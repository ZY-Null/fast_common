"""端到端 MCP 测试：真实启动 streamable-http 服务，再用 fastmcp 客户端连进去。

和 test_mcp.py（进程内内存传输）互补：这里走真实的 HTTP 传输，
覆盖命令行启动 -> uvicorn -> MCP 握手 -> tools/list -> tools/call -> 业务函数
这一整条链路。

单独运行：uv run pytest test/test_e2e_mcp.py -v
"""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp.types import TextContent

pytestmark = pytest.mark.e2e


@pytest.fixture()
async def tools(calc_mcp_url):
    async with Client(calc_mcp_url) as client:
        return {tool.name: tool for tool in await client.list_tools()}


async def call_tool(url, name, arguments):
    async with Client(url) as client:
        return await client.call_tool(name, arguments)


async def tool_text(url, name, arguments):
    result = await call_tool(url, name, arguments)
    assert len(result.content) == 1
    block = result.content[0]
    assert isinstance(block, TextContent), f"unexpected content type: {type(block)}"
    return block.text


def input_schema(tool) -> dict:
    """取 tool 的入参 schema（MCP SDK v2 用 input_schema，旧版本是 inputSchema）。"""
    schema = getattr(tool, "input_schema", None)
    if schema is None:
        schema = tool.inputSchema  # fastmcp 2.x / MCP SDK v1
    return schema


EXPECTED_TOOLS = {"calc_calc_add", "calc_calc_sub", "calc_calc_mul", "calc_calc_div", "calc_calc_concat", "calc_calc_ping"}


async def test_tools_listed_over_http(tools):
    assert set(tools) == EXPECTED_TOOLS


@pytest.mark.parametrize(
    ("name", "props", "required"),
    [
        ("calc_calc_add", ["a", "b"], ["a", "b"]),
        ("calc_calc_sub", ["a", "b"], ["a", "b"]),
        ("calc_calc_mul", ["a", "b"], ["a", "b"]),
        ("calc_calc_div", ["a", "b"], ["a", "b"]),
        ("calc_calc_concat", ["parts", "sep"], ["parts"]),
        ("calc_calc_ping", [], None),
    ],
)
async def test_tool_input_schemas_are_flat(tools, name, props, required):
    """无论 register_tool 还是 register_tool_unpack，MCP 侧都应是扁平入参。"""
    schema = input_schema(tools[name])
    assert list(schema.get("properties", {})) == props
    assert schema.get("required") == required
    for nested in ("req_body", "operands"):
        assert nested not in schema.get("properties", {})


async def test_concat_schema_array_type(tools):
    """list[str] 字段应被描述成 JSON array，而不是被拍平成字符串。"""
    parts = input_schema(tools["calc_calc_concat"])["properties"]["parts"]
    assert parts["type"] == "array"
    assert parts["items"]["type"] == "string"


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("calc_calc_add", {"a": 1, "b": 2}, "3.0"),
        ("calc_calc_add", {"a": -1.5, "b": 0.5}, "-1.0"),
        ("calc_calc_sub", {"a": 5, "b": 2}, "3.0"),
        ("calc_calc_mul", {"a": 3, "b": 4}, "12.0"),
        ("calc_calc_div", {"a": 8, "b": 2}, "4.0"),
        ("calc_calc_concat", {"parts": ["a", "b"], "sep": "-"}, "a-b"),
        ("calc_calc_concat", {"parts": ["x", "y"]}, "xy"),
    ],
)
async def test_tool_calls_over_http(calc_mcp_url, name, arguments, expected):
    assert await tool_text(calc_mcp_url, name, arguments) == expected


async def test_ping_tool_over_http(calc_mcp_url):
    result = await call_tool(calc_mcp_url, "calc_calc_ping", {})
    assert result.structured_content == {"status": "ok", "service": "calc"}


async def test_division_by_zero_raises_tool_error(calc_mcp_url):
    with pytest.raises(ToolError):
        await call_tool(calc_mcp_url, "calc_calc_div", {"a": 1, "b": 0})


async def test_missing_required_argument_raises_tool_error(calc_mcp_url):
    with pytest.raises(ToolError):
        await call_tool(calc_mcp_url, "calc_calc_add", {"a": 1})


async def test_unknown_tool_raises(calc_mcp_url):
    with pytest.raises(ToolError):
        await call_tool(calc_mcp_url, "calc_nope", {})


async def test_server_survives_a_failing_call(calc_mcp_url):
    """一次失败的 tool 调用不该影响后续请求。"""
    with pytest.raises(ToolError):
        await call_tool(calc_mcp_url, "calc_calc_div", {"a": 1, "b": 0})
    assert await tool_text(calc_mcp_url, "calc_calc_add", {"a": 2, "b": 3}) == "5.0"
