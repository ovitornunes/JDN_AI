# Plano de Desenvolvimento — JDN AI Manager

Desenvolvimento dividido em etapas. Cada etapa so comeca apos autorizacao
explicita do usuario. Nenhuma etapa pula a anterior.

## Missao do sistema (a partir da Etapa 3)

O JDN AI Manager e um **Gestor IA de Trafego especializado em Meta Ads para
eventos**. Objetivo principal: **aumentar vendas de ingressos**. Toda
decisao, metrica e recomendacao geradas pelo sistema devem priorizar:

1. reduzir CPA;
2. aumentar ROAS;
3. aumentar volume de vendas;
4. identificar campanhas vencedoras;
5. identificar campanhas perdedoras;
6. encontrar os melhores publicos;
7. encontrar os melhores criativos;
8. prever se a meta de vendas sera atingida;
9. recomendar exatamente o que fazer diariamente.

As etapas 4 a 7 abaixo (analise, vendas, previsao, recomendacoes) sao onde
essa priorizacao vira logica de negocio concreta.

### Diretor de Marketing IA (a partir da Etapa 7)

O foco deixou de ser so coletar dados e passou a ser gerar DECISOES. O
`DiretorMarketingIA` (`recommendations/director.py`) responde diariamente,
sempre com sete secoes completas (nunca so numeros):

1. O que devo fazer hoje?
2. Quanto devo investir hoje?
3. Qual campanha aumentar?
4. Qual campanha diminuir?
5. Qual campanha desligar?
6. Qual publico criar?
7. Qual criativo substituir?
8. Qual criativo repetir?
9. Onde existe desperdicio?
10. Qual campanha pode escalar?
11. Vou atingir a meta?
12. Qual faturamento previsto?
13. Quantos ingressos previstos?
14. Qual risco existe?

Ver `python main.py diretor` (terminal) e `python main.py painel` (painel
executivo HTML, `reports/painel_executivo.html`).

## Etapa 1 — Arquitetura do projeto ✅ (concluida nesta conversa)

- Estrutura de pastas completa (`src/`, `data/`, `logs/`, `tests/`, `docs/`, `scripts/`).
- Modelos de dominio (`Campanha`, `ConjuntoAnuncios`, `Anuncio`, `Publico`, `Criativo`, `Venda`).
- Modulo de configuracao (`.env` + `config_evento.json`).
- Modulos placeholder para analytics, sales, prediction, recommendations e reports.
- Interface (nao implementada) da integracao com a Meta Ads API.
- CLI inicial (`main.py status`) que valida a configuracao sem conectar a nenhuma API.
- Testes basicos de estrutura.
- **Sem conexao real com a Meta Ads. Sem token solicitado. Sem chamadas de API.**

## Etapa 2 — Preenchimento dos dados do evento

- Preencher `config_evento.json` com os dados reais do evento JDN (meta de
  ingressos, datas, lotes, orcamento, publico-alvo).
- Definir formato de entrada manual das vendas (planilha/CSV) para uso
  enquanto nao ha integracao automatica com uma plataforma de ticketing.
- Validar `EventoConfig` com regras de negocio reais (ex.: soma dos lotes
  bate com a meta, datas em ordem cronologica).

## Etapa 3 — Integracao somente-leitura com a Meta Marketing API ✅ (concluida nesta conversa)

> Chamada de "Etapa 2" pelo usuario ao autorizar; mantida aqui como Etapa 3
> para preservar a numeracao original do plano.

A partir desta etapa, o projeto passa a ser tratado como um **Gestor IA de
Trafego especializado em Meta Ads para eventos**, com foco em reduzir CPA,
aumentar ROAS, aumentar volume de vendas e recomendar acoes diarias.

- `integrations/meta_ads/http_client.py` — cliente HTTP **somente GET**,
  com retry/backoff para erros transitorios (rate limit / 5xx) e leitura do
  header de uso de rate limit da Meta.
- `integrations/meta_ads/pagination.py` — segue `paging.next` ate esgotar os
  resultados, com limite de seguranca contra loops.
- `integrations/meta_ads/exceptions.py` — hierarquia de erros especifica
  (auth, permissao, rate limit, requisicao invalida, erro generico).
- `integrations/meta_ads/mappers.py` — traducao de status/datas/orcamento/
  targeting/criativo do formato da Meta para os modelos de dominio.
- `integrations/meta_ads/campaigns.py`, `adsets.py`, `ads.py` — busca de
  campanhas, conjuntos e anuncios (com criativo expandido).
- `integrations/meta_ads/insights.py` — busca de insights/metricas por
  nivel (conta/campanha/conjunto/anuncio) e por periodo customizado.
- `integrations/meta_ads/history.py` — histórico local em `data/raw/meta_ads/`
  de tudo que for consultado, para auditoria e reprocessamento offline.
- `integrations/meta_ads/client.py` — facade `MetaAdsClient` reunindo tudo
  acima, com nomes em portugues.
- `main.py` — comandos `meta testar-conexao`, `meta campanhas`,
  `meta conjuntos`, `meta anuncios`, `meta insights`.
- Testes com HTTP simulado (`responses`), sem nenhuma chamada real.

**Regras de somente leitura, garantidas estruturalmente:** o cliente HTTP
usado por toda a integracao (`MetaGraphHTTPClient`) so implementa `get()` e
`get_absolute()`. Nao existe, em nenhum arquivo, um metodo `post`/`put`/
`patch`/`delete` para campanhas, conjuntos, anuncios, criativos ou publicos.

**Pendente para o usuario:** preencher `META_ACCESS_TOKEN` e
`META_AD_ACCOUNT_ID` (e opcionalmente `META_APP_ID`/`META_APP_SECRET`/
`META_BUSINESS_ID`) no arquivo `.env`. Nenhuma chamada real foi feita nesta
etapa.

## Etapa 4 — Motor de analise (campanhas, publicos e criativos) ✅ (concluida nesta conversa)

- `analytics/metrics.py` — `Metricas` (CTR, CPC, CPM, CPA, ROAS, frequencia)
  e `agregar()` para consolidar varios `InsightRecord` (ex.: dias de um periodo).
- `analytics/campaign_analyzer.py` — `CampaignAnalyzer`, classifica cada
  campanha como VENCEDORA/PERDEDORA/NEUTRA contra os limites de
  `config_evento.json` (`kpis_alvo`), com motivos explicitos e auditaveis;
  rankings por ROAS e por CPA.
- `analytics/audience_analyzer.py` — `AudienceAnalyzer`, ranking de melhores/
  piores publicos (conjuntos de anuncios), enriquecido com `Publico`.
- `analytics/creative_analyzer.py` — `CreativeAnalyzer`, ranking de melhores
  criativos e deteccao de fadiga (frequencia acima do limite).
- `analytics/engine.py` — `MotorAnalise`, orquestra tudo: busca insights nos
  tres niveis via `MetaAdsClient` (somente leitura) e consolida em
  `RelatorioAnalise`.
- `main.py` — comando `analisar --date-preset ...`.
- `tests/test_analytics.py` — testes deterministicos com dados sinteticos
  (sem rede).

**Validado com dados reais da conta conectada (somente leitura).** Durante a
validacao, dois bugs reais foram encontrados e corrigidos:

1. **`typer==0.12.3` incompativel com `click` mais recente (8.4.2):** opcoes
   com valor (ex.: `--date-preset last_30d`) eram interpretadas como flags
   booleanas, quebrando todo comando com parametro. Corrigido atualizando
   para `typer==0.26.8` (que exigiu tambem atualizar `rich` para `15.0.0`).
2. **Filtro de conversao contava eventos que nao sao compra:** o filtro
   original (`"offsite_conversion"` como substring) casava com QUALQUER
   evento de pixel (`add_to_cart`, `initiate_checkout`, `view_content`,
   etc.), nao apenas compras — inflando conversoes e distorcendo CPA/ROAS.
   Corrigido para filtrar estritamente por `"purchase"`
   (`TIPOS_ACAO_VENDA = ("purchase",)` em `integrations/meta_ads/insights.py`).

**Achado de negocio relevante:** apos a correcao, a conta conectada mostrou
**0 eventos de compra via Pixel nos ultimos 30 dias** (apesar de
`add_to_cart`/`initiate_checkout`/`view_content` estarem disparando
normalmente e R$ 208,44 terem sido investidos). Isso sugere que o evento de
compra do Pixel pode nao estar configurado corretamente na pagina de
checkout/ticketing, ou que as vendas nao estao sendo atribuidas de volta a
Meta. Vale investigar fora deste sistema antes de confiar no ROAS calculado.

**Pendente para o usuario:** preencher `kpis_alvo` em `config_evento.json`
(`cpa_maximo_aceitavel`, `roas_minimo_aceitavel`, etc.) — sem isso, todas as
campanhas ficam classificadas como NEUTRA por falta de meta para comparar.

## Etapa 5 — Rastreamento de vendas ✅ (concluida nesta conversa)

Nao ha integracao automatica com a plataforma de ticketing (Clube do
Ingresso) nesta etapa — nenhuma credencial/API foi solicitada ou usada. A
entrada de dados e **manual, por arquivo CSV**, que e o caminho disponivel
sem depender de acesso a uma API de terceiros ainda nao autorizada.

- `sales/importers/csv_importer.py` — `importar_csv()`, tolera variacoes de
  nome de coluna (id/codigo/pedido, data/data_venda, quantidade/qtd, etc.)
  e formato de valor (BR `1.234,56` ou US `1234.56`).
- `sales/sales_tracker.py` — `SalesTracker` com `por_lote()`, `por_dia()`,
  `por_origem()` e `progresso_meta()` (vendidos/faltam/percentual vs
  `meta_ingressos` de `config_evento.json`).
- `sales/storage.py` — `VendasStore`, persiste o consolidado em
  `data/processed/vendas/vendas_consolidado.json`, com `mesclar()`
  deduplicando por `Venda.id` entre importacoes sucessivas.
- `sales/exceptions.py` — `VendaImportError` para falhas de importacao
  (coluna obrigatoria ausente, arquivo inexistente, linha invalida).
- `main.py` — comandos `vendas importar --arquivo <csv>` e `vendas resumo`.
- `tests/test_sales.py` — 14 testes deterministicos (parsing de CSV,
  agregacoes, persistencia/merge), sem rede.

**Convencao de pastas:** CSVs brutos (exports manuais) vao em
`data/raw/vendas/`; o consolidado processado fica em
`data/processed/vendas/` — nenhum dos dois e versionado no git.

**Pendente para o usuario:** exportar (ou preencher manualmente) um CSV de
vendas reais da Clube do Ingresso e rodar `python main.py vendas importar`.
Uma integracao via API com a plataforma de ticketing, se ela oferecer uma,
so sera implementada mediante autorizacao explicita — seguindo o mesmo
padrao "somente leitura primeiro" usado com a Meta.

## Etapa 6 — Previsao de atingimento da meta ✅ (concluida nesta conversa)

- `prediction/goal_predictor.py` — `GoalPredictor` reescrito: tres cenarios
  (pessimista/realista/otimista) calculados a partir do ritmo REAL de vendas
  (`SalesTracker`), nao mais de um parametro manual. Cenarios sao atribuidos
  por ordenacao dos ritmos (historico vs. recente), entao o rotulo continua
  correto tanto acelerando quanto desacelerando.
- `prediction/lotes.py` — `analisar_lotes()`, cruza `meta_vendas.lotes` de
  `config_evento.json` com vendas reais por lote.
- `prediction/correlacao.py` — `correlacionar_gasto_vendas()`, correlacao de
  Pearson entre gasto diario em ads e vendas diarias REAIS (nao a atribuicao
  da Meta, que hoje nao captura Purchase — ver Etapa 4).
- `main.py` — comando `prever [--incluir-ads]`.
- `tests/test_prediction.py` — 12 testes deterministicos, sem rede.

## Etapa 7 — Diretor de Marketing IA + Painel Executivo ✅ (concluida nesta conversa)

A partir desta etapa o sistema deixa de apenas coletar dados e passa a gerar
DECISOES diarias completas. Substituiu o placeholder `StrategyEngine` da
Etapa 1 e tambem cobre o que seria a Etapa 8 (relatorios/visualizacao).

- `recommendations/models.py` — `Decisao` (sete secoes obrigatorias:
  diagnostico, evidencias, hipoteses, plano de acao, prioridade, impacto
  esperado, confianca — nunca vazias, mesmo quando falta dado real) e
  `RelatorioDiario`.
- `recommendations/director.py` — `DiretorMarketingIA`, responde as 14
  perguntas fixas (o que fazer hoje, quanto investir, qual campanha
  aumentar/diminuir/desligar/escalar, qual publico criar, qual criativo
  substituir/repetir, onde ha desperdicio, vou atingir a meta, faturamento e
  ingressos previstos, quais riscos existem). So LE dados ja calculados por
  `analytics`/`prediction`/`sales` — nunca chama a Meta nem executa nenhuma
  acao; todo plano de acao e uma recomendacao para execucao manual.
- `reports/executive_panel.py` — painel HTML autocontido e 100% local
  (`reports/painel_executivo.html`), regenerado a cada execucao, sem
  depender de nenhum servico externo. Segue o skill de dataviz: paleta
  categorica/status validada, tema claro/escuro, stat tiles, meter de
  progresso da meta, grafico de vendas por dia, cards de decisao com badges
  de prioridade (nunca cor sozinha — sempre com rotulo).
- `main.py` — comandos `diretor` (terminal) e `painel [--abrir]` (HTML).
- `tests/test_director.py` (12 testes) + `tests/test_executive_panel.py`
  (7 testes) — deterministicos, sem rede.
- `analytics`: adicionados `CreativeAnalyzer.piores_criativos()` e
  `RelatorioAnalise.criativos_com_fadiga` para dar suporte ao Diretor.

**Bug real encontrado e corrigido durante a validacao:** o ranking de
"melhor publico"/"melhor criativo" caia para desempate por CTR quando
nenhum candidato tinha conversao registrada (situacao atual da conta, dado
o problema de Purchase da Etapa 4) — mas o texto ainda dizia "melhor
retorno"/"desempenho comprovado", o que era enganoso. Corrigido: quando
todos os candidatos tem 0 conversoes, o Diretor agora deixa explicito que o
ranking usa CTR (nao retorno comprovado), baixa a prioridade e a confianca.

**Validado com dados reais da conta conectada** (`python main.py diretor` e
`python main.py painel`, somente leitura). Como esperado, com `kpis_alvo`,
`orcamento` e `meta_ingressos` ainda nao preenchidos em `config_evento.json`
e sem vendas importadas, boa parte do relatorio real de hoje recomenda
preencher essa configuracao — isso e o comportamento correto e honesto do
sistema, nao um bug.

### Etapa 7.1 — Centro de Decisoes (Plano de Acao) ✅ (concluida nesta conversa)

Extensao do Diretor: um relatorio executivo de **formato fixo**, pensado
para leitura em menos de um minuto e, no futuro, envio automatico por
WhatsApp/Telegram/E-mail (por isso o renderizador e texto simples — nenhum
envio real foi implementado, so o texto).

- `recommendations/plano_acao.py` — `montar_plano_de_acao()` +
  `renderizar_plano_texto()`. Novo: "Status Geral do Evento" (Excelente/Bom/
  Atencao/Critico) e "Chance de bater a meta" (%), ambos heuristicas
  transparentes e documentadas a partir dos 3 cenarios do `GoalPredictor`
  (nunca 0%/100% — o metodo e simples demais para justificar certeza).
  Prioridades agora ordenadas por prioridade ALTA/MEDIA/BAIXA e, dentro do
  mesmo nivel, por `impacto_financeiro_estimado` (R$, quando calculavel).
  Alertas de Pixel/Purchase/Frequencia/CPM/CPA/CTR baixo (o de Pixel usa um
  novo `MetaAdsClient.listar_pixels()`, formalizando a investigacao manual
  feita na Etapa 4). Sobreposicao de publico e uma heuristica aproximada
  (compara faixa etaria + interesses apenas entre os publicos ja rankeados —
  nao e a ferramenta oficial de Audience Overlap da Meta).
- `integrations/meta_ads/pixels.py` — `PixelsService`/`PixelInfo`, somente
  leitura (`GET act_{id}/adspixels`).
- `config/settings.py` — `EventoConfig.data_evento`.
- `main.py` — comando `plano-de-acao [--salvar arquivo.txt]`.
- `tests/test_plano_acao.py` — 22 testes deterministicos, sem rede.

**Dois bugs reais encontrados e corrigidos durante a validacao com dados reais:**

1. **Crash de encoding, nao so cosmetico:** `print()` com os emojis do
   template (⬆⬇❌🆕) derrubava o comando inteiro com `UnicodeEncodeError` em
   consoles Windows com codepage legado (cp1252) — diferente do mojibake
   cosmetico ja visto em etapas anteriores (aquele so exibia errado; este
   quebrava a execucao). Corrigido reconfigurando `sys.stdout`/`sys.stderr`
   para UTF-8 no inicio de `main.py`.
2. **Contradicao no relatorio:** com todos os publicos empatados em 0
   conversoes (mesmo problema de Purchase da Etapa 4), o mesmo conjunto
   podia aparecer simultaneamente em "Testar" e "Excluir". Corrigido:
   "Testar" agora nunca sugere um conjunto que ja esta em "Excluir", e avisa
   explicitamente quando o candidato nao tem conversao comprovada.

### Etapa 7.2 — Head de Growth: veredito por entidade ✅ (concluida nesta conversa)

O Diretor evoluiu de recomendacoes tematicas para um VEREDITO INDIVIDUAL em
cada campanha, conjunto de anuncios, anuncio, publico e criativo — sempre
uma das 7 decisoes fixas (Continuar/Escalar/Reduzir orcamento/Pausar/
Duplicar/Criar variacao/Excluir), sempre com motivo e confianca.

- `recommendations/regras.py` — `severidade_perdedora`/`GASTO_MINIMO_PARA_DESPERDICIO`
  extraidos de `director.py` para um modulo neutro (evita import circular
  entre director/plano_acao/vereditos).
- `recommendations/vereditos.py` — `Decisao7`, `Veredito`,
  `gerar_todos_vereditos()`. Duas lentes de decisao: orcamento/entrega
  (campanha/conjunto/anuncio) vs. curadoria de ativo (publico/criativo) —
  respondem perguntas diferentes mesmo compartilhando os mesmos dados.
- `analytics/engine.py` — `RelatorioAnalise.todos_publicos`/`todos_criativos`
  (lista completa, nao so top/piores 5) para avaliar CADA entidade.
- `main.py` — comando `diretor` agora tambem imprime uma tabela por
  entidade; `plano-de-acao` ganhou secao "Vereditos por entidade" (resumo +
  ate 3 acionaveis por tipo, lista completa via `diretor`).
- `tests/test_vereditos.py` — 22 testes deterministicos.

**Validado com dados reais.** Encontrado e corrigido: o ranking de "melhor
publico"/"melhor criativo" usava CTR como desempate quando 0 conversoes —
texto agora deixa isso explicito e baixa a confianca, em vez de soar como
retorno comprovado.

### Etapa 7.3 — Modo funil sem Purchase + vendas manuais ✅ (concluida nesta conversa)

Usuario esclareceu que nao tem acesso a CSV automatico/webhook/API da
plataforma de ticketing — so Meta Ads, Meta Pixel, Gerenciador de Eventos e
o que ele mesmo digitar em `config_evento.json`. O sistema foi ajustado
para nunca depender do evento Purchase.

**Bug critico corrigido:** `Metricas.roas` podia retornar `0.0` (nao
`None`) quando havia gasto mas nenhuma receita confirmada — isso fazia o
sistema exibir "ROAS 0.00" como se fosse um resultado medido, quando na
verdade era "sem dado". Corrigido para retornar `None` sempre que nao ha
receita > 0, e todos os pontos que formatavam `roas:.2f}` sem checar `None`
foram corrigidos (`vereditos.py`, `plano_acao.py`, `campaign_analyzer.py`)
para nao quebrar com `TypeError`.

- `analytics/metrics.py` — `Metricas.view_content/add_to_cart/initiate_checkout`
  (contagens), `custo_por_view_content/add_to_cart/initiate_checkout`,
  `taxa_clique_para_pagina/pagina_para_carrinho/carrinho_para_checkout`.
- `integrations/meta_ads/insights.py` — `TIPOS_ACAO_VIEW_CONTENT/ADD_TO_CART/INITIATE_CHECKOUT`,
  `InsightRecord.total_view_content()/total_add_to_cart()/total_initiate_checkout()`,
  suporte a `breakdowns` (idade/sexo/posicionamento/regiao).
- `integrations/meta_ads/pixels.py` + `MetaAdsClient.listar_pixels()` —
  saude do Pixel (last_fired_time), somente leitura.
- `config_evento.json` / `EventoConfig` — nova secao `vendas_manuais`
  (vendas_acumuladas, vendas_hoje, faturamento_acumulado, ticket_medio,
  teto_trafego, investimento_acumulado).
- `prediction/modo_manual.py` — `calcular_ritmo_necessario()` (faltam, media
  diaria necessaria, se esta no ritmo) e `comparar_investimento()` (ROI
  geral). **Nunca atribui vendas manuais a campanhas especificas.**
- `analytics/tendencia.py` + `MotorAnalise.analisar_tendencia()` —
  compara periodo atual vs anterior (CTR/CPM/CPC/frequencia/custos de
  funil/taxas), nunca ROAS/CPA.
- `analytics/breakdown.py` — agrupamento generico por dimensao de breakdown.
- `recommendations/relatorio_funil.py` — `RelatorioFunil`, novo relatorio
  diario (melhorando/piorando, melhor/pior campanha/conjunto/anuncio,
  fadiga/saturacao separadas, gargalo do funil, escalar/manter/reduzir/
  observar/testar, verificar rastreamento, ritmo, investimento x resultado).
- `main.py` — comando `relatorio-funil [--dias-tendencia N] [--salvar arquivo]`.
- `tests/test_analytics.py`, `test_modo_manual.py`, `test_tendencia.py`,
  `test_breakdown.py`, `test_relatorio_funil.py` — 45 novos testes.
- `docs/exemplo_relatorio_funil.txt` — exemplo com dados 100% simulados
  (pedido explicitamente), mostrando o relatorio completo com cenario rico
  (campanha escalando, campanha excluida, fadiga, saturacao, tendencia).

**Validado com dados reais e simulados** (`python main.py relatorio-funil`).
149 testes no total, 148 passando (1 skip esperado — `.env` ja preenchido).

### Etapa 7.3.1 — Gasto hoje/7 dias, orcamento restante, projecao de ritmo ✅

Extensao pedida pelo usuario: o relatorio do funil passou a incluir gasto
hoje, gasto dos ultimos 7 dias, CTR/CPC/CPM/frequencia/funil no topo
("Metricas gerais"), orcamento restante e uma projecao simples de quantos
ingressos o ritmo atual atinge ate a data-limite.

- `config/settings.py` — `EventoConfig.orcamento_total_ads`/`orcamento_diario_medio`
  (secao `orcamento` de `config_evento.json`).
- `prediction/modo_manual.py` — `RitmoNecessario.projecao_no_ritmo_atual`/
  `atinge_meta_no_ritmo_atual` (vendidos + vendas_hoje * dias_restantes —
  sinal rapido baseado em 1 dia, nao previsao precisa); nova
  `OrcamentoRestante` + `calcular_orcamento_restante()`.
- `recommendations/relatorio_funil.py` — `RelatorioFunil` ganhou
  `metricas_gerais` (de `RelatorioAnalise.resumo_geral`), `gasto_hoje`,
  `gasto_ultimos_7_dias`, `orcamento_restante`; nova secao "Metricas
  gerais" no texto renderizado, mais os dois novos campos nas secoes de
  ritmo e investimento.
- `main.py` — `relatorio-funil` agora busca `gasto_hoje` (nivel=account,
  date_preset=today) e `gasto_ultimos_7_dias` (nivel=account,
  date_preset=last_7d) via `MetaAdsClient.buscar_insights()` + `agregar()`,
  sempre somente leitura (GET).
- `tests/test_modo_manual.py` (+5), `tests/test_relatorio_funil.py` (+10)
  — 163 testes no total, 162 passando (1 skip esperado).

**Validado com dados reais da conta conectada** (`python main.py
relatorio-funil`, sem alterar nenhuma campanha). Achado real: gasto de
hoje (R$ 480,44) maior que a soma dos ultimos 7 dias anteriores (R$
208,48) — pico de gasto no dia, vale checar com o gestor de trafego se foi
intencional. `investimento_acumulado` em `config_evento.json` ainda esta
em 0 (nao preenchido pelo usuario), entao ROI geral/orcamento utilizado
ficam sem base real ate esse numero ser digitado.

### Etapa 7.4 — Purchase como conversao principal ✅

Usuario pediu para remover o modo temporario sem Purchase: Purchase volta
a ser a conversao PRINCIPAL para compras/CPA/receita atribuida/ROAS/
ranking de campanhas/recomendacoes de escalar-reduzir. ViewContent/
AddToCart/InitiateCheckout continuam servindo so como diagnostico de
funil (gargalo/fadiga/saturacao) — nunca como substituto de venda.
`vendas_manuais` passa a ser explicitamente "conferencia externa" (nunca
fonte primaria de CPA/ROAS/ranking, nunca atribuida a campanhas).

**Nova regra:** nunca recomendar mudanca (escalar/reduzir/pausar/
duplicar) com base em uma unica compra ou amostra insuficiente — CPA/ROAS
calculados com 1-2 compras sao ruido estatistico.

- `analytics/metrics.py` — `MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL = 3`.
- `analytics/campaign_analyzer.py::_classificar` — `0 < conversoes < 3`
  agora forca NEUTRA (nao VENCEDORA/PERDEDORA), com motivo explicito de
  amostra insuficiente, em vez de deixar 1 compra decidir a classificacao.
- `recommendations/vereditos.py::_decidir_orcamento/_decidir_ativo` — mesmo
  gate: `0 < conversoes < 3` vira CONTINUAR/Confianca.BAIXA com motivo de
  amostra insuficiente, em vez de ESCALAR/REDUZIR/DUPLICAR.
- `recommendations/director.py` — `_decisao_publico_criar`/
  `_decisao_criativos_repetir` agora distinguem "0 conversoes" de "amostra
  insuficiente" (1-2 conversoes), com `_retorno_comprovado()`/`_motivo_amostra()`.
- `recommendations/relatorio_funil.py` — docstring/regras atualizadas
  (removida a linguagem "modo sem Purchase"); nova secao "Metricas
  gerais" mostra Compras/CPA/Receita atribuida/ROAS do Purchase; secao de
  investimento agora prioriza a receita/ROAS da Meta e rotula os dados
  manuais como "Conferencia externa".
- `prediction/modo_manual.py` — docstring atualizada para "conferencia
  externa" (comportamento — nunca atribuir a campanha — ja estava correto).
- `tests/test_analytics.py`, `test_vereditos.py` — testes com 1 conversao
  ajustados para o novo comportamento (amostra insuficiente), mais testes
  novos cobrindo o gate explicitamente. 167 testes no total, 166 passando
  (1 skip esperado).

**Validado com dados reais da conta conectada** (`python main.py diretor`
e `python main.py plano-de-acao`, sem alterar nenhuma campanha). A conta
segue com 0 compras (Purchase) atribuidas pela Meta no periodo — por isso
nenhuma campanha e classificada como vencedora/perdedora ainda (nao e uma
limitacao do codigo, e a ausencia real de dado). Ver decisao "Riscos
identificados" no relatorio: o Purchase pode nao estar disparando
corretamente na pagina de confirmacao de pagamento — vale investigar com a
plataforma de ticketing.

### Etapa 7.5 — Dashboard Web executivo (HTML/CSS/JS autocontido) ✅

Painel visual complementar ao `painel_executivo.html` da Etapa 7 — mais
denso, com graficos SVG feitos a mao (sem biblioteca externa), tema claro/
escuro e auto-refresh.

- `reports/executive_dashboard.py` — `gerar_dashboard_html()` /
  `salvar_dashboard_html()`. Topbar (status Meta/Pixel/API), grade de KPIs,
  graficos (gasto diario, vendas, ROAS/CPA/CTR/CPM/frequencia por campanha,
  funil), Central de Campanhas (tabela + resumo), alertas, previsao, resumo
  executivo (maximo 10 linhas). Paleta e regras seguem o skill de dataviz
  (cores categoricas fixas por campanha, status nunca so por cor).
- `main.py` — comando `dashboard [--date-preset] [--dias-tendencia]
  [--nao-abrir] [--watch]`, abre automaticamente no navegador ao terminar.
- `tests/test_executive_dashboard.py` — HTML valido/autocontido (sem
  `<script src=`/link externo, exceto a excecao documentada abaixo),
  conteudo perigoso escapado, secoes degradam sem quebrar quando faltam
  dados.

**Unica excecao a "100% local"**: as miniaturas de criativos (Central de
Criativos) apontam para a CDN da propria Meta (`image_url`/`thumbnail_url`)
— necessario para mostrar a imagem/video real de cada anuncio.

### Etapa 7.6 — Vendas automaticas via Purchase + servidor local ✅

Usuario reportou que o numero de vendas manuais no dashboard nao
atualizava (`config_evento.json` ja estava em 445, o painel ainda mostrava
o valor antigo). Investigando, dois problemas reais foram corrigidos e o
sistema evoluiu para usar o evento Purchase da Meta como fonte automatica
principal de vendas (mantendo os dados manuais so como conferencia).

**Bug de contagem (achado direto na conta real, nao hipotetico):** a Meta
retorna o MESMO evento de compra sob varios `action_type` redundantes ao
mesmo tempo (`purchase`, `omni_purchase`,
`offsite_conversion.fb_pixel_purchase`, `onsite_web_purchase`, etc., todos
com o mesmo valor). Somar qualquer combinacao desses tipos infla o
resultado — chegou a contar 16 compras e R$1.080,02 de receita quando o
real era 2 compras e R$180,00.

- `integrations/meta_ads/insights.py` — `InsightRecord._valor_prioritario()`:
  em vez de somar tipos de acao, monta um dicionario do primeiro valor
  visto por tipo e retorna o valor do PRIMEIRO tipo encontrado numa lista
  de prioridade (`TIPOS_ACAO_VENDA = ("purchase", "omni_purchase",
  "offsite_conversion.fb_pixel_purchase")`) — nunca soma dois tipos que
  podem representar o mesmo evento real.
- `analytics/vendas_meta.py` — `VendasAutomaticas` (vendas/receita de hoje,
  ontem, 7 dias, periodo disponivel, CPA, ROAS, data do ultimo Purchase
  confirmado) + `montar_vendas_automaticas()`. Quando nao ha Purchase
  recente, mostra exatamente `"Vendas automaticas indisponiveis — ultimo
  Purchase confirmado em {data}."` (ou mensagem generica se nunca houve) —
  nunca mantem um valor antigo como se fosse atual.
- **Bug de cache corrigido:** `get_evento_config()` usava `@lru_cache` e,
  em processos de servidor de vida longa, nunca relia
  `config_evento.json` apos a primeira carga — por isso o 445 nao
  aparecia. Corrigido com `.cache_clear()` antes de cada regeneracao do
  dashboard.
- `server/dashboard_server.py` — servidor HTTP local
  (`http.server.ThreadingHTTPServer`) com `/api/status`, `/api/dados`,
  `/api/atualizar` (POST), trava de concorrencia (`threading.Event`) para
  nunca rodar duas coletas da Meta ao mesmo tempo, e redacao de token em
  qualquer log/estado exposto (`redigir()`).
- `main.py` — `dashboard --server [--porta] [--intervalo]` sobe o
  servidor, gera a primeira versao, entra em loop de atualizacao periodica
  (padrao 30 min) e abre o navegador; grava `reports/server.pid` para o
  `.bat` de parar saber qual processo matar.
- `iniciar_dashboard.bat` / `atualizar_dashboard.bat` / `parar_dashboard.bat`
  — atalhos Windows para subir, forcar uma atualizacao (POST
  `/api/atualizar`) e parar o servidor.
- `docs/AGENDAMENTO_WINDOWS.md` — instrucoes (GUI + `schtasks`) para
  agendar coletas as 09h/15h/21h. **Nenhuma tarefa foi criada
  automaticamente** — e documentacao para o usuario executar se quiser.
- `tests/test_vendas_meta.py`, `tests/test_dashboard_server.py` — 16 testes
  novos, incluindo regressao para o bug de export ausente
  (`server/__init__.py` nao reexportava `montar_servidor`, o que so
  quebrava em execucao real — `python main.py dashboard --server` — nao
  nos testes unitarios, que importavam do submodulo direto).

**Validado com dados reais da conta conectada.** Apos a correcao, 2
compras / R$180,00 batem exatamente com o Gerenciador de Eventos da Meta.

### Etapa 7.7 — Laboratorio de Publicos e Criativos ✅

Extensao do dashboard: nota de desempenho (0-100) e classificacao por
emoji para cada publico/criativo, sugestao de novos publicos (nunca
inventando um que nao exista na conta) e um plano estrategico consolidado.

- `recommendations/lab.py` — `calcular_nota_desempenho()` (CTR 25pts,
  Frequencia 20pts, Custo/CPM 20pts, Retorno 35pts — so entra na nota se
  `conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL`, senao os pontos
  sao redistribuidos entre os outros criterios); `montar_analise_publicos/
  criativos()`; `sugerir_novos_publicos()` (analise de lacuna contra os
  tipos de publico ja existentes na conta); `gerar_proximos_testes()`;
  `montar_ranking_campanhas()`; `diagnosticar_campanha()`;
  `montar_plano_estrategico()` (fazer hoje / fazer na semana / proximos
  testes / evitar / investir mais / cortar).
- **Bug real corrigido (achado com dados reais):** `_decidir_ativo()`
  recomendava "Duplicar" para qualquer `roas > 0`, inclusive ROAS 0,77
  (prejuizo real). Corrigido com `ROAS_PONTO_DE_EQUILIBRIO = 1.0`: abaixo
  do ponto de equilibrio, nunca "Escalar"/"Duplicar", mesmo com conversoes.
  Mesmo gate aplicado em `plano_acao.py::_publicos_escalar`.
- `reports/executive_dashboard.py` — novas secoes "Central de Publicos",
  "Sugestao de novos publicos", "Central de Criativos" (com miniatura),
  "Proximos Testes Recomendados".
- `tests/test_lab.py` — 30 testes deterministicos.

### Etapa 7.8 — JDN AI Manager 2.0: linguagem simples, Home, ideias de publicos e aprendizado continuo ✅ (parcial)

Pedido do usuario para o sistema deixar de "parecer um projeto de
programacao" e responder, em uma linguagem direta, perguntas como "Como
estamos hoje?", "Vamos bater a meta?", "O que fazer agora?" — sem exigir
que quem le entenda jargao de trafego pago. Trabalho ainda em andamento;
o que ja foi implementado e validado com `pytest`:

- `recommendations/linguagem_simples.py` — traduz CTR/CPM/CPA/ROAS/
  frequencia/gasto-vs-resultado em frases (ex.: `ROAS 3,10` vira "Cada R$1
  investido retornou R$3,10.", formatado com virgula decimal em vez de
  ponto). Usado nos captions dos KPIs e no "Resumo da IA" por campanha
  (`resumo_ia_campanha()`).
- `reports/executive_dashboard.py::_home_hero_html()` — nova secao "Como
  estamos hoje" no topo do dashboard: situacao geral (🟢/🟡/🔴, derivada de
  `PlanoDeAcao.status_geral`), gasto/receita/compras de hoje, meta, quanto
  falta, chance de bater a meta, melhor/pior campanha, melhor publico,
  melhor criativo, principal problema e principal oportunidade — tudo em
  uma tela, sem precisar ler o resto do painel.
- `reports/executive_dashboard.py::_plano_conta_fosse_minha_html()` — "O
  que eu faria se essa conta fosse minha", plano hora a hora (08h-17h) a
  partir das acoes de `PlanoEstrategico.fazer_hoje`/`fazer_semana`,
  deixando explicito que e so um guia de prioridade, nao um agendamento
  automatico de nenhuma acao real.
- `recommendations/ideias_publico.py` — "Central de Ideias de Publicos e
  Interesses": catalogo de interesses por categoria (Musica, Entretenimento,
  Comportamento) verificados ao vivo contra a API real de busca de
  interesses da Meta (`GET /search?type=adinterest`) — nunca afirma que um
  interesse existe sem confirmar; quando nao encontrado, mostra "Confirmar
  no Gerenciador de Anuncios". Tambem lista os tipos de publico possiveis
  (Lookalike, Remarketing, Advantage+, publicos personalizados por evento
  de pixel, etc.). Persistido em `data/ideias_publicos.json`, gerado sob
  demanda (`python main.py ideias-publico`) — deliberadamente FORA do ciclo
  de atualizacao automatica de 30 min, para nao gastar ~25 chamadas de API
  a cada regeneracao do dashboard.
- `recommendations/aprendizado.py` — "Aprendizado Continuo": registro
  manual (`python main.py aprendizado registrar --titulo ... --funcionou
  ... --nao-funcionou ...`) do resultado de cada teste encerrado (melhor
  publico/interesse/criativo), persistido em `data/aprendizados.json`, sem
  nunca sobrescrever o historico. Deliberadamente sem deteccao automatica
  de "quando um teste terminou" — decidir isso e do usuario, uma heuristica
  automatica seria fragil demais para uma decisao que afeta orcamento real.
- `recommendations/lab.py::SugestaoTeste` — estendido com publico/
  interesses sugeridos, orcamento inicial recomendado, tempo minimo de
  teste, indicadores de avaliacao, quando encerrar e criterios para
  escalar — sempre com o aviso de que a decisao final depende dos
  resultados reais da conta.
- Tabelas pesquisaveis/ordenaveis: a Central de Campanhas ganhou um campo
  de busca e cabecalhos clicaveis (ordenacao asc/desc, numerica ou por
  texto conforme a coluna) — JS puro, sem biblioteca externa.
- "O que fazer hoje" passou a mostrar a confianca de cada prioridade como
  estrelas (★★★/★★/★) em vez de um rotulo de texto.
- `tests/test_executive_dashboard.py::TestJDN2Ponto0`,
  `TestIdeiasEAprendizado`, `TestVendasAutomaticas` — 15 testes novos.

**Ainda pendente desta etapa** (nao implementado ainda): reformulacao
visual completa inspirada em Linear/Stripe/Notion (mais espaco em branco,
sombras/tipografia refinadas — hoje so houve adicoes pontuais de CSS, sem
um passe visual holistico), e rodar `python main.py ideias-publico` contra
a conta real pela primeira vez (a funcionalidade esta implementada e
testada com cliente simulado, mas o catalogo real em
`data/ideias_publicos.json` ainda nao foi gerado).

## Etapa 9 — Automacao e agendamento (opcional, a definir)

- Agendamento periodico de coleta + analise + relatorio.
- Alertas automaticos (ex.: e-mail/Slack) quando metricas saem dos limites
  definidos em `kpis_alvo`.
- **Envio automatico do Plano de Acao por WhatsApp/Telegram/E-mail**
  (mencionado como objetivo futuro ao construir o Centro de Decisoes na
  Etapa 7.1). `renderizar_plano_texto()` ja produz o texto pronto para isso;
  falta a integracao de envio em si — exigira credenciais/API de terceiros
  (ex.: WhatsApp Business API, Bot Token do Telegram, SMTP), que so serao
  solicitadas/usadas mediante autorizacao explicita do usuario, seguindo o
  mesmo padrao usado com a Meta.

---

**Regra geral do projeto:** nenhuma etapa que envolva credenciais, chamadas
de rede ou integracao externa comeca sem autorizacao explicita do usuario
nesta conversa.
