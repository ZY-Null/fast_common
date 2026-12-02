"""加减乘除 + 字符串拼接的示例服务，同时也是 e2e 测试的被测对象。

同一个 router 既能当 REST 接口，也能注册成 MCP tool：

    python examples/fast_common_calc.py api 8000
    python examples/fast_common_calc.py mcp streamable-http 10086

函数体贴近真实业务（不返回常量），所以测试用真实请求校验时，
能覆盖参数传输、类型转换、错误传播、返回值序列化这一整条链路。
"""

from fastapi import Body
from pydantic import BaseModel, Field

from fast_common import ApiRouterInfo
from fast_common.start_server import run_service

router = ApiRouterInfo(prefix="/calc", tags=["CALC"])


class BinaryOperands(BaseModel):
    a: float = Field(..., description="左操作数")
    b: float = Field(..., description="右操作数")


class ConcatInput(BaseModel):
    parts: list[str] = Field(..., description="待拼接的字符串列表")
    sep: str = Field(default="", description="连接符")


@router.register_tool_unpack(
    tool_name="calc_add",
    method="POST",
    url="/add",
    tool_description="两数相加",
    arg_model=BinaryOperands,
)
async def add(operands: BinaryOperands) -> float:
    return operands.a + operands.b


@router.register_tool_unpack(
    tool_name="calc_sub",
    method="POST",
    url="/sub",
    tool_description="两数相减",
    arg_model=BinaryOperands,
)
async def sub(operands: BinaryOperands) -> float:
    return operands.a - operands.b


@router.register_tool(
    tool_name="calc_mul",
    method="POST",
    url="/mul",
    tool_description="两数相乘（离散参数写法）",
)
async def mul(
    a: float = Body(..., description="左操作数"),
    b: float = Body(..., description="右操作数"),
) -> float:
    return a * b


@router.register_tool_unpack(
    tool_name="calc_div",
    method="POST",
    url="/div",
    tool_description="两数相除，除数为 0 时报错",
    arg_model=BinaryOperands,
)
async def div(operands: BinaryOperands) -> float:
    if operands.b == 0:
        raise ValueError("division by zero")
    return operands.a / operands.b


@router.register_tool_unpack(
    tool_name="calc_concat",
    method="POST",
    url="/concat",
    tool_description="按连接符拼接字符串列表",
    arg_model=ConcatInput,
)
async def concat(req: ConcatInput) -> str:
    return req.sep.join(req.parts)


@router.register_tool(
    tool_name="calc_ping",
    method="GET",
    url="/ping",
    tool_description="健康检查，无参数、GET 方法",
)
async def ping():
    return {"status": "ok", "service": "calc"}


if __name__ == "__main__":
    run_service([router])
