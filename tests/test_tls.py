"""
src/core/tls.py — nunca pode derrubar o boot: se o truststore faltar ou
falhar, o app segue com o certifi.
"""

from __future__ import annotations

import sys
import types

from src.core.tls import usar_certificados_do_sistema


def test_liga_quando_truststore_funciona(monkeypatch):
    chamado = []
    fake = types.ModuleType("truststore")
    fake.inject_into_ssl = lambda: chamado.append(True)
    monkeypatch.setitem(sys.modules, "truststore", fake)
    assert usar_certificados_do_sistema() == (True, "")
    assert chamado == [True]


def test_sem_truststore_segue_sem_erro(monkeypatch):
    monkeypatch.setitem(sys.modules, "truststore", None)  # força ImportError
    ligou, motivo = usar_certificados_do_sistema()
    assert ligou is False
    assert "indisponível" in motivo


def test_falha_na_injecao_segue_sem_erro(monkeypatch):
    fake = types.ModuleType("truststore")

    def _explode():
        raise RuntimeError("sem acesso ao repositório")
    fake.inject_into_ssl = _explode
    monkeypatch.setitem(sys.modules, "truststore", fake)
    ligou, motivo = usar_certificados_do_sistema()
    assert ligou is False
    assert "RuntimeError" in motivo
