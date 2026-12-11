"""
Importação de lançamentos a partir de um JSON colado/aberto pelo
operador (build-133). O JSON tem o MESMO formato que o Gemini devolve
na extração, mais a chave `imposto` — então o resto do fluxo
(`montar_lancamentos`, tabela de revisão, RPA) é idêntico.

Formato e exemplo completos: docs/importar-json.md.
"""

from __future__ import annotations

import json
import re

from .mapping import MappingRepository
from .models import Imposto

FORMATO = "auto-conferi"


class ImportacaoError(ValueError):
    """JSON inválido. Mensagem em PT-BR, pronta pra mostrar ao operador."""


def _numero(valor, onde: str) -> float:
    """Aceita 990869.06 (número) ou "990.869,06" / "990869,06" (texto BR)."""
    if isinstance(valor, bool):
        raise ImportacaoError(f"{onde}: valor inválido ({valor!r}).")
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        txt = valor.strip().replace("R$", "").replace(" ", "")
        if "," in txt:
            txt = txt.replace(".", "").replace(",", ".")
        try:
            return float(txt)
        except ValueError:
            pass
    raise ImportacaoError(f"{onde}: valor inválido ({valor!r}).")


def _limpar_texto(texto: str) -> str:
    """Tira cercas de markdown (```json ... ```) se o operador colou
    junto com o bloco de código."""
    texto = texto.strip()
    m = re.match(r"^```[a-zA-Z]*\s*(.*?)\s*```$", texto, re.DOTALL)
    return m.group(1) if m else texto


def ler_importacao(texto: str, mapping: MappingRepository) -> tuple[Imposto, dict]:
    """Valida o JSON e devolve (imposto, extracao) prontos pro
    `montar_lancamentos`. Levanta ImportacaoError com mensagem PT-BR."""
    texto = _limpar_texto(texto or "")
    if not texto:
        raise ImportacaoError("Nada foi colado. Cole o conteúdo do arquivo JSON ou abra o arquivo.")
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as e:
        raise ImportacaoError(
            f"O texto não é um JSON válido (linha {e.lineno}, coluna {e.colno}). "
            "Confira se colou o arquivo inteiro."
        ) from e
    if not isinstance(dados, dict):
        raise ImportacaoError("O JSON tem que ser um objeto { ... } com as chaves 'imposto' e 'linhas'.")

    formato = dados.get("formato")
    if formato is not None and formato != FORMATO:
        raise ImportacaoError(f"Formato '{formato}' desconhecido — esperado '{FORMATO}'.")

    chave = str(dados.get("imposto", "")).strip()
    disponiveis = mapping.impostos_disponiveis()
    if not chave:
        raise ImportacaoError("Falta a chave 'imposto' (ex.: \"ICMS_DIFAL\").")
    if chave not in disponiveis:
        raise ImportacaoError(
            f"Imposto '{chave}' não existe no app. Disponíveis: {', '.join(sorted(disponiveis))}."
        )
    imposto = mapping.imposto(chave)

    linhas_in = dados.get("linhas")
    if not isinstance(linhas_in, list) or not linhas_in:
        raise ImportacaoError("Falta a lista 'linhas' (pelo menos 1 lançamento).")

    colunas_ok = set(imposto.colunas_tipo_folha)
    linhas_out: list[dict] = []
    for i, linha in enumerate(linhas_in, start=1):
        onde = f"Linha {i}"
        if not isinstance(linha, dict):
            raise ImportacaoError(f"{onde}: tem que ser um objeto {{ ... }}.")
        if not linha.get("cnpj") and not linha.get("filial_documento"):
            raise ImportacaoError(f"{onde}: falta 'cnpj' ou 'filial_documento' pra saber a filial.")
        valores_in = linha.get("valores")
        if valores_in is None and imposto.coluna_sem_divisao and linha.get("total_filial") is not None:
            # Sem divisão: o montar_lancamentos joga o total na coluna padrão.
            valores_in = {}
        if not isinstance(valores_in, dict) or (not valores_in and not (
            imposto.coluna_sem_divisao and linha.get("total_filial") is not None
        )):
            raise ImportacaoError(f"{onde}: falta 'valores' (ex.: {{\"ICMS\": 900000.00}}).")
        valores: dict[str, float] = {}
        for col, v in valores_in.items():
            if colunas_ok and col not in colunas_ok:
                raise ImportacaoError(
                    f"{onde}: coluna '{col}' não existe em {chave}. "
                    f"Use: {', '.join(imposto.colunas_tipo_folha)}."
                )
            valores[col] = _numero(v, f"{onde} / {col}")
        nova = dict(linha)
        nova["valores"] = valores
        if linha.get("total_filial") is not None:
            nova["total_filial"] = _numero(linha["total_filial"], f"{onde} / total_filial")
        linhas_out.append(nova)

    extracao = {
        "mes_ref": str(dados.get("mes_ref") or ""),
        "ano_ref": str(dados.get("ano_ref") or ""),
        "linhas": linhas_out,
    }
    return imposto, extracao
