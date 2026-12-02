from fastmcp import FastMCP
from fastmcp.tools import FunctionTool
from fast_common import ToolsInfo
from typing import Literal
from fast_common.public import unpack_model
import ipaddress
import socket

# 特殊监听地址：仅当以这些地址监听时，才额外打印各网卡的访问地址
_SPECIAL_LISTEN_HOSTS = {"0.0.0.0", "::", "localhost", "127.0.0.1", "::1"}

# 需要排除的本地地址网段（不额外打印）
_EXCLUDED_NETWORKS = [
    ipaddress.ip_network("192.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("172.0.0.0/8"),
]


def _collect_extra_ipv4_addresses() -> list[str]:
    """收集本地所有 IPv4 地址，排除 192/8、127/8、172/8 网段后返回。

    保留类似公网的 IPv4 地址，包括 10.0.0.0/8 网段。
    """
    candidates: set[str] = set()

    # 1) 通过主机名解析出的地址
    try:
        _, _, addr_list = socket.gethostbyname_ex(socket.gethostname())
        candidates.update(addr_list)
    except OSError:
        pass

    # 2) 通过 UDP 连接获取出口地址（可拿到本机主地址）
    try:
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp_sock.connect(("8.8.8.8", 80))
            candidates.add(str(udp_sock.getsockname()[0]))
        finally:
            udp_sock.close()
    except OSError:
        pass

    # 3) 遍历所有网卡接口地址
    try:
        for index, name in socket.if_nameindex():
            try:
                for info in socket.getaddrinfo(name, None, socket.AF_INET):
                    candidates.add(info[4][0])
            except OSError:
                continue
    except (OSError, AttributeError):
        pass

    result = []
    for ip_str in candidates:
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if addr.version != 4:
            continue
        if any(addr in net for net in _EXCLUDED_NETWORKS):
            continue
        result.append(ip_str)
    return sorted(result)


def _print_extra_listen_info(port: int):
    """当以特殊地址(0.0.0.0/localhost等)监听时，为每个本机地址额外打印访问入口。"""
    for ip_str in _collect_extra_ipv4_addresses():
        print(f"INFO:     Uvicorn running on http://{ip_str}:{port} (Press CTRL+C to quit)")


def _is_special_listen_host(host: str) -> bool:
    """检测监听地址是否为 localhost / 0.0.0.0 等特殊地址。"""
    return host in _SPECIAL_LISTEN_HOSTS


class McpMgr:
    MCP_TRANSPORT = Literal["stdio", "sse", "streamable-http"]
    def __init__(self):
        self.mcp = FastMCP(name="vscode mcp_server", version="0.0.0")
        pass

    def add_tools(self, fn: callable, tool_name: str, tool_desc: str):
        new_tool = FunctionTool.from_function(fn, name=tool_name, description=tool_desc)
        self.mcp.add_tool(new_tool)

    def add_tool_dynamic(self, tool_info: ToolsInfo):
        if tool_info.param_model is not None:
            ModelType = tool_info.param_model
            @unpack_model(ModelType)
            async def callback_func(**params):
                return await tool_info.callback(ModelType.model_validate(params))
            self.mcp.tool(name_or_fn=callback_func, name=tool_info.name, description=tool_info.description)
        else:
            self.mcp.tool(name_or_fn=tool_info.callback, name=tool_info.name, description=tool_info.description)

    def load_tools_info(self, tools_info: list[ToolsInfo]):
        for tool_info in tools_info:
            self.add_tool_dynamic(tool_info)

    def run(self, port: int|None = None, host: str = "0.0.0.0"):
        """ 
        使用streamable-http启动mcp服务，其他的方式(sse, stdio等通过run_mcp_service实现)
        """
        mcp_port = port
        if mcp_port is None:
            mcp_port = 10086
        if _is_special_listen_host(host):
            _print_extra_listen_info(mcp_port)
        self.mcp.run(transport="streamable-http", host=host, port=mcp_port)
    
    def delete_tool(self, name: str):
        """移除一个已注册的 tool。

        fastmcp 2.x 在 FastMCP 上直接暴露 remove_tool；3.x/4.x 把注册表搬到
        provider 里，入口变成 provider.remove_tool(name, version=None)。
        两种都试一下，避免升级依赖后这个方法静默失效。
        """
        remover = getattr(self.mcp, "remove_tool", None)
        if callable(remover):
            remover(name)
            return
        provider = getattr(self.mcp, "_local_provider", None)
        if provider is not None and callable(getattr(provider, "remove_tool", None)):
            provider.remove_tool(name)
            return
        tool_manager = getattr(self.mcp, "_tool_manager", None)
        if tool_manager is not None and callable(getattr(tool_manager, "remove_tool", None)):
            tool_manager.remove_tool(name)
            return
        raise RuntimeError(
            f"this fastmcp version exposes no way to remove a tool (tried "
            f"FastMCP.remove_tool / _local_provider / _tool_manager)"
        )
    
    def run_mcp_service(self, transport: MCP_TRANSPORT, port:int|None = None, host: str = "0.0.0.0"):
        if transport == "stdio":
            self.mcp.run(transport=transport)
        else:
            if _is_special_listen_host(host):
                _print_extra_listen_info(port if port is not None else 8000)
            self.mcp.run(transport=transport, host=host, port=port)