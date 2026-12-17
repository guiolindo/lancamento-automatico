# Importar lançamentos por JSON

Botão **Importar JSON** no Operador Financeiro (ao lado de "Extrair dados")
e no Orçamento (ao lado de "Extrair notas do PDF").
Carrega lançamentos de um arquivo pronto (colado na janela ou aberto do
disco, `.json` ou `.txt`) **sem passar pelo Gemini**. Serve pra quando o
JSON é montado fora do app — por exemplo, a partir de uma foto/scan da
guia enviada pro agente de IA no chat.

As **datas** (emissão, contábil, vencimento) **não** vêm do arquivo: o
operador escolhe no painel antes de importar, igual na extração.

Depois de importado, o fluxo é o mesmo da extração: tabela de revisão →
Executar.

## Formato

É o mesmo formato que o Gemini devolve na extração, mais a chave
`imposto`:

```json
{
  "formato": "auto-conferi",
  "imposto": "ICMS_DIFAL",
  "mes_ref": "11",
  "ano_ref": "2026",
  "linhas": [
    {
      "cnpj": "28548486003646",
      "filial_documento": "Feira de Santana II",
      "descricao": "ICMS REGIME NORMAL - COMERCIO",
      "documento": "1234567890",
      "valores": {"ICMS": 900000.00, "DIFAL": 100000.50},
      "total_filial": 1000000.50
    }
  ]
}
```

| Campo | Obrigatório | O que é |
|---|---|---|
| `formato` | não | Se vier, tem que ser `"auto-conferi"`. |
| `imposto` | sim | Chave do imposto em `mapeamento.json` (`IRRF`, `INSS`, `FGTS_CONSIG`, `ICMS_DIFAL`). O combo do painel muda pra ele. |
| `mes_ref`, `ano_ref` | não | Referência (vai pros placeholders da observação). |
| `observacao` | não | Texto da observação pra **todo o lote**, no lugar do padrão do imposto (ex.: `"INSS SOBRE FOLHA 13º SALÁRIO - REFERENTE A: 2026"`). Aceita `{mes_ref}`, `{ano_ref}`, `{filial_nome}`, `{tipo_folha}`, `{descricao}`. |
| `linhas[].cnpj` | um dos dois | CNPJ da filial, com ou sem pontuação. Tem prioridade — resolvido por `cnpjs_filiais.json`. |
| `linhas[].filial_documento` | um dos dois | Nome da filial (fuzzy match no de-para). Usado se não houver CNPJ ou se o CNPJ não estiver cadastrado. |
| `linhas[].valores` | sim* | Uma chave por coluna do imposto (`colunas_tipo_folha`); cada uma vira um lançamento. Coluna com nome errado é recusada. Aceita número (`990869.06`) ou texto BR (`"990.869,06"`). |
| `linhas[].total_filial` | depende | Obrigatório quando o imposto tem `validar_total: true` (ICMS_DIFAL): a soma dos `valores` tem que bater. |
| `linhas[].descricao` | depende | Vai pra observação quando o template do imposto usa `{descricao}` (ICMS_DIFAL). |
| `linhas[].documento` | não | Informativo (ex.: Nº de série da guia). Não é usado no lançamento. |

\* Pode faltar (ou vir `{}`) quando o imposto tem `coluna_sem_divisao` e a
linha traz `total_filial`: o total inteiro vai pra essa coluna.

Validações que recusam o arquivo (mensagem aparece na própria janela):
JSON malformado, imposto inexistente, sem linhas, coluna desconhecida,
valor não numérico, linha sem CNPJ nem nome de filial. Se a soma não
bater com `total_filial`, nada é lançado e aparece o detalhe da diferença.

## Tipos suportados

### `ICMS_DIFAL` — Guia DAE Bahia, ICMS Regime Normal + ICMS DIFAL

Uma guia vira **dois lançamentos**:

| Coluna | Espécie TOTVS | Valor |
|---|---|---|
| `ICMS` | `ICMS` | anotado à mão como "icms - …" |
| `DIFAL` | `ICMSDF` | anotado à mão como "difal - …" |

- Pessoa: **83387** (Governo do Estado da Bahia).
- Filial: pelo campo **CNPJ / CPF** da guia (o município não distingue
  loja I, loja II e CD da mesma cidade).
- Observação: texto literal de **ESPECIFICAÇÃO DA RECEITA**
  (ex.: "ICMS REGIME NORMAL - COMERCIO").
- `total_filial` = **TOTAL A RECOLHER**. ICMS + DIFAL tem que fechar
  exatamente.
- **Sem divisão escrita à mão = tudo ICMS**: `valores` vazio (ou
  omitido) + `total_filial` → um lançamento só, espécie ICMS, com o
  total da guia. Divisão anotada pela metade que não fecha com o total
  continua sendo recusada.
- A guia vem impressa 2× na página (duas vias): é **uma** linha só.

### `ADIANTAMENTO` — Adiantamento Mensal

Relatório "ADIANTAMENTO MENSAL - MM.AAAA / TOTAL POR FILIAL". Uma linha
por filial, valor = coluna **LÍQUIDO** (a quantidade de funcionários é
ignorada).

- Coluna: `ADIANTAMENTO` → espécie **ADSAL**.
- Pessoa: código Consinco **da própria filial**.
- Observação: `ADIANTAMENTO MENSAL - REF: MM/AAAA - <filial>`.
- "BARAO" = ADM Barão, "SALVADOR" = ADM Salvador, "CAMPINA VERDE" = CD
  Campina Verde, "CD 300" = CD Ribeirão das Neves, "LINHA VERDE" = Serra
  Verde. Ao gerar o JSON, confira a soma com os subtotais ATACADO,
  VAREJO e TOTAL GERAL impressos.

## Orçamento — recibos TAP e DL

Na tela **Orçamento** o JSON usa `template` (fornecedor em
`mapeamento_orcamento.json`) e `notas`, no mesmo formato que o Gemini
devolve. Por enquanto só os fornecedores de recibo (**TAP**, **DL**). Escolha
**data de lançamento e vencimento** no painel **antes** de importar.

```json
{
  "formato": "auto-conferi",
  "template": "TAP",
  "notas": [
    {
      "pagina": 1,
      "ano": "2026",
      "numero": "1234",
      "datas": ["2026-09-20", "2026-10-13"],
      "valor": 150.25,
      "descricao": "CRED - CD300 08/2026",
      "cnpj_prestador": "31548807000197",
      "cnpj_tomador": "28548486001783"
    }
  ]
}
```

| Campo | O que é |
|---|---|
| `template` | `TAP` ou `DL`. O combo de fornecedor muda pra ele. |
| `ano`, `numero` | Campos "ANO" e "RECIBO Nº", **separados**. O app concatena (`2026` + `1234` → `20261234`). |
| `datas` | Datas do cabeçalho do recibo (`AAAA-MM-DD` ou `DD/MM/AAAA`). TAP tem duas (DATA e Emissão): o app usa a mais antiga. DL tem uma. Não incluir as datas repetidas da tabela de itens. |
| `valor` | VALOR do recibo (número ou texto BR). |
| `descricao` | Texto literal da 1ª linha da tabela de itens — vira a observação. |
| `cnpj_prestador` | CNPJ do fornecedor (assinatura embaixo). Se não for o do template, a nota é ignorada. |
| `cnpj_tomador` | CNPJ de "Recebemos de". Define a filial (Nota + Contab L1/L2). |
| `pagina` | Opcional; sem ele, numera pela ordem. |

Depois de importar, a tabela de revisão é a mesma da extração (validação
do tomador, coluna Emissor, menu de edição).
