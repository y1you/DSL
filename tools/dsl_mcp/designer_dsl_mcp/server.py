"""stdio MCP tools for controlled Substance Designer DSL editing."""

from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from .client import DslMcpClient, DslMcpError


_MCP_HOST = os.environ.get("DSL_MCP_PUBLIC_HOST", "127.0.0.1")
try:
    _MCP_PORT = int(os.environ.get("DSL_MCP_PUBLIC_PORT", "18767"))
except ValueError:
    _MCP_PORT = 18767
mcp = FastMCP("Substance Designer DSL", host=_MCP_HOST, port=_MCP_PORT, streamable_http_path="/mcp", stateless_http=True)


def _client() -> DslMcpClient:
    endpoint = os.environ.get("DSL_MCP_URL", "http://127.0.0.1:18766")
    token = os.environ.get("DSL_MCP_TOKEN", "")
    if not token:
        raise DslMcpError("missing_token", "Set DSL_MCP_TOKEN to the token printed by the Designer DSL plugin.")
    try:
        timeout = max(0.1, float(os.environ.get("DSL_MCP_TIMEOUT", "15")))
    except ValueError:
        timeout = 15.0
    return DslMcpClient(endpoint, token, timeout)


def _call(operation) -> dict[str, Any]:
    try:
        return {"ok": True, "result": operation()}
    except DslMcpError as error:
        return {"ok": False, "error": error.as_dict()}


@mcp.tool()
def dsl_status() -> dict[str, Any]:
    """读取连接状态、编译器资源上限和任务状态。"""
    return _call(lambda: _client().status())


@mcp.tool()
def dsl_get_contract(section: str = "all") -> dict[str, Any]:
    """读取 DSL 规则、语法、函数、示例、注释规范及编译器资源上限。"""
    return _call(lambda: _client().contract(section))


@mcp.tool()
def dsl_list_graphs() -> dict[str, Any]:
    """列出已识别的函数图及其工程内宿主路径。"""
    return _call(lambda: _client().list_graphs())


@mcp.tool()
def dsl_get_graph_context(graph_id: str) -> dict[str, Any]:
    """读取目标图的源码、版本、宿主能力和最近诊断。"""
    return _call(lambda: _client().graph_context(graph_id))


@mcp.tool()
def dsl_get_graph_parameters(graph_id: str) -> dict[str, Any]:
    """读取指定函数图所属 Substance Graph 的 Graph Parameters 和 parameters_revision；创建前核对返回的目标图。"""
    return _call(lambda: _client().graph_parameters(graph_id))


@mcp.tool()
def dsl_create_graph_parameter(
    graph_id: str, identifier: str, type: str, default_value: bool | int | float | str | list[int | float],
    expected_parameters_revision: str, request_id: str,
    min: int | float | None = None, max: int | float | None = None,
    clamp: bool | None = None, step: int | float | None = None,
    visible_if: str | None = None, label: str | None = None, group: str | None = None,
) -> dict[str, Any]:
    """创建父级 Substance Graph 参数；先读取参数，核对目标并传 parameters_revision。支持 bool/int/int2/int3/int4/float/float2/float3/float4/string 默认值及 min/max/clamp/step/visible_if/label/group。既有 Identifier 不覆盖，不自动编译或保存工程。"""
    return _call(lambda: _client().create_graph_parameter(
        graph_id=graph_id, identifier=identifier, type=type, default_value=default_value,
        expected_parameters_revision=expected_parameters_revision, request_id=request_id,
        min=min, max=max, clamp=clamp, step=step, visible_if=visible_if, label=label, group=group,
    ))


@mcp.tool()
def dsl_get_graph_preview(graph_id: str) -> dict[str, Any]:
    """按需计算 Pixel Processor PNG。采样输入连接未经验证时画面可能误导；无采样依赖时可用于迭代。"""
    return _call(lambda: _client().graph_preview(graph_id))


@mcp.tool()
def dsl_submit_and_compile(graph_id: str, source: str, expected_revision: str, request_id: str) -> dict[str, Any]:
    """提交完整 DSL 源码并异步编译；采样源码须先逐端口写明所需图像、用途与备注。"""
    return _call(lambda: _client().submit(graph_id, source, expected_revision, request_id))


@mcp.tool()
def dsl_validate_source(source: str) -> dict[str, Any]:
    """校验完整 DSL 源码、采样端口说明和实时编译器诊断，不修改函数图。"""
    return _call(lambda: _client().validate(source))


@mcp.tool()
def dsl_get_job(job_id: str) -> dict[str, Any]:
    """读取 DSL 编译任务状态及可用于修复的结构化诊断。"""
    return _call(lambda: _client().job(job_id))


@mcp.tool()
def dsl_cancel_job(job_id: str) -> dict[str, Any]:
    """取消尚未提交 Designer 图修改的 DSL 编译任务。"""
    return _call(lambda: _client().cancel(job_id))


def main() -> None:
    transport = os.environ.get("DSL_MCP_TRANSPORT", "stdio").strip().lower()
    if transport in {"http", "streamable-http"}:
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
