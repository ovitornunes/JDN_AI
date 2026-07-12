# JDN AI Manager

Gestor inteligente de marketing e vendas para o evento **Juntou Deu Nisso (JDN)**.

O sistema tem como objetivo final analisar automaticamente a conta de Meta Ads do evento
(campanhas, conjuntos de anuncios, anuncios, publicos e criativos), cruzar esses dados com
as vendas de ingressos, gerar recomendacoes estrategicas e prever se a meta de ingressos
sera atingida antes da data do evento.

> **Status atual: Etapa 7.8 — JDN AI Manager 2.0 (parcial) + Dashboard Web + Vendas automaticas via Purchase.**
> Purchase (via Meta Pixel) e a conversao PRINCIPAL para compras/CPA/receita atribuida/ROAS/
> ranking de campanhas/recomendacoes de escalar e reduzir — usando uma cadeia de prioridade
> entre os `action_type` redundantes que a Meta retorna para o mesmo evento (nunca soma dois
> tipos que podem representar a mesma compra). ViewContent/AddToCart/InitiateCheckout
> continuam servindo so como diagnostico de funil (gargalo/fadiga/saturacao), nunca como venda.
> Nunca calcula ROAS sem receita confirmada, e nunca recomenda mudanca com base em uma unica
> compra ou amostra insuficiente (minimo de 3 compras — ver `MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL`
> em `analytics/metrics.py`). `vendas_manuais` em `config_evento.json` (preenchidas a mao, sem
> CSV/API de terceiros) funciona apenas como CONFERENCIA EXTERNA de ritmo/meta/ROI de CONTA —
> nunca atribuida a campanhas especificas e nunca substitui o Purchase da Meta. Para cada
> campanha, conjunto, anuncio, publico e criativo, o Head de Growth (`python main.py diretor`)
> da um veredito entre 7 decisoes fixas (Continuar/Escalar/Reduzir orcamento/Pausar/Duplicar/
> Criar variacao/Excluir), sempre com motivo e confianca. O Centro de Decisoes
> (`python main.py plano-de-acao`) e o Relatorio Diario do Funil
> (`python main.py relatorio-funil`) consolidam tudo em relatorios executivos — status geral,
> chance de bater a meta, o que esta melhorando/piorando, gargalo do funil, alertas de
> rastreamento — prontos para, no futuro, serem enviados por WhatsApp/Telegram/E-mail (nenhum
> envio automatico existe ainda). Um Dashboard Web local (`python main.py dashboard`),
> respondendo em linguagem simples ("Como estamos hoje?", "Vamos bater a meta?", "O que fazer
> agora?"), pode ser aberto todos os dias — ou deixado rodando como servidor local
> (`--server`) com atualizacao automatica periodica e botao "ATUALIZAR AGORA". Tudo validado
> com dados reais da conta conectada em **modo somente leitura** — nenhuma campanha foi
> alterada, e o sistema nunca executa nenhuma acao sozinho.

### Garantias de somente leitura

- O cliente HTTP usado por toda a integracao (`MetaGraphHTTPClient`) so implementa
  `get()`/`get_absolute()`. Nao existe nenhum metodo de escrita em nenhum arquivo do
  pacote `integrations/meta_ads/`.
- Nenhuma campanha, conjunto, anuncio, criativo ou publico e alterado, pausado ou
  publicado pelo sistema.
- Toda consulta feita e opcionalmente salva como histórico local em
  `data/raw/meta_ads/`, para auditoria.

## Visao geral da arquitetura

```
JDN_AI/
├── main.py                        # Ponto de entrada do sistema (CLI)
├── config_evento.json             # Dados do evento, metas e configuracao de negocio
├── .env.example                   # Modelo de variaveis de ambiente (segredos ficam fora do git)
├── requirements.txt               # Dependencias Python do projeto
├── README.md                      # Este arquivo
├── docs/
│   ├── PLANO_DESENVOLVIMENTO.md   # Plano de desenvolvimento em etapas
│   └── ARQUITETURA.md             # Detalhamento da arquitetura tecnica
├── data/
│   ├── raw/                       # Dados brutos importados (ex.: exports da Meta, planilhas de vendas)
│   ├── processed/                 # Dados tratados/normalizados, prontos para analise
│   └── cache/                     # Cache local de resultados (ex.: respostas de API, calculos pesados)
├── logs/                          # Arquivos de log gerados em tempo de execucao
├── scripts/                       # Scripts utilitarios de linha de comando
├── tests/                         # Testes automatizados
└── src/jdn_ai_manager/            # Codigo-fonte principal do sistema (pacote Python)
    ├── config/                    # Carregamento e validacao de configuracoes (.env + config_evento.json)
    ├── core/                      # Modelos de dominio e excecoes centrais do sistema
    ├── integrations/
    │   └── meta_ads/              # Integracao SOMENTE LEITURA com a Meta Marketing API
    │       ├── http_client.py     # Cliente HTTP (so GET), retry/backoff, leitura de rate limit
    │       ├── pagination.py      # Segue paging.next ate esgotar os resultados
    │       ├── exceptions.py      # Hierarquia de erros (auth, permissao, rate limit, etc.)
    │       ├── mappers.py         # Traducao do formato da Meta para os modelos de dominio
    │       ├── campaigns.py       # Busca de campanhas
    │       ├── adsets.py          # Busca de conjuntos de anuncios
    │       ├── ads.py             # Busca de anuncios (com criativo expandido)
    │       ├── insights.py        # Busca de insights/metricas por nivel e periodo
    │       ├── history.py         # Historico local das consultas (data/raw/meta_ads/)
    │       ├── pixels.py          # Pixels/datasets da conta (alerta de saude do Pixel)
    │       └── client.py          # MetaAdsClient — facade de alto nivel
    ├── analytics/                 # Motor de analise (CTR/CPC/CPM/CPA/ROAS, funil, tendencia)
    │   ├── metrics.py              # Metricas puras (ROAS/CPA so com receita/conversao confirmada)
    │   ├── campaign_analyzer.py    # Classificacao de campanhas contra kpis_alvo
    │   ├── audience_analyzer.py    # Ranking de melhores/piores publicos
    │   ├── creative_analyzer.py    # Ranking de melhores criativos + deteccao de fadiga
    │   ├── tendencia.py            # comparar_tendencia() — melhorando/piorando entre periodos
    │   ├── breakdown.py            # Agrupamento generico por idade/sexo/posicionamento/regiao
    │   └── engine.py               # MotorAnalise — orquestra tudo em um RelatorioAnalise
    ├── sales/                     # Rastreamento de vendas (import manual por CSV)
    │   ├── importers/csv_importer.py  # importar_csv() — tolera aliases de coluna e valor BR/US
    │   ├── sales_tracker.py            # SalesTracker — por_lote/por_dia/por_origem/progresso_meta
    │   ├── storage.py                  # VendasStore — persiste e mescla em data/processed/vendas/
    │   └── exceptions.py               # VendaImportError
    ├── prediction/                 # Previsao de atingimento da meta
    │   ├── goal_predictor.py        # GoalPredictor — cenarios pessimista/realista/otimista
    │   ├── lotes.py                 # analisar_lotes() — status dos lotes vs vendas reais
    │   ├── correlacao.py            # correlacao_pearson() — gasto diario x vendas diarias
    │   └── modo_manual.py           # ritmo/ROI a partir de vendas_manuais (nunca por campanha)
    ├── recommendations/            # Diretor de Marketing IA + Head de Growth + Centro de Decisoes
    │   ├── models.py                 # Decisao (7 secoes obrigatorias), RelatorioDiario
    │   ├── regras.py                  # Regras compartilhadas (severidade_perdedora, etc.)
    │   ├── director.py               # DiretorMarketingIA — as 14 perguntas diarias
    │   ├── vereditos.py               # Head de Growth — 7 decisoes por entidade, sempre com motivo
    │   ├── plano_acao.py             # Centro de Decisoes — "GESTOR IA - PLANO DE ACAO"
    │   ├── relatorio_funil.py        # Relatorio diario do funil (Purchase principal + diagnostico de funil)
    │   ├── lab.py                     # Laboratorio de Publicos e Criativos (nota 0-100, plano estrategico)
    │   ├── linguagem_simples.py       # Traduz CTR/CPM/CPA/ROAS/frequencia em frases simples
    │   ├── ideias_publico.py          # Catalogo de interesses/publicos verificado ao vivo na Meta
    │   └── aprendizado.py             # Registro manual de aprendizados de testes encerrados
    ├── analytics/vendas_meta.py    # Vendas automaticas a partir do Purchase (hoje/ontem/7d/periodo)
    ├── server/                     # Servidor HTTP local do Dashboard (atualizacao automatica)
    │   └── dashboard_server.py       # /api/status, /api/dados, /api/atualizar — trava de concorrencia
    ├── reports/                    # Relatorios e painel executivo
    │   ├── executive_panel.py        # Painel HTML local (reports/painel_executivo.html)
    │   └── executive_dashboard.py    # Dashboard Web (reports/dashboard.html) — visual, auto-refresh
    └── utils/                      # Utilitarios compartilhados (logging, helpers)
```

## Principios do projeto

1. **Etapas controladas** — cada etapa do desenvolvimento e proposta, revisada e autorizada
   antes de avancar para a proxima. Nenhuma integracao externa (Meta Ads, plataformas de
   ingresso, etc.) e implementada sem autorizacao explicita.
2. **Configuracao fora do codigo** — segredos (tokens, chaves de API) vivem apenas em `.env`
   (nunca versionado). Dados de negocio do evento (metas, orcamento, publico-alvo) vivem em
   `config_evento.json`.
3. **Separacao por responsabilidade** — cada modulo do pacote `jdn_ai_manager` tem uma
   responsabilidade unica (analise, previsao, recomendacao, integracao, etc.), permitindo
   evoluir ou substituir partes do sistema de forma isolada.
4. **Escalabilidade** — a estrutura foi desenhada para comportar multiplas fontes de dados
   no futuro (Meta Ads, plataforma de venda de ingressos, outras redes de anuncios) sem
   necessidade de reescrever o core do sistema.

## Como configurar o ambiente

```bash
# 1. Criar e ativar um ambiente virtual
python -m venv .venv
.venv\Scripts\activate        # Windows

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Instalar o pacote local em modo editavel (necessario para os imports "jdn_ai_manager.*")
pip install -e .

# 4. Copiar o arquivo de variaveis de ambiente
copy .env.example .env

# 5. Ajustar config_evento.json com os dados reais do evento (metas, datas, orcamento)

# 6. Verificar que a estrutura esta funcionando (nao conecta a nenhuma API)
python main.py status
```

Os passos acima nao fazem nenhuma chamada externa.

### Ativando a integracao com a Meta (opcional, quando voce quiser conectar de verdade)

Preencha no `.env` (nunca commitado, ja esta no `.gitignore`):

```
META_ACCESS_TOKEN=<seu token de acesso>
META_AD_ACCOUNT_ID=act_XXXXXXXXXXXX
META_API_VERSION=v19.0
```

Depois disso, os comandos abaixo passam a funcionar (todos somente leitura):

```bash
python main.py meta testar-conexao
python main.py meta campanhas
python main.py meta conjuntos --campanha-id <id>
python main.py meta anuncios --conjunto-id <id>
python main.py meta insights --nivel campaign --date-preset last_7d

# Motor de analise: classifica campanhas e ranqueia publicos/criativos
python main.py analisar --date-preset last_30d
```

O comando `analisar` compara CPA/ROAS contra `kpis_alvo` em `config_evento.json`
(preencha `cpa_maximo_aceitavel` e `roas_minimo_aceitavel` para habilitar a
classificacao VENCEDORA/PERDEDORA — sem isso, tudo aparece como NEUTRA).

Sem o `.env` preenchido, esses comandos exibem uma mensagem explicando o que falta,
em vez de tentar chamar a API.

### Vendas de ingressos (import manual por CSV — sem integracao com API de ticketing ainda)

Coloque o export de vendas em `data/raw/vendas/` e rode:

```bash
python main.py vendas importar --arquivo data/raw/vendas/export.csv
python main.py vendas resumo
```

O CSV aceita nomes de coluna com variacoes comuns (`data`/`data_venda`, `quantidade`/`qtd`,
`valor`/`total`, etc.) e valores no formato BR (`1.234,56`) ou US (`1234.56`). `lote` e
`origem` sao opcionais. Cada importacao e mesclada (deduplicada por `id`) com o
consolidado em `data/processed/vendas/vendas_consolidado.json`.

### Previsao de meta

Com vendas importadas e `meta_ingressos`/`data_limite_meta` preenchidos em `config_evento.json`:

```bash
python main.py prever                 # cenarios pessimista/realista/otimista + status dos lotes
python main.py prever --incluir-ads    # tambem correlaciona gasto diario em ads com vendas diarias
```

### Diretor de Marketing IA e painel executivo

```bash
python main.py diretor                 # as 14 decisoes diarias, completas, no terminal
python main.py painel                  # gera reports/painel_executivo.html
python main.py painel --abrir          # gera e abre no navegador padrao
```

O Diretor nunca responde so com numeros: toda decisao vem com diagnostico, evidencias,
hipoteses, plano de acao, prioridade, impacto esperado e grau de confianca — mesmo quando
falta dado (nesse caso, a decisao explica o que configurar/importar, em vez de inventar
numeros). Nenhum comando executa qualquer acao sobre a Meta; todo plano de acao e uma
recomendacao para voce executar manualmente.

### Centro de Decisoes (Plano de Acao)

```bash
python main.py plano-de-acao                          # imprime o relatorio no terminal
python main.py plano-de-acao --salvar relatorio.txt    # tambem salva em arquivo
```

Relatorio de formato fixo — status geral do evento (Excelente/Bom/Atencao/Critico), chance
de bater a meta, prioridades ordenadas por impacto financeiro estimado, campanhas a
aumentar/diminuir/desligar/criar, criativos e publicos a ajustar, alertas de Pixel/Purchase/
frequencia/CPM/CPA/CTR, previsao em multiplos horizontes (hoje/7 dias/15 dias/data do
evento) e resumo executivo. Saida em texto simples (com os emojis do formato pedido),
pronta para no futuro ser enviada por WhatsApp/Telegram/E-mail — nenhum envio automatico
existe ainda, so o texto e gerado localmente.

### Relatorio Diario do Funil (Purchase como conversao principal)

```bash
python main.py relatorio-funil                          # imprime o relatorio no terminal
python main.py relatorio-funil --dias-tendencia 7        # janela de comparacao de tendencia
python main.py relatorio-funil --salvar relatorio.txt    # tambem salva em arquivo
```

Para operar sem depender do evento Purchase: usa ViewContent/AddToCart/InitiateCheckout como
sinais de funil (nunca como venda), nunca calcula ROAS sem receita confirmada, e usa
`vendas_manuais` de `config_evento.json` so para ritmo/meta/ROI de conta (nunca atribuido a
campanha alguma). Traz o que esta melhorando/piorando (comparando periodos), melhor/pior
campanha/conjunto/anuncio, fadiga de criativos e saturacao de publicos (separadas), gargalo
do funil, o que escalar/manter/reduzir/observar/testar, o que verificar no rastreamento, e a
comparacao investimento x resultado geral — tudo com grau de confianca. Veja um exemplo
completo (dados simulados) em [`docs/exemplo_relatorio_funil.txt`](docs/exemplo_relatorio_funil.txt).

### Preencher vendas manuais (sem CSV/API de ticketing)

Edite a secao `vendas_manuais` em `config_evento.json`. Esses valores sao usados so como
CONFERENCIA EXTERNA (ritmo/meta/ROI de conta) — a fonte principal de vendas/CPA/ROAS por
campanha e o Purchase automatico da Meta (ver secao do Dashboard abaixo):

```json
"vendas_manuais": {
  "vendas_acumuladas": 445,
  "vendas_hoje": 10,
  "faturamento_acumulado": 22250.0,
  "ticket_medio": 50.0,
  "teto_trafego": 0.0,
  "investimento_acumulado": 0.0
}
```

### Dashboard Web (visual, vendas automaticas via Purchase, atualizacao automatica)

```bash
python main.py dashboard                      # gera reports/dashboard.html e abre no navegador
python main.py dashboard --nao-abrir          # so gera o arquivo
python main.py dashboard --watch              # regenera em loop (sem servidor HTTP)
python main.py dashboard --server             # sobe servidor local com auto-refresh + botao ATUALIZAR AGORA
python main.py dashboard --server --porta 8000 --intervalo 1800
```

No modo `--server`, o dashboard fica disponivel em `http://localhost:8000` (porta
configuravel), recalcula sozinho no intervalo definido (padrao 30 min) e nunca substitui os
ultimos dados validos por um estado vazio em caso de erro na coleta. Os atalhos
`iniciar_dashboard.bat` / `atualizar_dashboard.bat` / `parar_dashboard.bat` (raiz do projeto)
fazem a mesma coisa por clique duplo no Windows. Agendamento no Windows Task Scheduler
(coletas fixas por horario) e opcional e documentado, sem nenhuma tarefa criada
automaticamente, em [`docs/AGENDAMENTO_WINDOWS.md`](docs/AGENDAMENTO_WINDOWS.md).

O dashboard abre com "Como estamos hoje?" (situacao geral 🟢/🟡/🔴 e os principais numeros do
dia em uma tela), traduz metricas tecnicas em frases simples (ex.: "Cada R$1 investido
retornou R$3,10." em vez de so "ROAS 3.1"), e inclui o Laboratorio de Publicos e Criativos
(nota de desempenho 0-100), a Central de Ideias de Publicos e Interesses (verificados ao vivo
na Meta — nunca inventa um interesse que nao existe) e o Aprendizado Continuo.

```bash
python main.py ideias-publico                 # busca interesses reais na Meta, salva data/ideias_publicos.json
python main.py aprendizado registrar --titulo "Teste Lookalike 1%" \
  --funcionou "CPA caiu 20%" --nao-funcionou "CTR nao mudou" --melhor-publico "Lookalike 1%"
python main.py aprendizado listar
```

## Proximos passos

Etapas 1 a 7.8 concluidas (7.8 parcialmente): arquitetura, integracao Meta somente-leitura,
motor de analise, vendas, previsao, Diretor de Marketing IA, Plano de Acao, Dashboard Web,
vendas automaticas via Purchase, Laboratorio de Publicos e Criativos e o inicio da
transformacao "JDN AI Manager 2.0" (linguagem simples, Home, ideias de publicos, aprendizado
continuo). Veja o plano completo, incluindo achados e bugs corrigidos durante a validacao com
dados reais, em [`docs/PLANO_DESENVOLVIMENTO.md`](docs/PLANO_DESENVOLVIMENTO.md) — inclui o
que ainda falta da Etapa 7.8 (passe visual "premium" completo, geracao do catalogo real de
ideias de publico). A Etapa 9 (automacao/agendamento) segue em aberto, a definir com o
usuario.
# JDN_AI
