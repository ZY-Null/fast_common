from dataclasses import dataclass, field
from typing import Literal, Callable, Optional, Type, get_type_hints
from pydantic import BaseModel
from functools import wraps
import inspect
from functools import wraps, update_wrapper

def unpack_model(model_class, in_body: bool = False):
    """
    装饰器：保持离散参数签名，同时确保类型注解正确

    in_body: 为 True 时把每个字段标注为 FastAPI 的 Body 字段，
             使展开后的离散参数仍然走 JSON 请求体（否则 FastAPI 会把标量参数当作 query 参数）。
             MCP 侧不需要，保持 False 即可。
    """
    def decorator(func):
        # 获取模型字段
        fields = model_class.model_fields
        # 构建新的参数列表和类型注解
        parameters = []
        new_annotations = {}
        for field_name, field_info in fields.items():
            # 获取字段类型注解
            annotation = field_info.annotation
            if annotation is None:
                # 如果字段没有显式注解，尝试从默认值推断或使用 Any
                from typing import Any
                annotation = Any
            # 创建参数
            default = field_info.default if not field_info.is_required() else inspect.Parameter.empty
            if in_body:
                from typing import Annotated
                from fastapi import Body
                annotation = Annotated[annotation, Body(description=field_info.description)]
            param = inspect.Parameter(
                name=field_name,
                kind=inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=default,
                annotation=annotation
            )
            parameters.append(param)
            new_annotations[field_name] = annotation
        # 保留原始函数的返回类型注解
        original_hints = get_type_hints(func)
        if 'return' in original_hints:
            new_annotations['return'] = original_hints['return']
        # 创建新签名
        new_sig = inspect.Signature(parameters)
        # 创建包装函数
        @wraps(func)
        async def wrapper(**kwargs):
            # 这里直接调用原函数，参数验证由 MCP 服务器处理
            return await func(**kwargs)
        # 使用 update_wrapper 来保留更多属性
        wrapper = update_wrapper(wrapper, func)
        # 更新签名和注解
        wrapper.__signature__ = new_sig
        wrapper.__annotations__ = new_annotations
        return wrapper
    return decorator

HTTP_REQ_TYPE = Literal["GET","POST","PUT","DELETE","PATCH"]

@dataclass
class ToolsInfo:
    method: HTTP_REQ_TYPE
    url: str
    name: str
    description: str
    callback: Callable[[any], any]
    param_model: Optional[Type[BaseModel]] = None


@dataclass
class ApiRouterInfo:
    prefix: str = ""
    tags: list[str] = field(default_factory=list[str])
    tools: list[ToolsInfo] = field(default_factory=list[ToolsInfo])

    def register_tool(self, tool_name: str, method: HTTP_REQ_TYPE, url: str, tool_description: str):
        def decorator(func: Callable):
            if all(tool.name != tool_name for tool in self.tools):
                toolInfo: ToolsInfo = ToolsInfo(
                    method=method,
                    url=url,
                    name=tool_name,
                    description=tool_description,
                    param_model=None,
                    callback=func
                )
                self.tools.append(toolInfo)
            return func
        return decorator
    
    def register_tool_unpack(self, tool_name: str, method: HTTP_REQ_TYPE, url: str, tool_description: str, arg_model: Type[BaseModel]):
        def decorator(func: Callable):
            if all(tool.name != tool_name for tool in self.tools):
                toolInfo: ToolsInfo = ToolsInfo(
                    method=method,
                    url=url,
                    name=tool_name,
                    description=tool_description,
                    param_model=arg_model,
                    callback=func
                )
                self.tools.append(toolInfo)
            return func
        return decorator
