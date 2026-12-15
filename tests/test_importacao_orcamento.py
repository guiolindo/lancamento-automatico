"""
JSON de importação do módulo Orçamento (build-136) — recibos TAP/DL.
Valores fictícios.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.importacao_json import ImportacaoError, ler_importacao, ler_importacao_orcamento
from src.core.mapping import MappingRepository

CONFIG = Path(__file__).resolve().parent.parent / "src" / "config"


@pytest.fixture(scope="module")
def templates() -> dict:
    with open(CONFIG / "mapeamento_orcamento.json", encoding="utf-8") as f:
        return json.load(f)["templates"]


def _doc(**extra) -> dict:
    d = {
        "formato": "auto-conferi",
        "template": "TAP",
        "notas": [{
            "pagina": 1, "ano": "2026", "numero": "1234",
            "datas": ["2026-09-20", "2026-10-13"],
            "valor": 150.25, "descricao": "CRED - CD300 08/2026",
            "cnpj_prestador": "31.548.807/0001-97",
            "cnpj_tomador": "28.548.486/0017-83",
        }],
    }
    d.update(extra)
    return d


def test_recibo_tap_valido(templates):
    chave, itens = ler_importacao_orcamento(json.dumps(_doc()), templates)
    assert chave == "TAP"
    assert itens == [{
        "pagina": 1, "ano": "2026", "numero": "1234",
        "datas": ["2026-09-20", "2026-10-13"],
        "valor": 150.25, "descricao": "CRED - CD300 08/2026",
        "cnpj_prestador": "31548807000197", "cnpj_tomador": "28548486001783",
    }]


def test_dl_tambem_aceito(templates):
    chave, _ = ler_importacao_orcamento(json.dumps(_doc(template="DL")), templates)
    assert chave == "DL"


def test_valor_em_formato_brasileiro(templates):
    doc = _doc()
    doc["notas"][0]["valor"] = "R$ 1.150,25"
    _, itens = ler_importacao_orcamento(json.dumps(doc), templates)
    assert itens[0]["valor"] == 1150.25


def test_varias_notas_numeradas_pela_ordem(templates):
    doc = _doc()
    segunda = dict(doc["notas"][0], numero="1235")
    del segunda["pagina"]
    doc["notas"].append(segunda)
    _, itens = ler_importacao_orcamento(json.dumps(doc), templates)
    assert [(n["pagina"], n["numero"]) for n in itens] == [(1, "1234"), (2, "1235")]


def test_template_que_nao_e_recibo_ainda_nao_suportado(templates):
    with pytest.raises(ImportacaoError, match="ainda não está disponível para OTIMO"):
        ler_importacao_orcamento(json.dumps(_doc(template="OTIMO")), templates)


def test_template_inexistente(templates):
    with pytest.raises(ImportacaoError, match="não existe no app"):
        ler_importacao_orcamento(json.dumps(_doc(template="XPTO")), templates)


def test_sem_notas(templates):
    with pytest.raises(ImportacaoError, match="notas"):
        ler_importacao_orcamento(json.dumps(_doc(notas=[])), templates)


def test_valor_invalido(templates):
    doc = _doc()
    doc["notas"][0]["valor"] = "cento e cinquenta"
    with pytest.raises(ImportacaoError, match="valor inválido"):
        ler_importacao_orcamento(json.dumps(doc), templates)


def test_json_do_operador_colado_no_orcamento(templates):
    doc = {"imposto": "ICMS_DIFAL", "linhas": [{"cnpj": "1", "valores": {"ICMS": 1}}]}
    with pytest.raises(ImportacaoError, match="Operador Financeiro"):
        ler_importacao_orcamento(json.dumps(doc), templates)


def test_json_do_orcamento_colado_no_operador():
    mapping = MappingRepository(CONFIG / "mapeamento.json")
    with pytest.raises(ImportacaoError, match="Orçamento"):
        ler_importacao(json.dumps(_doc()), mapping)
