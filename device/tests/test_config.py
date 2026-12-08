"""Parser de `.env`: comentarios inline, comillas, `export` y BOM."""

from __future__ import annotations

import os
from pathlib import Path

from device.config import load_dotenv


def _load(tmp_path: Path, text: str) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(text, encoding="utf-8")
    load_dotenv(env_file)


def test_inline_comment_is_removed(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_MODEL", raising=False)
    _load(tmp_path, "NOVA_TEST_MODEL=small   # tiny | base | small\n")
    assert os.environ["NOVA_TEST_MODEL"] == "small"


def test_empty_value_with_comment(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_WAKE", raising=False)
    _load(tmp_path, "NOVA_TEST_WAKE=            # vacio = hey jarvis\n")
    assert os.environ["NOVA_TEST_WAKE"] == ""


def test_quoted_value_keeps_hash_and_spaces(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_NAME", raising=False)
    _load(tmp_path, 'NOVA_TEST_NAME="Nova #1"  # comentario\n')
    assert os.environ["NOVA_TEST_NAME"] == "Nova #1"


def test_single_quotes(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_TZ", raising=False)
    _load(tmp_path, "NOVA_TEST_TZ='America/Mexico_City'\n")
    assert os.environ["NOVA_TEST_TZ"] == "America/Mexico_City"


def test_export_prefix(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_PORT", raising=False)
    _load(tmp_path, "export NOVA_TEST_PORT=8000\n")
    assert os.environ["NOVA_TEST_PORT"] == "8000"


def test_value_with_equals_and_hash_without_space(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_URL", raising=False)
    _load(tmp_path, "NOVA_TEST_URL=http://host:8000/x?a=1#frag\n")
    assert os.environ["NOVA_TEST_URL"] == "http://host:8000/x?a=1#frag"


def test_existing_variable_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_TEST_KEEP", "desde-entorno")
    _load(tmp_path, "NOVA_TEST_KEEP=desde-archivo\n")
    assert os.environ["NOVA_TEST_KEEP"] == "desde-entorno"


def test_bom_and_blank_lines(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_BOM", raising=False)
    (tmp_path / ".env").write_bytes(b"\xef\xbb\xbf\n# comentario\nNOVA_TEST_BOM=ok\n")
    load_dotenv(tmp_path / ".env")
    assert os.environ["NOVA_TEST_BOM"] == "ok"


def test_invalid_lines_are_ignored(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_TEST_OK", raising=False)
    _load(tmp_path, "sin-igual\n=sin-llave\nNOVA_TEST_OK=1\n")
    assert os.environ["NOVA_TEST_OK"] == "1"
