from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QDate, QRect, QSize, Qt, QThread
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget
)

from . import icons as _icons

from ..core import calibracao as calib_store
from ..core.gemini_client import MODELO_PADRAO
from ..core.logger import log
from ..core.mapping import MappingRepository
from ..core.models import Imposto, Lancamento
from ..core.settings_store import SettingsStore
from .calibracao_dialog import CalibracaoDialog
from .depara_dialog import DeParaDialog
from .hud_execucao import HudExecucao
from .lote_resumo_dialog import LoteResumoDialog
from .orcamento_dialog import OrcamentoPage
from .preview_table import PreviewTable
from .widgets import DateEditFast
from .setup_dialog import SetupDialog
from .theme import qss
from .updater_bar import UpdaterBar
from .workers import ExtracaoWorker, LoteWorker


# Cada item de nav: (chave, icon_factory_name, rótulo, tooltip)
# Nomenclatura: os rótulos da sidebar ecoam o vocabulário do TOTVS
# (as duas telas reais que o user opera — "Operador Financeiro" e
# "Orçamento"). Antes o dashboard era "Novo lote" (rótulo de AÇÃO,
# quebrava o modelo mental de "cada seção = um módulo do TOTVS").
NAV_ITEMS = [
    ("dashboard",     "icon_lote",     "Operador Financeiro", "Lançar IRRF, INSS e FGTS/Consignado na tela 'Inclusão de Títulos' do TOTVS"),
    ("orcamento",     "icon_lote",     "Orçamento",           "Lançar Notas Fiscais de Despesa (Ótimo, Pluxee, DAE) na tela do módulo Orçamento"),
    ("mapeamento",    "icon_filiais",  "Filiais",             "Editar de-para de filiais (código, aliases, código Consinco)"),
    ("configuracoes", "icon_config",   "Config",              "Chave da API do Gemini e ajustes"),
    ("sobre",         "icon_sobre",    "Sobre",               "Versão e créditos do Auto Conferi"),
]

NOME_SECAO = {
    "dashboard":     "Operador Financeiro — Inclusão de Títulos",
    "orcamento":     "Orçamento — Notas Fiscais de Despesa",
    "mapeamento":    "Filiais (De-Para)",
    "configuracoes": "Configurações",
}


class MainWindow(QMainWindow):
    def __init__(self, settings: SettingsStore, mapping: MappingRepository, mapping_path: Path):
        super().__init__()
        self.settings = settings
        self.mapping = mapping
        self.mapping_path = mapping_path
        self.setWindowTitle("Auto Conferi — Automação Fiscal TOTVS")
        self.setAcceptDrops(True)  # aceita drag-and-drop de arquivos
        self.resize(1320, 840)
        self.setMinimumSize(1040, 680)
        self._tema = self.settings.get("tema", "escuro") or "escuro"
        self.setStyleSheet(qss(self._tema))

        self._thread: QThread | None = None
        self._worker_extracao: ExtracaoWorker | None = None
        self._worker_lote: LoteWorker | None = None
        self._arquivo_selecionado: Path | None = None
        self._lancamentos: list[Lancamento] = []
        self._calibracao = calib_store.carregar()
        self._eventos: list[str] = []
        self._hud: HudExecucao | None = None
        # Registra se o lote atual está usando o HUD (mono-monitor). Usado
        # em _on_pedir_confirmacao_manual pra decidir se abre QMessageBox
        # ou usa o painel do HUD.
        self._lote_com_hud = False

        self._montar_ui()
        self._verificar_setup()

    # ---------------- UI ----------------

    def _buscar_asset(self, relativo: str) -> Path | None:
        import sys
        candidatos = [
            Path(__file__).resolve().parent.parent / "assets" / relativo,
            Path(sys.executable).resolve().parent / "src" / "assets" / relativo,
            Path(sys.executable).resolve().parent / "assets" / relativo,
        ]
        for c in candidatos:
            if c.exists():
                return c
        return None

    def _montar_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._montar_sidebar())
        root.addWidget(self._montar_shell(), 1)

    # -------- Sidebar fina (só ícones) --------

    def _montar_sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(184)
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 20, 0, 16)
        v.setSpacing(2)

        # Cabeçalho: logo + wordmark
        head = QHBoxLayout()
        head.setContentsMargins(16, 0, 16, 16)
        head.setSpacing(10)
        logo = QLabel()
        logo_path = self._buscar_asset("branding/logo_autoconferi_48.png")
        if logo_path:
            pm = QPixmap(str(logo_path))
            logo.setPixmap(pm.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        head.addWidget(logo)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel("Auto Conferi")
        brand.setObjectName("SidebarBrand")
        brand.setStyleSheet("font-size: 14px; font-weight: 700; color: inherit;")
        brand_col.addWidget(brand)
        tag = QLabel("fiscal · TOTVS")
        tag.setStyleSheet("font-size: 10px; color: #B7C2CF;")
        brand_col.addWidget(tag)
        head.addLayout(brand_col)
        head.addStretch(1)

        head_wrap = QWidget()
        head_wrap.setLayout(head)
        v.addWidget(head_wrap)

        # Itens de nav com ícone SVG desenhado + label
        self._nav_buttons: dict[str, QPushButton] = {}
        for key, icon_fn, rotulo, tip in NAV_ITEMS:
            btn = QPushButton("  " + rotulo)
            btn.setProperty("navItem", True)
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(getattr(_icons, icon_fn)("#B7C2CF"))
            btn.setIconSize(QSize(16, 16))
            btn.clicked.connect(lambda _=False, k=key: self._trocar_secao(k))
            self._nav_buttons[key] = btn
            v.addWidget(btn)

        self._nav_buttons["dashboard"].setProperty("active", True)
        # Ícone do ativo na cor accent do tema atual (verde-fisco no dark,
        # navy no light).
        from .theme import PALETTE_DARK, PALETTE_LIGHT
        _p = PALETTE_LIGHT if self._tema == "claro" else PALETTE_DARK
        self._nav_buttons["dashboard"].setIcon(_icons.icon_lote(_p["accent"]))
        v.addStretch(1)

        # Toggle de tema no rodapé com ícone
        self._btn_tema = QPushButton()
        self._btn_tema.setProperty("navItem", True)
        self._btn_tema.setCursor(Qt.PointingHandCursor)
        self._btn_tema.setIconSize(QSize(16, 16))
        self._btn_tema.clicked.connect(self._toggle_tema)
        self._atualizar_texto_tema()
        v.addWidget(self._btn_tema)

        # Rodapé com versão
        from ..main import BUILD_MARKER
        versao = QLabel("v " + BUILD_MARKER.split(" ")[0])
        versao.setStyleSheet("color: #718096; font-size: 10px; padding: 8px 16px 0 16px;")
        v.addWidget(versao)

        return side

    def _atualizar_texto_tema(self) -> None:
        if self._tema == "claro":
            self._btn_tema.setText("  Modo escuro")
            self._btn_tema.setIcon(_icons.icon_tema_dark("#B7C2CF"))
            self._btn_tema.setToolTip("Mudar pra modo escuro")
        else:
            self._btn_tema.setText("  Modo claro")
            self._btn_tema.setIcon(_icons.icon_tema_light("#B7C2CF"))
            self._btn_tema.setToolTip("Mudar pra modo claro")

    def _toggle_tema(self) -> None:
        self._tema = "claro" if self._tema == "escuro" else "escuro"
        self.settings.set("tema", self._tema)
        self.setStyleSheet(qss(self._tema))
        self._atualizar_texto_tema()

    # -------- Shell: topbar + content --------

    def _montar_shell(self) -> QWidget:
        shell = QWidget()
        lay = QVBoxLayout(shell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Barra de atualização (escondida por padrão, aparece no topo
        # quando o operador clica Atualizar)
        self._updater_bar = UpdaterBar()
        lay.addWidget(self._updater_bar)

        lay.addWidget(self._montar_topbar())

        # Stack de páginas — build-99. Antes o conteúdo era único
        # (dashboard). Orçamento abria dialog modal, que ficou ruim de
        # UX. Agora vira segunda página do stack e a sidebar troca entre
        # elas como qualquer nav decente.
        self._pages = QStackedWidget()
        self._pages.addWidget(self._montar_content())          # index 0: dashboard
        self._orcamento_page = OrcamentoPage(self.settings, main_window=self)
        self._pages.addWidget(self._orcamento_page)            # index 1: orçamento
        lay.addWidget(self._pages, 1)

        return shell

    def _montar_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Topbar")
        bar.setFixedHeight(56)
        h = QHBoxLayout(bar)
        h.setContentsMargins(28, 0, 28, 0)
        h.setSpacing(8)

        # Breadcrumb: Home › Novo Lote
        lb_home = QLabel("Início")
        lb_home.setProperty("breadcrumb", True)
        h.addWidget(lb_home)

        lb_sep = QLabel("›")
        lb_sep.setProperty("breadcrumb", True)
        h.addWidget(lb_sep)

        self._lb_secao = QLabel(NOME_SECAO["dashboard"])
        self._lb_secao.setProperty("breadcrumbActive", True)
        h.addWidget(self._lb_secao)

        h.addStretch(1)

        # Ações rápidas do topbar
        self._lbl_status_calib_top = QLabel()
        self._lbl_status_calib_top.setProperty("muted", True)
        h.addWidget(self._lbl_status_calib_top)
        self._atualizar_status_calibracao()

        self._btn_atualizar = QPushButton("Atualizar app")
        self._btn_atualizar.setProperty("ghost", True)
        self._btn_atualizar.setToolTip(
            "Buscar uma versão nova do Auto Conferi no GitHub e aplicar "
            "na próxima abertura. O app checa sozinho no boot; este botão "
            "é atalho manual."
        )
        self._btn_atualizar.setCursor(Qt.PointingHandCursor)
        self._btn_atualizar.clicked.connect(self._verificar_atualizacao)
        h.addWidget(self._btn_atualizar)

        return bar

    # -------- Content --------

    def _montar_content(self) -> QWidget:
        """Layout single-screen: cabeçalho, stepper compacto, toolbar de
        ação, resumo, tabela dominante, painel atividade lateral
        colapsável."""
        wrap = QFrame()
        wrap.setObjectName("Content")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(24, 16, 24, 16)
        v.setSpacing(12)

        # Cabeçalho — paralelo com o do Orçamento pra reforçar
        # "cada seção = um módulo com identidade própria".
        titulo = QLabel("Inclusão de Títulos — Operador Financeiro")
        titulo.setStyleSheet("font-size: 20px; font-weight: 700; letter-spacing: -0.3px;")
        v.addWidget(titulo)
        sub = QLabel("Relatórios de folha (IRRF, INSS, FGTS/Consignado). Extraia do PDF e execute no TOTVS.")
        sub.setStyleSheet("color: #94A3B8; font-size: 12px;")
        sub.setWordWrap(True)
        v.addWidget(sub)

        # STEPPER: [1 Documento] → [2 Revisar] → [3 Executar]
        v.addWidget(self._stepper())

        # TOOLBAR: Selecionar arquivo | nome | Extrair | busca | filtros
        v.addWidget(self._toolbar_acoes())

        # RESUMO: contagem, valor total, alertas
        v.addWidget(self._resumo_lote())

        # Área principal: TABELA (esquerda, dominante) + ATIVIDADE (direita, colapsável)
        col2 = QHBoxLayout()
        col2.setSpacing(12)
        col2.addWidget(self._area_tabela(), 3)
        col2.addWidget(self._card_atividade(), 0)
        v.addLayout(col2, 1)

        # RODAPÉ: status esquerdo + botão Executar direito
        v.addWidget(self._rodape_executar())

        return wrap

    # ----- Componentes do layout single-screen -----

    def _stepper(self) -> QWidget:
        wrap = QFrame()
        wrap.setProperty("card", True)
        h = QHBoxLayout(wrap)
        h.setContentsMargins(16, 8, 16, 8)
        h.setSpacing(4)

        self._step_labels: list[QLabel] = []
        passos = [("1", "Documento"), ("2", "Revisar"), ("3", "Executar")]
        for i, (num, texto) in enumerate(passos):
            box = QHBoxLayout()
            box.setSpacing(8)
            lb_num = QLabel(num)
            lb_num.setProperty("stepNum", True)
            lb_num.setFixedSize(22, 22)
            lb_num.setAlignment(Qt.AlignCenter)
            box.addWidget(lb_num)
            lb_txt = QLabel(texto)
            lb_txt.setStyleSheet("font-size: 12px; font-weight: 600;")
            self._step_labels.append(lb_txt)
            box.addWidget(lb_txt)
            h.addLayout(box)
            if i < len(passos) - 1:
                sep = QLabel("›")
                sep.setStyleSheet("color: #718096; font-size: 16px; padding: 0 6px;")
                h.addWidget(sep)

        h.addStretch(1)
        # KPIs pequenos à direita
        self._kpi_qtd_label = QLabel("0 lançamentos")
        self._kpi_qtd_label.setStyleSheet("color: #B7C2CF; font-size: 12px;")
        h.addWidget(self._kpi_qtd_label)
        h.addWidget(QLabel(" · "))
        self._kpi_valor_label = QLabel("R$ 0,00")
        self._kpi_valor_label.setStyleSheet(
            "color: #F5F7FA; font-size: 13px; font-weight: 700;"
            "font-family: 'Cascadia Mono', 'Consolas';"
        )
        h.addWidget(self._kpi_valor_label)
        return wrap

    def _toolbar_acoes(self) -> QWidget:
        # Toolbar em DUAS linhas dentro do mesmo card. Uma só linha
        # não cabia com 3 QDateEdit de 145px + combo + botão selecionar
        # + label arquivo + botão extrair (build-79 sobrepunha labels e
        # cortava textos). Dividindo o layout: linha 1 imposto+arquivo+
        # extrair, linha 2 as 3 datas.
        wrap = QFrame()
        wrap.setProperty("card", True)
        outer = QVBoxLayout(wrap)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(8)

        # ----- Linha 1: IMPOSTO | arquivo | Extrair
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        row1.addWidget(self._campo_inline("IMPOSTO"))
        self._combo_imposto = QComboBox()
        # Popular do mapping em vez de hardcode — mapeamento.json vira
        # a fonte única de "quais impostos o app suporta". Adicionar
        # imposto novo = editar JSON e o combo já mostra.
        for chave in sorted(self.mapping.impostos_disponiveis()):
            self._combo_imposto.addItem(chave)
        self._combo_imposto.setFixedWidth(110)
        row1.addWidget(self._combo_imposto)

        sep1 = QFrame()
        sep1.setObjectName("Divisor")
        sep1.setFixedSize(1, 24)
        row1.addWidget(sep1)

        btn_pick = QPushButton("  Selecionar arquivo")
        btn_pick.setIcon(_icons.icon_lote("#B7C2CF"))
        btn_pick.setIconSize(QSize(14, 14))
        btn_pick.setProperty("ghost", True)
        btn_pick.clicked.connect(self._selecionar_arquivo)
        row1.addWidget(btn_pick)

        self._label_arquivo = QLabel("Nenhum arquivo · arraste um aqui")
        self._label_arquivo.setStyleSheet("color: #B7C2CF; font-size: 12px;")
        self._label_arquivo.setToolTip("Você pode arrastar o arquivo direto pra janela do app.")
        self._label_arquivo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._label_arquivo.setMinimumWidth(80)
        row1.addWidget(self._label_arquivo, 1)

        self._btn_importar = QPushButton("Importar JSON")
        self._btn_importar.setProperty("ghost", True)
        self._btn_importar.setToolTip(
            "Carregar lançamentos de um arquivo JSON pronto (colado ou aberto), "
            "sem passar pelo Gemini. As datas vêm do painel abaixo."
        )
        self._btn_importar.clicked.connect(self._importar_json)
        row1.addWidget(self._btn_importar)

        self._btn_extrair = QPushButton("Extrair dados")
        self._btn_extrair.setProperty("primary", True)
        self._btn_extrair.setMinimumWidth(150)
        self._btn_extrair.clicked.connect(self._extrair)
        row1.addWidget(self._btn_extrair)

        outer.addLayout(row1)

        # ----- Linha 2: EMISSÃO / CONTÁBIL / VENCIMENTO
        # REGRAS DE ORDEM (TOTVS recusa se violadas — enforçadas via
        # setMinimumDate abaixo):
        #   contábil >= emissão   ·   vencimento >= contábil
        # Width 145 pra dd/MM/aaaa + botão popup caberem sem cortar o ano.
        LARG_DATA = 145
        hoje = QDate.currentDate()

        row2 = QHBoxLayout()
        row2.setSpacing(10)

        row2.addWidget(self._campo_inline("EMISSÃO"))
        self._date_emissao = DateEditFast(hoje)
        self._date_emissao.setDisplayFormat("dd/MM/yyyy")
        self._date_emissao.setCalendarPopup(True)
        self._date_emissao.setFixedWidth(LARG_DATA)
        self._date_emissao.setToolTip("Data de emissão do documento")
        row2.addWidget(self._date_emissao)

        row2.addSpacing(12)
        row2.addWidget(self._campo_inline("CONTÁBIL"))
        self._date_contabil = DateEditFast(hoje)
        self._date_contabil.setDisplayFormat("dd/MM/yyyy")
        self._date_contabil.setCalendarPopup(True)
        self._date_contabil.setFixedWidth(LARG_DATA)
        self._date_contabil.setMinimumDate(hoje)
        self._date_contabil.setToolTip(
            "Data contábil (Inclusão no TOTVS). Nunca pode ser antes da "
            "emissão — o TOTVS recusa."
        )
        row2.addWidget(self._date_contabil)

        row2.addSpacing(12)
        row2.addWidget(self._campo_inline("VENCIMENTO"))
        self._date_vencimento = DateEditFast(hoje)
        self._date_vencimento.setDisplayFormat("dd/MM/yyyy")
        self._date_vencimento.setCalendarPopup(True)
        self._date_vencimento.setFixedWidth(LARG_DATA)
        self._date_vencimento.setMinimumDate(hoje)
        self._date_vencimento.setToolTip(
            "Data de vencimento. Nunca pode ser antes da contábil — o "
            "TOTVS recusa."
        )
        row2.addWidget(self._date_vencimento)

        row2.addStretch(1)
        outer.addLayout(row2)

        # Enforcement das regras — quando emissão muda, minimum da
        # contábil sobe. Quando contábil muda, minimum do vencimento.
        # Auto-bump se o valor atual ficou inválido.
        self._date_emissao.dateChanged.connect(self._on_emissao_mudou)
        self._date_contabil.dateChanged.connect(self._on_contabil_mudou)

        return wrap

    def _resumo_lote(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet("QFrame { background: transparent; }")
        outer = QVBoxLayout(wrap)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(6)

        # Linha 1: RESUMO FISCAL grande (build-79). Vazia antes de
        # extrair; depois mostra "IRRF · Ref. 09/2026 · 12 filiais ·
        # R$ 47.320,80" em accent, dando personalidade fiscal (sai do
        # "cara de SaaS genérico"). Escondida por padrão.
        from .theme import PALETTE_DARK, PALETTE_LIGHT
        _p = PALETTE_LIGHT if self._tema == "claro" else PALETTE_DARK
        self._lbl_resumo_fiscal = QLabel("")
        self._lbl_resumo_fiscal.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {_p['accent']}; "
            f"font-family: 'Cascadia Mono', 'Consolas', 'Segoe UI'; "
            f"letter-spacing: 0.2px; padding: 2px 0;"
        )
        self._lbl_resumo_fiscal.setVisible(False)
        outer.addWidget(self._lbl_resumo_fiscal)

        # Linha 2: badge de status + checkboxes + botão recalibrar
        h = QHBoxLayout()
        h.setSpacing(16)
        outer.addLayout(h)

        self._label_status_revisao = QLabel("Aguardando documento")
        self._label_status_revisao.setProperty("badge", "pendente")
        h.addWidget(self._label_status_revisao)

        self._chk_apenas_primeiro = QCheckBox("Testar só o 1º")
        self._chk_apenas_primeiro.setChecked(False)
        self._chk_apenas_primeiro.setToolTip(
            "Executa só o primeiro lançamento — pra validar antes do lote inteiro."
        )
        h.addWidget(self._chk_apenas_primeiro)

        self._chk_confirmar_auto = QCheckBox("Confirmar '+' automático")
        self._chk_confirmar_auto.setChecked(
            bool(self.settings.get("rpa.confirmar_automaticamente", True))
        )
        self._chk_confirmar_auto.stateChanged.connect(self._on_toggle_confirmar_auto)
        h.addWidget(self._chk_confirmar_auto)

        h.addStretch(1)

        self._btn_calibrar = QPushButton("Recalibrar")
        self._btn_calibrar.setProperty("ghost", True)
        self._btn_calibrar.setToolTip(
            "Marcar a posição de cada campo da tela 'Inclusão de Títulos' "
            "manualmente. A calibração salva prevalece sobre a visão "
            "automática — refaça se algum click começar a cair fora."
        )
        self._btn_calibrar.clicked.connect(self._abrir_calibracao)
        h.addWidget(self._btn_calibrar)

        return wrap

    def _area_tabela(self) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        v = QVBoxLayout(card)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        self._tabela = PreviewTable()
        self._tabela.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # Conecta menu contextual: PreviewTable emite sinais, MainWindow
        # executa (ver _on_pediu_* handlers). Separação: tabela não sabe
        # sobre workers nem QInputDialog.
        self._tabela.pediu_editar_filial.connect(self._on_pediu_editar_filial)
        self._tabela.pediu_editar_valor.connect(self._on_pediu_editar_valor)
        self._tabela.pediu_remover.connect(self._on_pediu_remover)
        self._tabela.pediu_reprocessar.connect(self._on_pediu_reprocessar)
        v.addWidget(self._tabela, 1)

        return card

    def _rodape_executar(self) -> QWidget:
        wrap = QFrame()
        wrap.setStyleSheet("QFrame { background: transparent; }")
        h = QHBoxLayout(wrap)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(10)

        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress.setMinimumWidth(200)
        h.addWidget(self._progress, 1)
        h.addStretch(1)

        self._btn_cancelar = QPushButton("Cancelar")
        self._btn_cancelar.setProperty("danger", True)
        self._btn_cancelar.setVisible(False)
        self._btn_cancelar.clicked.connect(self._cancelar)
        h.addWidget(self._btn_cancelar)

        self._btn_executar = QPushButton("Executar no TOTVS")
        self._btn_executar.setProperty("brand", True)
        self._btn_executar.setMinimumWidth(200)
        self._btn_executar.setEnabled(False)
        self._btn_executar.clicked.connect(self._executar)
        h.addWidget(self._btn_executar)

        return wrap

    # -------- KPIs --------

    def _campo_inline(self, texto: str) -> QLabel:
        lb = QLabel(texto)
        lb.setProperty("inlineLabel", True)
        return lb

    # -------- Card 'Atividade' (log) --------

    def _card_atividade(self) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        card.setMinimumWidth(280)
        card.setMaximumWidth(360)
        v = QVBoxLayout(card)
        v.setContentsMargins(20, 22, 20, 20)
        v.setSpacing(12)

        cab = QHBoxLayout()
        h2 = QLabel("Atividade")
        h2.setProperty("h2", True)
        cab.addWidget(h2)
        cab.addStretch(1)
        btn_limpar = QPushButton("Limpar")
        btn_limpar.setProperty("iconOnly", True)
        btn_limpar.setText("×")
        btn_limpar.setToolTip("Limpar log")
        btn_limpar.clicked.connect(lambda: (self._log.clear(), self._eventos.clear()))
        cab.addWidget(btn_limpar)
        v.addLayout(cab)

        self._log = QPlainTextEdit()
        self._log.setObjectName("LogConsole")
        self._log.setReadOnly(True)
        v.addWidget(self._log, 1)

        return card

    # ---------------- Setup ----------------

    def _verificar_setup(self) -> None:
        if not self.settings.tem_chave_gemini():
            self._abrir_setup(inicial=True)
        # Check de atualização automático no boot — dá 4s pra janela
        # renderizar + Windows Defender fazer a checagem CRL/OCSP inicial
        # do certificado do github.com (essa demora costuma ser 5-15s na
        # primeira request HTTPS após o boot da máquina).
        from PySide6.QtCore import QTimer
        QTimer.singleShot(4000, self._check_atualizacao_boot)

    def _check_atualizacao_boot(self, tentativa: int = 1) -> None:
        """Boot check — usa o mesmo helper thread + watchdog.
        Se falhar (rede lenta na primeira request HTTPS), agenda retry
        automático. Delays entre tentativas: 30s, 60s, 120s. Após a 4ª
        tentativa, para — usuário pode acionar manualmente pelo botão."""
        from PySide6.QtCore import QTimer

        # Não intercepta o botão se manual já está rolando ou se o botão
        # está em uso pelo próprio check anterior; simplesmente agenda.
        self._btn_atualizar.setText("Verificando…")
        self._btn_atualizar.setEnabled(False)

        def on_done(info):
            self._btn_atualizar.setEnabled(True)

            if info is not None:
                # Sucesso — não precisa mais retry
                self._btn_atualizar.setText("Atualizar")
                if info.tem_atualizacao:
                    # Download automático silencioso — sem popup. Só a
                    # barra laranja no topo mostra o progresso. Usuário
                    # continua trabalhando; update aplica na próxima
                    # abertura.
                    self._log_line(
                        f"↓ Nova versão disponível: {info.build_marker_remoto} — "
                        "baixando em segundo plano"
                    )
                    self._updater_bar.iniciar(info)
                else:
                    self._log_line("i Versão local já é a mais recente")
                return

            # Falha — decide se agenda outra tentativa
            proximos_delays = {1: 30, 2: 60, 3: 120}
            if tentativa in proximos_delays:
                delay_s = proximos_delays[tentativa]
                self._btn_atualizar.setText("Atualizar")  # deixa neutro
                self._btn_atualizar.setToolTip(
                    f"Falha ao consultar GitHub. Tentando de novo em {delay_s}s."
                )
                self._log_line(
                    f"⚠ Tentativa {tentativa} de verificar atualização falhou — "
                    f"nova tentativa em {delay_s}s"
                )
                QTimer.singleShot(delay_s * 1000,
                                  lambda: self._check_atualizacao_boot(tentativa + 1))
            else:
                # Última tentativa também falhou — desiste, deixa manual
                self._btn_atualizar.setText("⚠ Atualizar")
                self._btn_atualizar.setToolTip(
                    "Não consegui consultar o GitHub em várias tentativas. "
                    "Clique pra tentar manualmente."
                )
                self._log_line(
                    "⚠ Todas as tentativas automáticas de verificar atualização falharam. "
                    "Use o botão Atualizar quando quiser tentar de novo."
                )

        self._rodar_check_em_thread(on_done)

    def _abrir_setup(self, inicial: bool = False) -> None:
        # A chave nunca é passada pra UI — o dialog só sabe SE existe
        # (via bool), pra decidir placeholder/rótulo. Ver secret_store.
        ja_tem = self.settings.tem_chave_gemini()
        dlg = SetupDialog(self, chave_ja_configurada=ja_tem)
        dlg.setStyleSheet(qss(self._tema))
        if dlg.exec():
            if dlg.substituir():
                self.settings.set_gemini_api_key(dlg.chave())
                self._log_line("✓ Chave da API Gemini salva (criptografada)")
            elif not ja_tem:
                self._log_line("⚠ Chave em branco — extração indisponível")
        elif inicial:
            self._log_line("⚠ Sem chave configurada — extração ficará indisponível")

    def _atualizar_status_calibracao(self) -> None:
        # Prioridade real desde build-100: calibração manual, se
        # completa, PREVALECE — visão automática só entra como fallback
        # quando não há calibração salva. Antes o texto aqui dizia o
        # oposto ("auto-detect ativo, manual como backup"), inconsistente
        # com o código.
        if not hasattr(self, "_lbl_status_calib_top"):
            return
        if self._calibracao.esta_completa():
            self._lbl_status_calib_top.setText("● Calibração manual salva")
            self._lbl_status_calib_top.setStyleSheet("color:#22C55E; font-size:11px;")
            self._lbl_status_calib_top.setToolTip(
                "Sua calibração manual dos 11 campos do TOTVS está salva "
                "e é usada em todo lote. Se um dia os cliques caírem "
                "fora, refaça pelo botão 'Recalibrar'."
            )
        else:
            self._lbl_status_calib_top.setText("● Sem calibração · visão automática")
            self._lbl_status_calib_top.setStyleSheet("color:#B45309; font-size:11px;")
            self._lbl_status_calib_top.setToolTip(
                "Sem calibração manual salva. O app vai tentar detectar "
                "os campos do TOTVS automaticamente via visão computacional. "
                "Se falhar, clique em 'Recalibrar' pra marcar os campos manualmente."
            )

    # ---------------- Ações ----------------

    def _trocar_secao(self, chave: str) -> None:
        # 'mapeamento', 'configuracoes' e 'sobre' abrem DIALOG modal
        # (sem tela integrada — decisão histórica). 'orcamento' virou
        # página real do stack no build-99 (era dialog, ficou ruim).
        if chave in ("mapeamento", "configuracoes", "sobre"):
            if chave == "configuracoes":
                self._abrir_setup()
            elif chave == "mapeamento":
                dlg = DeParaDialog(self.mapping, self.mapping_path, self)
                dlg.setStyleSheet(qss(self._tema))
                if dlg.exec():
                    self._log_line("✓ De-Para atualizado e recarregado")
            elif chave == "sobre":
                self._abrir_sobre()
            return

        # Páginas reais do stack.
        if chave == "orcamento":
            self._pages.setCurrentIndex(1)
        else:
            self._pages.setCurrentIndex(0)

        for k, btn in self._nav_buttons.items():
            ativo = (k == chave)
            btn.setProperty("active", ativo)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            item = next((n for n in NAV_ITEMS if n[0] == k), None)
            if item:
                from .theme import PALETTE_DARK, PALETTE_LIGHT
                _p = PALETTE_LIGHT if self._tema == "claro" else PALETTE_DARK
                cor = _p["accent"] if ativo else _p["text_muted"]
                btn.setIcon(getattr(_icons, item[1])(cor))
        self._lb_secao.setText(NOME_SECAO.get(chave, chave))

    def _abrir_sobre(self) -> None:
        """Diálogo Sobre — créditos e info da versão."""
        from ..main import BUILD_MARKER
        box = QMessageBox(self)
        box.setWindowTitle("Sobre")
        box.setIcon(QMessageBox.Information)
        box.setTextFormat(Qt.RichText)
        box.setText(
            "<h3 style='margin:0 0 4px 0'>Auto Conferi</h3>"
            "<p style='color:#888;margin:0 0 12px 0'>Automação fiscal para TOTVS/Consinco.</p>"

            "<p style='margin:0 0 4px 0'><b>Novo lote</b> — Inclusão de Títulos "
            "(Operador Financeiro):</p>"
            "<p style='color:#888;margin:0 0 10px 0'>IRRF (folha, férias, rescisão, "
            "adiantamento) e INSS. Gemini lê o relatório; robô lança linha por linha "
            "com detecção de duplicidade e retry.</p>"

            "<p style='margin:0 0 4px 0'><b>Orçamento</b> — Notas Fiscais de "
            "Despesa:</p>"
            "<p style='color:#888;margin:0 0 12px 0'>Templates por fornecedor. "
            "Ótimo (vale-transporte, NFS-e) e DAE Bahia (ICMS energia). "
            "Preenche as 3 abas do form e clica Autorizar; duplicidade fica "
            "IGNORADA, número da NF não é inventado.</p>"

            f"<p style='margin:0'><b>Versão:</b> <code>{BUILD_MARKER}</code></p>"
            "<p style='margin:2px 0 0 0'><b>Autor:</b> Guilherme Júnio</p>"
            "<br>"
            "<p style='color:#888;font-size:11px;margin:0'>"
            "END aborta o lote a qualquer momento.<br>"
            "Portátil, roda sem admin, atualiza sozinho pelo GitHub.</p>"
        )
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()

    def _selecionar_arquivo(self) -> None:
        # Volta ao dialog NATIVO do Windows: tem PT-BR automaticamente,
        # pré-visualização de imagens, ordenação por data, atalhos do
        # Explorer. O dialog Qt próprio (DontUseNativeDialog) que a gente
        # tinha usando pra fugir do freeze de 15s no OneDrive/AV acabou
        # travando muito mais (50s+) e ficando em inglês.
        # Se o nativo ainda travar em algum PC específico, o usuário pode
        # arrastar o arquivo direto pra janela do app (drop event).
        ultimo = self.settings.get("ultima_pasta_upload", "") or str(Path.home())
        arquivo, _ = QFileDialog.getOpenFileName(
            self, "Selecionar documento",
            ultimo,
            "Documentos (*.pdf *.png *.jpg *.jpeg *.webp);;Todos os arquivos (*.*)",
        )
        if not arquivo:
            return
        self._aceitar_arquivo(Path(arquivo))
        return

    def _aceitar_arquivo(self, p: Path) -> None:
        """Registra o arquivo escolhido (via dialog OU drop). Único lugar
        que faz o setup do label + settings + log."""
        self._arquivo_selecionado = p
        self.settings.set("ultima_pasta_upload", str(p.parent))
        self._label_arquivo.setText(p.name)
        self._label_arquivo.setStyleSheet("color: #F5F7FA; font-size: 12px;")
        self._log_line(f"→ Arquivo selecionado: {p.name}")

    # ---------------- Drag & Drop ----------------
    # Suporte a arrastar arquivo pra dentro da janela. Extensões aceitas
    # são as mesmas do dialog (.pdf, .png, .jpg, .jpeg, .webp).
    _EXTS_ACEITAS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt convention)
        md = event.mimeData()
        if md.hasUrls():
            for url in md.urls():
                if url.isLocalFile():
                    ext = Path(url.toLocalFile()).suffix.lower()
                    if ext in self._EXTS_ACEITAS:
                        event.acceptProposedAction()
                        return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            p = Path(url.toLocalFile())
            if p.suffix.lower() in self._EXTS_ACEITAS and p.exists():
                self._aceitar_arquivo(p)
                event.acceptProposedAction()
                return
        event.ignore()

    def _imposto_atual(self) -> Imposto:
        return self.mapping.imposto(self._combo_imposto.currentText())

    def _extrair(self) -> None:
        if self._arquivo_selecionado is None:
            QMessageBox.warning(self, "Atenção", "Selecione um documento primeiro.")
            return
        # Descriptografa a chave só aqui (in-memory, passa pro worker
        # que roda em thread separada). Se DPAPI falhar (settings.json
        # veio de outro user/máquina), get_gemini_api_key devolve ''.
        api_key = self.settings.get_gemini_api_key()
        if not api_key:
            QMessageBox.warning(
                self, "Chave ausente",
                "Configure a chave da API Gemini antes de continuar.\n\n"
                "Se você já configurou, mas está vendo esse aviso, o "
                "arquivo de configurações pode ter vindo de outro usuário "
                "Windows. Cole a chave de novo pra reconfigurar."
            )
            self._abrir_setup(inicial=False)
            return

        self._btn_extrair.setEnabled(False)

        self._btn_importar.setEnabled(False)
        self._set_status_revisao("andamento", "Extraindo…")

        def _to_date(q):
            d = q.toPython()
            return date(d.year, d.month, d.day)

        emissao = _to_date(self._date_emissao.date())
        contabil = _to_date(self._date_contabil.date())
        vencto = _to_date(self._date_vencimento.date())

        worker = ExtracaoWorker(
            arquivo=self._arquivo_selecionado,
            api_key=api_key,
            modelo=self.settings.get("gemini_model", MODELO_PADRAO),
            imposto=self._imposto_atual(),
            mapping=self.mapping,
            data_emissao=emissao,
            data_contabilizacao=contabil,
            vencimento=vencto,
        )
        worker.log_line.connect(self._log_line)
        worker.finished.connect(self._on_extraido)
        worker.error.connect(self._on_erro_extracao)

        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        self._worker_extracao = worker
        thread.start()

    def _importar_json(self) -> None:
        """Mesmo destino da extração (_on_extraido), mas os dados vêm de
        um JSON colado/aberto em vez do Gemini."""
        from ..core.gemini_client import TotalNaoConfereError, montar_lancamentos
        from ..core.importacao_json import ler_importacao
        from .importar_json_dialog import ImportarJsonDialog

        dlg = ImportarJsonDialog(
            lambda texto: ler_importacao(texto, self.mapping), self,
            exemplo='{\n  "formato": "auto-conferi",\n  "imposto": "ICMS_DIFAL",\n  "linhas": [ ... ]\n}',
        )
        dlg.setStyleSheet(qss(self._tema))
        if not dlg.exec() or dlg.resultado is None:
            return
        imposto, extracao = dlg.resultado

        idx = self._combo_imposto.findText(imposto.chave)
        if idx >= 0:
            self._combo_imposto.setCurrentIndex(idx)

        def _to_date(q):
            d = q.toPython()
            return date(d.year, d.month, d.day)

        try:
            lancamentos, nao_resolvidas = montar_lancamentos(
                extracao, imposto, self.mapping,
                _to_date(self._date_emissao.date()),
                data_contabilizacao=_to_date(self._date_contabil.date()),
                vencimento=_to_date(self._date_vencimento.date()),
            )
        except TotalNaoConfereError as e:
            self._set_status_revisao("falha", "Valores não conferem")
            QMessageBox.critical(self, "Valores não conferem", str(e))
            return

        self._log_line(
            f"OK JSON importado ({imposto.chave}): {len(lancamentos)} lançamento(s)"
        )
        for linha in nao_resolvidas:
            self._log_line(f"[!] Filial não resolvida: {linha.filial_documento or '?'}")
        self._on_extraido(lancamentos, nao_resolvidas)

    def _set_status_revisao(self, badge: str, texto: str) -> None:
        self._label_status_revisao.setProperty("badge", badge)
        self._label_status_revisao.setText(texto)
        self._label_status_revisao.style().unpolish(self._label_status_revisao)
        self._label_status_revisao.style().polish(self._label_status_revisao)

    def _formatar_moeda(self, valor: float) -> str:
        return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _on_extraido(self, lancamentos: list, nao_resolvidas: list) -> None:
        self._btn_extrair.setEnabled(True)
        self._btn_importar.setEnabled(True)
        self._lancamentos = lancamentos
        self._tabela.carregar(lancamentos)
        total = sum(l.valor for l in lancamentos)
        self._kpi_qtd_label.setText(f"{len(lancamentos)} lançamento(s)")
        self._kpi_valor_label.setText(self._formatar_moeda(total))
        self._atualizar_resumo_fiscal()
        if nao_resolvidas:
            self._set_status_revisao("falha", f"{len(nao_resolvidas)} filial(is) não resolvidas")
        else:
            self._set_status_revisao("sucesso", "Pronto pra executar")
        self._btn_executar.setEnabled(bool(lancamentos))

    def _atualizar_resumo_fiscal(self) -> None:
        """Preenche a linha grande de resumo fiscal com base nos
        lançamentos atuais. Formato: 'IRRF · Ref. 09/2026 · 12 filiais
        · R$ 47.320,80'. Se vazio, esconde."""
        if not self._lancamentos:
            self._lbl_resumo_fiscal.setVisible(False)
            self._lbl_resumo_fiscal.setText("")
            return
        imposto_str = self._combo_imposto.currentText()
        # Pega mes_ref/ano_ref do primeiro lançamento (todos do mesmo lote
        # compartilham). Formato mês zero-padded pra ficar "09/2026".
        primeiro = self._lancamentos[0]
        try:
            mes = int(primeiro.mes_ref) if primeiro.mes_ref else 0
            ref = f"{mes:02d}/{primeiro.ano_ref}" if mes else str(primeiro.ano_ref or "")
        except (ValueError, TypeError):
            ref = f"{primeiro.mes_ref}/{primeiro.ano_ref}"
        # Filiais únicas (o lote pode ter N linhas pra mesma filial em
        # tipos de folha diferentes — conta uma vez)
        n_filiais = len({l.filial_codigo for l in self._lancamentos})
        total = sum(l.valor for l in self._lancamentos)
        partes = [imposto_str]
        if ref and ref != "None/None":
            partes.append(f"Ref. {ref}")
        partes.append(f"{n_filiais} filial(is)")
        partes.append(self._formatar_moeda(total))
        self._lbl_resumo_fiscal.setText("  ·  ".join(partes))
        self._lbl_resumo_fiscal.setVisible(True)

    def _on_erro_extracao(self, msg: str) -> None:
        self._btn_extrair.setEnabled(True)
        self._btn_importar.setEnabled(True)
        self._set_status_revisao("falha", "Falha na extração")
        QMessageBox.critical(self, "Erro na extração", msg)

    def _abrir_calibracao(self) -> None:
        dlg = CalibracaoDialog(self._calibracao, self)
        dlg.setStyleSheet(qss(self._tema))
        if dlg.exec():
            self._calibracao = dlg.calibracao()
            calib_store.salvar(self._calibracao)
            self._log_line(f"OK Calibração salva ({len(self._calibracao.campos)} campos)")
            self._atualizar_status_calibracao()

    def _executar(self) -> None:
        if not self._lancamentos:
            return
        resp = QMessageBox.question(
            self, "Confirmar execução",
            f"{len(self._lancamentos)} lançamentos serão lançados no TOTVS.\n\n"
            "A tela 'Inclusão de Títulos' precisa estar aberta e em branco.\n"
            "Não use mouse/teclado durante a execução.\n\n"
            "🛑 Emergência: tecla END a qualquer momento.\n\n"
            "Continuar?",
        )
        if resp != QMessageBox.Yes:
            return

        self._btn_executar.setEnabled(False)
        self._btn_extrair.setEnabled(False)
        self._btn_importar.setEnabled(False)
        self._btn_cancelar.setVisible(True)
        self._progress.setVisible(True)
        self._set_status_revisao("andamento", "Executando…")
        self._log_line(">> INICIANDO EXECUCAO — END = emergencia")

        lancamentos_exec = self._lancamentos
        if self._chk_apenas_primeiro.isChecked() and lancamentos_exec:
            lancamentos_exec = [lancamentos_exec[0]]
            self._log_line(
                f"i Modo teste: só o 1o ({lancamentos_exec[0].filial_nome} / "
                f"{lancamentos_exec[0].tipo_folha})"
            )

        self._progress.setMaximum(len(lancamentos_exec))
        self._progress.setValue(0)

        # Decide MONO vs MULTI monitor e prepara HUD se for o caso.
        # Ver ARCHITECTURE.md seção "Auto-posicionamento e HUD".
        self._lote_com_hud = False
        try:
            geo_tela_totvs = self._preparar_janela_para_execucao()
            if geo_tela_totvs is not None:
                self._log_line(
                    "i Monitor único detectado — minimizando janela e "
                    "abrindo HUD no canto superior direito"
                )
                self._hud = HudExecucao()
                self._hud.parar_clicado.connect(self._cancelar)
                self._hud.confirmacao_respondida.connect(
                    self._on_hud_confirmacao_respondida
                )
                self._hud.iniciar(len(lancamentos_exec), geo_tela_totvs)
                self._lote_com_hud = True
                self.showMinimized()
        except Exception:  # noqa: BLE001
            log.exception("Falha preparando janela pra execução — segue sem HUD")

        worker = LoteWorker(lancamentos_exec, self.settings.data, self._calibracao)
        worker.log_line.connect(self._log_line)
        worker.progresso.connect(self._on_progresso)
        worker.lancamento_atualizado.connect(self._tabela.atualizar_linha)
        worker.pedir_confirmacao_manual.connect(self._on_pedir_confirmacao_manual)
        worker.finished.connect(self._on_lote_finalizado)
        worker.error.connect(self._on_erro_lote)

        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        self._worker_lote = worker
        thread.start()

    def _on_progresso(self, i: int, total: int, msg: str) -> None:
        self._progress.setValue(i + 1)
        self._progress.setFormat(f"{i + 1}/{total} · {msg}")
        if self._hud is not None:
            self._hud.on_progresso(i, total, msg)

    def _on_lote_finalizado(self, sucessos: int, falhas: int) -> None:
        self._btn_executar.setEnabled(True)
        self._btn_extrair.setEnabled(True)
        self._btn_importar.setEnabled(True)
        self._btn_cancelar.setVisible(False)
        self._progress.setVisible(False)
        # Rede de segurança (build-126): converte EM_ANDAMENTO residual
        # em FALHA. Se ficasse pendurado, o menu contextual da tabela
        # desabilitava Remover/Reprocessar naquela linha.
        from ..core.models import StatusLancamento
        alterou = False
        for lanc in self._lancamentos:
            if lanc.status == StatusLancamento.EM_ANDAMENTO:
                lanc.status = StatusLancamento.FALHA
                if not lanc.erro:
                    lanc.erro = "Cancelado antes de terminar"
                alterou = True
        if alterou:
            self._tabela.carregar(self._lancamentos)
        if falhas == 0:
            self._set_status_revisao("sucesso", f"{sucessos} lançados")
        else:
            self._set_status_revisao("falha", f"{sucessos} ok · {falhas} falha(s)")
        self._log_line(
            f"# Lote finalizado às {datetime.now():%H:%M}: {sucessos} sucessos, {falhas} falhas"
        )
        self._encerrar_hud(sucessos, falhas)
        self._restaurar_janela_pos_lote()
        # Dialog custom no lugar do QMessageBox — mostra lista das
        # falhas com filial+erro e permite reprocessar só o que falhou.
        dlg = LoteResumoDialog(self._lancamentos, self)
        dlg.setStyleSheet(qss(self._tema))
        dlg.reprocessar_falhas.connect(self._reprocessar_falhas)
        dlg.exec()

    def _on_erro_lote(self, msg: str) -> None:
        self._btn_executar.setEnabled(True)
        self._btn_extrair.setEnabled(True)
        self._btn_importar.setEnabled(True)
        self._btn_cancelar.setVisible(False)
        self._progress.setVisible(False)
        self._set_status_revisao("falha", "Erro no lote")
        self._encerrar_hud(0, 1)
        self._restaurar_janela_pos_lote()
        # Rede de segurança (build-129): mesmo em erro grave, converte
        # EM_ANDAMENTO residual pra FALHA — senão o menu contextual
        # bloqueia Remover/Reprocessar na linha presa.
        from ..core.models import StatusLancamento
        alterou = False
        for lanc in self._lancamentos:
            if lanc.status == StatusLancamento.EM_ANDAMENTO:
                lanc.status = StatusLancamento.FALHA
                if not lanc.erro:
                    lanc.erro = "Lote abortado antes de terminar"
                alterou = True
        if alterou:
            self._tabela.carregar(self._lancamentos)
        QMessageBox.critical(self, "Erro no lote", msg)

    def _cancelar(self) -> None:
        if self._worker_lote:
            self._worker_lote.cancelar()
            self._log_line("⏹ Cancelamento solicitado…")

    def _on_emissao_mudou(self, nova: QDate) -> None:
        """Emissão mudou → contábil não pode mais ser antes dela.
        setMinimumDate impede seleção nova antes; se o valor atual do
        contábil ficou inválido (antes da nova emissão), pula pra ela."""
        self._date_contabil.setMinimumDate(nova)
        if self._date_contabil.date() < nova:
            self._date_contabil.setDate(nova)
            # dateChanged do contábil vai disparar em cascata e ajustar
            # o vencimento também

    def _on_contabil_mudou(self, nova: QDate) -> None:
        """Contábil mudou → vencimento não pode mais ser antes dela."""
        self._date_vencimento.setMinimumDate(nova)
        if self._date_vencimento.date() < nova:
            self._date_vencimento.setDate(nova)

    def _on_toggle_confirmar_auto(self, state: int) -> None:
        ativo = bool(state)
        self.settings.set("rpa.confirmar_automaticamente", ativo)
        self._log_line(
            "✓ Confirmação automática ativada"
            if ativo else
            "✎ Modo revisão manual"
        )

    def _on_pedir_confirmacao_manual(self, index: int, resumo: str) -> None:
        if not self._worker_lote:
            return
        # Se estamos em mono-monitor com HUD ativo, usa o painel do HUD
        # em vez de abrir QMessageBox (que restauraria a janela por cima
        # do TOTVS, quebrando toda a razão de ter minimizado).
        if self._hud is not None and self._lote_com_hud:
            self._hud.pedir_confirmacao_manual(index, resumo)
            return
        box = QMessageBox(self)
        box.setWindowTitle("Revisão manual — confirme no TOTVS")
        box.setIcon(QMessageBox.Question)
        box.setText(
            f"Lançamento preenchido:\n\n{resumo}\n\n"
            "Confira os campos no TOTVS e aperte o + para gravar.\n"
            "Depois escolha:"
        )
        btn_continuar = box.addButton("Próximo lançamento", QMessageBox.AcceptRole)
        box.addButton("Parar lote", QMessageBox.RejectRole)
        box.setDefaultButton(btn_continuar)
        box.exec()
        prosseguir = box.clickedButton() is btn_continuar
        self._worker_lote.responder_confirmacao(prosseguir)

    def _on_hud_confirmacao_respondida(self, prosseguir: bool) -> None:
        if self._worker_lote:
            self._worker_lote.responder_confirmacao(prosseguir)

    # ---------- Reprocessar falhas ----------
    def _reprocessar_falhas(self) -> None:
        """Filtra os lançamentos com status FALHA, reseta pra PENDENTE,
        substitui self._lancamentos com esse subset e dispara _executar
        de novo. O lote 'esquece' os sucessos porque eles já foram
        lançados no TOTVS — reprocessar tudo criaria duplicidade."""
        from ..core.models import StatusLancamento
        falhas = [l for l in self._lancamentos if l.status == StatusLancamento.FALHA]
        if not falhas:
            return
        for l in falhas:
            l.status = StatusLancamento.PENDENTE
            l.erro = None
        self._lancamentos = falhas
        self._tabela.carregar(falhas)
        self._atualizar_resumo_fiscal()
        self._log_line(f"↻ Reprocessando {len(falhas)} lançamento(s) que falharam")
        self._executar()

    # ---------- Menu contextual da tabela ----------
    def _on_pediu_editar_filial(self, i: int) -> None:
        from PySide6.QtWidgets import QInputDialog
        if not (0 <= i < len(self._lancamentos)):
            return
        lanc = self._lancamentos[i]
        atual = str(lanc.filial_codigo)
        novo, ok = QInputDialog.getText(
            self, "Editar filial",
            f"Código da filial (atual: {lanc.filial_nome} = {atual}):",
            text=atual,
        )
        if not ok or not novo.strip():
            return
        try:
            cod = int(novo.strip())
        except ValueError:
            QMessageBox.warning(self, "Filial inválida", "Código deve ser numérico.")
            return
        filial = self.mapping.filial_por_codigo(cod) if hasattr(self.mapping, "filial_por_codigo") else None
        if filial is None:
            # Se não achou no mapping, aceita mas avisa — usuário sabe o que faz
            resp = QMessageBox.question(
                self, "Filial não cadastrada",
                f"Código {cod} não está no de-para. Usar mesmo assim?",
            )
            if resp != QMessageBox.Yes:
                return
            lanc.filial_codigo = cod
        else:
            lanc.filial_codigo = filial.codigo
            lanc.filial_nome = filial.nome
        self._tabela.atualizar_linha(i)
        self._atualizar_resumo_fiscal()
        self._log_line(f"✎ Filial da linha {i + 1} editada pra {lanc.filial_nome} ({lanc.filial_codigo})")

    def _on_pediu_editar_valor(self, i: int) -> None:
        from PySide6.QtWidgets import QInputDialog
        if not (0 <= i < len(self._lancamentos)):
            return
        lanc = self._lancamentos[i]
        novo, ok = QInputDialog.getDouble(
            self, "Editar valor",
            f"Valor (atual: R$ {lanc.valor:,.2f}):",
            value=lanc.valor, minValue=0.0, maxValue=99999999.99, decimals=2,
        )
        if not ok:
            return
        lanc.valor = float(novo)
        self._tabela.atualizar_linha(i)
        # KPIs e resumo fiscal precisam refletir o novo total
        total = sum(l.valor for l in self._lancamentos)
        self._kpi_valor_label.setText(self._formatar_moeda(total))
        self._atualizar_resumo_fiscal()
        self._log_line(f"✎ Valor da linha {i + 1} editado pra {self._formatar_moeda(novo)}")

    def _on_pediu_remover(self, i: int) -> None:
        if not (0 <= i < len(self._lancamentos)):
            return
        lanc = self._lancamentos[i]
        resp = QMessageBox.question(
            self, "Remover do lote",
            f"Remover '{lanc.filial_nome} — {lanc.tipo_folha}' do lote?\n"
            "Isso não desfaz nada no TOTVS — só tira da lista antes do execução.",
        )
        if resp != QMessageBox.Yes:
            return
        self._tabela.remover_linha(i)
        # Ressincroniza a lista da MainWindow com a da tabela
        self._lancamentos = self._tabela.lancamentos()
        total = sum(l.valor for l in self._lancamentos)
        self._kpi_qtd_label.setText(f"{len(self._lancamentos)} lançamento(s)")
        self._kpi_valor_label.setText(self._formatar_moeda(total))
        self._atualizar_resumo_fiscal()
        self._btn_executar.setEnabled(bool(self._lancamentos))
        self._log_line(f"✂ Linha {i + 1} removida — {lanc.filial_nome}")

    def _on_pediu_reprocessar(self, i: int) -> None:
        """Reprocessa APENAS esta linha — reseta status pra PENDENTE,
        substitui self._lancamentos com [essa uma], dispara _executar."""
        from ..core.models import StatusLancamento
        if not (0 <= i < len(self._lancamentos)):
            return
        lanc = self._lancamentos[i]
        lanc.status = StatusLancamento.PENDENTE
        lanc.erro = None
        self._lancamentos = [lanc]
        self._tabela.carregar(self._lancamentos)
        self._atualizar_resumo_fiscal()
        self._log_line(f"↻ Reprocessando linha isolada: {lanc.filial_nome} — {lanc.tipo_folha}")
        self._executar()

    def _log_line(self, msg: str) -> None:
        self._log.appendPlainText(f"[{datetime.now():%H:%M:%S}] {msg}")
        log.info(msg)

    # ---------------- Auto-posicionamento (mono vs multi monitor) ----------------
    # Ver ARCHITECTURE.md seção "Auto-posicionamento e HUD" para o contrato.
    #
    # Regra: se o operador tem só um monitor, ao executar o lote a MainWindow
    # é minimizada e um HUD compacto aparece no canto superior direito da
    # tela — fora da região que o TOTVS está usando, mas visível pra
    # acompanhar o progresso. Em multi-monitor a janela principal fica
    # como está (num monitor, TOTVS no outro).

    def _encontrar_totvs_geometry(self) -> QRect | None:
        """Se a janela 'Operador Financeiro' estiver aberta, devolve seu
        rect na tela. Best-effort — só Windows."""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            achado = [0]

            @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
            def _cb(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value and "operador financeiro" in buf.value.lower():
                    achado[0] = hwnd
                    return False
                return True

            user32.EnumWindows(_cb, 0)
            hwnd = achado[0]
            if not hwnd:
                return None

            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return None
            return QRect(
                rect.left, rect.top,
                rect.right - rect.left, rect.bottom - rect.top,
            )
        except Exception:  # noqa: BLE001
            return None

    def _tela_que_contem(self, geo: QRect):
        """Devolve o QScreen cujo geometry contém o centro do rect,
        ou o primário se nenhum contiver (fora de tela)."""
        centro = geo.center()
        for screen in QGuiApplication.screens():
            if screen.geometry().contains(centro):
                return screen
        return QGuiApplication.primaryScreen()

    def _preparar_janela_para_execucao(self) -> QRect | None:
        """Chamado no início de _executar(). Se detectar monitor único,
        devolve o geometry da tela pra o HUD se posicionar (e o caller
        deve minimizar a MainWindow e mostrar o HUD). Se multi-monitor,
        devolve None — nada muda."""
        screens = QGuiApplication.screens()
        # Salva estado atual pra restaurar depois do lote
        self._estado_pre_lote = {
            "maximized": self.isMaximized(),
            "geometry": self.geometry(),
        }
        if len(screens) < 2:
            # Mono: HUD vai no canto superior direito do único monitor
            return QGuiApplication.primaryScreen().availableGeometry()

        # Multi-monitor: se acharmos o TOTVS num monitor, garante que a
        # MainWindow está num monitor DIFERENTE. Se já está, nada a fazer.
        geo_totvs = self._encontrar_totvs_geometry()
        if geo_totvs is not None:
            tela_totvs = self._tela_que_contem(geo_totvs)
            tela_atual = self.screen() or QGuiApplication.primaryScreen()
            if tela_atual is tela_totvs:
                # MainWindow tá na mesma tela do TOTVS — move pra outra
                for s in screens:
                    if s is not tela_totvs:
                        self._mover_para_tela(s)
                        break
        # Multi-monitor não usa HUD
        return None

    def _mover_para_tela(self, screen) -> None:
        geo_disponivel = screen.availableGeometry()
        alvo = self.geometry()
        alvo.moveCenter(geo_disponivel.center())
        # Clamp pra caber
        if alvo.width() > geo_disponivel.width():
            alvo.setWidth(geo_disponivel.width() - 40)
        if alvo.height() > geo_disponivel.height():
            alvo.setHeight(geo_disponivel.height() - 40)
        self.setGeometry(alvo)
        self.showMaximized()

    def _encerrar_hud(self, sucessos: int, falhas: int) -> None:
        if self._hud is not None:
            try:
                self._hud.finalizar(sucessos, falhas)
            except Exception:  # noqa: BLE001
                log.exception("Falha finalizando HUD")
            # HUD se auto-fecha em 3s via QTimer; limpa referência
            self._hud = None
        self._lote_com_hud = False

    def _restaurar_janela_pos_lote(self) -> None:
        """Após o lote, se tínhamos minimizado, restaura a janela como estava."""
        estado = getattr(self, "_estado_pre_lote", None)
        if not estado:
            return
        if estado.get("maximized"):
            self.showMaximized()
        else:
            self.setGeometry(estado["geometry"])
            self.showNormal()
        self.raise_()
        self.activateWindow()
        self._estado_pre_lote = None

    # ---------------- Shutdown limpo ----------------
    # Se o usuário fechar o app OU o Windows mandar shutdown, precisamos
    # garantir que nenhum QThread/worker fique rodando — senão o processo
    # pode segurar o shutdown do Windows (ele espera timeout, mata forçado).
    def closeEvent(self, event) -> None:  # noqa: N802 (Qt convention)
        try:
            self._encerrar_threads()
        except Exception:  # noqa: BLE001
            log.exception("Erro encerrando threads no closeEvent")
        super().closeEvent(event)

    def commitData(self, sm) -> None:  # noqa: N802 (Qt session manager)
        """Chamado pelo Windows quando shutdown/logoff é iniciado.
        Não pergunta nada, deixa o Windows fechar sem bloquear."""
        try:
            self._encerrar_threads()
        except Exception:  # noqa: BLE001
            pass

    def _encerrar_threads(self) -> None:
        """Força parada limpa de qualquer worker/thread em execução."""
        # Fecha HUD se estiver aberto — ele é uma janela top-level separada
        # e não fecharia sozinho quando a MainWindow fecha.
        if self._hud is not None:
            try:
                self._hud.close()
            except Exception:  # noqa: BLE001
                pass
            self._hud = None
        # Cancela worker do lote (se rodando) — ele checka cancel a cada
        # loop e sai
        if self._worker_lote:
            try:
                self._worker_lote.cancelar()
            except Exception:  # noqa: BLE001
                pass
        # Termina QThread se ainda tá rodando (2s de timeout — se não
        # sair, força)
        if self._thread and self._thread.isRunning():
            self._thread.quit()
            if not self._thread.wait(2000):
                log.warning("QThread não parou em 2s — terminando forçado")
                self._thread.terminate()
                self._thread.wait(1000)
        # Cancela lote do módulo Orçamento se houver
        if getattr(self, "_orcamento_page", None) is not None:
            try:
                self._orcamento_page.encerrar_threads()
            except Exception:  # noqa: BLE001
                pass

    # ---------------- Atualizador ----------------

    def _rodar_check_em_thread(self, on_done) -> None:
        """Roda updater.check() em background e chama on_done(info) no main
        thread. Guarda contra checks concorrentes — se já tem um rodando,
        ignora chamada nova. Watchdog de 20s pra prevenir travar."""
        import threading
        from ..core import updater
        from ..main import BUILD_MARKER
        from PySide6.QtCore import QTimer

        if getattr(self, "_check_em_curso", False):
            return
        self._check_em_curso = True

        resultado: dict = {}

        def worker():
            try:
                resultado["info"] = updater.check(BUILD_MARKER)
            except Exception as e:  # noqa: BLE001
                log.exception("check inesperado")
                resultado["info"] = None
                resultado["erro"] = str(e)

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        # Watchdog: se não terminar em 20s, assume falha
        def _finalizar():
            self._check_em_curso = False
            info = resultado.get("info")
            try:
                on_done(info)
            except Exception:  # noqa: BLE001
                log.exception("on_done falhou")

        def _tentar_finalizar():
            if not t.is_alive():
                _finalizar()
            else:
                # Ainda rodando — tenta de novo em 500ms, até watchdog
                QTimer.singleShot(500, _tentar_finalizar)

        # Watchdog absoluto: 22s max, força cleanup
        def _timeout_forcado():
            if getattr(self, "_check_em_curso", False):
                log.warning("[updater] watchdog: check demorou > 22s, dando timeout forçado")
                resultado.setdefault("info", None)
                _finalizar()

        QTimer.singleShot(500, _tentar_finalizar)
        QTimer.singleShot(22000, _timeout_forcado)

    def _verificar_atualizacao(self) -> None:
        """Botão manual 'Atualizar' no topbar."""
        if getattr(self, "_check_em_curso", False):
            return
        self._btn_atualizar.setEnabled(False)
        self._btn_atualizar.setText("Verificando…")

        def on_done(info):
            self._btn_atualizar.setEnabled(True)
            self._btn_atualizar.setText("Atualizar")
            if info is None:
                QMessageBox.information(
                    self, "Atualização",
                    "Não consegui consultar o GitHub agora. Pode ser conexão "
                    "lenta ou API temporariamente indisponível. Veja o log."
                )
                return
            if not info.tem_atualizacao:
                QMessageBox.information(
                    self, "Atualização",
                    f"Você já tá na versão mais recente.\n\nLocal: {info.build_marker_local}",
                )
                return
            # Botão manual "Atualizar": também dispara direto, sem
            # confirmação. Clicar no botão já É a confirmação. O log
            # e a barra laranja no topo mostram o download acontecendo.
            self._log_line(
                f"↓ Baixando atualização {info.build_marker_remoto}…"
            )
            self._updater_bar.iniciar(info)

        self._rodar_check_em_thread(on_done)
