import httpx
import pytest

from redcheck_mcp.api import NOT_AUTHENTICATED, UNAVAILABLE, RedCheckAPI, RedCheckError
from redcheck_mcp.config import Config, ConfigError

pytestmark = pytest.mark.anyio


def client(handler) -> RedCheckAPI:
    return RedCheckAPI("http://redcheck.test", "secret", transport=httpx.MockTransport(handler))


async def failing_with(response: httpx.Response) -> RedCheckError:
    with pytest.raises(RedCheckError) as caught:
        await client(lambda request: response).get("/x")
    return caught.value


async def test_sends_the_bearer_token_and_drops_empty_params():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json=[])

    await client(handler).get("/tasks", params={"from": "2026-12-01", "active": None, "deleted": True})
    assert seen == {"auth": "Bearer secret", "params": {"from": "2026-12-01", "deleted": "true"}}


async def test_problem_detail_becomes_the_message():
    error = await failing_with(httpx.Response(404, json={"title": "Not Found", "status": 404, "detail": "Task not found"}))
    assert str(error) == "Task not found"
    assert error.status == 404


async def test_field_errors_are_listed():
    error = await failing_with(httpx.Response(400, json={
        "detail": "Request validation failed",
        "fieldErrors": [{"field": "title", "message": "Title is required"}],
    }))
    assert str(error) == "Request validation failed title: Title is required"


async def test_plain_text_errors_are_kept_when_short():
    error = await failing_with(httpx.Response(400, text="No pending tasks to analyze."))
    assert str(error) == "No pending tasks to analyze."


async def test_empty_errors_get_a_generic_message():
    assert str(await failing_with(httpx.Response(403))) == "You are not allowed to do this."
    assert str(await failing_with(httpx.Response(404))) == "Not found."


async def test_401_says_the_token_is_missing_or_expired():
    assert str(await failing_with(httpx.Response(401))) == NOT_AUTHENTICATED


async def test_server_errors_never_leak_their_body():
    error = await failing_with(httpx.Response(500, json={"detail": "NullPointerException at line 42"}))
    assert str(error) == UNAVAILABLE


async def test_network_failures_say_redcheck_is_unavailable():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(RedCheckError, match="unavailable"):
        await client(handler).get("/x")


async def test_bodies_json_text_and_empty():
    assert await client(lambda r: httpx.Response(200, json={"a": 1})).get("/x") == {"a": 1}
    assert await client(lambda r: httpx.Response(200, text='{"plan": []}')).get("/x") == {"plan": []}
    assert await client(lambda r: httpx.Response(200, text="started")).get("/x") == "started"
    assert await client(lambda r: httpx.Response(204)).get("/x") is None


def test_config_reads_the_environment():
    config = Config.from_env({"REDCHECK_API_URL": "http://api/ ", "REDCHECK_API_TOKEN": " t ", "MCP_PORT": "9000"})
    assert config == Config(api_url="http://api", api_token="t", host="127.0.0.1", port=9000)


def test_config_needs_the_api_url_and_a_numeric_port():
    with pytest.raises(ConfigError, match="REDCHECK_API_URL"):
        Config.from_env({})
    with pytest.raises(ConfigError, match="MCP_PORT"):
        Config.from_env({"REDCHECK_API_URL": "http://api", "MCP_PORT": "eighty"})
