"""
Verificação HTTPS pelos certificados do Windows (build-135).

A rede da empresa faz inspeção de HTTPS: o firewall/antivírus reassina
as conexões com um certificado raiz próprio, que o TI instala no
repositório de certificados do Windows. O Chrome confia porque usa esse
repositório; o Python não, porque usa a lista embutida do `certifi` —
e toda chamada ao Gemini e ao GitHub falhava com
"CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain".

`truststore` faz o módulo `ssl` do Python (e com ele o `requests`)
verificar pelo repositório do sistema operacional. A verificação continua
ligada — o app passa a confiar exatamente no que o Windows confia. Não
contorna nenhum bloqueio: se o TI bloquear um site, o erro continua
aparecendo, só que como bloqueio e não como certificado.
"""

from __future__ import annotations


def usar_certificados_do_sistema() -> tuple[bool, str]:
    """Liga a verificação pelo repositório do sistema. Chamar uma vez, no
    começo do processo, antes de qualquer conexão HTTPS. Nunca levanta
    exceção: se falhar, o app segue com o certifi (comportamento antigo).
    Devolve (ligou, motivo_se_nao_ligou)."""
    try:
        import truststore
    except ImportError as e:
        return False, f"truststore indisponível: {e}"
    try:
        truststore.inject_into_ssl()
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    return True, ""
