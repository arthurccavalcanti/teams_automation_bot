"""Cursor não expõe /chat/completions, então usamos o Cursor SDK
através de uma ponte Node (`cursor_bridge/bridge.mjs`).

O id do modelo enviado ao SDK é LITELLM_MODEL
sem o prefixo de provedor ("openai/composer-2.5" -> "composer-2.5").
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from teams_automation_bot.config import Settings

logger = logging.getLogger(__name__)

CURSOR_API_HOSTS = frozenset({"api.cursor.com"})
CURSOR_MODEL_PREFIX = "cursor/"
BRIDGE_DIR = Path(__file__).resolve().parent / "cursor_bridge"
BRIDGE_SCRIPT = BRIDGE_DIR / "bridge.mjs"

_PROMPT_TEMPLATE = """Você está sendo usado apenas como um modelo de geração de texto.
Não use ferramentas: não leia nem edite arquivos e não execute comandos.
Responda somente com o conteúdo pedido, sem comentários sobre estas regras.

### Instruções do sistema
{system}

### Mensagem do usuário
{user}
"""


class CursorAgentError(RuntimeError):
    pass


def is_cursor_provider(settings: Settings) -> bool:
    base = (settings.litellm_api_base or "").strip()
    host = ""
    if base:
        host = (urlparse(base if "://" in base else f"https://{base}").hostname or "").lower()
    return host in CURSOR_API_HOSTS or settings.litellm_model.strip().lower().startswith(CURSOR_MODEL_PREFIX)


def cursor_model_id(model: str) -> str:
    """Remove o prefixo de provedor do LiteLLM ("openai/", "cursor/")."""
    return model.strip().split("/", 1)[-1]


def build_cursor_prompt(system: str, user: str) -> str:
    return _PROMPT_TEMPLATE.format(system=system.strip(), user=user.strip())


def _estimate_tokens(text: str, model: str) -> int:
    from clients.llm.tokens import count_tokens

    return count_tokens(text, model)


class CursorAgentClient:
    """Executa um prompt único no Cursor SDK e devolve texto + uso de tokens."""

    def __init__(self, settings: Settings,
                 runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
        self._settings = settings
        self._runner = runner

    def complete(self, *, system: str, user: str):
        from clients.llm.client import CompletionResult

        if not (self._settings.litellm_api_key or "").strip():
            raise CursorAgentError("LITELLM_API_KEY não configurada")
        if not BRIDGE_SCRIPT.is_file() or not (BRIDGE_DIR / "node_modules" / "@cursor" / "sdk").is_dir():
            raise CursorAgentError(
                f"Ponte do Cursor SDK não instalada: rode `npm install` em {BRIDGE_DIR}"
            )

        prompt = build_cursor_prompt(system, user)
        model = cursor_model_id(self._settings.litellm_model)
        timeout_s = max(10, int(self._settings.cursor_timeout_seconds))
        runtime = "cloud" if self._settings.cursor_runtime == "cloud" else "local"
        # Diretório vazio: o agente local não deve ter nenhum arquivo do projeto ao alcance.
        workdir = tempfile.mkdtemp(prefix="bot-teams-cursor-")
        env = dict(os.environ)
        env["CURSOR_API_KEY"] = self._settings.litellm_api_key.strip()
        payload = {"prompt": prompt, "model": model, "runtime": runtime,
                   "cwd": workdir, "timeoutMs": timeout_s * 1000}
        try:
            proc = self._runner(
                [self._settings.cursor_node_path, str(BRIDGE_SCRIPT)],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                cwd=str(BRIDGE_DIR),
                timeout=timeout_s + 30,
            )
        except subprocess.TimeoutExpired as exc:
            raise CursorAgentError(f"Cursor não respondeu em {timeout_s}s") from exc
        except FileNotFoundError as exc:
            raise CursorAgentError(
                f"Node.js não encontrado ({self._settings.cursor_node_path}); defina CURSOR_NODE_PATH"
            ) from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        data = _parse_bridge_output(proc.stdout)
        if proc.returncode != 0 or data.get("status") != "finished":
            detail = data.get("error") or data.get("status") or (proc.stderr or "")[-300:].strip()
            raise CursorAgentError(f"Falha no Cursor SDK: {detail or 'erro desconhecido'}")

        text = data.get("text") or ""
        usage = data.get("usage") or None
        if usage:
            prompt_tokens = int(usage.get("inputTokens") or 0)
            completion_tokens = int(usage.get("outputTokens") or 0)
            total_tokens = int(usage.get("totalTokens") or prompt_tokens + completion_tokens)
        else:
            # O SDK não informou uso: estimativa local para a cota mensal continuar funcionando.
            prompt_tokens = _estimate_tokens(prompt, self._settings.litellm_model)
            completion_tokens = _estimate_tokens(text, self._settings.litellm_model)
            total_tokens = prompt_tokens + completion_tokens
        logger.info("Cursor SDK concluiu run %s (%s ms, %s tokens)",
                    data.get("runId"), data.get("durationMs"), total_tokens)
        return CompletionResult(
            content=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )


def _parse_bridge_output(stdout: str | None) -> dict[str, Any]:
    for line in reversed((stdout or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}
