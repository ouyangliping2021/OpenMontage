"""One fresh local browser-use session. Run in a child to isolate the SDK and event loop."""

import asyncio
import base64
import json
import logging
import os
from pathlib import Path
import sys

if __package__:
    from .public_http import get_once, public_target
else:  # executed by path, potentially with a separate browser-use environment
    from public_http import get_once, public_target


class PageRequests:
    """Fulfill CDP reads through the same checked transport as web_fetch."""

    def __init__(self, client):
        self.client = client
        self.tasks = set()
        self.slots = asyncio.Semaphore(6)
        self.requests = 0
        self.remaining = 12 * 1024 * 1024
        self.error = None

    def paused(self, event, session_id=None):
        task = asyncio.create_task(self.handle(event, session_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def handle(self, event, session_id):
        request = event["request"]
        key = event["requestId"]
        kind = event["resourceType"]
        self.requests += 1
        try:
            if (request["method"] != "GET" or self.requests > 64
                    or kind not in {"Document", "Script", "Stylesheet", "XHR", "Fetch"}):
                raise ValueError("Blocked browser request")
            async with self.slots:
                if self.remaining <= 0:
                    raise ValueError("Page exceeded the byte limit")
                status, headers, body = await asyncio.to_thread(get_once, request["url"], timeout=6)
                self.remaining -= len(body)
                if self.remaining < 0 or (kind == "Document" and status >= 400):
                    raise ValueError("Page unavailable")
        except Exception:
            if kind == "Document":
                self.error = "Document blocked, unavailable or too large"
            await self.client.send.Fetch.failRequest(
                params={"requestId": key, "errorReason": "BlockedByClient"}, session_id=session_id)
            return
        # Pass through navigation and security headers, never cookies or download instructions.
        keep = {"content-type", "location", "access-control-allow-origin", "content-security-policy",
                "x-content-type-options", "x-frame-options", "cross-origin-resource-policy"}
        fields = [{"name": k, "value": v} for k, v in headers.items() if k.lower() in keep]
        await self.client.send.Fetch.fulfillRequest(
            params={"requestId": key, "responseCode": status, "responseHeaders": fields,
                    "body": base64.b64encode(body).decode("ascii")}, session_id=session_id)


# Parameters are JSON-encoded by the Page API. No caller-supplied scripts or actions.
EXTRACT = """(selector, limit) => {
    const node = document.querySelector(selector);
    if (!node) return null;
    const text = (node.innerText || '').trim();
    const links = [];
    for (const a of node.querySelectorAll('a[href]')) {
        if (/^https?:$/.test(a.protocol) && a.innerText && !a.username && !a.password && a.href.length <= 2048)
            links.push({title: a.innerText.trim().slice(0, 160), url: a.href});
        if (links.length >= 20) break;
    }
    return {title: document.title.slice(0,500), text: text.slice(0,limit),
            truncated: text.length > limit, links};
}"""


async def browse(data, executable):
    from browser_use import Browser

    browser = Browser(
        executable_path=executable, headless=True, user_data_dir=Path.cwd() / "profile",
        downloads_path=Path.cwd() / "downloads", enable_default_extensions=False,
        auto_download_pdfs=False, accept_downloads=False, captcha_solver=False,
        # Other targets, WebSockets and workers cannot issue direct network requests.
        # Only the controlled tab is supplied responses by PageRequests.
        args=["--proxy-server=http://127.0.0.1:1", "--proxy-bypass-list=<-loopback>",
              "--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
    )
    try:
        await browser.start()
        page = await browser.new_page()
        client = browser.cdp_client
        reads = PageRequests(client)
        client.register.Fetch.requestPaused(reads.paused)
        sid = await page.session_id
        await client.send.Fetch.enable(params={"patterns": [{"urlPattern": "*"}]}, session_id=sid)
        await page.goto(data["url"])
        await asyncio.sleep(data.get("wait_ms", 1200) / 1000)
        for _ in range(data.get("scrolls", 0)):
            await page.evaluate("() => window.scrollBy(0, window.innerHeight)")
            await asyncio.sleep(0.4)
        if reads.error:
            raise ValueError(reads.error)
        url = await page.get_url()
        public_target(url)
        raw = await page.evaluate(EXTRACT, data.get("selector", "body"), data.get("max_chars", 12000))
        result = json.loads(raw) if raw else None
        if not result or not result.get("text"):
            raise ValueError("No rendered text for this selector")
        return dict(result, url=url)
    finally:
        await browser.kill()


async def main():
    logging.disable(logging.CRITICAL)
    data = json.load(sys.stdin)
    try:
        return {"data": await asyncio.wait_for(browse(data, sys.argv[1]), 30)}
    except ImportError:
        return {"error": "Install requirements-browser.txt in the browser Python environment"}
    except asyncio.TimeoutError:
        return {"error": "Headless page timed out"}
    except Exception as exc:
        return {"error": f"Headless read failed ({type(exc).__name__}). Check Chromium, URL and selector."}


if __name__ == "__main__":
    os.environ.update(BROWSER_USE_CONFIG_DIR=str(Path.cwd() / "config"), BROWSER_USE_SETUP_LOGGING="false",
                      ANONYMIZED_TELEMETRY="false", BROWSER_USE_CLOUD_SYNC="false", PYTHON_DOTENV_DISABLED="1")
    print(json.dumps(asyncio.run(main())))
