# Changelog

Histórico de builds do **Auto Conferi**. Cada entrada corresponde a um
`BUILD_MARKER` em `src/main.py` e a um commit em `main`.

Formato: `## build-N — título` seguido de bullets curtos. Do mais novo
para o mais antigo.

## build-139 — JSON: observação do lote

Pedido: INSS do 13º com "13º" na descrição. O JSON de importação do
Operador Financeiro aceita `observacao` (texto, com os mesmos campos
entre chaves dos templates) que substitui a observação padrão do imposto
em todas as linhas do lote. Campo entre chaves desconhecido é recusado
na janela de importação. Sem `observacao`, nada muda.

Testes 127 → 132.

## build-138 — Imposto ADIANTAMENTO (Adiantamento Mensal)

Relatório "ADIANTAMENTO MENSAL - MM.AAAA / TOTAL POR FILIAL" no Operador
Financeiro: 1 lançamento por filial, espécie **ADSAL**, pessoa = código
Consinco da própria filial (mesma regra do FGTS_CONSIG), valor = coluna
LÍQUIDO. Observação `ADIANTAMENTO MENSAL - REF: {mes_ref}/{ano_ref} -
{filial_nome}`.

- `mapeamento.json`: imposto `ADIANTAMENTO`.
- Prompt Gemini `PROMPT_ADIANTAMENTO`: usa só a coluna LÍQUIDO, ignora
  subtotais/TOTAL GERAL, mapeia BARAO/SALVADOR/CAMPINA VERDE/CD 300/LINHA
  VERDE, associa valores pela ordem (foto torta).
- Os 29 nomes do relatório resolvem pro código certo (teste).

Testes 124 → 127.

## build-137 — Gemini: modelo padrão conferido e centralizado

Conferido na lista oficial de modelos (dez/2026): `gemini-3.5-flash-lite`
continua sendo o Flash-Lite estável mais novo, indicado pra leitura de
documentos, sem data de desligamento. Mantido.

- `MODELO_PADRAO` em `gemini_client.py`, usado pelo cliente e pelas duas
  telas. Antes o Orçamento e o `GeminiClient` ainda tinham
  `gemini-2.5-flash-lite` como reserva (só valia se a configuração não
  tivesse modelo, mas o 2.5 agora é restrito a contas antigas).
- Migração automática de modelos antigos ganhou `gemini-2.5-pro`
  (desligado em 01/12/2026) e `gemini-3.1-flash-lite` (desliga em
  07/05/2027) → `gemini-3.5-flash-lite`.
- Teste garante que o default do `settings_store` e o `MODELO_PADRAO`
  não divergem.

## build-136 — Orçamento: "Importar JSON" pros recibos TAP/DL

Pedido do operador: poder mandar o JSON das notas TAP pronto, como já
dá no Operador Financeiro.

- Botão **Importar JSON** na tela Orçamento, ao lado de "Extrair notas
  do PDF". JSON com `template` (TAP/DL) + `notas` no mesmo formato que o
  Gemini devolve; muda o combo de fornecedor e cai no mesmo ponto da
  extração (`_carregar_itens`, separado de `_on_extraido`). Datas vêm do
  painel.
- `ler_importacao_orcamento()` em `core/importacao_json.py`; a
  normalização de cada recibo virou `normalizar_recibo()`, usada pelo
  Gemini e pela importação — os dois caminhos tratam os dados igual.
- JSON colado na tela errada (Operador ↔ Orçamento) dá mensagem dizendo
  onde importar.
- `ImportarJsonDialog` virou genérico (recebe a função de leitura).
- `_converter_recibos` lê o vencimento do campo da tela sempre (antes
  dependia de o campo estar visível na hora).
- Por enquanto só templates de recibo; OTIMO/PLUXEE/DAE dão aviso.
- Verificado rodando a classe real da tela (Qt offscreen) com JSON
  fictício: Nº concatenado, emissão mais antiga, vencimento da tela,
  filial pelo CNPJ tomador, prestador errado ignorado.

Testes 113 → 123.

## build-135 — HTTPS pelos certificados do Windows

Erro em produção: toda extração falhava com `SSLError:
CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain`
(Gemini; o auto-update também já mostrava isso no log). A rede da empresa
faz inspeção de HTTPS e reassina as conexões com um certificado raiz
próprio, instalado pelo TI no Windows. O Chrome confia; o Python não,
porque usava só a lista embutida do `certifi`.

- `src/core/tls.py`: liga o `truststore`, que faz o `ssl` do Python (e o
  `requests`) verificar pelo repositório de certificados do Windows. A
  verificação continua ligada — o app confia no mesmo que o Windows. Não
  contorna bloqueio do TI.
- Chamado no começo do `launcher.py` (antes de auto-recovery, updater e
  Gemini) e no `src/main.py` (pra `python -m src.main`). Se falhar, o app
  segue com o `certifi` como antes; o resultado vai pro `boot_trace.log`.
- `truststore==0.10.4` no requirements e `--include-package=truststore`
  no build Nuitka.
- Reproduzido num ambiente com proxy de certificado próprio: sem o
  truststore, o mesmo erro; com ele, a conexão passa.

Testes 110 → 113.

## build-134 — ICMS + DIFAL: guia sem divisão escrita = tudo ICMS

Regra do operador: quando a guia DAE não tem a divisão anotada à mão,
o total inteiro é ICMS.

- Nova opção de imposto `coluna_sem_divisao` (ICMS_DIFAL → `"ICMS"`):
  linha sem nenhum valor (vazio ou tudo zero) e com `total_filial` vira
  um lançamento só nessa coluna, com o total. Fica no
  `montar_lancamentos`, então vale pra extração do Gemini e pro JSON
  importado.
- JSON de importação aceita `valores` vazio ou ausente nesse caso.
- Divisão parcial que não fecha com o total continua recusada (é
  leitura incompleta, não "sem divisão").

Testes 104 → 110.

## build-133 — Guia DAE ICMS + DIFAL e botão "Importar JSON"

Dois pedidos do operador, no Operador Financeiro:

**1. Novo imposto `ICMS_DIFAL`** — guia DAE Bahia de ICMS Regime Normal
em que a mesma guia vira **2 lançamentos**: espécie `ICMS` e espécie
`ICMSDF`. A divisão vem de anotação à mão no papel ("icms - …",
"difal - …").
- Pessoa 83387 (Governo do Estado da Bahia).
- Filial pelo **CNPJ** da guia (`cnpjs_filiais.json`) — o município
  sozinho não separa Feira de Santana I, II e CD. `montar_lancamentos`
  passa a aceitar `cnpj` em qualquer linha; sem CNPJ cai no nome, como
  antes.
- Observação = texto literal da "Especificação da receita", via novo
  placeholder `{descricao}`.
- Nova flag de imposto `validar_total`: ICMS + DIFAL tem que bater com o
  "Total a recolher". Se não bater, **nada é lançado**
  (`TotalNaoConfereError`, mensagem em PT-BR com o detalhe da
  diferença). Necessário porque o Executar do Operador lança todas as
  linhas da tabela, sem filtrar por status.
- Prompt Gemini `PROMPT_ICMS_DIFAL`: 1 linha por guia (ignora a 2ª
  via), lê a divisão manuscrita, ignora outras anotações (nomes,
  "PG 09/12"), devolve `valores` vazio se não houver divisão.

**2. Botão "Importar JSON"** ao lado de "Extrair dados": cola ou abre
um arquivo `.json`/`.txt` com lançamentos prontos (mesmo formato da
extração do Gemini + chave `imposto`). Datas continuam vindo do painel.
Validação em `src/core/importacao_json.py` (JSON malformado, imposto
inexistente, coluna com nome errado, valor não numérico → erro na
própria janela). Formato em `docs/importar-json.md`.

`AGENTS.md` ganhou o protocolo pra agentes gerarem esse JSON a partir
de foto enviada no chat (perguntar o tipo, conferir somas, validar
rodando o código, nunca commitar dados reais).

`cnpj_utils.carregar_cnpjs_filiais()` agora é o único leitor de
`cnpjs_filiais.json` (o Orçamento usava uma cópia própria).

Suite pytest: 81 → 104.

## build-132 — TAP/DL: Nº documento concatena ANO + Nº recibo

Novo erro reportado pelo operador: o TOTVS espera o campo "Número do
documento" como `ano + número do recibo` concatenados. Ex.:

- Recibo com ANO=2026, RECIBO Nº=1205 → vai pra o TOTVS como **"20261205"**
- Recibo com ANO=2026, RECIBO Nº=405 → **"2026405"**
- Recibo com ANO=2025, RECIBO Nº=1030 → **"20251030"**

Antes o app mandava só o número do recibo cru ("1205", "405"). TOTVS
provavelmente rejeitava como duplicata com outro título real do mesmo
número.

Mudanças:
- `_PROMPT_RECIBO`: agora pede `ano` como campo separado (comportamento
  pré-build: Gemini extraía só `numero`). Prompt deixa explícito que
  NÃO deve concatenar — o app faz.
- `extrair_recibos`: dict de saída ganha chave `"ano"` (dígitos).
- `_converter_recibos`: concatena `ano + numero` ao criar NotaDespesa.
  Se ano vier vazio, cai no número cru (pelo menos operador vê e
  edita manualmente).

Suite pytest: 76 → 81. Novo `test_recibo_numero_concat.py` cobre:
exemplos do operador, fallback sem ano, ignorar pontuação, edge
cases.

## build-131 — TAP/DL: picker separado "Data de Vencimento"

Esqueci no build-130. Pros recibos TAP/DL, o operador precisa escolher
a data de vencimento INDEPENDENTE da data de lançamento (ao contrário
de OTIMO/PLUXEE onde vencimento = lançamento sempre).

Adicionado:
- Campo "VENCIMENTO" + `DateEditFast` ao lado de "DATA LANÇTO". Fica
  oculto por padrão; aparece só quando o template selecionado é do
  tipo "recibo" (TAP/DL). O `_on_template_mudou` liga/desliga a
  visibilidade.
- `NotaDespesa.vencimento_manual: Optional[date]` novo.
- `_converter_recibos` lê `self._date_venc.date()` e copia pra cada
  NotaDespesa criada (operador pode editar nota a nota depois).
- `rpa_orcamento`: `vencimento_igual_a == "vencimento_manual"` agora
  usa `nota.vencimento_manual`. Default inalterado (data_lancto).
- Templates TAP/DL: `aba_financeiro.vencimento_igual_a =
  "vencimento_manual"`.

Suite pytest: 74 → 76 (+2 testes do vencimento_manual + regressão
dos OTIMO/PLUXEE inalterados).

## build-130 — TAP + DL: recibos de ressarcimento no Orçamento

Dois fornecedores novos no módulo Orçamento. **Documentos são recibos
simples**, não NFS-e tradicionais — por isso o `tipo_extracao` virou
`"recibo"` separado, com prompt próprio no Gemini.

Características comuns:
- Natureza despesa: **265**
- Contab L1 + L2: filial resolvida pelo **CNPJ tomador** (igual
  OTIMO/PLUXEE desde build-121); L2 preenche só o **CR** específico
  do fornecedor (não troca `conta_debito`).
- Validação do tomador em 3 níveis (build-121) ligada — bloqueia
  nota endereçada pra fora do grupo.
- **Observação dinâmica**: Gemini extrai o texto literal da célula
  de descrição (ex: "CRED - CD300 08/2026", "CRED - POCOS DE CALDAS
  04/2026") e o template usa `{descricao}` como placeholder nas
  observações Nota + Financeiro.

Diferenças entre TAP e DL:

| | TAP | DL |
|---|---|---|
| CNPJ fornecedor | 31.548.807/0001-97 | 38.321.120/0001-63 |
| Pessoa | 80088 | 108101 |
| CR (Contab L2) | 150001 | 150004 |
| Datas no doc | DUAS (DATA + Emissão) | UMA |
| Regra de emissão | mais antiga das duas | única |

Mudanças no código:
- `models.py`: NotaDespesa ganha `descricao` + `datas_candidatas`.
- `gemini_client.py`: `_PROMPT_RECIBO` + `extrair_recibos()`.
- `orcamento_dialog.py`: dispatch pro novo tipo + `_converter_recibos()`.
- `rpa_orcamento._formatar_template`: placeholder `{descricao}`.
- `mapeamento_orcamento.json`: templates TAP e DL.

Suite pytest: 59 → 74 (+15 cobrindo todos os campos dos templates,
regra de data, CRs distintos, placeholder nas observações).

## build-129 — fix END deixava a próxima nota em EM_ANDAMENTO

Bug reportado: ao apertar END no meio do lote, a próxima nota ficava
em "Em curso" permanentemente — Executar pulava ela, e o menu
contextual bloqueava Remover/Reprocessar.

Build-126 cobria o abort DENTRO do try principal mas tinha dois gaps:

GAP 1 — SETUP FORA DO TRY
`rpa_orcamento.lancar()` e `rpa_totvs.lancar()` tinham o setup inicial
(status=EM_ANDAMENTO + notificar + `_check_abort()`) **antes** do `try`.
Se o operador apertava END entre notas, `abort_event` já estava set, e
quando o loop entrava na próxima nota:
  1. Seta `status = EM_ANDAMENTO`
  2. `_check_abort()` levanta EmergencyAbortException imediatamente
  3. Exception escapa do `except EmergencyAbortException` (que está no
     try abaixo) → nota fica EM_ANDAMENTO
Fix: mover o setup pra DENTRO do try. Agora o except pega qualquer
abort e marca FALHA.

GAP 2 — _on_erro_worker SEM REDE DE SEGURANÇA
A rede de segurança do build-126 só rodava em `_on_finished_worker`
(caminho normal). Se o worker emitia `error` (ex: `rpa.encerrar()`
falha no finally, exception externa ao loop), a nota em curso ficava
presa — `_on_erro_worker` só mostrava o messagebox e saía.
Fix: `_on_erro_worker` (Orçamento) e `_on_erro_lote` (Operador
Financeiro) agora também varrem EM_ANDAMENTO → FALHA antes do
QMessageBox.critical.

Suite pytest: 57 → 59. Novos testes em `test_abort_status.py` cobrem
o gap do setup-fora-do-try e a rede de segurança no caminho de erro.

## build-128 — CLAUDE.md → AGENTS.md (convenção agente-agnóstica)

Observação do usuário: `CLAUDE.md` é convenção Claude-específica. Se
outros agentes entrarem no repo (Codex, Cursor, Manus, Grok, Gemini,
Aider), eles procuram um outro arquivo.

O padrão que virou informal-standard: **`AGENTS.md`** (impulsionado
pelo Codex/OpenAI, adotado por Cursor, Aider, Manus, Grok Studio,
alguns clientes do Gemini). Movido o mapa (do build-127) pra
`AGENTS.md`. `CLAUDE.md` fica como stub 10-linhas apontando pra ele
— Claude Code continua achando automaticamente, sem duplicar
conteúdo (que sairia de sincronia).

`README.md` e `ARCHITECTURE.md` referenciam AGENTS.md agora.

Sem mudança de código. `git mv` preserva histórico do arquivo.

## build-127 — CLAUDE.md como mapa curto na raiz

Insight do usuário: docs somam 130KB (README 17 + ARCHITECTURE 65 +
DECISIONS 20 + CHANGELOG 8 + docs/ 20). Ainda cabem no contexto do
Opus 4.7 (200KB), mas conforme o projeto crescer, uma IA que entra
fria vai gastar contexto lendo doc irrelevante pra a tarefa dela.

Solução: `CLAUDE.md` (~8KB) na raiz, seguindo a convenção que o
próprio Claude Code adota (`/init`). Não substitui documentação —
aponta pra ela cirurgicamente:

- Overview em 5 linhas do projeto.
- Tabela "pra fazer X, leia Y" — 12 linhas cobrindo os tipos de
  tarefa que aparecem (novo imposto, novo fornecedor, mexer no
  auto-update, RPA, visão, UI, teste, empacotamento, build antigo).
- Lista "nunca faça isto" — 8 armadilhas destrutivas (não trocar
  Nuitka por PyInstaller, não usar google-generativeai, não
  force-push em main, não `params={key}` no Gemini, etc.).
- Convenções: commit (BUILD_MARKER + footer), idioma, comentários,
  tests.
- Mapa de arquivos condensado (`src/`, `build/`, `tests/`).
- Como o boot funciona em 7 linhas (com pointer pra ARCHITECTURE §2
  pra detalhes).

`ARCHITECTURE.md` e `README.md` ganharam pointer no topo: "IA
começa por CLAUDE.md".

## build-126 — Fix "Remover/Reprocessar aparecia cinza" após cancelar

Bug reportado: no Orçamento, "Remover deste lote" ficava desabilitado
(cinza) numa linha e não dava pra clicar. Investigação:

O menu contextual desabilita Remover e Reprocessar quando o status é
EM_ANDAMENTO (faz sentido — não dá pra mexer numa linha que o RPA está
processando). Mas se o operador aperta END ou clica "Cancelar lote" no
meio, `rpa_orcamento.lancar()` re-raise EmergencyAbortException SEM
converter o status. A nota fica em EM_ANDAMENTO pra sempre — mesmo
após o lote acabar — e o menu contextual bloqueia as duas ações.

Correção em 3 camadas:

1. `rpa_orcamento.lancar()` / `rpa_totvs.executar_lancamento()`: no
   `except EmergencyAbortException` (e no `ManualAbortException` no
   Operador Financeiro) — marca `status = FALHA` com erro descritivo
   ("Cancelado (tecla END)" / "Cancelado no modo revisão") ANTES do
   re-raise.
2. Worker do Orçamento (`workers.py`): emite `nota_atualizada` também
   nos paths de abort/falha-com-parar-em-falha pra grid refletir.
3. Rede de segurança em `_on_finished_worker` (Orçamento) e
   `_on_lote_finalizado` (Operador Financeiro): pós-lote, varre a
   lista e converte EM_ANDAMENTO residual → FALHA "Cancelado antes de
   terminar". Cobre casos extremos que os passos 1-2 não pegam
   (disconnect, crash grave).

Suite pytest: 51 → 57. Novos testes em `test_abort_status.py`
documentam o contrato "abort marca FALHA" pros dois módulos.

## build-125 — OTIMO revisão: coluna Emissor + reprocessar de verdade

Dois bugs de UX que o operador reportou depois do build-122:

**1. Tabela do OTIMO sem info suficiente pra conferir.**
Desde o build-121 o roteamento por CNPJ tomador decide pra qual filial
a nota vai. Mas a tabela do OTIMO (COLS_NFSE) só mostrava
`#, Pág., Número NF, Data Emissão, Valor, Status` — o operador não via
PRA QUEM cada nota estava indo. Um "Status: OK" na linha não dizia
nada sobre o destino. Agora tem coluna **"Emissor"** entre Data e Valor,
mostrando `"codigo — nome"` da filial resolvida (ou `"?"` quando não
bateu — vira revisão manual óbvia).

**2. "Marcar como pendente (reprocessar)" não funcionava de verdade.**
Só resetava `status = PENDENTE`. Se a nota tinha sido barrada por
"filial não cadastrada" (RAIZ_GRUPO do build-121) e o operador
cadastrasse a filial nova em `cnpjs_filiais.json` entre tanto, o dict
em memória continuava velho e a linha continuava sem filial resolvida
— reprocessar ficava sem efeito prático. Agora:
- Recarrega `cnpjs_filiais.json` do disco.
- Re-roda a resolução da nota (`_rerresolver_nota`): filial de emissão
  pelo CNPJ tomador, filial da caneta pelo rabisco, filial DAE pelo
  CNPJ do próprio DAE.
- Reaplica a validação do tomador — se ainda não resolveu, volta pra
  IGNORADO com o motivo atualizado (não fica "meio-pendente" mentindo
  que vai lançar).

**Adicional:**
- Menu contextual do OTIMO ganhou **"Editar filial de emissão…"** —
  antes só tinha pro DAE. Ajusta `filial_emissao_codigo`/`filial_emissao_nome`
  quando o auto-resolve falha e o operador sabe qual é a filial certa.
- `_executar_lote` do OTIMO agora exige `filial_emissao_codigo` na
  lista de "pendentes" quando o template pede `validar_cnpj_tomador`.
  Sem isso, o RPA cairia no fallback `empresa_codigo: "6"` (Contagem)
  silenciosamente pra qualquer linha sem tomador resolvido — combinação
  que voltaria a lançar em Contagem à força, defeat the whole build-121.

## build-124 — Segurança: chave em header + logger redator + erros PT-BR

Log de produção mostrou dois problemas convergentes:

1. **Vazamento da chave**: `requests.exceptions.SSLError` colocava a
   URL completa no `str(exc)`, incluindo `?key=<CHAVE>`. Quando o
   `log.exception("Falha na extração")` rodava, a chave ia parar em
   `logs/lancamento.log` em plaintext. O caso reportado teve a chave
   aparecendo duas vezes num arquivo de log.
2. **UX ruim de erro**: mensagens em inglês + JSON + traceback Python
   apareciam pro operador via `f"{type(e).__name__}: {e}"`. Um operador
   leigo não sabe o que é "SSLError certificate verify failed"; um
   traceback intimida.

Correções em 3 camadas:

- **Chave em header**: `gemini_client._post_gemini()` centraliza
  todos os 3 POSTs pro Gemini e passa a chave em `x-goog-api-key`, não
  em `params={"key": ...}`. URL nunca mais carrega a chave, então
  tracebacks do `requests` não vazam.
- **Logger redator**: `logger._RedactApiKeys` (Filter) +
  `_RedactingFormatter` rodam sobre TODA mensagem/traceback logada,
  redigindo `?key=…`, `&api-key=…`, `x-goog-api-key: …`, e chaves
  soltas com prefixos Google (`AIza…`, `AQ.Ab8…`). Retroativo:
  protege até código antigo que ainda logue URL manual.
- **Erros amigáveis**: `GeminiError` (subclasse de `RuntimeError` pra
  compat) carrega mensagem já em PT-BR — `_mensagem_para_http()` e
  `_mensagem_para_exception()` traduzem HTTP 400/401/403/429/5xx e
  exceptions do `requests` (SSLError, ConnectTimeout, ReadTimeout,
  ConnectionError) pra frases claras: **"Chave inválida"**, **"Limite
  atingido — espera 1 min"**, **"Antivírus interceptando — chama o
  TI"**, etc. Nunca expõe `str(exc)` original ao operador — traceback
  detalhado fica só no log (agora redigido).

`workers.py` e `orcamento_dialog.py` emitem `str(GeminiError)` puro
pra UI. Erro fora dos padrões vira "Falha inesperada — chama o
suporte".

Suite pytest: 31 → **51 testes** (+13 tradutores Gemini, +7 redação
logger). `docs/operations.md` e `docs/faq.md` atualizados com a tabela
dos erros e a nota de segurança.

## build-123 — Orçamento: delays exclusivos para + e Autorizar

Módulo Orçamento faz transação real (natureza despesa, plano de contas
como subforms internos) — precisa de mais tempo em cada click
estrutural. Antes reutilizava as chaves do Operador Financeiro, o que
forçava um empate impossível: subir os delays quebrava a velocidade do
Operador (que roda bem em 100-200ms), abaixar quebrava o Orçamento.

Chaves novas, exclusivas do Orçamento (defaults 4000 ms cada):

- `orcamento_apos_plus_ms` — após clicar "+" (absorve a janela de
  detecção de popup de duplicidade).
- `orcamento_apos_autorizar_ms` — após clicar "Autorizar".

Removidos os delays redundantes que se somavam (`apos_confirmar_ms`
antes do Autorizar e `entre_notas_ms` depois). Fluxo agora é: **click +
→ 4s → popup check → click Autorizar → 4s → próxima nota**.

`delays_version` bumpado 2 → 3 — usuário existente pega os novos
defaults automaticamente via `_migrar_delays()` no próximo boot.

## build-122 — OTIMO Contab: troca filial das 2 linhas pro CNPJ tomador

Completa o roteamento por tomador do build-121. Antes as duas linhas
da Contab ficavam na filial default (fixa em Contagem no modo simples
`replicar_valor_nas_linhas: 2`). Agora usam o modo estruturado
`linha1`+`linha2`, ambas com `trocar_filial_para: "filial_emissao"` —
a mesma filial resolvida pelo CNPJ tomador é aplicada nas duas linhas
da contabilização.

Zero código novo — só troca no template `mapeamento_orcamento.json`.
A mecânica `trocar_filial_para` já existia desde o build-107 (PLUXEE).

## build-121 — OTIMO: validação do CNPJ tomador em 3 níveis

Fecha o gap deixado pelo build-120. Antes: OTIMO validava só o
prestador (que a nota veio do Ótimo mesmo) e sempre lançava na
Contagem, mesmo que a nota fosse endereçada a outra filial ou a uma
empresa fora do grupo por engano. Agora:

- **CNPJ tomador bate exato com filial cadastrada** → OK, lança na
  filial resolvida (não mais Contagem à força).
- **Só a raiz (8 primeiros dígitos) bate** → IGNORADA, motivo "Filial
  não cadastrada" — operador cadastra a filial em `cnpjs_filiais.json`
  e reprocessa.
- **Nem a raiz bate** → IGNORADA, motivo "CNPJ de outra empresa" —
  nota chegou por engano.
- **CNPJ tomador nem veio na extração** → IGNORADA — não dá pra
  validar destino.

Custo de token no Gemini: zero. `_PROMPT_NFSE` já pedia `cnpj_tomador`
desde build-107 (Pluxee).

Ativado via `validar_cnpj_tomador: true` no template. Lógica pura em
`src/core/cnpj_utils.py` (9 unit tests cobrindo os 4 resultados).
Total da suite: 31 passing.

## build-120 — OTIMO: CNPJ preenchido

Preenche `cnpj_esperado` do template OTIMO em `mapeamento_orcamento.json`
(`10426715000164`). Ao lançar um lote do Ótimo, o app rejeita PDFs
que sejam de outro fornecedor — mesma proteção do PLUXEE (build-107).

## build-119 — docs split + suite de tests

Inspirado no repo irmão `guiolindo/Notas-despesas` (o backend web que
alimenta a fila do Auto Conferi). Sem mudança de comportamento no app.

- `docs/` com 4 arquivos temáticos: `getting-started.md`,
  `operations.md`, `faq.md`, `testing.md`. Cada um resolve um perfil
  ("nunca rodou", "produção quebrou", "dúvida do operador", "vai mexer
  no código"). ARCHITECTURE.md continua sendo o mergulho profundo.
- `CREDITS.md` com todas as libs, licenças e a atribuição do TOTVS /
  Consinco como marca registrada da TOTVS S.A.
- `requirements-dev.txt` separado (ruff pinado + pytest + pytest-cov).
- `tests/` com 22 unit tests em 3 arquivos: `test_models.py` (dataclasses
  + retrocompat do FGTS_CONSIG), `test_mapping.py` (carrega
  mapeamento.json real do repo + fuzzy exato/alias/acento/case), e
  `test_keyboard.py` (regressão do bug de acento do build-105).
  `conftest.py` stuba PySide6/pyautogui/pywinauto pra rodar em Linux.
- `.github/workflows/lint.yml` ganha o job `pytest` (~1s).
- `keyboard_utils.py`: setup Win32 guardado por `hasattr(ctypes, "windll")`.
  O runtime real continua 100% Windows, mas o módulo importa limpo em
  Linux/macOS pra os unit tests rodarem no CI.
- README ganha sumário no topo e um bloco "Documentação técnica completa"
  no rodapé com ponteiros por perfil.

## build-118 — housekeeping (LICENSE, CHANGELOG, CI de lint, templates)

- Adicionado `LICENSE` (uso interno restrito).
- Adicionado `CHANGELOG.md` com histórico consolidado dos builds 98–117.
- Adicionado workflow `.github/workflows/lint.yml` (ruff) — roda em todo
  push e PR. Separado do `build-exe.yml` pra não gastar 10 min por lint.
- Adicionado `.github/pull_request_template.md` + templates de issue
  (bug / feature).
- README com badges (build, versão, licença) e nota do módulo padronizada
  ("Operador Financeiro" no lugar de "Novo lote", alinhando com build-117).

## build-117 — UX: vocabulário do TOTVS

- Sidebar e breadcrumb: **"Operador Financeiro"** no lugar de "Novo lote"
  (nome real da tela do TOTVS).
- Cabeçalhos simétricos entre os 2 módulos: título + subtítulo antes do
  stepper.
- Corrigida narrativa da calibração (dizia "auto ativo, manual como
  backup" — desde build-100 é o contrário: manual PREVALECE).
- Botão "Recalibrar (backup)" → "Recalibrar" com tooltip honesto.
- Botão "Atualizar" → "Atualizar app".

## build-116 — docs sync

- README/ARCHITECTURE/DECISIONS atualizados até build-115. 19 gotchas
  documentadas em ARCHITECTURE, 12 decisões em DECISIONS.

## build-115 — Operador Financeiro: mais 3 delays cortados

- `apos_confirmar` 500ms (era mais); `apos_especie` 150ms; `apos_pessoa`
  200ms. Lote de 30 linhas ficou ~2min mais rápido.

## build-114 — Operador Financeiro: delays enxutos

- Paridade com o Orçamento: default 150ms, apos_click 120ms,
  apos_selectall 100ms, entre_campos 100ms, typewrite 1ms.

## build-113 — imposto FGTS_CONSIG

- Novo tipo de imposto que gera 2 lançamentos por linha (MFGTS + CONSIG),
  cada um com sua espécie, pessoa = código Consinco da própria filial.
- `Imposto` model ganhou `pessoa_por_filial`, `especie_por_coluna`,
  `observacao_por_coluna`.

## build-112 — fix check de rede

- Cabo desligado não bloqueava o app: `USERDNSDOMAIN` fica cacheada no
  logon. Adicionado segundo estágio com `socket.gethostbyname` (timeout
  3s) que valida conectividade real.

## build-111 — fix Contab do Orçamento

- Ordem invertida: **Valor antes da Filial** — o TOTVS Consinco rola a
  tabela horizontalmente ao ganhar foco de edição, então preencher
  Valor por último jogava "REGULARBA" na coluna Percentual.
- Adicionado `contab_linha2_filial` (Pluxee troca filial nas 2 linhas).

## build-110 — Orçamento: painel Atividade + menu contextual

- Delays enxutos no Orçamento; +1s entre Autorizar e próxima nota.
- Painel de Atividade (log ao vivo) igual ao do Operador Financeiro.
- Menu contextual: editar número/valor/data/filial/caneta, marcar
  pendente, remover linha.

## build-109 — fuzzy caneta desambigua LOJA vs CD

- "CD Feira de Santana" caía como "Feira de Santana" (loja) por 1 ponto
  no WRatio. Fix: rerank pós-fuzzy com boost +15 se prefixo CD bate,
  penalty −20 se cruza.

## build-108 — fix access violation no clipboard

- `keyboard_utils.py` chamava Win32 sem `argtypes`/`restype` → HANDLE
  truncado em Win x64 → memória inválida. Configurados types nas 8 APIs.
- Aliases pro fuzzy (Linha Verde → Serra Verde, LEM → Luis Eduardo).

## build-107 — Pluxee vale combustível

- NFS-e Pluxee (vale-combustível), multi-página.
- Valida CNPJ do prestador contra template.
- Extrai anotação a caneta via Gemini Vision + fuzzy match com aliases
  pra resolver filial de destino.

## build-106 — docs sync + Sobre reescrito

- README/ARCHITECTURE/DECISIONS até build-105.
- Diálogo "Sobre" reescrito, sem jargão genérico de I.A.

## build-105 — fix acentos + UI enxuta

- "Elétrica" virava "eltrica": `pyautogui.typewrite` ignora silenciosamente
  non-ASCII. Fix: `keyboard_utils.digitar_texto` usa clipboard + Ctrl+V
  quando o texto tem non-ASCII.
- Textos genéricos com "cara de I.A." removidos da UI.

## build-104 — Orçamento: offsets visão corrigidos + multi-monitor

- Offsets da visão computacional reescritos usando calibração real que o
  usuário mandou.
- Suporte a multi-monitor: janela procura o TOTVS onde ele estiver.

## build-103 — fix duplicidade Orçamento

- Detecta duplicidade LOGO após digitar Nota Fiscal (aba Nota), antes de
  perder tempo preenchendo Financeiro/Contab.

## build-102 — docs (Orçamento + DAE)

- Documentado módulo Orçamento, DAE Bahia e gotchas novas.

## build-101 — DAE Bahia (ICMS energia elétrica)

- Regime normal + adicional Fundo de Pobreza (2 lançamentos).
- Resolve empresa por CNPJ, identifica tipo automaticamente.

## build-100 — manual PREVALECE sobre visão automática

- Ao calibrar manualmente, a config salva ganha da auto-detecção da
  visão. Antes a visão sobrescrevia a cada boot, frustrando o operador.

## build-99 — Orçamento como página integrada

- Deixa de ser diálogo modal. QStackedWidget navegável na sidebar,
  paridade UX com o Operador Financeiro.

## build-98 — fix ordem do fluxo Orçamento

- `+` e `Autorizar` UMA vez, no final, depois de todas as abas — não a
  cada aba.
