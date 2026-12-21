"""Authenticated HTTP client for the DSL plugin's loopback MCP bridge."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class DslMcpError(RuntimeError):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {"code": self.code, "message": str(self)}
        if self.details is not None:
            value["details"] = self.details
        return value


class DslMcpClient:
    def __init__(self, base_url: str, token: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def status(self) -> dict[str, Any]: return self._get("/status")
    def contract(self, section: str = "all") -> dict[str, Any]: return self._get("/contract", {"section": section})
    def list_graphs(self) -> dict[str, Any]: return self._get("/graphs")
    def graph_context(self, graph_id: str) -> dict[str, Any]: return self._get("/context", {"graph_id": graph_id})
    def graph_parameters(self, graph_id: str) -> dict[str, Any]: return self._get("/parameters", {"graph_id": graph_id})
    def create_graph_parameter(self, **arguments: Any) -> dict[str, Any]: return self._post("/parameters/create", arguments)
    def graph_preview(self, graph_id: str) -> dict[str, Any]:
        return self._get("/preview", {"graph_id": graph_id}, timeout=max(self.timeout, 45.0))
    def job(self, job_id: str) -> dict[str, Any]: return self._get("/job", {"job_id": job_id})
    def submit(self, graph_id: str, source: str, expected_revision: str, request_id: str) -> dict[str, Any]:
        return self._post("/submit", {"graph_id": graph_id, "source": source, "expected_revision": expected_revision, "request_id": request_id})
    def validate(self, source: str) -> dict[str, Any]: return self._post("/validate", {"source": source})
    def cancel(self, job_id: str) -> dict[str, Any]: return self._post("/cancel", {"job_id": job_id})

    def _get(self, path: str, query: dict[str, str] | None = None,
             timeout: float | None = None) -> dict[str, Any]:
        url = self.base_url + path
        if query:
            url += "?" + urlencode(query)
        return self._request(Request(url, headers=self._headers(), method="GET"), timeout)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = self._headers()
        headers["Content-Type"] = "application/json; charset=utf-8"
        return self._request(Request(self.base_url + path, data=payload, headers=headers, method="POST"))

    def _headers(self) -> dict[str, str]:
        return {"Accept": "application/json", "X-DSL-MCP-Token": self.token}

    def _request(self, request: Request, timeout: float | None = None) -> dict[str, Any]:
        try:
            with urlopen(request, timeout=timeout or self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            try:
                payload = json.loads(error.read().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise DslMcpError("http_error", f"DSL MCP bridge returned HTTP {error.code}.") from error
            raise self._error_from_payload(payload) from error
        except (URLError, TimeoutError, OSError) as error:
            raise DslMcpError("designer_unavailable", f"Cannot connect to DSL MCP bridge {self.base_url}: {error}") from error
        except json.JSONDecodeError as error:
            raise DslMcpError("invalid_response", "DSL MCP bridge returned invalid JSON.") from error
        if not isinstance(payload, dict):
            raise DslMcpError("invalid_response", "DSL MCP bridge response must be an object.")
        if not payload.get("ok"):
            raise self._error_from_payload(payload)
        result = payload.get("result")
        if not isinstance(result, dict):
            raise DslMcpError("invalid_response", "DSL MCP bridge response is missing a result object.")
        return result

    @staticmethod
    def _error_from_payload(payload: dict[str, Any]) -> DslMcpError:
        error = payload.get("error", {})
        return DslMcpError(str(error.get("code", "bridge_error")), str(error.get("message", "DSL MCP bridge failed.")), error.get("details"))
