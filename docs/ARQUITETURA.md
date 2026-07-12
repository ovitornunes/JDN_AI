# Arquitetura — JDN AI Manager

## Camadas do sistema

```
┌─────────────────────────────────────────────────────────────┐
│  main.py (CLI)                                               │
└───────────────────────────┬───────────────────────────────────┘
                             │
┌───────────────────────────▼───────────────────────────────────┐
│  config/            configuracao (.env + config_evento.json)  │
└───────────────────────────┬───────────────────────────────────┘
                             │
┌───────────────────────────▼───────────────────────────────────┐
│  integrations/meta_ads/    obtem dados brutos (SOMENTE LEITURA)│
└───────────────────────────┬───────────────────────────────────┘
                             │  produz/consome
┌───────────────────────────▼───────────────────────────────────┐
│  core/models.py     entidades de dominio (Campanha, Anuncio,  │
│                      ConjuntoAnuncios, Publico, Criativo,      │
│                      Venda)                                    │
└───────┬───────────────┬───────────────┬───────────────┬───────┘
        │               │               │               │
┌───────▼──────┐ ┌──────▼──────┐ ┌──────▼───────┐ ┌─────▼──────┐
│ analytics/   │ │ sales/      │ │ prediction/  │ │ recommend-  │
│ metricas de  │ │ rastreio de │ │ projecao da  │ │ ations/     │
│ campanhas,   │ │ vendas de   │ │ meta de      │ │ motor de    │
│ publicos e   │ │ ingressos   │ │ ingressos    │ │ recomenda-  │
│ criativos    │ │             │ │              │ │ coes        │
└───────┬──────┘ └──────┬──────┘ └──────┬───────┘ └─────┬──────┘
        └───────────────┴───────────────┴───────────────┘
                             │
                    ┌────────▼─────────┐
                    │  reports/         │
                    │  relatorio final  │
                    └───────────────────┘
```

## Fluxo de dados (visao futura, apos a integracao ser autorizada)

1. `integrations/meta_ads` busca campanhas, conjuntos, anuncios, publicos e
   criativos da conta de Meta Ads e os converte para os modelos definidos em
   `core/models.py`.
2. `sales` recebe (manualmente ou via integracao futura com a plataforma de
   ingressos) os registros de venda e os converte em `Venda`.
3. `analytics` calcula metricas de desempenho sobre os modelos carregados.
4. `prediction` cruza o ritmo de vendas com a meta e o prazo definidos em
   `config_evento.json` para projetar o atingimento da meta.
5. `recommendations` combina as saidas de `analytics` e `prediction` para
   gerar recomendacoes acionaveis.
6. `reports` consolida tudo em um relatorio final para o usuario.

## Por que separar por modulos?

- **Testabilidade** — cada modulo pode ser testado isoladamente com dados
  falsos (fixtures), sem depender da Meta Ads API estar disponivel.
- **Substituibilidade** — a fonte de dados de campanhas (`integrations/meta_ads`)
  ou de vendas (`sales`) pode mudar (ex.: trocar de plataforma de ingressos)
  sem impactar `analytics`, `prediction` ou `recommendations`.
- **Evolucao incremental** — cada etapa do plano de desenvolvimento adiciona
  logica dentro de um modulo ja existente, em vez de exigir reestruturacao.

## Decisoes tecnicas da Etapa 1

- **Pydantic** para os modelos de dominio (`core/models.py`) e configuracao
  (`config/settings.py`) — validacao de tipos e valores padrao de forma
  declarativa.
- **loguru** para logging estruturado, com saida simultanea em console e
  arquivo rotativo em `logs/`.
- **typer + rich** para uma CLI simples e legivel (`main.py`), que sera
  expandida em etapas futuras com novos comandos (ex.: `analisar`, `prever`,
  `recomendar`).
- **src layout** (`src/jdn_ai_manager/`) em vez de pacote na raiz — evita
  problemas de import ambiguo e e o padrao recomendado para projetos Python
  que serao instalados como pacote (`pip install -e .`).
