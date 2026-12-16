"""
Adiantamento Mensal (build-138): 1 lançamento por filial, espécie ADSAL,
pessoa = código Consinco da própria filial. Valores fictícios.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.core.gemini_client import montar_lancamentos
from src.core.mapping import MappingRepository

MAPPING = Path(__file__).resolve().parent.parent / "src" / "config" / "mapeamento.json"

# Nome como vem no relatório → código TOTVS esperado
NOMES_DO_RELATORIO = {
    "BARAO": 502, "CAMPINA VERDE": 301, "CD 300": 300, "CD FEIRA DE SANTANA": 201,
    "CD HORTI": 302, "SALVADOR": 501, "ARAXA": 30, "BARREIRAS": 23, "CONTAGEM": 6,
    "CONTAGEM II": 24, "FEIRA DE SANTANA": 22, "FEIRA DE SANTANA II": 31,
    "ITABUNA": 26, "ITUIUTABA": 32, "JEQUIE": 19, "JUAZEIRO": 28, "LINHA VERDE": 16,
    "LUIS EDUARDO": 20, "MANHUAÇU": 15, "MURIAE": 18, "NOVA SERRANA": 10,
    "PASSOS": 7, "PAULO AFONSO": 17, "POÇOS DE CALDAS": 11, "PORTO SEGURO": 29,
    "POUSO ALEGRE": 27, "RIBEIRAO DAS NEVES": 14, "SANTO ANTONIO DE JESUS": 25,
    "VITORIA DA CONQUISTA": 21,
}


@pytest.fixture(scope="module")
def mapping() -> MappingRepository:
    return MappingRepository(MAPPING)


def _montar(mapping):
    linhas = [{"filial_documento": n, "valores": {"ADIANTAMENTO": 1000.0 + i}}
              for i, n in enumerate(NOMES_DO_RELATORIO)]
    extracao = {"mes_ref": "12", "ano_ref": "2026", "linhas": linhas}
    return montar_lancamentos(extracao, mapping.imposto("ADIANTAMENTO"), mapping,
                              date(2026, 12, 16), cnpjs={})


def test_todas_as_filiais_do_relatorio_resolvem(mapping):
    lancs, nao_resolvidas = _montar(mapping)
    assert nao_resolvidas == []
    assert [l.filial_codigo for l in lancs] == list(NOMES_DO_RELATORIO.values())


def test_especie_adsal_e_pessoa_da_propria_filial(mapping):
    lancs, _ = _montar(mapping)
    for l in lancs:
        assert l.especie == "ADSAL"
        assert l.pessoa_codigo == mapping.filial_por_codigo(l.filial_codigo).codigo_consinco


def test_observacao(mapping):
    lancs, _ = _montar(mapping)
    assert lancs[0].observacao == "ADIANTAMENTO MENSAL - REF: 12/2026 - ADM Barao"
