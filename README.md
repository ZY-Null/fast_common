# fast_common

用一套声明在 fastapi 路由和 fastmcp 工具之间复用同一份业务实现：写一个 `async` 函数，
挂到 `ApiRouterInfo` 上，既可以作为 REST 接口暴露，也可以注册成 MCP tool。
分组靠 `ApiRouterInfo(prefix, tags)`，路由靠注册时的 `method` / `url`。

示例见 `examples/fast_common_base.py`。

## 安装

```bash
uv pip install -e .
```

依赖：`fastapi`、`fastmcp`、`pydantic`、`uvicorn`。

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
| `add_tool_dynamic(tool_info)` | 按 `ToolsInfo` 注册；带 `param_model` 时自动展开 |
| `load_tools_info(tools_info)` | 批量注册（`router.tools` 直接丢进来） |
| `run(port=None, host="0.0.0.0")` | 以 `streamable-http` 启动，端口默认 10086 |
| `run_mcp_service(transport, port=None, host="0.0.0.0")` | `stdio` / `sse` / `streamable-http` 三选一 |
| `delete_tool(name)` | 运行时移除 tool |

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
uv sync                       # 装 dev 依赖（pytest / pytest-asyncio）
uv run pytest test/test_api.py -v   # FastAPI 侧
uv run pytest test/test_mcp.py -v   # MCP 侧
uv run pytest -q                    # 全部
```

两个文件都直接加载 `examples/fast_common_base.py` 里的 `router`，不另造夹具数据：

- `test/test_api.py`：用 `TestClient` 打三个路由，覆盖扁平 body 是否生效、
  缺必填字段是否 422、用 query 传参是否被拒、编码参数是否生效、
  openapi 里 `read-file-unpack` 是否只有 requestBody 而没有 query 参数
- `test/test_mcp.py`：用 fastmcp 的 `Client` 走内存传输，覆盖 tool 是否注册、
  `readFile_unpack` 的入参 schema 是否扁平（`file_path`/`encoding`，required 只有前一个）、
  能否真正调用成功、缺必填参数是否报 `ToolError`，以及 host/IP 收集这两个工具函数

`test_unpack_body_is_flat_not_nested` / `test_unpack_rejects_query_params` 是给
`in_body` 那个坑留的回归用例：把 `@unpack_model(ModelType, in_body=True)` 改回
`@unpack_model(ModelType)`，这两个连同另外 4 个用例会一起失败。


## 与 icenter `api_collect/src/fast_common` 的同步记录

- `unpack_model` 从 `mcp_mgr.py` 移到 `public.py`，并由 `fast_common` 顶层导出
- `FastapiMgr` 的 `param_model` 分支也改用 `unpack_model`（此前只有 MCP 侧用了）
- `McpMgr.run` / `run_mcp_service` 增加 `host` 参数，特殊监听地址额外打印网卡访问地址
- `start_server.run_service` 的参数回显改走 stderr（兼容 stdio）
- 本仓库额外修复：`unpack_model` 增加 `in_body` 选项，保证展开后 HTTP 入参仍走 JSON body，
  而不是被 FastAPI 当成 query 参数
