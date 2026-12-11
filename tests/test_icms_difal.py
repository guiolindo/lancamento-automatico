"""
Guia DAE ICMS + DIFAL no Operador Financeiro (build-133): 1 guia vira
2 lançamentos (espécies ICMS e ICMSDF), filial pelo CNPJ, observação =
especificação da receita, e ICMS + DIFAL tem que fechar com o total.
Valores fictícios.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.core.gemini_client import TotalNaoConfereError, montar_lancamentos
from src.core.mapping import MappingRepository

MAPPING = Path(__file__).resolve().parent.parent / "src" / "config" / "mapeamento.json"
CNPJS = {"28548486003646": {"codigo": 31, "nome": "Feira de Santana II"}}
EMISSAO = date(2026, 12, 8)
CONTABIL = date(2026, 12, 9)
VENCTO = date(2026, 12, 9)


@pytest.fixture(scope="module")
def mapping() -> MappingRepository:
    return MappingRepository(MAPPING)


def _extracao(**linha_extra) -> dict:
    linha = {
        "cnpj": "28.548.486/0036-46",
        "filial_documento": "FEIRA DE SANTANA",
        "descricao": "ICMS REGIME NORMAL - COMERCIO",
        "valores": {"ICMS": 900000.00, "DIFAL": 100000.50},
        "total_filial": 1000000.50,
    }
    linha.update(linha_extra)
    return {"mes_ref": "11", "ano_ref": "2026", "linhas": [linha]}


def _montar(mapping, extracao):
    imposto = mapping.imposto("ICMS_DIFAL")
    return montar_lancamentos(
        extracao, imposto, mapping, EMISSAO,
        data_contabilizacao=CONTABIL, vencimento=VENCTO, cnpjs=CNPJS,
    )


def test_imposto_configurado(mapping):
    imp = mapping.imposto("ICMS_DIFAL")
    assert imp.pessoa_codigo == 83387
    assert imp.especie_por_coluna == {"ICMS": "ICMS", "DIFAL": "ICMSDF"}
    assert imp.colunas_tipo_folha == ["ICMS", "DIFAL"]
    assert imp.validar_total is True


def test_uma_guia_vira_dois_lancamentos(mapping):
    lancs, nao_resolvidas = _montar(mapping, _extracao())
    assert nao_resolvidas == []
    assert [(l.especie, l.valor) for l in lancs] == [("ICMS", 900000.00), ("ICMSDF", 100000.50)]


def test_filial_vem_do_cnpj_nao_do_municipio(mapping):
    """Município 'FEIRA DE SANTANA' sozinho cairia na loja 22; o CNPJ
    0036-46 é a Feira de Santana II (31)."""
    lancs, _ = _montar(mapping, _extracao())
    assert {l.filial_codigo for l in lancs} == {31}


def test_pessoa_observacao_e_datas(mapping):
    lancs, _ = _montar(mapping, _extracao())
    for l in lancs:
        assert l.pessoa_codigo == 83387
        assert l.observacao == "ICMS REGIME NORMAL - COMERCIO"
        assert (l.data_emissao, l.data_contabilizacao, l.vencimento) == (EMISSAO, CONTABIL, VENCTO)


def test_soma_diferente_do_total_recusa_tudo(mapping):
    """Um dígito trocado na leitura (90.000 em vez de 900.000) não pode
    virar lançamento."""
    with pytest.raises(TotalNaoConfereError, match="Feira de Santana II"):
        _montar(mapping, _extracao(valores={"ICMS": 90000.00, "DIFAL": 100000.50}))


def test_sem_total_recusa(mapping):
    with pytest.raises(TotalNaoConfereError, match="não informado"):
        _montar(mapping, _extracao(total_filial=None))


def test_sem_divisao_manuscrita_vira_tudo_icms(mapping):
    """Regra do operador: guia sem anotação à mão = total inteiro em ICMS.
    Gemini devolve valores vazios nesse caso."""
    lancs, _ = _montar(mapping, _extracao(valores={}))
    assert [(l.especie, l.valor) for l in lancs] == [("ICMS", 1000000.50)]


def test_sem_divisao_com_zeros_vira_tudo_icms(mapping):
    lancs, _ = _montar(mapping, _extracao(valores={"ICMS": 0, "DIFAL": 0}))
    assert [(l.especie, l.valor) for l in lancs] == [("ICMS", 1000000.50)]


def test_sem_divisao_e_sem_total_recusa(mapping):
    with pytest.raises(TotalNaoConfereError):
        _montar(mapping, _extracao(valores={}, total_filial=None))


def test_divisao_parcial_que_nao_fecha_continua_recusando(mapping):
    """Só o ICMS anotado (sem DIFAL) e não bate com o total: não é
    'sem divisão', é leitura errada/incompleta — recusa."""
    with pytest.raises(TotalNaoConfereError):
        _montar(mapping, _extracao(valores={"ICMS": 900000.00}))


def test_cnpj_desconhecido_cai_no_nome(mapping):
    lancs, nao_resolvidas = _montar(
        mapping, _extracao(cnpj="11111111000111", filial_documento="Feira de Santana II")
    )
    assert nao_resolvidas == []
    assert {l.filial_codigo for l in lancs} == {31}


def test_filial_inexistente_vai_pra_nao_resolvidas(mapping):
    lancs, nao_resolvidas = _montar(
        mapping, _extracao(cnpj="11111111000111", filial_documento="Cidade Que Nao Existe")
    )
    assert lancs == []
    assert len(nao_resolvidas) == 1


def test_fgts_consig_continua_igual(mapping):
    """Regressão: placeholder {descricao} novo não muda impostos antigos."""
    imposto = mapping.imposto("FGTS_CONSIG")
    extracao = {"mes_ref": "08", "ano_ref": "2026", "linhas": [
        {"filial_documento": "Contagem", "valores": {"FGTS": 100.0, "CONSIG": 50.0}},
    ]}
    lancs, _ = montar_lancamentos(extracao, imposto, mapping, EMISSAO, cnpjs={})
    assert [l.observacao for l in lancs] == [
        "FGTS MENSAL - REF: 08/2026 - Contagem",
        "FGTS CONSIGNADO - REF: 08/2026 - Contagem",
    ]
