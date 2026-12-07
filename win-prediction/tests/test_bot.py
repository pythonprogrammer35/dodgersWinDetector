"""Which Ollama model bot.py picks. No Ollama needed: the installed list is faked."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import bot


def model(name: str, size: int, family: str) -> SimpleNamespace:
    return SimpleNamespace(model=name, size=size, details=SimpleNamespace(family=family))


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)


def test_default_when_downloaded():
    installed = [model("qwen2.5:1.5b", 1, "qwen2"), model("qwen2.5:7b", 5, "qwen2")]
    assert bot.pick_model(installed) == "qwen2.5:7b"


def test_falls_back_to_largest_installed_qwen():
    installed = [model("llama3.1:8b", 9, "llama"), model("qwen2.5:1.5b", 1, "qwen2"),
                 model("qwen2.5:3b", 2, "qwen2")]
    assert bot.pick_model(installed) == "qwen2.5:3b"


def test_any_model_when_no_qwen():
    assert bot.pick_model([model("llama3.1:8b", 9, "llama")]) == "llama3.1:8b"


def test_nothing_installed_keeps_default():
    assert bot.pick_model([]) == "qwen2.5:7b"


def test_env_always_wins(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "mistral:7b")
    assert bot.pick_model([model("qwen2.5:7b", 5, "qwen2")]) == "mistral:7b"
    assert bot.requested_model() == "mistral:7b"
