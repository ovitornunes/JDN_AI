"""
Modo de vendas manuais — CONFERENCIA EXTERNA para quando nao ha acesso a
CSV/API/webhook da plataforma de ticketing.

Purchase (via Meta Pixel) e a fonte PRINCIPAL de compras/CPA/receita/ROAS
em todo o sistema (ver `analytics/metrics.py`). Os numeros que o usuario
digita aqui (`config_evento.json`, secao `vendas_manuais`:
vendas_acumuladas, vendas_hoje, faturamento_acumulado, ticket_medio,
teto_trafego, investimento_acumulado) servem apenas como um segundo ponto
de referencia — util quando a atribuicao da Meta pode estar subcontando
vendas (ex.: checkout fora do dominio com Pixel, venda por outro canal).
Este modulo usa esses numeros SOMENTE para tres coisas:

1. Ritmo necessario (quanto falta vender, media diaria necessaria, se o
   ritmo de hoje esta no nivel necessario).
2. Projecao simples da meta com base nesse ritmo.
3. Comparacao entre investimento e resultado GERAL da conta (conferencia
   externa ao ROAS calculado via Purchase).

*** NUNCA atribui essas vendas a nenhuma campanha/conjunto/anuncio
especifico, e NUNCA substitui o Purchase da Meta como fonte de CPA/ROAS/
ranking/decisao de escalar-reduzir — nao ha como saber de onde vieram sem
um evento de conversao confirmado, e fingir que sabe seria inventar dado
(violaria a regra central do sistema: nunca afirmar venda sem Purchase ou
dado manual explicito). ***
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from jdn_ai_manager.config.settings import EventoConfig


@dataclass
class RitmoNecessario:
    vendidos: int
    meta: int
    faltam: int
    dias_restantes: int
    media_diaria_necessaria: float | None
    vendas_hoje: int
    no_ritmo: bool | None
    """True se vendas_hoje >= media_diaria_necessaria; None quando nao da para calcular (sem meta ou data-limite)."""
    projecao_no_ritmo_atual: int | None = None
    """
    vendidos + vendas_hoje * dias_restantes — projecao simples SE o ritmo de
    hoje se mantiver todos os dias restantes. Baseada em um unico dia, entao
    e ruidosa por natureza (nao e uma media movel) — util como sinal rapido,
    nao como previsao precisa. None quando nao da para calcular.
    """
    atinge_meta_no_ritmo_atual: bool | None = None
    """True se `projecao_no_ritmo_atual` >= meta. None quando a projecao nao pode ser calculada."""


@dataclass
class ComparacaoInvestimento:
    investimento_acumulado: float
    faturamento_acumulado: float
    roi_geral: float | None
    """faturamento_acumulado / investimento_acumulado — visao de CONTA INTEIRA, nunca por campanha. None sem investimento informado."""
    custo_por_venda_geral: float | None
    """investimento_acumulado / vendas_acumuladas — custo medio geral por ingresso vendido. None sem vendas informadas."""


@dataclass
class OrcamentoRestante:
    orcamento_total_ads: float
    investimento_acumulado: float
    restante: float
    percentual_utilizado: float | None
    """0-100. None se orcamento_total_ads nao configurado."""


def calcular_ritmo_necessario(evento: EventoConfig, data_referencia: date) -> RitmoNecessario | None:
    """
    Quanto falta vender e o ritmo diario necessario para bater a meta,
    calculado apenas a partir dos numeros manuais (`vendas_manuais` em
    config_evento.json) — nenhuma atribuicao a campanhas especificas.

    Retorna None se `meta_ingressos` ou uma data-limite (`data_evento` ou
    `data_limite_meta`) nao estiverem configurados — sem isso, nao ha ritmo
    para calcular.
    """
    meta = evento.meta_ingressos
    data_limite = evento.data_limite_meta or evento.data_evento
    if not meta or not data_limite:
        return None

    vendidos = evento.vendas_acumuladas
    faltam = max(meta - vendidos, 0)
    dias_restantes = max((data_limite - data_referencia).days, 0)
    media_necessaria = (faltam / dias_restantes) if dias_restantes > 0 else None

    no_ritmo = None
    if media_necessaria is not None:
        no_ritmo = evento.vendas_hoje >= media_necessaria

    projecao_no_ritmo_atual = None
    atinge_meta_no_ritmo_atual = None
    if dias_restantes >= 0:
        projecao_no_ritmo_atual = round(vendidos + evento.vendas_hoje * dias_restantes)
        atinge_meta_no_ritmo_atual = projecao_no_ritmo_atual >= meta

    return RitmoNecessario(
        vendidos=vendidos,
        meta=meta,
        faltam=faltam,
        dias_restantes=dias_restantes,
        media_diaria_necessaria=media_necessaria,
        vendas_hoje=evento.vendas_hoje,
        no_ritmo=no_ritmo,
        projecao_no_ritmo_atual=projecao_no_ritmo_atual,
        atinge_meta_no_ritmo_atual=atinge_meta_no_ritmo_atual,
    )


def comparar_investimento(evento: EventoConfig) -> ComparacaoInvestimento | None:
    """
    Compara investimento acumulado com faturamento acumulado, em nivel de
    CONTA (nunca de campanha especifica — ver regra no docstring do modulo).
    Retorna None se nem investimento nem faturamento foram informados.
    """
    investimento = evento.investimento_acumulado
    faturamento = evento.faturamento_acumulado
    vendas = evento.vendas_acumuladas

    if not investimento and not faturamento:
        return None

    roi = (faturamento / investimento) if investimento else None
    custo_por_venda = (investimento / vendas) if (investimento and vendas) else None

    return ComparacaoInvestimento(
        investimento_acumulado=investimento,
        faturamento_acumulado=faturamento,
        roi_geral=roi,
        custo_por_venda_geral=custo_por_venda,
    )


def calcular_orcamento_restante(evento: EventoConfig) -> OrcamentoRestante | None:
    """
    Quanto do orcamento total planejado (`orcamento.orcamento_total_ads`)
    ainda resta, comparado ao `investimento_acumulado` informado manualmente.
    Retorna None se `orcamento_total_ads` nao estiver configurado.
    """
    orcamento_total = evento.orcamento_total_ads
    if not orcamento_total:
        return None

    investido = evento.investimento_acumulado
    restante = orcamento_total - investido
    percentual = (investido / orcamento_total * 100) if orcamento_total else None

    return OrcamentoRestante(
        orcamento_total_ads=orcamento_total,
        investimento_acumulado=investido,
        restante=restante,
        percentual_utilizado=percentual,
    )
