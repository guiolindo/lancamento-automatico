from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from ..core.importacao_json import ImportacaoError, ler_importacao
from ..core.mapping import MappingRepository
from ..core.models import Imposto


class ImportarJsonDialog(QDialog):
    """Cola ou abre um JSON de lançamentos (gerado fora do app) e valida
    antes de fechar. Erro de validação aparece dentro da própria janela —
    o operador corrige e tenta de novo sem perder o texto colado."""

    def __init__(self, mapping: MappingRepository, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Importar lançamentos")
        self.setModal(True)
        self.setMinimumSize(640, 480)
        self._mapping = mapping
        self.resultado: tuple[Imposto, dict] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        titulo = QLabel("Importar lançamentos (JSON)")
        titulo.setProperty("h1", True)
        layout.addWidget(titulo)

        desc = QLabel(
            "Cole abaixo o conteúdo do arquivo JSON ou abra o arquivo. "
            "As datas de emissão, contábil e vencimento vêm do painel "
            "principal, não do arquivo."
        )
        desc.setWordWrap(True)
        desc.setProperty("muted", True)
        layout.addWidget(desc)

        self._texto = QPlainTextEdit()
        fonte = QFont("Consolas")
        fonte.setStyleHint(QFont.Monospace)
        self._texto.setFont(fonte)
        self._texto.setPlaceholderText('{\n  "formato": "auto-conferi",\n  "imposto": "ICMS_DIFAL",\n  "linhas": [ ... ]\n}')
        layout.addWidget(self._texto, 1)

        self._erro = QLabel("")
        self._erro.setWordWrap(True)
        self._erro.setStyleSheet("color: #F87171; font-size: 12px;")
        self._erro.setVisible(False)
        layout.addWidget(self._erro)

        botoes = QHBoxLayout()
        btn_abrir = QPushButton("Abrir arquivo…")
        btn_abrir.setProperty("ghost", True)
        btn_abrir.clicked.connect(self._abrir_arquivo)
        botoes.addWidget(btn_abrir)
        botoes.addStretch(1)
        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.setProperty("ghost", True)
        btn_cancelar.clicked.connect(self.reject)
        botoes.addWidget(btn_cancelar)
        btn_ok = QPushButton("Importar")
        btn_ok.setProperty("primary", True)
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self._importar)
        botoes.addWidget(btn_ok)
        layout.addLayout(botoes)

    def _abrir_arquivo(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Abrir arquivo de lançamentos", "",
            "Lançamentos (*.json *.txt);;Todos os arquivos (*)",
        )
        if not caminho:
            return
        try:
            texto = Path(caminho).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            self._mostrar_erro(f"Não consegui ler o arquivo: {e}")
            return
        self._texto.setPlainText(texto)
        self._importar()

    def _importar(self) -> None:
        try:
            self.resultado = ler_importacao(self._texto.toPlainText(), self._mapping)
        except ImportacaoError as e:
            self._mostrar_erro(str(e))
            return
        self.accept()

    def _mostrar_erro(self, msg: str) -> None:
        self._erro.setText(msg)
        self._erro.setVisible(True)
