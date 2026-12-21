"""用官方 MCP 客户端对当前 Pixel Processor 做编译与图像预览实机验证。"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


SOURCE = '''float2 uv = get_float2("$pos");
float bend = sin(uv.y * 12.0) * 0.12;
float rings = sin((uv.x + bend) * 24.0);
float grain = sin((uv.x + bend * 0.4) * 90.0 + sin(uv.y * 18.0) * 0.7);
return 0.5 + rings * 0.3 + grain * 0.08;'''


def unpack(response):
    payload = response.structuredContent
    if not isinstance(payload, dict) or not payload.get("ok"):
        raise RuntimeError(f"MCP tool failed: {response.content}")
    return payload["result"]


async def main() -> None:
    token = os.environ.get("DSL_MCP_TOKEN", "")
    if not token:
        raise RuntimeError("Set DSL_MCP_TOKEN before running the verifier.")
    url = os.environ.get("DSL_MCP_HTTP_URL", "http://127.0.0.1:18766/mcp")
    variant = os.environ.get("DSL_PREVIEW_VARIANT", "1")
    source = (SOURCE if variant == "1" else SOURCE.replace("24.0", "35.0")
              .replace("90.0", "64.0").replace("18.0", "9.0"))
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=45.0) as client:
        async with streamable_http_client(url, http_client=client, terminate_on_close=False) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                names = {item.name for item in (await session.list_tools()).tools}
                if "dsl_get_graph_preview" not in names:
                    raise RuntimeError("Loaded DSL plugin does not expose dsl_get_graph_preview.")
                contract = unpack(await session.call_tool("dsl_get_contract", {"section": "functions"}))
                functions = {item["name"] for item in contract["functions"]}
                if not {"sin", "get_float2"}.issubset(functions):
                    raise RuntimeError("The running compiler lacks required test functions.")
                listed = unpack(await session.call_tool("dsl_list_graphs", {}))
                graph_id = listed.get("active_graph_id") or listed.get("editor_active_graph_id")
                if not graph_id:
                    raise RuntimeError("No active DSL graph. Open the Pixel Processor's DSL tab.")
                context = unpack(await session.call_tool("dsl_get_graph_context", {"graph_id": graph_id}))
                if not context.get("preview", {}).get("available"):
                    raise RuntimeError(f"Active graph is not a supported Pixel Processor: {context.get('label')}")
                validated = unpack(await session.call_tool("dsl_validate_source", {"source": source}))
                if not validated.get("success"):
                    raise RuntimeError(f"DSL validation failed: {validated.get('diagnostics')}")
                submitted = unpack(await session.call_tool("dsl_submit_and_compile", {
                    "graph_id": graph_id, "source": source,
                    "expected_revision": context["revision"], "request_id": f"preview-live-{uuid4().hex}",
                }))
                job_id = submitted["job"]["job_id"]
                for _ in range(120):
                    job = unpack(await session.call_tool("dsl_get_job", {"job_id": job_id}))
                    if job["state"] in {"succeeded", "failed", "conflict", "cancelled"}:
                        break
                    await asyncio.sleep(0.5)
                else:
                    raise RuntimeError("Compilation did not finish within 60 seconds.")
                if job["state"] != "succeeded":
                    raise RuntimeError(f"Compilation {job['state']}: {job.get('diagnostics')}")
                preview_response = await session.call_tool("dsl_get_graph_preview", {"graph_id": graph_id})
                preview = unpack(preview_response)
                image_items = [item for item in preview_response.content if item.type == "image"]
                if len(image_items) != 1:
                    raise RuntimeError("Preview did not return one MCP image content block.")
                image_data = base64.b64decode(image_items[0].data, validate=True)
                if not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise RuntimeError("Preview content is not a PNG.")
                destination = Path(__file__).resolve().parents[2] / "dist" / f"visual-preview-live-v{variant}.png"
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(image_data)
                print(json.dumps({
                    "graph_id": graph_id,
                    "label": context.get("label"),
                    "job_state": job["state"],
                    "node_count": job.get("result", {}).get("node_count"),
                    "preview": preview,
                    "png_path": str(destination),
                    "png_bytes": len(image_data),
                }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        print(f"[DSL visual preview verifier] {error}", file=sys.stderr)
        raise
