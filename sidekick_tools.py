import os
from contextlib import asynccontextmanager
from pathlib import Path

from langchain_community.agent_toolkits import FileManagementToolkit
from langchain_community.tools.wikipedia.tool import WikipediaQueryRun
from langchain_community.utilities import GoogleSerperAPIWrapper, WikipediaAPIWrapper
from langchain_core.tools import Tool


def workspace_tools(workspace: Path):
    workspace.mkdir(parents=True, exist_ok=True)
    files = FileManagementToolkit(
        root_dir=str(workspace.resolve()),
        selected_tools=["read_file", "write_file", "list_directory"],
    )
    tools = files.get_tools() + [WikipediaQueryRun(api_wrapper=WikipediaAPIWrapper())]
    if os.getenv("SERPER_API_KEY"):
        search = GoogleSerperAPIWrapper()
        tools.append(Tool(name="search", func=search.run, coroutine=search.arun,
                          description="Search the web for publicly available information."))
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
