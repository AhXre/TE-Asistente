"""P4 - Cliente LLM minimo compatible con la API de OpenAI (/chat/completions).

Funciona con OpenAI, Groq, OpenRouter, Together, o un servidor local con
Ollama / llama.cpp (que exponen la misma API). Se configura con variables:
  LLM_BASE_URL  (ej. https://api.groq.com/openai/v1  o  http://localhost:11434/v1)
  LLM_API_KEY   (vacio para Ollama)
  LLM_MODEL     (ej. llama-3.1-8b-instant, gpt-4o-mini, qwen2.5:7b)

Lo usan StructuredLLMParser (P4) y QASkill (P5). Si no esta configurado o no
hay red, lanza LLMUnavailable y los modulos usan su respaldo local.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

log = logging.getLogger("nlu.llm")


class LLMUnavailable(RuntimeError):
    pass


class LLMClient:
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 model: Optional[str] = None, timeout_sec: float = 15.0) -> None:
        self.base_url = (base_url if base_url is not None else os.getenv("LLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.timeout = timeout_sec

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 300,
             temperature: float = 0.2) -> str:
        if not self.configured:
            raise LLMUnavailable("LLM_BASE_URL no configurado")
        try:
            import httpx
        except ImportError as exc:
            raise LLMUnavailable("httpx no instalado") from exc
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            resp = httpx.post(f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            return str(resp.json()["choices"][0]["message"]["content"])
        except Exception as exc:
            raise LLMUnavailable(f"LLM no respondio: {exc}") from exc

    def chat_json(self, system: str, user: str, max_tokens: int = 300) -> dict:
        raw = self.chat(system, user, json_mode=True, max_tokens=max_tokens, temperature=0.0)
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMUnavailable(f"respuesta no es JSON: {raw[:120]}") from exc
        if not isinstance(data, dict):
            raise LLMUnavailable("respuesta JSON no es un objeto")
        return data
