"""Run inside the production image with networking disabled."""
import asyncio
import unittest
from unittest.mock import patch

from playwright.async_api import Browser
from hosted_browser import browser_tool


class HostedBrowser(unittest.IsolatedAsyncioTestCase):
    async def test_recovers_from_disconnected_browser(self):
        original = Browser.new_context
        launches = 0
        async def disconnect_first(browser, **kwargs):
            nonlocal launches
            launches += 1
            if launches == 1:
                await browser.close()
            return await original(browser, **kwargs)

        html = '<body>Hello Sidekick<script>document.body.innerText="unexpected"</script></body>'
        with patch("hosted_browser.fetch_html", return_value=html), patch.object(Browser, "new_context", disconnect_first):
            reply = await browser_tool({"example.org"}).ainvoke("https://example.org")
        self.assertEqual(reply, "Hello Sidekick")
        self.assertEqual(launches, 2)


if __name__ == "__main__":
    unittest.main()
