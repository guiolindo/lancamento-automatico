"""
Leitura do JSON de importação (build-133). Valores fictícios.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.importacao_json import ImportacaoError, ler_importacao
from src.core.mapping import MappingRepository

MAPPING = Path(__file__).resolve().parent.parent / "src" / "config" / "mapeamento.json"


@pytest.fixture(scope="module")
def mapping() -> MappingRepository:
    return MappingRepository(MAPPING)


def _doc(**extra) -> dict:
    d = {
        "formato": "auto-conferi",
        "imposto": "ICMS_DIFAL",
        "mes_ref": "11",
        "ano_ref": "2026",
        "linhas": [{
            "cnpj": "28548486003646",
            "descricao": "ICMS REGIME NORMAL - COMERCIO",
            "valores": {"ICMS": 900000.00, "DIFAL": 100000.50},
            "total_filial": 1000000.50,
        }],
    }
    d.update(extra)
    return d


def test_json_valido(mapping):
    imposto, extracao = ler_importacao(json.dumps(_doc()), mapping)
    assert imposto.chave == "ICMS_DIFAL"
    assert extracao["mes_ref"] == "11"
    assert extracao["linhas"][0]["valores"] == {"ICMS": 900000.00, "DIFAL": 100000.50}


def test_aceita_bloco_markdown_colado(mapping):
    texto = "```json\n" + json.dumps(_doc()) + "\n```"
    imposto, _ = ler_importacao(texto, mapping)
    assert imposto.chave == "ICMS_DIFAL"


def test_aceita_valor_em_formato_brasileiro(mapping):
    doc = _doc()
    doc["linhas"][0]["valores"] = {"ICMS": "900.000,00", "DIFAL": "R$ 100.000,50"}
    doc["linhas"][0]["total_filial"] = "1.000.000,50"
    _, extracao = ler_importacao(json.dumps(doc), mapping)
    assert extracao["linhas"][0]["valores"] == {"ICMS": 900000.00, "DIFAL": 100000.50}
    assert extracao["linhas"][0]["total_filial"] == 1000000.50


@pytest.mark.parametrize("texto, trecho", [
    ("", "Nada foi colado"),
    ("{ isso não é json", "não é um JSON válido"),
    ("[1, 2]", "objeto"),
])
def test_texto_invalido(mapping, texto, trecho):
    with pytest.raises(ImportacaoError, match=trecho):
        ler_importacao(texto, mapping)


def test_imposto_inexistente(mapping):
    with pytest.raises(ImportacaoError, match="não existe no app"):
        ler_importacao(json.dumps(_doc(imposto="ISS")), mapping)


def test_sem_imposto(mapping):
    doc = _doc()
    del doc["imposto"]
    with pytest.raises(ImportacaoError, match="Falta a chave 'imposto'"):
        ler_importacao(json.dumps(doc), mapping)


def test_formato_errado(mapping):
    with pytest.raises(ImportacaoError, match="Formato"):
        ler_importacao(json.dumps(_doc(formato="outro-app")), mapping)


def test_sem_linhas(mapping):
    with pytest.raises(ImportacaoError, match="linhas"):
        ler_importacao(json.dumps(_doc(linhas=[])), mapping)


@pytest.mark.parametrize("valores", [None, {}])
def test_sem_divisao_importa_como_tudo_icms(mapping, valores):
    from datetime import date
    from src.core.gemini_client import montar_lancamentos
    doc = _doc()
    if valores is None:
        del doc["linhas"][0]["valores"]
    else:
        doc["linhas"][0]["valores"] = valores
    imposto, extracao = ler_importacao(json.dumps(doc), mapping)
    d = date(2026, 12, 9)
    lancs, _ = montar_lancamentos(extracao, imposto, mapping, d,
                                  cnpjs={"28548486003646": {"codigo": 31}})
    assert [(l.especie, l.valor) for l in lancs] == [("ICMS", 1000000.50)]


def test_sem_valores_e_sem_total_recusa(mapping):
    doc = _doc()
    del doc["linhas"][0]["valores"]
    del doc["linhas"][0]["total_filial"]
    with pytest.raises(ImportacaoError, match="falta 'valores'"):
        ler_importacao(json.dumps(doc), mapping)


def test_coluna_com_nome_errado(mapping):
    """Erro de digitação na chave não pode virar lançamento silencioso."""
    doc = _doc()
    doc["linhas"][0]["valores"] = {"ICMS": 900000.00, "DIFA": 100000.50}
    with pytest.raises(ImportacaoError, match="coluna 'DIFA'"):
        ler_importacao(json.dumps(doc), mapping)


def test_linha_sem_filial(mapping):
    doc = _doc()
    del doc["linhas"][0]["cnpj"]
    with pytest.raises(ImportacaoError, match="cnpj"):
        ler_importacao(json.dumps(doc), mapping)


def test_valor_nao_numerico(mapping):
    doc = _doc()
    doc["linhas"][0]["valores"]["ICMS"] = "novecentos"
    with pytest.raises(ImportacaoError, match="valor inválido"):
        ler_importacao(json.dumps(doc), mapping)


def test_observacao_do_lote_substitui_a_padrao(mapping):
    from datetime import date
    from src.core.gemini_client import montar_lancamentos
    doc = {"imposto": "INSS", "observacao": "INSS SOBRE 13º SALÁRIO - {filial_nome}",
           "linhas": [{"filial_documento": "Contagem", "valores": {"VALOR": 100.0}}]}
    imposto, extracao = ler_importacao(json.dumps(doc), mapping)
    lancs, _ = montar_lancamentos(extracao, imposto, mapping, date(2026, 12, 17), cnpjs={})
    assert lancs[0].observacao == "INSS SOBRE 13º SALÁRIO - Contagem"


def test_sem_observacao_no_lote_mantem_a_padrao(mapping):
    from datetime import date
    from src.core.gemini_client import montar_lancamentos
    doc = {"imposto": "INSS", "linhas": [{"filial_documento": "Contagem", "valores": {"VALOR": 100.0}}]}
    imposto, extracao = ler_importacao(json.dumps(doc), mapping)
    lancs, _ = montar_lancamentos(extracao, imposto, mapping, date(2026, 12, 17), cnpjs={})
    assert lancs[0].observacao == "INSS SOBRE FOLHA - REFERENTE A: 11/2026"


@pytest.mark.parametrize("obs, trecho", [
    ("", "tem que ser um texto"),
    (123, "tem que ser um texto"),
    ("INSS {competencia}", "não conhece"),
])
def test_observacao_invalida(mapping, obs, trecho):
    doc = {"imposto": "INSS", "observacao": obs,
           "linhas": [{"filial_documento": "Contagem", "valores": {"VALOR": 1.0}}]}
    with pytest.raises(ImportacaoError, match=trecho):
        ler_importacao(json.dumps(doc), mapping)
