"""Host-side tests for the Agent protocol helpers."""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "designer_plugin" / "DSL" / "DSL" / "agent_client.py"


def _load_module():
    # The protocol helpers are host-testable without Designer's PySide6 package.
    pyside6 = types.ModuleType("PySide6")
    qtcore = types.ModuleType("PySide6.QtCore")
    qtcore.QSettings = object
    spec = importlib.util.spec_from_file_location("agent_client_for_test", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"PySide6": pyside6, "PySide6.QtCore": qtcore}):
        spec.loader.exec_module(module)
    return module


agent_client = _load_module()


class AgentClientTests(unittest.TestCase):
    def test_normalizes_chat_completions_url(self) -> None:
        self.assertEqual(
            agent_client.chat_completions_url("https://example.test/v1/"),
            "https://example.test/v1/chat/completions",
        )
        self.assertEqual(
            agent_client.chat_completions_url("http://localhost:11434/v1"),
            "http://localhost:11434/v1/chat/completions",
        )

    def test_rejects_non_https_non_local_endpoint(self) -> None:
        with self.assertRaises(agent_client.AgentError):
            agent_client.chat_completions_url("http://example.test/v1")

    def test_extracts_exactly_one_complete_dsl_block(self) -> None:
        response = "Fixed the output type.\n```dsl\nfloat value = 1.0;\nreturn value;\n```"
        self.assertEqual(agent_client.extract_dsl_source(response), "float value = 1.0;\nreturn value;")
        self.assertIsNone(agent_client.extract_dsl_source("```dsl\nreturn 1.0;"))
        self.assertIsNone(agent_client.extract_dsl_source("```dsl\nreturn 1.0;\n```\n```dsl\nreturn 2.0;\n```"))
        self.assertIsNone(agent_client.extract_dsl_source("```python\nreturn 1.0;\n```"))
        self.assertIsNone(agent_client.extract_dsl_source("```hlsl\nreturn 1.0;\n```"))
        self.assertIsNone(agent_client.extract_dsl_source("```\nreturn 1.0;\n```"))

    def test_rejects_oversized_dsl_block(self) -> None:
        source = "x" * (256 * 1024 + 1)
        self.assertIsNone(agent_client.extract_dsl_source(f"```dsl\n{source}\n```"))

    def test_requires_first_line_assumptions_for_new_texture_slots(self) -> None:
        source = 'float4 color = sample_color(get_float2("$pos"), 2, 0);\nreturn color;'
        self.assertEqual(agent_client.texture_sample_slots(source), {2})
        self.assertEqual(agent_client.missing_texture_slot_assumptions(source, {2}), {2})
        documented = "// Agent texture slots: 2=normal\n" + source
        self.assertEqual(agent_client.missing_texture_slot_assumptions(documented, {2}), set())
        self.assertEqual(agent_client.texture_slot_assumption_line(documented), "// Agent texture slots: 2=normal")

    def test_client_requires_model_but_not_key(self) -> None:
        with self.assertRaises(agent_client.AgentError):
            agent_client.AgentClient("https://example.test/v1", "", "key")
        self.assertIsInstance(
            agent_client.AgentClient("https://example.test/v1", "model", ""),
            agent_client.AgentClient,
        )

    def test_rejects_stream_without_completion_marker(self) -> None:
        original_urlopen = agent_client.urlopen
        agent_client.urlopen = lambda _request, timeout: io.BytesIO(
            b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'
        )
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "test-key")
            with self.assertRaises(agent_client.AgentError):
                list(client.stream([{"role": "user", "content": "Hi"}]))
        finally:
            agent_client.urlopen = original_urlopen

    def test_allows_streams_larger_than_256_kib(self) -> None:
        content = "x" * (300 * 1024)
        original_urlopen = agent_client.urlopen
        agent_client.urlopen = lambda _request, timeout: io.BytesIO(
            f'data: {{"choices":[{{"delta":{{"content":"{content}"}}}}]}}\n\ndata: [DONE]\n\n'.encode("utf-8")
        )
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "")
            self.assertEqual("".join(chunk for kind, chunk in client.stream([{"role": "user", "content": "Hi"}]) if kind == "content"), content)
        finally:
            agent_client.urlopen = original_urlopen

    def test_streams_openai_content_deltas(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return io.BytesIO(
                b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":" world"}}]}\n\n'
                b"data: [DONE]\n\n"
            )

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "test-key")
            self.assertEqual(
                list(client.stream([{"role": "user", "content": "Hi"}])),
                [("content", "hello"), ("content", " world")],
            )
        finally:
            agent_client.urlopen = original_urlopen
        payload = json.loads(captured["request"].data.decode("utf-8"))
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["reasoning_effort"], "medium")
        self.assertEqual(captured["request"].get_header("Authorization"), "Bearer test-key")
        self.assertEqual(captured["timeout"], 15)

    def test_streams_tool_calls_and_sends_tool_schema(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return io.BytesIO(
                b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call-1","type":"function","function":{"name":"dsl_get_","arguments":"{\\"graph"}}]}}]}\n\n'
                b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"context","arguments":"_id\\":\\"g\\"}"}}]}}]}\n\n'
                b"data: [DONE]\n\n"
            )

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "")
            chunks = list(client.stream([{"role": "user", "content": "Hi"}], [{"type": "function", "function": {"name": "dsl_get_graph_context"}}]))
        finally:
            agent_client.urlopen = original_urlopen
        self.assertEqual(chunks[0][0], "tool_calls")
        calls = json.loads(chunks[0][1])
        self.assertEqual(calls[0]["function"]["name"], "dsl_get_context")
        self.assertEqual(json.loads(calls[0]["function"]["arguments"]), {"graph_id": "g"})
        payload = json.loads(captured["request"].data.decode("utf-8"))
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(payload["tools"][0]["function"]["name"], "dsl_get_graph_context")

    def test_sends_selected_reasoning_effort(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return io.BytesIO(b"data: [DONE]\n\n")

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "", "high")
            list(client.stream([{"role": "user", "content": "Hi"}]))
        finally:
            agent_client.urlopen = original_urlopen
        payload = json.loads(captured["request"].data.decode("utf-8"))
        self.assertEqual(payload["reasoning_effort"], "high")

    def test_sends_none_reasoning_effort_when_disabled(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return io.BytesIO(b"data: [DONE]\n\n")

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "", "")
            list(client.stream([{"role": "user", "content": "Hi"}]))
        finally:
            agent_client.urlopen = original_urlopen
        payload = json.loads(captured["request"].data.decode("utf-8"))
        self.assertEqual(payload["reasoning_effort"], "none")

    def test_omits_authorization_header_without_key(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return io.BytesIO(b"data: [DONE]\n\n")

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "")
            self.assertEqual(list(client.stream([{"role": "user", "content": "Hi"}])), [])
        finally:
            agent_client.urlopen = original_urlopen
        self.assertIsNone(captured["request"].get_header("Authorization"))

    def test_streams_reasoning_separately_from_final_content(self) -> None:
        original_urlopen = agent_client.urlopen
        agent_client.urlopen = lambda _request, timeout: io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"check types"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"final answer"}}]}\n\n'
            b"data: [DONE]\n\n"
        )
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "")
            self.assertEqual(
                list(client.stream([{"role": "user", "content": "Hi"}])),
                [("reasoning", "check types"), ("content", "final answer")],
            )
        finally:
            agent_client.urlopen = original_urlopen

    def test_lists_openai_compatible_models(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return io.BytesIO(b'{"data":[{"id":"z-model"},{"id":"a-model"},{"id":"a-model"}]}')

        original_urlopen = agent_client.urlopen
        agent_client.urlopen = fake_urlopen
        try:
            client = agent_client.AgentClient("https://example.test/v1", "test-model", "test-key")
            self.assertEqual(client.list_models(), ["a-model", "z-model"])
        finally:
            agent_client.urlopen = original_urlopen
        self.assertEqual(captured["request"].get_method(), "GET")
        self.assertEqual(captured["request"].full_url, "https://example.test/v1/models")
        self.assertEqual(captured["request"].get_header("Authorization"), "Bearer test-key")
