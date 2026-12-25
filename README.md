# fast_common

用一套声明在 fastapi 路由和 fastmcp 工具之间复用同一份业务实现：写一个 `async` 函数，
挂到 `ApiRouterInfo` 上，既可以作为 REST 接口暴露，也可以注册成 MCP tool。
分组靠 `ApiRouterInfo(prefix, tags)`，路由靠注册时的 `method` / `url`。

示例见 `examples/fast_common_base.py`。

## 安装

```bash
uv sync            # 或 uv pip install -e .
```

依赖（下限即当前验证通过的版本）：

| 包 | 版本 | 说明 |
| --- | --- | --- |
| `fastapi` | >= 0.165.0 | 走 starlette 1.x |
| `fastmcp` | >= 4.2.6,< 5 | 基于 mcp SDK 2.x |
| `pydantic` | >= 2.14.4 | |
| `uvicorn` | >= 0.55.0 | |

测试另需 `pytest`、`pytest-asyncio`、`httpx2`（在 dev 依赖组里）。

Python：`requires-python = ">=3.13"`，`.python-version` 钉在 `3.14`。
3.13.13 和 3.14.5 / 3.14.10 上都跑过全量用例。3.11/3.12 不再保证可用
（锁文件里已经不再保留 cp311/cp312 的 wheel）。

关于 `httpx` / `httpx2`：新版这一栈已经整体切到 `httpx2`
（`mcp` 2.x、`starlette` 1.x 的 `TestClient` 都用它，源码里是
`import httpx2 as httpx`），装完之后环境里不会再有旧的 `httpx`。
所以业务代码和测试都直接 `import httpx2 as httpx`，不要写 `import httpx`，
否则在新环境里是 ImportError。

## 快速开始

```python
from fast_common import ApiRouterInfo, McpMgr, FastapiMgr
from pydantic import BaseModel, Field

router = ApiRouterInfo(prefix="/demo", tags=["DEMO"])

class ReadParam(BaseModel):
    file_path: str = Field(..., description="文件路径")
    encoding: str = Field(default="utf-8", description="解码方式")

@router.register_tool(tool_name="readFile", method="POST", url="/read-file", tool_description="读取文件")
async def read_file(file_path: str, encoding: str = "utf-8"):
    with open(file_path, "r", encoding=encoding) as f:
        return f.read()

def run_mcp():
    mgr = McpMgr()
    mgr.load_tools_info(router.tools)
    mgr.run(port=10086)

def run_http():
    mgr = FastapiMgr()
    mgr.load_tools_router(router)
    mgr.startServer(port=8000)
```

## 两种注册方式

`ApiRouterInfo` 提供两个装饰器，区别只在“参数怎么描述”。

| | `register_tool` | `register_tool_unpack` |
| --- | --- | --- |
| 函数签名 | 自己写离散参数（推荐），或写一个 pydantic 模型参数 | 固定一个 `BaseModel` 参数 |
| MCP tool 入参 schema | 跟函数签名一致 | 由 `arg_model` 的字段展开成扁平参数 |
| HTTP 入参 | 跟函数签名一致（标量参数是 query，`Body(...)` 是 body） | 由 `arg_model` 的字段展开成扁平 JSON body |
| 适用场景 | 新接口的默认选择 | 参数较多、想集中做校验/复用模型的老代码 |

```python
@router.register_tool_unpack(
    tool_name="readFile_unpack",
    method="POST",
    url="/read-file-one-model",
    tool_description="单个 BaseModel 作为参数",
    arg_model=ReadParam,
)
async def read_file_one_model(req_body: ReadParam):
    with open(req_body.file_path, "r", encoding=req_body.encoding) as f:
        return f.read()
```

上面的工具对 MCP 客户端暴露的参数是 `file_path`、`encoding` 两个扁平字段，
对 HTTP 客户端也是一个扁平的 JSON body：

```json
{"file_path": "/tmp/a.txt", "encoding": "utf-8"}
```

而不是 `{"req_body": {...}}`。字段的 `description`、是否有默认值都会带到 openapi / tool schema 里。

## `unpack_model`

`fast_common.unpack_model(model_class, in_body=False)` 是上面展开动作的实现：

- 按 `model_class.model_fields` 重建函数的 `__signature__` / `__annotations__`，
  让 fastmcp、fastapi 都按离散参数来看待这个函数；
- 业务函数仍然收到一个 `BaseModel` 实例（框架内用 `model_validate(params)` 组装）；
- `in_body=True` 时给每个字段加上 `fastapi.Body` 标注。FastAPI 对普通标量参数的默认处理是
  **query 参数**，不加这个标注，展开后的 HTTP 接口会变成 `?file_path=...` 形式，
  而且没有 body。`McpMgr` 走默认 `False`，`FastapiMgr` 走 `True`。

需要自己写动态工具时可以直接用：

```python
from fast_common import unpack_model

@unpack_model(ReadParam)
async def my_tool(**params):
    return await impl(ReadParam.model_validate(params))
```

## McpMgr

| 方法 | 说明 |
| --- | --- |
| `add_tools(fn, tool_name, tool_desc)` | 直接按函数签名注册一个 tool |
| `add_tool_dynamic(tool_info, tool_name=None, tags=None)` | 按 `ToolsInfo` 注册；带 `param_model` 时自动展开 |
| `load_tools_info(tools_info, *, prefix="", tags=None)` | 批量注册；`prefix` 会拼成 `<prefix>_<name>`，`tags` 透传给 fastmcp |
| `run(port=None, host="0.0.0.0")` | 以 `streamable-http` 启动，端口默认 10086 |
| `run_mcp_service(transport, port=None, host="0.0.0.0")` | `stdio` / `sse` / `streamable-http` 三选一 |
| `delete_tool(name)` | 运行时移除 tool |

`load_tools_info` 的 `prefix` 与 FastAPI 把 router 的 prefix 拼进 path 对应：
`load_tools_info(router.tools, prefix="calc")` 会把 `calc_add` 注册成 `calc_calc_add`，
客户端在扁平的 tool 列表里也能看出工具属于哪个 router。`start_server.run_service`
会自动取 `router.prefix` 的最后一段作为前缀（`/icenter_app` → `icenter_app`），
并把 `router.tags` 作为 fastmcp tags 传下去（出现在 tools/list 的
`_meta.fastmcp.tags` 里）。重名 tool 会被跳过并打 warning，不会静默覆盖。

`delete_tool` 在 fastmcp 2.x / 3.x / 4.x 上都能用：优先调 `FastMCP.remove_tool`，
没有就退到 `_local_provider.remove_tool`（3.x/4.x 把注册表搬进了 provider），
再退到 `_tool_manager.remove_tool`；三条路都没有时抛 `RuntimeError` 而不是静默失败。

`host` 默认 `0.0.0.0`。当监听 `0.0.0.0`、`::`、`localhost`、`127.0.0.1`、`::1` 时，
启动前会额外把本机各网卡的访问地址打印出来，方便直接复制给客户端：

```
INFO:     Uvicorn running on http://10.137.204.207:10086 (Press CTRL+C to quit)
```

地址收集会排除 `192.0.0.0/8`、`127.0.0.0/8`、`172.0.0.0/8`，保留 `10.0.0.0/8` 等网段。

## FastapiMgr

| 方法 | 说明 |
| --- | --- |
| `load_tools_router(api_router)` | 把一个 `ApiRouterInfo` 挂成 APIRouter（带 prefix/tags） |
| `startServer(port)` | `uvicorn` 起服务，host 目前写死 `0.0.0.0` |

FastAPI 文档地址：`http://127.0.0.1:<port>/docs`。

## 命令行入口

`fast_common/start_server.py` 提供了一个基于 `sys.argv` 的简易启动器：

```bash
python -m fast_common.start_server api 8000
python -m fast_common.start_server mcp streamable-http 10086
python -m fast_common.start_server mcp stdio
```

- 第 1 个参数：`api` 或 `mcp`
- `api`：第 2 个参数是端口
- `mcp`：第 2 个参数是传输方式，第 3 个参数是端口

解析出来的参数会以 JSON 打印到 **stderr**。stdio 传输下 stdout 是 MCP 协议通道，
任何非协议输出都不能写 stdout，否则客户端会解析失败。

以 root / sudo 运行会直接报错退出。业务侧用法：

```python
from fast_common.start_server import run_service
run_service([router])
```

注意：当前 `mcp_main` 只把 `transport`、`port` 透传给 `run_mcp_service`，
`host` 还没有做成命令行参数，只能用默认的 `0.0.0.0`。

## 测试

```bash
uv sync                                  # 装 dev 依赖（pytest / pytest-asyncio）
uv run pytest -q                         # 单元测试（进程内，默认）
uv run pytest -q -m e2e                  # 端到端测试（真实启动服务）
uv run pytest -q -m ""                   # 全部
```

分两层，分别回答不同的问题：

进程内（`test/test_api.py`、`test/test_mcp.py`，20 个用例）
直接 import `examples/fast_common_base.py` 的 router，用 `TestClient` 和
fastmcp 的内存 `Client` 打。快（3 秒内），覆盖路由注册、扁平入参、必填校验、
openapi/schema 形状这些纯逻辑。

端到端（`test/test_e2e_api.py`、`test/test_e2e_mcp.py`，45 个用例）
用 `subprocess` 真实启动 `examples/fast_common_calc.py`，等端口就绪后
用 `httpx2` / fastmcp `Client` 连上去。覆盖的是
命令行参数解析 -> uvicorn 监听 -> 协议握手 -> 参数传输 -> 业务函数 -> 序列化 / 错误传播
这一整条链路，断言的就是真实客户端会收到的响应。

`examples/fast_common_calc.py` 是这套 e2e 的被测对象：加减乘除 + 字符串拼接
（`/calc/add`、`/calc/sub`、`/calc/mul`、`/calc/div`、`/calc/concat`、`/calc/ping`），
同一个 router 既能 `api 8000` 起 REST，也能 `mcp streamable-http 10086` 起 MCP。
业务函数做真实计算而不是返回常量，所以断言能真的校验参数有没有正确送达。

几处刻意的设计：

- 端口用 `bind(("127.0.0.1", 0))` 现取，避免写死端口在并行/CI 上撞车
- 服务用 `start_new_session=True` 起在独立进程组，teardown 按进程组收，
  失败时把服务自身的 stdout/stderr 一起打出来方便定位
- e2e API 的 `httpx2.Client` 禁用了 keep-alive 复用（`max_keepalive_connections=0`）：
  uvicorn 在未捕获异常（500）之后会 RST 掉那条连接，复用会得到 `ReadError`，
  那是 uvicorn 的行为，不是被测代码的问题
- `-m e2e` 用例默认不跑（`addopts = "-m 'not e2e'"`），CI 里想跑就显式加 `-m ""`

回归有效性：把 `@unpack_model(ModelType, in_body=True)` 改回 `@unpack_model(ModelType)`，
e2e API 会有 17 个用例失败（扁平 body 变成 query、422 和 500 全部错位）；
把 MCP 侧的展开去掉，e2e MCP 整体报错。这两组用例不是摆设。


## 依赖大版本升级记录（fastapi 0.128→0.165 / fastmcp 2.14→4.2）

升级后全部 65 个用例通过，且 `-W error::DeprecationWarning` 下也干净。
实际踩到的差异只有四处，其余 API 保持兼容：

1. `httpx` → `httpx2`
   `mcp` 2.x 直接依赖 `httpx2`，`starlette` 1.x 的 `TestClient` 里写的是
   `import httpx2 as httpx`（找不到才回落旧包）。升完之后环境里没有 `httpx` 了，
   任何 `import httpx` 都会 ImportError，测试代码统一改成 `import httpx2 as httpx`。

2. `FastMCP.remove_tool` 没了
   fastmcp 3.x/4.x 把 tool 注册表从 `_tool_manager` 搬到了 provider，
   `remove_tool` 只剩在 `mcp._local_provider` 上。`McpMgr.delete_tool` 因此改成
   三条路依次尝试（见上文），同时支持 2.x 和 3.x/4.x。

3. MCP SDK v2 把 `Tool.inputSchema` 改名 `input_schema`
   fastmcp 只在旧名上留了弃用兼容层（访问会打 `FastMCPDeprecationWarning`）。
   测试里改成读 `input_schema`，并对旧版本保留 `inputSchema` 回落。
   另外注意服务端 `mcp.list_tools()` 返回的是 fastmcp 的 `FunctionTool`（字段叫
   `parameters`），只有**客户端** `Client.list_tools()` 拿到的才是协议层
   `mcp.types.Tool`（字段叫 `input_schema`）。断言协议形状要用客户端那一侧。

4. `mcp._tool_manager` 不存在了
   测试原来用它枚举已注册 tool，改成公开的 `await mcp.list_tools()`。

确认没变的：`FunctionTool.from_function(fn, name=, description=)`、
`FastMCP.tool(name_or_fn=, name=, description=)`、`FastMCP.run(transport=, host=, port=)`、
`stdio`/`sse`/`streamable-http` 三种传输（`sse` 在 4.2.6 上实测仍可用）、
FastAPI 的 `add_api_route(name=, path=, endpoint=, methods=, description=)`、
`TestClient`，以及 `unpack_model` 那套 `__signature__` 改写。

## 与 icenter `api_collect/src/fast_common` 的同步记录

- `unpack_model` 从 `mcp_mgr.py` 移到 `public.py`，并由 `fast_common` 顶层导出
- `FastapiMgr` 的 `param_model` 分支也改用 `unpack_model`（此前只有 MCP 侧用了）
- `McpMgr.run` / `run_mcp_service` 增加 `host` 参数，特殊监听地址额外打印网卡访问地址
- `start_server.run_service` 的参数回显改走 stderr（兼容 stdio）
- 本仓库额外修复：`unpack_model` 增加 `in_body` 选项，保证展开后 HTTP 入参仍走 JSON body，
  而不是被 FastAPI 当成 query 参数
