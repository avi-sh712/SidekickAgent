"""Read-only public HTTPS pages on owner-configured hosts."""
import asyncio
import http.client
import ipaddress
import socket
import ssl
from contextlib import closing
from urllib.parse import urlsplit

from langchain_core.tools import tool


def fetch_html(url, allowed_hosts):
    parsed = urlsplit(url)
    host = parsed.hostname
    if (parsed.scheme != "https" or parsed.port not in (None, 443) or parsed.username is not None
            or parsed.password is not None or host not in allowed_hosts):
        raise ValueError("Page is outside the configured HTTPS host allowlist.")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(item[4][0]) for item in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
        raise ValueError("Host must resolve to public addresses.")
    # Connect to the checked address, preserving TLS hostname verification.
    with closing(http.client.HTTPSConnection(host, timeout=8)) as conn:
        with socket.create_connection((str(ips[0]), 443), timeout=8) as raw:
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            conn.request("GET", path, headers={"Accept": "text/html", "Accept-Encoding": "identity"})
            res = conn.getresponse()
            if res.status != 200 or res.headers.get_content_type() != "text/html":
                raise ValueError("Expected an HTML page with HTTP 200.")
            body = res.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise ValueError("Page exceeds the 1 MiB limit.")
            return body.decode(res.headers.get_content_charset() or "utf-8", errors="replace")


async def render(html):
    from playwright.async_api import async_playwright
    # Each read owns a new browser. A disconnected process is discarded.
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            context = await browser.new_context(java_script_enabled=False, offline=True,
                                                service_workers="block", accept_downloads=False)
            await context.route("**/*", lambda route: route.abort())
            page = await context.new_page()
            await page.set_content(html, wait_until="domcontentloaded", timeout=5000)
            return (await page.locator("body").inner_text(timeout=5000))[:16000]
        finally:
            await browser.close()


def browser_tool(allowed_hosts):
    @tool
    async def read_web_page(url: str) -> str:
        """Read the visible text of an HTML page from a configured public HTTPS host."""
        from playwright.async_api import Error
        html = await asyncio.to_thread(fetch_html, url, allowed_hosts)
        try:
            return await render(html)
        except Error:
            return await render(html)
    return read_web_page
