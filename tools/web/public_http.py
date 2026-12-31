"""Bounded public GETs shared by the text reader and the isolated browser worker."""

import ipaddress
import os
import socket
import ssl
from urllib.parse import urljoin, urlsplit

import certifi
import requests
import urllib3


MAX_BYTES = 2 * 1024 * 1024
REDIRECTS = {301, 302, 303, 307, 308}


def public_target(url):
    if not url or len(url) > 4096 or "\\" in url or any(ord(c) <= 32 for c in url):
        raise ValueError("Expected a public HTTP(S) URL")
    parsed = urlsplit(url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
            or "%" in parsed.hostname or parsed.port not in (None, 80, 443)):
        raise ValueError("Use a public HTTP(S) URL without credentials on port 80 or 443")
    # Resolve the IDNA spelling used by the transport, not a second Unicode mapping.
    host = urlsplit(requests.Request("GET", url).prepare().url).hostname.rstrip(".")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for entry in addresses:
        addr = ipaddress.ip_address(entry[4][0])
        if addr.version == 6 and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback:
            raise ValueError("Only public destinations are allowed")
    if not addresses:
        raise ValueError("No public address found")
    return host, port, addresses[0][4][0]


def get_once(url, *, timeout=10, limit=MAX_BYTES):
    """Resolve each hop before connecting. Pin direct sockets, preserving SNI and Host.

    When configured, the operator's HTTP(S) proxy is the trusted outbound resolver.
    Do not pick up cookies, netrc credentials or any caller-provided headers.
    """
    host, port, ip = public_target(url)
    request = requests.Request("GET", url).prepare()
    parts = urlsplit(request.url)
    headers = {"Host": parts.netloc, "Accept-Encoding": "identity", "User-Agent": "OpenMontage/1.0"}
    proxy = requests.utils.select_proxy(request.url, requests.utils.get_environ_proxies(request.url))
    ca = (os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE")
          or os.getenv("SSL_CERT_FILE") or certifi.where())
    tls = ssl.create_default_context(cafile=ca)
    if proxy:
        pool = urllib3.ProxyManager(proxy, ssl_context=tls)
        target = request.url
    elif parts.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(ip, port, server_hostname=host, assert_hostname=host, ssl_context=tls)
        target = request.path_url
    else:
        pool = urllib3.HTTPConnectionPool(ip, port)
        target = request.path_url
    with pool:
        response = pool.urlopen("GET", target, headers=headers, redirect=False, retries=False,
                                timeout=urllib3.Timeout(total=timeout), preload_content=False)
        try:
            if response.status in REDIRECTS:
                return response.status, response.headers, b""
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Unexpected compressed response")
            body = response.read(limit + 1, decode_content=False)
            if len(body) > limit:
                raise ValueError("Response exceeds the byte limit")
            return response.status, response.headers, body
        finally:
            response.close()


def fetch_text(url, max_chars):
    from bs4 import BeautifulSoup

    for _ in range(6):
        status, headers, body = get_once(url)
        if status not in REDIRECTS:
            break
        if not headers.get("Location"):
            raise ValueError("Missing redirect URL")
        url = urljoin(url, headers["Location"])
    else:
        raise ValueError("Too many redirects")
    if not 200 <= status < 300:
        raise ValueError(f"HTTP {status}")
    kind = headers.get("Content-Type", "").split(";")[0].strip().lower()
    title = ""
    encoding = None
    if "charset=" in headers.get("Content-Type", "").lower():
        encoding = requests.utils.get_encoding_from_headers(headers)
    if kind in {"text/html", "application/xhtml+xml"}:
        soup = BeautifulSoup(body, "html.parser", from_encoding=encoding)
        if soup.title:
            title = soup.title.get_text(" ", strip=True)[:500]
        for node in soup(["script", "style", "template", "noscript", "nav", "footer", "svg"]):
            node.decompose()
        main = soup.find("main") or soup.find("article") or soup.body or soup
        text = main.get_text("\n", strip=True)
    elif kind in {"text/plain", "text/markdown", "application/json", "text/csv"}:
        text = body.decode(encoding or "utf-8", errors="replace").strip()
    else:
        raise ValueError("Expected HTML, plain text, Markdown, JSON or CSV")
    if not text.strip():
        raise ValueError("No readable text in response")
    return dict(url=url, title=title, text=text[:max_chars], truncated=len(text) > max_chars)
