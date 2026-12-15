from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .logger import log


def _default_path() -> Path:
    """Localiza pasta de config com fallback se Path.home() falhar."""
    import os
    import sys
    candidatos = []
    try:
        candidatos.append(Path.home())
    except Exception:  # noqa: BLE001
        pass
    for var in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
        val = os.environ.get(var)
        if val:
            candidatos.append(Path(val))
    candidatos.append(Path(sys.argv[0]).resolve().parent)
    for c in candidatos:
        try:
            base = c / ".lancamento-automatico"
            base.mkdir(parents=True, exist_ok=True)
            return base / "settings.json"
        except Exception:  # noqa: BLE001
            continue
    base = Path(os.getcwd())
    return base / "settings.json"


DEFAULTS: dict[str, Any] = {
    # gemini_api_key foi DESCONTINUADO — chave agora vive só em
    # gemini_api_key_enc (base64 do DPAPI). Se aparecer plain,
    # _migrar_chave_gemini abaixo transfere e apaga. Ver secret_store.
    "gemini_api_key_enc": "",
    "gemini_model": "gemini-3.5-flash-lite",  # = gemini_client.MODELO_PADRAO (teste garante)
    "delays": {
        # Delays enxutos v2 — visão computacional já entrega click preciso,
        # não precisa mais de folga generosa. Se algum PC ficar rápido demais
        # e o TOTVS "furar" letras, aumente pontualmente no settings.json.
        "apos_click_ms": 40,              # foco chega na VM
        "apos_selectall_ms": 15,          # backspace/delete registrar
        "intervalo_digitacao_s": 0.002,   # entre teclas do typewrite
        "entre_campos_ms": 30,
        "apos_especie_ms": 300,           # banco/agência auto-preencher
        "apos_pessoa_ms": 300,            # P.Nota auto-preencher
        "apos_gerar_parcelas_ms": 800,
        "apos_confirmar_ms": 800,
        "timeout_janela_s": 30,
        # Delays exclusivos do módulo Orçamento (build-123). Módulo
        # Orçamento faz transação com subforms internos (natureza
        # despesa, plano de contas) e precisa de mais tempo em cada
        # click estrutural — não compartilha com os delays do Operador
        # Financeiro acima.
        "orcamento_apos_plus_ms": 4000,
        "orcamento_apos_autorizar_ms": 4000,
    },
    "delays_version": 3,
    "rpa": {
        "titulo_janela": "Operador Financeiro",
        "titulo_janela_erro": "",
        "max_tentativas_duplicidade": 10,
        "confirmar_automaticamente": True,
    },
    "ultima_pasta_upload": "",
    "tema": "escuro",
}


class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = path or _default_path()
        self._data: dict[str, Any] = {}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self._data = json.loads(json.dumps(DEFAULTS))
            self.save()
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except (OSError, json.JSONDecodeError):
            log.exception("Falha lendo settings.json — usando defaults")
            self._data = json.loads(json.dumps(DEFAULTS))
        self._merge_defaults(self._data, DEFAULTS)
        self._migrar_modelos_obsoletos()
        self._migrar_delays()
        self._migrar_chave_gemini()

    def _migrar_delays(self) -> None:
        """Força atualizar delays quando bump de versão — usuário existente
        pega os novos defaults sem apagar settings.json."""
        versao_atual = self._data.get("delays_version", 1)
        versao_defaults = DEFAULTS.get("delays_version", 1)
        if versao_atual < versao_defaults:
            log.info("Migrando delays v%d -> v%d", versao_atual, versao_defaults)
            self._data["delays"] = json.loads(json.dumps(DEFAULTS["delays"]))
            self._data["delays_version"] = versao_defaults
            self.save()

    def _migrar_modelos_obsoletos(self) -> None:
        """Substitui nomes de modelo Gemini removidos/descontinuados."""
        obsoletos = {
            "gemini-2.0-flash-exp": "gemini-3.5-flash-lite",
            "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
            "gemini-2.5-flash": "gemini-3.5-flash-lite",
            "gemini-2.5-pro": "gemini-3.5-flash-lite",         # desligado em 01/12/2026
            "gemini-3.1-flash-lite": "gemini-3.5-flash-lite",  # desliga em 07/05/2027
            "gemini-1.0-pro": "gemini-3.5-flash-lite",
            "gemini-pro": "gemini-3.5-flash-lite",
            "gemini-pro-vision": "gemini-3.5-flash-lite",
        }
        atual = self._data.get("gemini_model")
        if atual in obsoletos:
            novo = obsoletos[atual]
            log.info("Migrando modelo Gemini: %s -> %s", atual, novo)
            self._data["gemini_model"] = novo
            self.save()

    def _migrar_chave_gemini(self) -> None:
        """Se ainda existe `gemini_api_key` em plain text (upgrade do
        build-84 ou anterior), cifra pra `gemini_api_key_enc` e apaga
        a versão plain. Roda uma vez por instalação."""
        plain = self._data.get("gemini_api_key")
        if plain:  # existe e não é vazio → migra
            from . import secret_store
            log.info("Migrando gemini_api_key (plain) → gemini_api_key_enc (DPAPI)")
            enc = secret_store.encrypt_str(plain)
            if enc:
                self._data["gemini_api_key_enc"] = enc
                # Remove APENAS após confirmar que o enc foi gerado.
                # Se encryption falhou, mantém plain pra não perder a chave.
                self._data.pop("gemini_api_key", None)
                self.save()
            else:
                log.warning("Migração da chave Gemini falhou — mantendo plain (será tentada de novo)")
        elif "gemini_api_key" in self._data:
            # Vazia — só limpa
            self._data.pop("gemini_api_key", None)
            self.save()

    def get_gemini_api_key(self) -> str:
        """Devolve a chave em plain text (descriptografada in-memory).
        Retorna '' se não configurada OU se a descriptografia falhar
        (ex: settings.json foi copiado de outra máquina/usuário)."""
        from . import secret_store
        enc = self._data.get("gemini_api_key_enc", "") or ""
        return secret_store.decrypt_str(enc)

    def set_gemini_api_key(self, plaintext: str) -> None:
        """Cifra e salva. Vazio limpa."""
        from . import secret_store
        enc = secret_store.encrypt_str(plaintext or "")
        self._data["gemini_api_key_enc"] = enc
        # Garante que nunca sobrou plain
        self._data.pop("gemini_api_key", None)
        self.save()

    def tem_chave_gemini(self) -> bool:
        """Só chega até o disco, sem descriptografar — útil pra checks
        rápidos que não precisam do valor (ex: primeira execução)."""
        return bool(self._data.get("gemini_api_key_enc"))

    def _merge_defaults(self, current: dict, defaults: dict) -> None:
        for k, v in defaults.items():
            if k not in current:
                current[k] = json.loads(json.dumps(v))
            elif isinstance(v, dict) and isinstance(current[k], dict):
                self._merge_defaults(current[k], v)

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def get(self, key: str, default: Any = None) -> Any:
        parts = key.split(".")
        cur: Any = self._data
        for p in parts:
            if not isinstance(cur, dict) or p not in cur:
                return default
            cur = cur[p]
        return cur

    def set(self, key: str, value: Any) -> None:
        parts = key.split(".")
        cur = self._data
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value
        self.save()

    @property
    def data(self) -> dict[str, Any]:
        return self._data
