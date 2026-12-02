"""MCP 侧测试：examples/fast_common_base.py 注册的三个 tool。

单独运行：uv run pytest test/test_mcp.py -v
"""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from fast_common import McpMgr


@pytest.fixture()
def manager(demo_router):
    mgr = McpMgr()
    mgr.load_tools_info(demo_router.tools)
    return mgr


@pytest.fixture()
def server(manager):
    return manager.mcp


async def _tools_by_name(server):
    async with Client(server) as client:
        return {tool.name: tool for tool in await client.list_tools()}


async def test_tools_registered(server):
    tools = await _tools_by_name(server)
    assert set(tools) == {"readFile_httpversion", "readFile_mcpversion", "readFile_unpack"}


async def test_unpack_tool_schema_is_flat(server):
    """register_tool_unpack 应把模型字段展开成扁平的入参 schema。"""
    tool = (await _tools_by_name(server))["readFile_unpack"]
    schema = tool.inputSchema
    assert set(schema["properties"]) == {"file_path", "encoding"}
    assert schema["required"] == ["file_path"]
    assert "req_body" not in schema["properties"]


async def test_unpack_tool_call_returns_content(server, sample_file):
    async with Client(server) as client:
        result = await client.call_tool("readFile_unpack", {"file_path": str(sample_file)})
    assert result.content[0].text == "hello-fast-common"


async def test_unpack_tool_call_honours_encoding(server, gbk_file):
    async with Client(server) as client:
        result = await client.call_tool(
            "readFile_unpack", {"file_path": str(gbk_file), "encoding": "gbk"}
        )
    assert result.content[0].text == "你好世界"


async def test_unpack_tool_rejects_missing_required(server):
    async with Client(server) as client:
        with pytest.raises(ToolError):
            await client.call_tool("readFile_unpack", {"encoding": "utf-8"})


async def test_model_param_tool_keeps_nested_schema(server):
    """对照组：register_tool + 模型参数不会展开，仍是单个 req_body。"""
    tool = (await _tools_by_name(server))["readFile_httpversion"]
    assert list(tool.inputSchema["properties"]) == ["req_body"]


async def test_model_param_tool_call(server, sample_file):
    async with Client(server) as client:
        result = await client.call_tool(
            "readFile_httpversion", {"req_body": {"file_path": str(sample_file)}}
        )
    assert result.content[0].text == "hello-fast-common"


def test_special_listen_host():
    from fast_common.mcp_mgr import _is_special_listen_host

    assert _is_special_listen_host("0.0.0.0")
    assert _is_special_listen_host("127.0.0.1")
    assert not _is_special_listen_host("10.1.2.3")


def test_extra_ipv4_addresses_are_filtered():
    from fast_common.mcp_mgr import _collect_extra_ipv4_addresses, _EXCLUDED_NETWORKS

    import ipaddress

    for ip_str in _collect_extra_ipv4_addresses():
        addr = ipaddress.ip_address(ip_str)
        assert addr.version == 4
        assert not any(addr in net for net in _EXCLUDED_NETWORKS)


def test_delete_tool(manager, demo_router):
    manager.delete_tool(demo_router.tools[0].name)
    remaining = {tool.name for tool in manager.mcp._tool_manager._tools.values()}
    assert demo_router.tools[0].name not in remaining
