import json
import subprocess
from dataclasses import replace
from types import SimpleNamespace

import pytest

import clients.llm.cursor as cursor
import clients.llm.tokens as tokens
from teams_automation_bot.config import get_settings
from clients.llm.client import LiteLLMClient
from clients.llm.cursor import CursorAgentClient, CursorAgentError, cursor_model_id, is_cursor_provider


def _settings(**overrides):
    base = replace(get_settings(), litellm_model="gemini/gemini-2.0-flash", litellm_api_base=None,
                   litellm_api_key="test-key-123", cursor_runtime="local", cursor_timeout_seconds=60,
                   cursor_node_path="node")
    return replace(base, **overrides)


def _cursor_settings(**overrides):
    return _settings(litellm_model="openai/composer-2.5", litellm_api_base="https://api.cursor.com/v1", **overrides)


@pytest.fixture
def fake_bridge(tmp_path, monkeypatch):
    (tmp_path / "node_modules" / "@cursor" / "sdk").mkdir(parents=True)
    script = tmp_path / "bridge.mjs"
    script.write_text("// fake")
    monkeypatch.setattr(cursor, "BRIDGE_DIR", tmp_path)
    monkeypatch.setattr(cursor, "BRIDGE_SCRIPT", script)
    return tmp_path


def _runner(stdout: dict | str, returncode: int = 0, calls: list | None = None):
    def run(args, **kwargs):
        if calls is not None:
            calls.append((args, kwargs))
        out = stdout if isinstance(stdout, str) else json.dumps(stdout)
        return subprocess.CompletedProcess(args, returncode, stdout=out + "\n", stderr="")
    return run


@pytest.mark.parametrize("base,model,expected", [
    ("https://api.cursor.com/v1", "openai/composer-2.5", True),
    ("api.cursor.com", "openai/composer-2.5", True),
    (None, "cursor/composer-2.5", True),
    (None, "gemini/gemini-2.0-flash", False),
    ("https://my-gateway.example.com/v1", "openai/gpt-4o-mini", False),
])
def test_is_cursor_provider(base, model, expected):
    assert is_cursor_provider(_settings(litellm_api_base=base, litellm_model=model)) is expected


def test_cursor_model_id_strips_provider_prefix():
    assert cursor_model_id("openai/composer-2.5") == "composer-2.5"
    assert cursor_model_id("cursor/composer-2.5") == "composer-2.5"
    assert cursor_model_id("composer-2.5") == "composer-2.5"


def test_non_cursor_path_uses_litellm_completion():
    client = LiteLLMClient(_settings())
    assert client._cursor is None
    seen = {}

    def fake_completion(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="olá"))],
            usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2, total_tokens=5),
        )

    client._completion = fake_completion
    res = client.complete(system="s", user="u")
    assert (res.content, res.prompt_tokens, res.completion_tokens, res.total_tokens) == ("olá", 3, 2, 5)
    assert seen["model"] == "gemini/gemini-2.0-flash"
    assert seen["messages"][0] == {"role": "system", "content": "s"}


def test_cursor_branch_bypasses_litellm(fake_bridge, monkeypatch):
    calls = []
    client = LiteLLMClient(_cursor_settings())
    assert client._cursor is not None
    client._completion = lambda **kw: pytest.fail("litellm completion must not be called for Cursor")
    client._cursor._runner = _runner({"status": "finished", "text": "OK", "runId": "run-1", "durationMs": 10,
                                      "usage": {"inputTokens": 100, "outputTokens": 5, "totalTokens": 105}},
                                     calls=calls)
    res = client.complete(system="Seja breve.", user="Responda OK")
    assert (res.content, res.prompt_tokens, res.completion_tokens, res.total_tokens) == ("OK", 100, 5, 105)

    args, kwargs = calls[0]
    payload = json.loads(kwargs["input"])
    assert payload["model"] == "composer-2.5"
    assert payload["runtime"] == "local"
    assert "Seja breve." in payload["prompt"] and "Responda OK" in payload["prompt"]
    assert kwargs["env"]["CURSOR_API_KEY"] == "test-key-123"
    # A chave só vai pelo ambiente do processo filho.
    assert "test-key-123" not in kwargs["input"] and all("test-key-123" not in a for a in args)
    assert kwargs["timeout"] == 90


def test_cursor_cloud_runtime(fake_bridge):
    calls = []
    client = CursorAgentClient(_cursor_settings(cursor_runtime="cloud"),
                               runner=_runner({"status": "finished", "text": "x", "usage": None}, calls=calls))
    client.complete(system="s", user="u")
    assert json.loads(calls[0][1]["input"])["runtime"] == "cloud"


def test_cursor_without_usage_estimates_tokens(fake_bridge):
    client = CursorAgentClient(_cursor_settings(),
                               runner=_runner({"status": "finished", "text": "resposta longa " * 10, "usage": None}))
    res = client.complete(system="sistema", user="pergunta")
    assert res.prompt_tokens > 0 and res.completion_tokens > 0
    assert res.total_tokens == res.prompt_tokens + res.completion_tokens


def test_cursor_error_status_raises(fake_bridge):
    client = CursorAgentClient(_cursor_settings(),
                               runner=_runner({"status": "error", "error": "modelo inválido"}, returncode=1))
    with pytest.raises(CursorAgentError, match="modelo inválido"):
        client.complete(system="s", user="u")


def test_cursor_timeout_raises(fake_bridge):
    def run(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])
    with pytest.raises(CursorAgentError, match="não respondeu"):
        CursorAgentClient(_cursor_settings(), runner=run).complete(system="s", user="u")


def test_cursor_missing_node_raises(fake_bridge):
    def run(args, **kwargs):
        raise FileNotFoundError("node")
    with pytest.raises(CursorAgentError, match="CURSOR_NODE_PATH"):
        CursorAgentClient(_cursor_settings(), runner=run).complete(system="s", user="u")


def test_cursor_requires_key(fake_bridge):
    with pytest.raises(CursorAgentError, match="LITELLM_API_KEY"):
        CursorAgentClient(_cursor_settings(litellm_api_key=None)).complete(system="s", user="u")


def test_cursor_requires_installed_bridge(tmp_path, monkeypatch):
    monkeypatch.setattr(cursor, "BRIDGE_DIR", tmp_path)
    monkeypatch.setattr(cursor, "BRIDGE_SCRIPT", tmp_path / "bridge.mjs")
    with pytest.raises(CursorAgentError, match="npm install"):
        CursorAgentClient(_cursor_settings()).complete(system="s", user="u")


def test_token_helpers_fall_back_when_tokenizer_fails(monkeypatch):
    def boom(**kwargs):
        raise ValueError("unknown model")
    monkeypatch.setattr(tokens, "token_counter", boom)
    monkeypatch.setattr(tokens, "encode", boom)
    assert tokens.count_tokens("a" * 40, "openai/composer-2.5") == 10
    assert tokens.truncate_to_token_limit("a" * 100, "openai/composer-2.5", 5) == "a" * 20


def test_token_helpers_work_for_cursor_model_ids():
    assert tokens.count_tokens("hello world", "openai/composer-2.5") > 0
    assert tokens.model_max_input_tokens("openai/composer-2.5") > 0
