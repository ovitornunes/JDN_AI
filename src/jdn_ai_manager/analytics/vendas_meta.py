"""
Vendas automaticas via Meta Purchase — Etapa 7.8.

A fonte PRINCIPAL de vendas passa a ser o evento Purchase da Meta
(`Metricas.conversoes`/`receita`, ja calculados com `TIPOS_ACAO_VENDA` em
ORDEM DE PRIORIDADE — purchase, depois omni_purchase, depois
offsite_conversion.fb_pixel_purchase — nunca somando variantes redundantes
do mesmo evento; ver `integrations/meta_ads/insights.py`). Os dados
digitados manualmente em `config_evento.json` (`vendas_manuais`) passam a
ser SOMENTE conferencia externa, nunca a fonte primaria.

*** NUNCA trata InitiateCheckout como venda. NUNCA mantem um numero antigo
como se estivesse atualizado — se a Meta nao respondeu nesta rodada (ou
nunca houve Purchase), o campo fica None e a mensagem de indisponibilidade
explica exatamente por que, com a data do ultimo Purchase confirmado
quando existir. Somente leitura, como todo o resto do sistema. ***
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from jdn_ai_manager.analytics.metrics import Metricas


@dataclass
class VendasAutomaticas:
    disponivel: bool
    vendas_hoje: int | None = None
    receita_hoje: float | None = None
    vendas_ontem: int | None = None
    vendas_7_dias: int | None = None
    vendas_periodo_disponivel: int | None = None
    receita_periodo_disponivel: float = 0.0
    cpa: float | None = None
    roas: float | None = None
    ultimo_purchase_em: date | None = None
    ultima_atualizacao: datetime | None = None
    mensagem_indisponivel: str | None = None


def montar_vendas_automaticas(
    historico: list[tuple[str, Metricas]],
    metricas_diarias: list[tuple[str, Metricas]],
    agora: datetime,
) -> VendasAutomaticas:
    """
    `historico`: janelas ja calculadas (Hoje/Ontem/3 dias/7 dias/14 dias/30
    dias — ver `main._montar_historico_janelas`). `metricas_diarias`: serie
    dia-a-dia (mesma fonte do grafico de gasto diario) usada so para achar a
    data do ultimo Purchase confirmado, quando as janelas agregadas nao tem
    nenhum no periodo mais recente.
    """
    if not historico:
        return VendasAutomaticas(
            disponivel=False,
            mensagem_indisponivel="Vendas automaticas indisponiveis — Meta Ads nao conectada ou sem dados no momento.",
            ultima_atualizacao=agora,
        )

    por_nome = dict(historico)
    hoje_m = por_nome.get("Hoje")
    ontem_m = por_nome.get("Ontem")
    sete_m = por_nome.get("7 dias")
    periodo_m = por_nome.get("30 dias") or por_nome.get("14 dias") or sete_m

    ultimo_purchase: date | None = None
    for data_str, m in metricas_diarias:
        if m.conversoes > 0:
            try:
                d = date.fromisoformat(data_str)
            except ValueError:
                continue
            if ultimo_purchase is None or d > ultimo_purchase:
                ultimo_purchase = d

    disponivel = bool(periodo_m and periodo_m.conversoes > 0)
    mensagem = None
    if not disponivel:
        if ultimo_purchase:
            mensagem = f"Vendas automaticas indisponiveis — ultimo Purchase confirmado em {ultimo_purchase.strftime('%d/%m/%Y')}."
        else:
            mensagem = "Vendas automaticas indisponiveis — nenhum Purchase confirmado pela Meta no periodo analisado."

    return VendasAutomaticas(
        disponivel=disponivel,
        vendas_hoje=hoje_m.conversoes if hoje_m else None,
        receita_hoje=hoje_m.receita if hoje_m else None,
        vendas_ontem=ontem_m.conversoes if ontem_m else None,
        vendas_7_dias=sete_m.conversoes if sete_m else None,
        vendas_periodo_disponivel=periodo_m.conversoes if periodo_m else None,
        receita_periodo_disponivel=periodo_m.receita if periodo_m else 0.0,
        cpa=periodo_m.cpa if periodo_m else None,
        roas=periodo_m.roas if periodo_m else None,
        ultimo_purchase_em=ultimo_purchase,
        ultima_atualizacao=agora,
        mensagem_indisponivel=mensagem,
    )
