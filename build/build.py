"""
Empacotamento portátil com Nuitka (RECOMENDADO).

Por que Nuitka em vez de PyInstaller:
- Compila Python para C e depois para binário nativo (não faz "unpack em runtime"),
  o que reduz drasticamente falsos-positivos de antivírus corporativos.
- Modo --standalone gera uma pasta autocontida com o .exe + DLLs — copia para
  pen-drive, roda direto em qualquer Windows sem admin, sem instalação, sem
  precisar de Python na máquina alvo.
- Sem UPX (compressão), sem descompactação em %TEMP% — perfis típicos de
  malware que fazem AV disparar.

Pré-requisitos (na SUA máquina de desenvolvimento, NÃO na do TOTVS):
    Python 3.11 ou 3.12 (Windows x64)
    pip install -r requirements.txt
    pip install nuitka zstandard ordered-set

    Compilador C (Nuitka baixa MSVC/MinGW automaticamente na 1a compilação,
    aceite quando ele perguntar).

Uso:
    python build/build.py

Saída:
    dist/LancamentoAutomatico.dist/         <- pasta portátil (copie inteira)
        LancamentoAutomatico.exe
        mapeamento.json                     <- editável pelo usuário final
        ... (DLLs e recursos)

Distribuição:
    Zipe a pasta 'LancamentoAutomatico.dist' e envie para a máquina alvo.
    Basta descompactar e clicar em LancamentoAutomatico.exe.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DIST = ROOT / "dist"
NOME = "LancamentoAutomatico"


def _icone() -> str | None:
    icon = ROOT / "build" / "app.ico"
    return str(icon) if icon.exists() else None


def run() -> int:
    if DIST.exists():
        shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir(parents=True, exist_ok=True)

    import os
    jobs = str(max(2, (os.cpu_count() or 2)))
    args = [
        sys.executable, "-m", "nuitka",
        "--standalone",
        "--assume-yes-for-downloads",
        "--enable-plugin=pyside6",
        # 'attach' = sem console em duplo clique, mas se rodar do CMD, saída
        # aparece no terminal.
        "--windows-console-mode=attach",
        # Sem esses, o bundle pode crashar com STATUS_FATAL_APP_EXIT
        # (0x40000015) quando alguma lib do PySide6/google/etc. tenta
        # imprimir warnings durante o boot, mas o stdout/stderr não existe
        # (porque estamos em modo GUI). Redirecionamos pra arquivos ao
        # lado do exe.
        #
        # AV-SAFETY (build-88): sai de %TEMP% (red-flag clássico de
        # dropper) pra %HOME% (home dir do usuário Windows, neutro).
        # IMPORTANTE — Nuitka só aceita variáveis da sua lista fixa:
        # %HOME%, %TEMP%, %CACHE_DIR%, %PROGRAM%, %PROGRAM_BASE%,
        # %PID%, %TIME%, %TIMESTAMP%, %COMPANY%, %PRODUCT%, %VERSION%,
        # %NONE%.
        # NÃO tem %USERPROFILE% (tentei no build-86, quebrou o CI com
        # 'FATAL: Found unknown variable name USERPROFILE'), NÃO tem
        # %PROGRAM_DIR%.
        # Nome do arquivo sem subpasta porque Nuitka NÃO cria parent
        # dirs — se apontasse pra %HOME%/.lancamento-automatico/... e
        # a pasta não existisse no primeiro boot, o redirect falharia
        # silenciosamente e a app crashava com STATUS_FATAL_APP_EXIT.
        # %HOME% sempre existe.
        "--force-stdout-spec=%HOME%/AutoConferi.stdout.log",
        "--force-stderr-spec=%HOME%/AutoConferi.stderr.log",
        # Performance de build (não de runtime): desabilita LTO — LTO custa
        # 20+ min extras em máquinas com PySide6 e não muda anti-AV.
        "--lto=no",
        f"--jobs={jobs}",
        # Corta subpacotes pesados que não usamos, para reduzir tempo/tamanho.
        "--nofollow-import-to=tkinter",
        "--nofollow-import-to=unittest",
        "--nofollow-import-to=pydoc",
        "--nofollow-import-to=doctest",
        "--company-name=Auto Conferi",
        "--product-name=Auto Conferi",
        # Bumpa a cada rebrand pra forçar o cache de ícones do Windows a
        # atualizar (Explorer segura ícone antigo com muita força).
        "--file-version=0.2.0.0",
        "--product-version=0.2.0.0",
        "--file-description=Auto Conferi - automacao fiscal para TOTVS/Consinco",
        "--copyright=Guilherme Junio",
        f"--output-dir={DIST}",
        f"--output-filename={NOME}.exe",
        # Empacota o mapeamento.json dentro da pasta standalone.
        f"--include-data-files={SRC / 'config' / 'mapeamento.json'}=config/mapeamento.json",
        # E o mapeamento_orcamento.json (templates do módulo Orçamento, build-95).
        f"--include-data-files={SRC / 'config' / 'mapeamento_orcamento.json'}=config/mapeamento_orcamento.json",
        # cnpjs_filiais.json — mapeamento CNPJ→filial (DAE, build-101).
        f"--include-data-files={SRC / 'config' / 'cnpjs_filiais.json'}=config/cnpjs_filiais.json",
        # Templates de referência da tela do TOTVS + branding (ícones,
        # wordmark) — a pasta inteira src/assets/ vai pro bundle.
        f"--include-data-dir={SRC / 'assets'}=src/assets",
        # Nosso pacote — o launcher só faz import dinâmico dele.
        "--include-package=src",
        # Libs com imports dinâmicos.
        "--include-package=pywinauto",
        "--include-package=comtypes",
        "--include-package=rapidfuzz",
        "--include-package=PIL",
        "--include-package=certifi",
        "--include-package=charset_normalizer",
        "--include-package=idna",
        "--include-package=urllib3",
        "--include-package=requests",
        # Import condicional por SO (truststore._windows) — incluir explícito.
        "--include-package=truststore",
        "--include-package=cv2",
        "--include-package=numpy",
        "--include-package=mss",
        "--include-package=pygetwindow",
        # Data files (cacert.pem principalmente).
        "--include-package-data=certifi",
        "--include-package-data=pywinauto",
        "--include-package-data=comtypes",
        # Anti-bloat: cortar libs pesadas que sabidamente NÃO usamos.
        "--noinclude-setuptools-mode=nofollow",
        "--noinclude-pytest-mode=nofollow",
        "--noinclude-unittest-mode=nofollow",
        "--noinclude-IPython-mode=nofollow",
    ]

    icone = _icone()
    if icone:
        args.append(f"--windows-icon-from-ico={icone}")

    args.append(str(ROOT / "launcher.py"))

    print(">>", " ".join(args))
    r = subprocess.run(args, cwd=str(ROOT))
    if r.returncode != 0:
        return r.returncode

    # Nuitka nomeia a pasta pelo entrypoint (launcher.dist). Renomeia pro
    # nome comercial.
    origem_pasta = DIST / "launcher.dist"
    destino_pasta = DIST / f"{NOME}.dist"
    if origem_pasta.exists() and origem_pasta != destino_pasta:
        if destino_pasta.exists():
            shutil.rmtree(destino_pasta)
        origem_pasta.rename(destino_pasta)

    # Copia o mapeamento.json ao lado do .exe para permitir edição pelo usuário
    # sem mexer em subpastas.
    mapeamento_ext = destino_pasta / "mapeamento.json"
    mapeamento_int = destino_pasta / "config" / "mapeamento.json"
    if mapeamento_int.exists() and not mapeamento_ext.exists():
        shutil.copy2(mapeamento_int, mapeamento_ext)
        print(f"Copiado: {mapeamento_ext}")

    # Mesmo pattern pro mapeamento_orcamento.json (build-95).
    orc_ext = destino_pasta / "mapeamento_orcamento.json"
    orc_int = destino_pasta / "config" / "mapeamento_orcamento.json"
    if orc_int.exists() and not orc_ext.exists():
        shutil.copy2(orc_int, orc_ext)
        print(f"Copiado: {orc_ext}")

    # cnpjs_filiais.json (build-101).
    cnpj_ext = destino_pasta / "cnpjs_filiais.json"
    cnpj_int = destino_pasta / "config" / "cnpjs_filiais.json"
    if cnpj_int.exists() and not cnpj_ext.exists():
        shutil.copy2(cnpj_int, cnpj_ext)
        print(f"Copiado: {cnpj_ext}")

    # Extrai BUILD_MARKER do src/main.py e escreve build_marker.txt ao
    # lado do exe. O launcher lê esse arquivo pra saber qual versão está
    # instalada SEM precisar importar src.main (que pode estar quebrado
    # num build ruim). Usado pelo auto-recovery de boot em launcher.py.
    import re as _re
    try:
        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        m = _re.search(r'BUILD_MARKER\s*=\s*"([^"]+)"', main_src)
        if m:
            bm = m.group(1)
            (destino_pasta / "build_marker.txt").write_text(bm, encoding="utf-8")
            print(f"build_marker.txt: {bm}")
        else:
            print("AVISO: BUILD_MARKER não encontrado em src/main.py")
    except Exception as e:
        print(f"AVISO: falha escrevendo build_marker.txt: {e}")

    print()
    print("=" * 60)
    print(f"Pronto: {destino_pasta}")
    print("Zipe essa pasta inteira e leve para a maquina do TOTVS.")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(run())
