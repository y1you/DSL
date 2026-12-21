"""OpenAI-compatible streaming client and local Agent configuration."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
from threading import Lock
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PySide6.QtCore import QSettings


_SETTINGS_GROUP = "DslAgent"
_BASE_URL_KEY = "base_url"
_MODEL_KEY = "model"
_REASONING_EFFORT_KEY = "reasoning_effort"
_AUTO_APPLY_KEY = "auto_apply_validated_dsl"
_API_KEY_KEY = "api_key_dpapi"
_MAX_MODEL_LIST_BYTES = 256 * 1024
_MAX_STREAM_BYTES = 32 * 1024 * 1024
# Rust validates the Agent protocol marker: // Agent texture slots: N=role.


class AgentError(RuntimeError):
    """A user-facing Agent request or configuration error."""


def _native_agent_bridge():
    """Load the native service when this module is imported outside its package."""
    try:
        from . import compiler
    except ImportError:
        try:
            module_directory = str(Path(__file__).parent)
            if module_directory not in sys.path:
                sys.path.insert(0, module_directory)
            import compiler
        except ImportError:
            return None
    return compiler


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _windows_dpapi() -> tuple[Any, Any]:
    if not hasattr(ctypes, "windll"):
        raise AgentError("Windows DPAPI is unavailable on this platform.")
    crypt32 = ctypes.windll.crypt32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    return crypt32, kernel32


def _blob(data: bytes) -> tuple[_DataBlob, Any]:
    buffer = ctypes.create_string_buffer(data)
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer


def _blob_bytes(blob: _DataBlob) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData) if blob.cbData else b""


def _protect_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    crypt32, kernel32 = _windows_dpapi()
    source, source_buffer = _blob(api_key.encode("utf-8"))
    encrypted = _DataBlob()
    if not crypt32.CryptProtectData(
        ctypes.byref(source), None, None, None, None, 0, ctypes.byref(encrypted)
    ):
        raise AgentError("Unable to encrypt the API key with Windows DPAPI.")
    try:
        return base64.b64encode(_blob_bytes(encrypted)).decode("ascii")
    finally:
        kernel32.LocalFree(encrypted.pbData)
        del source_buffer


def _unprotect_api_key(encrypted_api_key: str) -> str:
    if not encrypted_api_key:
        return ""
    crypt32, kernel32 = _windows_dpapi()
    try:
        encrypted_bytes = base64.b64decode(encrypted_api_key.encode("ascii"), validate=True)
    except ValueError as error:
        raise AgentError("The saved API key is invalid. Configure it again.") from error
    source, source_buffer = _blob(encrypted_bytes)
    plaintext = _DataBlob()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 0, ctypes.byref(plaintext)
    ):
        raise AgentError("The saved API key cannot be decrypted. Configure it again.")
    try:
        return _blob_bytes(plaintext).decode("utf-8")
    finally:
        kernel32.LocalFree(plaintext.pbData)
        del source_buffer


class AgentSettings:
    """User-local Agent settings; the API key is DPAPI-protected at rest."""

    @staticmethod
    def load() -> tuple[str, str, str, str]:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        base_url = str(settings.value(_BASE_URL_KEY, ""))
        model = str(settings.value(_MODEL_KEY, ""))
        reasoning_effort = str(settings.value(_REASONING_EFFORT_KEY, "medium"))
        encrypted_api_key = str(settings.value(_API_KEY_KEY, ""))
        settings.endGroup()
        return base_url, model, _unprotect_api_key(encrypted_api_key), reasoning_effort

    @staticmethod
    def save(base_url: str, model: str, api_key: str, reasoning_effort: str = "medium") -> None:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.setValue(_BASE_URL_KEY, base_url.strip().rstrip("/"))
        settings.setValue(_MODEL_KEY, model.strip())
        settings.setValue(_REASONING_EFFORT_KEY, reasoning_effort.strip().lower())
        if api_key:
            settings.setValue(_API_KEY_KEY, _protect_api_key(api_key))
        settings.endGroup()

    @staticmethod
    def clear_api_key() -> None:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.remove(_API_KEY_KEY)
        settings.endGroup()

    @staticmethod
    def save_reasoning_effort(reasoning_effort: str) -> None:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.setValue(_REASONING_EFFORT_KEY, reasoning_effort.strip().lower())
        settings.endGroup()

    @staticmethod
    def load_auto_apply() -> bool:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        value = settings.value(_AUTO_APPLY_KEY, True)
        settings.endGroup()
        return str(value).lower() not in ("false", "0")

    @staticmethod
    def save_auto_apply(enabled: bool) -> None:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.setValue(_AUTO_APPLY_KEY, enabled)
        settings.endGroup()


def chat_completions_url(base_url: str) -> str:
    bridge = _native_agent_bridge()
    if bridge is None:
        raise AgentError("The native Agent service is unavailable.")
    try:
        result = bridge.native_agent_call("agent_chat_completions_url", base_url)
    except ValueError as error:
        raise AgentError(str(error)) from error
    if result is None:
        raise AgentError("The native Agent service is unavailable.")
    return result


def models_url(base_url: str) -> str:
    bridge = _native_agent_bridge()
    if bridge is None:
        raise AgentError("The native Agent service is unavailable.")
    try:
        result = bridge.native_agent_models_url(base_url)
    except ValueError as error:
        raise AgentError(str(error)) from error
    if result is None:
        raise AgentError("The native Agent service is unavailable.")
    return result


def extract_dsl_source(response: str) -> str | None:
    """Accept exactly one complete fenced DSL/HLSL/plain code block."""
    bridge = _native_agent_bridge()
    return bridge.native_extract_dsl_source(response) if bridge else None


def texture_sample_slots(source: str) -> set[int]:
    """Return literal texture slots used by simple DSL sample calls."""
    bridge = _native_agent_bridge()
    result = bridge.native_texture_sample_slots(source) if bridge else None
    return result if result is not None else set()


def missing_texture_slot_assumptions(source: str, slots: set[int]) -> set[int]:
    """Require the leading DSL line to document newly assumed sample slots."""
    bridge = _native_agent_bridge()
    result = bridge.native_missing_texture_slot_assumptions(source, slots) if bridge else None
    return result if result is not None else set(slots)


def texture_slot_assumption_line(source: str) -> str:
    """Return the first Agent slot mapping."""
    bridge = _native_agent_bridge()
    result = bridge.native_texture_slot_assumption_line(source) if bridge else None
    return result if result is not None else ""


class AgentClient:
    """Streams OpenAI Chat Completions content without third-party dependencies."""

    def __init__(self, base_url: str, model: str, api_key: str, reasoning_effort: str = "medium") -> None:
        if not model.strip():
            raise AgentError("Configure an Agent model first.")
        self._url = chat_completions_url(base_url)
        self._model = model.strip()
        self._api_key = api_key
        self._reasoning_effort = reasoning_effort.strip().lower() or "none"
        self._response: Any | None = None
        self._lock = Lock()

    def cancel(self) -> None:
        with self._lock:
            response, self._response = self._response, None
        if response is not None:
            response.close()

    def list_models(self) -> list[str]:
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = Request(models_url(self._url.removesuffix("/chat/completions")), headers=headers, method="GET")
        try:
            response = urlopen(request, timeout=15)
            with self._lock:
                self._response = response
            payload = response.read(_MAX_MODEL_LIST_BYTES + 1)
            if len(payload) > _MAX_MODEL_LIST_BYTES:
                raise AgentError("The Agent model list exceeded the 256 KiB limit.")
            try:
                data = json.loads(payload.decode("utf-8"))
                models = data["data"]
                ids = sorted({str(model["id"]) for model in models if isinstance(model, dict) and model.get("id")})
            except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
                raise AgentError("The Agent service returned an invalid model list.") from error
            return ids
        except HTTPError as error:
            raise AgentError(f"Model request failed with HTTP {error.code}.") from error
        except URLError as error:
            raise AgentError(f"Unable to connect to the Agent service: {error.reason}") from error
        finally:
            self.cancel()

    def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> Iterator[tuple[str, str]]:
        payload_data: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
        }
        payload_data["reasoning_effort"] = self._reasoning_effort
        if tools:
            payload_data["tools"] = tools
            payload_data["tool_choice"] = "auto"
        payload = json.dumps(payload_data, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = Request(
            self._url,
            data=payload,
            headers=headers,
            method="POST",
        )
        received = 0
        tool_calls: dict[int, dict[str, Any]] = {}
        try:
            response = urlopen(request, timeout=15)
            with self._lock:
                self._response = response
            for raw_line in response:
                received += len(raw_line)
                if received > _MAX_STREAM_BYTES:
                    raise AgentError("The Agent response exceeded the 32 MiB limit.")
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    if tool_calls:
                        yield "tool_calls", json.dumps(
                            [tool_calls[index] for index in sorted(tool_calls)],
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    return
                try:
                    event = json.loads(data)
                    delta = event["choices"][0].get("delta", {})
                except (IndexError, KeyError, TypeError, json.JSONDecodeError) as error:
                    raise AgentError("The Agent service returned an invalid streaming response.") from error
                reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                content = delta.get("content", "")
                for call in delta.get("tool_calls", ()) or ():
                    if not isinstance(call, dict):
                        continue
                    try:
                        index = int(call.get("index", 0))
                    except (TypeError, ValueError):
                        continue
                    combined = tool_calls.setdefault(index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if isinstance(call.get("id"), str):
                        combined["id"] = call["id"]
                    function = call.get("function")
                    if isinstance(function, dict):
                        if isinstance(function.get("name"), str):
                            combined["function"]["name"] += function["name"]
                        if isinstance(function.get("arguments"), str):
                            combined["function"]["arguments"] += function["arguments"]
                if reasoning:
                    yield "reasoning", str(reasoning)
                if content:
                    yield "content", str(content)
            raise AgentError("The Agent stream ended before the completion marker.")
        except HTTPError as error:
            raise AgentError(f"Agent request failed with HTTP {error.code}.") from error
        except URLError as error:
            raise AgentError(f"Unable to connect to the Agent service: {error.reason}") from error
        finally:
            self.cancel()
