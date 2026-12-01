import os
import asyncio
from time import monotonic
from contextlib import asynccontextmanager
from pathlib import Path

from langchain_community.agent_toolkits import FileManagementToolkit
from langchain_community.tools.wikipedia.tool import WikipediaQueryRun
from langchain_community.utilities import GoogleSerperAPIWrapper, WikipediaAPIWrapper
from langchain_core.tools import tool
from artifacts import write_tool


def workspace_tools(workspace: Path):
    workspace.mkdir(parents=True, exist_ok=True)
    files = FileManagementToolkit(
        root_dir=str(workspace.resolve()),
        selected_tools=["read_file", "list_directory"],
    )
    tools = files.get_tools() + [write_tool(workspace), WikipediaQueryRun(api_wrapper=WikipediaAPIWrapper())]
    if os.getenv("SERPER_API_KEY"):
        provider = GoogleSerperAPIWrapper()
        search_lock = asyncio.Lock()
        next_search = 0.0

        @tool
        async def search(query: str) -> str:
            """Search the public web."""
            nonlocal next_search
            async with search_lock:
                await asyncio.sleep(max(0, next_search - monotonic()))
                next_search = monotonic() + 1
            return await provider.arun(query)

        tools.append(search)
    return tools


@asynccontextmanager
async def local_browser_tools():
    from playwright.async_api import async_playwright
    from langchain_community.agent_toolkits import PlayWrightBrowserToolkit

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            yield PlayWrightBrowserToolkit.from_browser(async_browser=browser).get_tools()
        finally:
            await browser.close()
