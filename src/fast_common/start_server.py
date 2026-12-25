#!/usr/bin/env python
# -*- coding: utf-8 -*-
from fast_common import McpMgr, FastapiMgr
from fast_common.public import ApiRouterInfo
import json
from datetime import datetime
import os
from pydantic import BaseModel
from typing import Literal
from sys import argv as input_param
import sys
from itertools import zip_longest


class McpServiceType(BaseModel):
    mcp_type: McpMgr.MCP_TRANSPORT = "streamable-http"
    service_port: int|None = None


class ApiServiceType(BaseModel):
    service_port: int|None = None

class ServiceArgs(BaseModel):
    service_type: Literal["api", "mcp"] = "api"
    mcp_args: McpServiceType = McpServiceType.model_validate({})
    api_args: ApiServiceType = ApiServiceType.model_validate({})
    

def parser_input_param()->ServiceArgs:
    args: ServiceArgs = ServiceArgs.model_validate({})
    service_args = input_param[1:]
    if len(service_args) == 0:
        return args
    service_type = service_args[0]
    args.service_type = service_type
    def make_param(field_names: list[str], _params: list):
        return dict(zip_longest(field_names, _params, fillvalue=None))
    
    if args.service_type == "api":
        args.api_args = ApiServiceType.model_validate(make_param(["service_port"], service_args[1:]))
    elif args.service_type == "mcp":
        args.mcp_args = McpServiceType.model_validate(make_param(["mcp_type","service_port",], service_args[1:]))
    return args

def is_root():
    """检查当前进程是否以 root 用户权限运行（包括 sudo）"""
    euid = os.geteuid()
    return euid == 0  # 检查有效用户 ID (EUID)


def mcp_main(args: McpServiceType, routers: list[ApiRouterInfo]):
    mcp_instance = McpMgr()
    """ get all mcp intf """
    for router in routers:
        # 把 router 的 prefix 拼进 tool 名（与 FastAPI 的 path 前缀一致），
        # 这样 MCP 客户端在扁平工具列表里也能看出工具属于哪个 router。
        # 前缀取 prefix 的最后一段（/icenter_app -> icenter_app），避免 /a/b 这种多级前缀
        # 把名字拉得过长。
        prefix = router.prefix.strip("/").split("/")[-1].replace("-", "_")
        mcp_instance.load_tools_info(router.tools, prefix=prefix, tags=set(router.tags or ()))
        
    mcp_instance.run_mcp_service(*args.model_dump().values())


def service_main(service_port: int|None, routers: list[ApiRouterInfo]):
    server = FastapiMgr()
    """ get all mcp intf """
    for router in routers:
        server.load_tools_router(router)
    server.startServer(port=service_port)


def _run_service(args: ServiceArgs, routers: list[ApiRouterInfo]):
    if is_root():
        print(
            "\033[1;31;47mError: It is said that you run this program with root-authority.\033[0m"
        )
        print("\033[1;31;47mError: The program should not be run as root.\033[0m")
        print("\033[1;31;47mError: The program should not be run with sudo.\033[0m")
        print(
            "\033[1;31;47mError: You should run this program as an regular user!\033[0m"
        )
        exit(1)
    if args.service_type == "api":
        service_main(args.api_args.service_port, routers)
    elif args.service_type == "mcp":
        mcp_main(args.mcp_args, routers)

def run_service(routers: list[ApiRouterInfo]| None = None):
    args = parser_input_param()
    # stdio 传输下 stdout 是 MCP 协议通道，任何非协议输出都必须走 stderr
    print(args.model_dump_json(indent=4, ensure_ascii=False), file=sys.stderr)
    arg_routers = []
    if routers != None:
        arg_routers = routers
    _run_service(args, arg_routers)


if __name__ == "__main__":
    run_service()
