"""Offline coverage for the optional web adapters and the existing project guard."""

import asyncio
import json
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import yaml

from lib.checkpoint import init_project, write_checkpoint
from lib.execution_limits import usage_report
from lib.operation_contracts import contract, validate_result
from lib.production import execute_tool, next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import PolicyDenied
from tools.base_tool import ToolStatus
from tools.tool_registry import ToolRegistry
from tools.web import WEB_TOOLS, adapters, public_http
from tools.web.__main__ import main
from tools.web.browser_worker import PageRequests


def sample(name="trim"):
    path = Path(__file__).parents[2] / "examples/production" / f"{name}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_discovery_is_offline_and_leaves_plans_unchanged(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: pytest.fail("unexpected DNS"))
    monkeypatch.setattr(adapters.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected process"))
    registry = ToolRegistry()
    registry.ensure_discovered("tools.web")
    assert set(registry.list_all()) == set(WEB_TOOLS)
    for name in WEB_TOOLS:
        tool = registry.get(name)
        assert not tool.fallback_tools and not tool.fallback
        spec = contract(tool, "run")
        assert spec["network"] and not registry.find_fallback(name)
        with pytest.raises(ValueError):
            validate_result(spec, {"metadata": True}, [])
    plan = Plan.model_validate(sample())
    assert [step.name for step in plan.steps] == ["compose"]
    assert set(plan.steps[0].tools).isdisjoint(WEB_TOOLS)


@pytest.mark.parametrize("mode", ["auto", "direct", "director", "promo"])
def test_no_workflow_enables_or_runs_web_tools(tmp_path, monkeypatch, mode):
    from lib.direct import run

    for tool in (adapters.WebSearch, adapters.WebFetch, adapters.BrowserUse):
        monkeypatch.setattr(tool, "execute", lambda *a: pytest.fail("implicit web call"))
    if mode == "auto":
        project = init_project(mode, title="Auto", pipeline_dir=tmp_path, production_plan=sample("auto"))
    else:
        project = tmp_path / mode
        data = sample("relay" if mode == "direct" else "director")
        if mode == "promo":
            data["director_profile"] = "promo"
        run(project, "plan", data)
    plan = load_plan(project)
    assert not plan.permissions.allow_web_search
    assert all(set(step.tools).isdisjoint(WEB_TOOLS) for step in plan.steps)
    assert usage_report(project)["calls"] == 0


@pytest.mark.parametrize("name", WEB_TOOLS)
def test_project_scope_does_not_grant_implicit_access(tmp_path, monkeypatch, name):
    data = sample()
    data["steps"][0]["tools"].append(name)
    with pytest.raises(ValueError, match="Web search is disabled"):
        Plan.model_validate(data)
    data["steps"][0]["tools"].remove(name)
    data.update(research="gap_fill", permissions={"allow_network": True, "allow_web_search": True})
    p = init_project("private", title="Test", pipeline_dir=tmp_path, production_plan=data)
    write_checkpoint(tmp_path, p.name, "compose", "in_progress", {})
    with pytest.raises(PolicyDenied, match="during compose"):
        execute_tool(p, name, {})
    monkeypatch.setenv("OPENMONTAGE_PROJECT", str(p))
    monkeypatch.setattr("sys.argv", ["tools.web", name, "{}"])
    assert main() == 1
    assert usage_report(p)["calls"] == 0


def test_explicit_project_call_only_charges_one_call(monkeypatch, tmp_path):
    data = sample()
    data.update(research="gap_fill", permissions={"allow_network": True, "allow_web_search": True})
    data["steps"][0].update(tools=["web_fetch"], operations={"web_fetch": ["run"]})
    p = init_project("allowed", title="Test", pipeline_dir=tmp_path, production_plan=data)
    write_checkpoint(tmp_path, p.name, "compose", "in_progress", {})
    before = (p / "checkpoint_compose.json").read_bytes()
    monkeypatch.setattr(public_http, "get_once", lambda url: (200, {"Content-Type": "text/plain"}, b"hello"))
    result = execute_tool(p, "web_fetch", {"url": "https://example.org/"})
    assert result.success and result.data["text"] == "hello"
    assert usage_report(p)["calls"] == 1
    assert next_action(p)["stage"] == "compose"
    assert (p / "checkpoint_compose.json").read_bytes() == before


def test_search_structured_results_and_no_auto_fetch(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(public_http, "get_once", lambda *a: pytest.fail("unexpected fetch"))
    rows = [{"href": url, "title": "题目", "body": "摘录"} for url in (
        "javascript:alert(1)", "https://example.org/", "https://example.org/", "https://example.net/")]
    search = Mock(return_value=rows)
    monkeypatch.setattr("ddgs.DDGS", lambda timeout: SimpleNamespace(text=search))
    monkeypatch.setattr("sys.argv", ["tools.web", "web_search", '{"query":"网页","max_results":2}'])
    assert main() == 0
    found = json.loads(capsys.readouterr().out)
    assert [r["url"] for r in found["results"]] == ["https://example.org/", "https://example.net/"]
    assert found["results"][0]["snippet"] == "摘录"
    assert not list(tmp_path.iterdir())
    search.return_value = []
    assert adapters.WebSearch().execute({"query": "example"}).data["results"] == []
    assert search.call_count == 2


@pytest.mark.parametrize("url", [
    "http://127.0.0.1", "http://127.1", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
    "http://169.254.169.254/", "https://10.0.0.1", "file:///etc/hosts", "https://a:b@example.org/",
    "http://192.168.0.1/", "https://example.org:22/", "http://[fe80::1]/",
])
def test_private_targets_and_unsupported_urls(url):
    with pytest.raises(ValueError):
        public_http.public_target(url)


def test_fetch_redirect_rechecked_and_limited(monkeypatch):
    original = public_http.get_once
    monkeypatch.setattr(public_http, "get_once", lambda url: (
        (302, {"Location": "http://127.0.0.1/"}, b"") if "example" in url else original(url)))
    result = adapters.WebFetch().execute({"url": "https://example.org/"})
    assert not result.success and "public destinations" in result.error
    monkeypatch.setattr(public_http, "get_once", lambda url: (302, {"Location": "/loop"}, b""))
    assert "Too many redirects" in adapters.WebFetch().execute({"url": "https://example.org/"}).error


def test_fetch_html_and_truncation(monkeypatch):
    html = "<title>测试</title><nav>omit</nav><main>主要内容<script>omit</script></main>"
    response = (200, {"Content-Type": "text/html"}, html.encode())
    monkeypatch.setattr(public_http, "get_once", Mock(side_effect=[(301, {"Location": "/new"}, b""), response]))
    result = adapters.WebFetch().execute({"url": "https://example.org/old", "max_chars": 3})
    assert result.data == {"url": "https://example.org/new", "title": "测试", "text": "主要内", "truncated": True}


def test_browser_explicit_only_sdk_isolated_and_missing_dep(monkeypatch):
    monkeypatch.setattr(adapters, "_browser_python", lambda: None)
    tool = adapters.BrowserUse()
    assert tool.get_status() == ToolStatus.UNAVAILABLE
    assert not tool.execute({"url": "https://example.org/"}).success
    monkeypatch.setattr(adapters, "_browser_python", lambda: "/python")
    monkeypatch.setattr(adapters, "_chromium", lambda: "/chrome")
    monkeypatch.setattr(adapters, "public_target", lambda url: None)
    monkeypatch.setenv("SECRET_KEY", "no forwarding")
    page = {"url": "https://example.org/", "title": "Rendered", "text": "OK", "truncated": False, "links": []}
    worker = Mock(return_value=SimpleNamespace(returncode=0, stdout=json.dumps({"data": page})))
    monkeypatch.setattr(adapters.subprocess, "run", worker)
    for invalid in ({"wait_ms": 9000}, {"scrolls": 6}, {"script": "alert(1)"}, {"headless": False}):
        assert not tool.execute({"url": page["url"], **invalid}).success
    assert not worker.called
    assert tool.execute({"url": page["url"], "selector": "main"}).data == page
    assert worker.call_count == 1
    kwargs = worker.call_args.kwargs
    assert not Path(kwargs["cwd"]).exists()
    assert "SECRET_KEY" not in kwargs["env"] and kwargs["timeout"] == 45


def test_browser_rejects_private_subresources_and_posts():
    fetch = SimpleNamespace(failRequest=AsyncMock(), fulfillRequest=AsyncMock())
    reads = PageRequests(SimpleNamespace(send=SimpleNamespace(Fetch=fetch)))
    for method, url in [("GET", "http://127.0.0.1/"), ("POST", "https://example.org/")]:
        event = {"requestId": "id", "resourceType": "Fetch", "request": {"method": method, "url": url}}
        asyncio.run(reads.handle(event, "sid"))
    assert fetch.failRequest.await_count == 2 and not fetch.fulfillRequest.called


def test_search_stays_with_requested_backend(monkeypatch):
    from ddgs.engines import ENGINES
    from ddgs.exceptions import DDGSException

    search = Mock(side_effect=[DDGSException("No results found."), DDGSException("timeout")])
    monkeypatch.setattr("ddgs.DDGS", lambda timeout: SimpleNamespace(text=search))
    monkeypatch.setattr(adapters.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected process"))
    tool = adapters.WebSearch()
    inputs = {"query": "岳麓山", "region": "cn-zh", "backend": "wikipedia"}
    empty = tool.execute(inputs)
    assert empty.success and empty.data == {"backend": "wikipedia", "results": []}
    validate_result(contract(tool, "run"), empty.data, [])
    assert not tool.execute(inputs).success
    monkeypatch.delitem(ENGINES["text"], "wikipedia")
    assert "disabled" in tool.execute(inputs).error
    assert search.call_count == 2
    assert all(call.kwargs["backend"] == "wikipedia" for call in search.call_args_list)


def test_reject_mixed_public_and_private_dns(monkeypatch):
    addresses = [(0, 0, 0, "", (ip, 443)) for ip in ("8.8.8.8", "127.0.0.1")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: addresses)
    with pytest.raises(ValueError, match="public destinations"):
        public_http.public_target("https://example.org/")


def test_direct_read_pins_ip_and_limits_bytes(monkeypatch):
    from unittest.mock import MagicMock

    monkeypatch.setattr(public_http, "public_target", lambda url: ("example.org", 443, "8.8.8.8"))
    monkeypatch.setattr(public_http.requests.utils, "get_environ_proxies", lambda url: {})
    pool = MagicMock()
    response = pool.return_value.urlopen.return_value
    response.status, response.headers = 200, {}
    response.read.return_value = b"abcd"
    monkeypatch.setattr(public_http.urllib3, "HTTPSConnectionPool", pool)
    with pytest.raises(ValueError, match="byte limit"):
        public_http.get_once("https://example.org/page", limit=3)
    assert pool.call_args.args == ("8.8.8.8", 443)
    assert pool.call_args.kwargs["server_hostname"] == "example.org"
    response.read.assert_called_once_with(4, decode_content=False)
    response.close.assert_called_once()


def test_browser_only_forwards_allowed_headers(monkeypatch):
    fetch = SimpleNamespace(failRequest=AsyncMock(), fulfillRequest=AsyncMock())
    reads = PageRequests(SimpleNamespace(send=SimpleNamespace(Fetch=fetch)))
    headers = {"Content-Type": "text/html", "Set-Cookie": "session=abc", "Content-Disposition": "attachment"}
    get = Mock(return_value=(200, headers, b"ok"))
    monkeypatch.setattr("tools.web.browser_worker.get_once", get)
    event = {"requestId": "id", "resourceType": "Document",
             "request": {"method": "GET", "url": "https://example.org/"}}
    asyncio.run(reads.handle(event, "sid"))
    fields = fetch.fulfillRequest.await_args.kwargs["params"]["responseHeaders"]
    assert fields == [{"name": "Content-Type", "value": "text/html"}]
    reads.requests = 64
    asyncio.run(reads.handle(event, "sid"))
    assert fetch.failRequest.await_count == 1 and get.call_count == 1
