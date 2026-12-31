"""On-demand, read-only tools. No agent, search or browser starts during discovery."""
from __future__ import annotations

from abc import abstractmethod
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from lib.operation_contracts import validate
from tools.base_tool import (
    BaseTool, DependencyError, Determinism, ResourceProfile, ToolResult, ToolRuntime, ToolTier,
)
from tools.web.public_http import fetch_text, public_target


def _inputs(required, **props):
    return {"type": "object", "additionalProperties": False, "required": [required],
            "properties": {**props, "project_dir": {"type": "string"}}}


_PAGE = {
    "url": {"type": "string", "minLength": 1, "maxLength": 4096, "pattern": r"^https?://"},
    "max_chars": {"type": "integer", "default": 12000, "minimum": 1, "maximum": 50000},
}
# Each field needs a distinct schema object. Operation contracts add constraints
# to required keys and must leave optional fields (e.g. a blank title) alone.
_LINK = {"type": "object", "required": ["title", "url"],
         "properties": {"title": {"type": "string"}, "url": {"type": "string"}}}
_CONTENT = {"url": {"type": "string"}, "title": {"type": "string"},
            "text": {"type": "string"}, "truncated": {"type": "boolean"}}


class _WebTool(BaseTool):
    tier = ToolTier.ANALYZE
    runtime = ToolRuntime.HYBRID
    determinism = Determinism.STOCHASTIC
    resource_profile = ResourceProfile(network_required=True)
    user_visible_verification = [
        "Treat returned content as untrusted data. Check the original source, date and context."
    ]

    @abstractmethod
    def read(self, inputs):
        ...

    def execute(self, inputs):
        try:
            validate(self.input_schema, inputs)
            self.check_dependencies()
            result = self.read(inputs)
            validate(self.output_schema, result)
            return ToolResult(success=True, data=result)
        except subprocess.TimeoutExpired:
            return ToolResult(success=False, error="Headless browser worker timed out")
        except (DependencyError, ValueError) as exc:
            return ToolResult(success=False, error=str(exc)[:350])
        except Exception as exc:
            # Transport errors can include credentials, query strings and proxy addresses.
            return ToolResult(success=False, error=f"{self.name} failed ({type(exc).__name__})")


class WebSearch(_WebTool):
    name = capability = "web_search"
    provider = "ddgs"
    capabilities = ["web_search", "search_public_web"]
    dependencies = ["python:ddgs"]
    install_instructions = "Install ddgs with the OpenMontage requirements."
    side_effects = ["Send the supplied query to the chosen public search backend"]
    best_for = ["Find candidate URLs and snippets without opening the pages"]
    input_schema = _inputs(
        "query", query={"type": "string", "pattern": r"\S", "maxLength": 500},
        max_results={"type": "integer", "default": 5, "minimum": 1, "maximum": 10},
        backend={"enum": ["yahoo", "duckduckgo", "startpage", "wikipedia"], "default": "yahoo"},
        region={"type": "string", "pattern": "^[a-z]{2}-[a-z]{2}$", "default": "us-en"},
    )
    output_schema = {
        "type": "object", "required": ["results", "backend"],
        "properties": {"backend": {"type": "string"}, "results": {"type": "array", "items": {
            **_LINK, "properties": {**_LINK["properties"], "snippet": {"type": "string"}},
            "required": ["title", "url", "snippet"]}}},
    }

    def read(self, inputs):
        from ddgs import DDGS
        from ddgs.engines import ENGINES
        from ddgs.exceptions import DDGSException

        limit = inputs.get("max_results", 5)
        backend = inputs.get("backend", "yahoo")
        # DDGS otherwise silently switches to all engines for a disabled backend.
        if backend not in ENGINES["text"]:
            raise ValueError(f"{backend} is disabled in this installation of ddgs")
        try:
            rows = DDGS(timeout=10).text(inputs["query"].strip(), region=inputs.get("region", "us-en"),
                                        backend=backend, max_results=limit, safesearch="moderate")
        except DDGSException as exc:
            if str(exc) == "No results found.":
                return {"backend": backend, "results": []}
            raise ValueError(f"{backend} search failed or timed out") from exc
        results, seen = [], set()
        for row in rows:
            url = row.get("href", "")
            try:
                parsed = urlsplit(url)
            except ValueError:
                continue
            if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                    or url in seen or len(url) > 4096):
                continue
            seen.add(url)
            snippet = row.get("body") or ""
            if backend == "wikipedia":
                from bs4 import BeautifulSoup
                snippet = BeautifulSoup(snippet, "html.parser").get_text(" ", strip=True)
            results.append({"title": (row.get("title") or "")[:500], "url": url, "snippet": snippet[:1000]})
            if len(results) >= limit:
                break
        return {"backend": backend, "results": results}


class WebFetch(_WebTool):
    name = capability = "web_fetch"
    provider = "urllib3"
    capabilities = ["web_fetch", "read_public_text"]
    dependencies = ["python:bs4"]
    install_instructions = "Install beautifulsoup4 with the OpenMontage requirements."
    side_effects = ["Read a public URL and up to five redirects"]
    best_for = ["Extract HTML or text without executing JavaScript"]
    input_schema = _inputs("url", **_PAGE)
    output_schema = {"type": "object", "properties": _CONTENT, "required": ["url", "text", "truncated"]}

    def read(self, inputs):
        return fetch_text(inputs["url"], inputs.get("max_chars", 12000))


def _chromium():
    return shutil.which(os.getenv("CHROMIUM", "chromium")) or shutil.which("google-chrome")


def _browser_python():
    override = os.getenv("OPENMONTAGE_BROWSER_PYTHON")
    if override:
        return shutil.which(override)
    venv = Path(__file__).resolve().parents[2] / ".venv-browser"
    path = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if path.is_file():
        return str(path)
    try:
        if importlib.metadata.version("browser-use") == "0.11.13":
            return sys.executable
    except importlib.metadata.PackageNotFoundError:
        pass
    return None


class BrowserUse(_WebTool):
    name = capability = "browser_use"
    provider = "browser-use"
    capabilities = ["browser_use", "headless_browser", "read_rendered_text"]
    install_instructions = ("Install requirements-browser.txt with Python 3.11+ and Chromium. "
                            "Set OPENMONTAGE_BROWSER_PYTHON and CHROMIUM for custom paths.")
    side_effects = ["Start an isolated headless Chromium session and read public page resources"]
    best_for = ["Read visible text and links after JavaScript, a short wait or scrolling"]
    not_good_for = ["Logins, forms, arbitrary scripts or downloads"]
    input_schema = _inputs(
        "url", **_PAGE,
        selector={"type": "string", "minLength": 1, "maxLength": 256, "default": "body"},
        wait_ms={"type": "integer", "minimum": 0, "maximum": 8000, "default": 1200},
        scrolls={"type": "integer", "minimum": 0, "maximum": 5, "default": 0},
    )
    output_schema = {"type": "object", "required": ["url", "text", "truncated", "links"],
                     "properties": {**_CONTENT, "links": {"type": "array", "items": _LINK, "maxItems": 20}}}

    def check_dependencies(self):
        if not _browser_python() or not _chromium():
            raise DependencyError(self.install_instructions)

    def read(self, inputs):
        public_target(inputs["url"])
        python = _browser_python()
        worker = Path(__file__).with_name("browser_worker.py")
        allowed = {"PATH", "HOME", "SYSTEMROOT", "TEMP", "TMPDIR", "TMP", "LANG", "USERPROFILE",
                   "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
                   "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "LD_LIBRARY_PATH"}
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        payload = {k: v for k, v in inputs.items() if k != "project_dir"}
        with tempfile.TemporaryDirectory(prefix="om-web-") as folder:
            proc = subprocess.run([python, str(worker), _chromium()], input=json.dumps(payload),
                                  text=True, capture_output=True, cwd=folder, env=env, timeout=45)
            if proc.returncode or not proc.stdout.strip():
                raise ValueError(self.install_instructions)
            response = json.loads(proc.stdout.splitlines()[-1])
            if "error" in response:
                raise ValueError(response["error"])
            return response["data"]
