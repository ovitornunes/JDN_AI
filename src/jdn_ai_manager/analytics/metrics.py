"""
Calculo de metricas de desempenho (CTR, CPC, CPM, CPA, ROAS, frequencia,
funil de conversao).

Todas as funcoes/classes aqui sao puras: recebem `InsightRecord` (ja obtidos
via `jdn_ai_manager.integrations.meta_ads.insights`) e derivam metricas.
Nenhuma chamada de rede acontece neste modulo.

*** REGRA CRITICA: ROAS e "conversoes" (CPA) SO existem quando ha receita/
compra CONFIRMADA (evento Purchase, via `TIPOS_ACAO_VENDA` = somente
"purchase") — nunca a partir de InitiateCheckout/AddToCart/ViewContent, que
sao sinais de funil, nao venda. Por isso `roas` e `cpa` retornam `None`
(nao 0.0) quando nao ha receita/conversao confirmada: 0.0 afirmaria "ROAS
zero comprovado", quando a verdade e "sem dado de venda disponivel" — essas
sao coisas diferentes e a diferenca importa para nao gerar decisoes erradas. ***

Este e o modulo central da missao do sistema como Gestor IA de Trafego:
reduzir CPA e aumentar ROAS dependem de calcular essas metricas de forma
correta e consistente em todos os analisadores (campanhas, publicos, criativos).
"""

from __future__ import annotations

from pydantic import BaseModel

from jdn_ai_manager.integrations.meta_ads.insights import TIPOS_ACAO_VENDA, InsightRecord

MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL = 3
"""
Abaixo deste numero de compras (Purchase), o CPA/ROAS calculado e
estatisticamente ruidoso demais (1-2 compras podem ser sorte/azar, nao um
padrao) para basear decisoes de escalar orcamento, reduzir orcamento ou
duplicar um ativo. Modulos de decisao (`recommendations/vereditos.py`,
`recommendations/director.py`, `analytics/campaign_analyzer.py`) tratam
`0 < conversoes < MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL` como "amostra
insuficiente" — nem sinal positivo nem negativo, so um pedido para aguardar
mais dados. Zero conversoes com gasto relevante continua sendo um sinal
valido (nao e "baseado em uma unica compra", e a ausencia completa dela).
"""


class Metricas(BaseModel):
    """Metricas agregadas de um periodo, para uma campanha/conjunto/anuncio."""

    impressoes: int = 0
    cliques: int = 0
    gasto: float = 0.0
    conversoes: int = 0
    receita: float = 0.0
    alcance: int = 0
    frequencia: float = 0.0

    # Sinais de funil (NAO sao venda) — usados quando o evento Purchase nao
    # esta disponivel/confiavel, para medir progresso sem afirmar receita.
    view_content: int = 0
    add_to_cart: int = 0
    initiate_checkout: int = 0

    @property
    def ctr(self) -> float:
        """Click-through rate, em percentual."""
        return (self.cliques / self.impressoes * 100) if self.impressoes else 0.0

    @property
    def cpc(self) -> float:
        """Custo por clique."""
        return (self.gasto / self.cliques) if self.cliques else 0.0

    @property
    def cpm(self) -> float:
        """Custo por mil impressoes."""
        return (self.gasto / self.impressoes * 1000) if self.impressoes else 0.0

    @property
    def cpa(self) -> float | None:
        """Custo por conversao (compra confirmada). None quando nao houve conversao — CPA indefinido, nao zero."""
        return (self.gasto / self.conversoes) if self.conversoes else None

    @property
    def roas(self) -> float | None:
        """
        Retorno sobre investimento em anuncios (receita / gasto). None quando
        nao houve gasto OU nao ha receita CONFIRMADA (Purchase) — nunca 0.0
        so porque ainda nao houve venda, para nao passar a falsa impressao
        de "ja sabemos que o ROAS e zero".
        """
        if not self.gasto or not self.receita:
            return None
        return self.receita / self.gasto

    @property
    def custo_por_view_content(self) -> float | None:
        """Custo por ViewContent (sinal de topo de funil). None se nao houve nenhum."""
        return (self.gasto / self.view_content) if self.view_content else None

    @property
    def custo_por_add_to_cart(self) -> float | None:
        """Custo por AddToCart (sinal de meio de funil). None se nao houve nenhum."""
        return (self.gasto / self.add_to_cart) if self.add_to_cart else None

    @property
    def custo_por_initiate_checkout(self) -> float | None:
        """Custo por InitiateCheckout (sinal de fundo de funil — NUNCA venda). None se nao houve nenhum."""
        return (self.gasto / self.initiate_checkout) if self.initiate_checkout else None

    @property
    def taxa_clique_para_pagina(self) -> float | None:
        """% de cliques que resultaram em ViewContent (chegaram na pagina). None sem cliques."""
        return (self.view_content / self.cliques * 100) if self.cliques else None

    @property
    def taxa_pagina_para_carrinho(self) -> float | None:
        """% de ViewContent que evoluiram para AddToCart. None sem ViewContent."""
        return (self.add_to_cart / self.view_content * 100) if self.view_content else None

    @property
    def taxa_carrinho_para_checkout(self) -> float | None:
        """% de AddToCart que evoluiram para InitiateCheckout. None sem AddToCart."""
        return (self.initiate_checkout / self.add_to_cart * 100) if self.add_to_cart else None


def agregar(insights: list[InsightRecord], tipos_acao_venda: tuple[str, ...] = TIPOS_ACAO_VENDA) -> Metricas:
    """
    Soma uma lista de `InsightRecord` (ex.: varios dias do mesmo objeto) em um
    unico `Metricas` consolidado.

    Atencao: `alcance` (reach) NAO e uma metrica estritamente aditiva entre
    dias — o mesmo usuario pode ser alcancado em mais de um dia. Somar reach
    diario superestima o alcance unico real do periodo. Por isso, para
    analises sensiveis a frequencia/alcance, prefira buscar insights sem
    `time_increment` (um unico registro agregado pela propria Meta para o
    periodo inteiro) em vez de quebrar por dia.
    """
    impressoes = sum(i.impressions for i in insights)
    cliques = sum(i.clicks for i in insights)
    gasto = sum(i.spend for i in insights)
    alcance = sum(i.reach for i in insights)
    conversoes = sum(i.total_conversoes(tipos_acao_venda) for i in insights)
    receita = sum(i.total_receita(tipos_acao_venda) for i in insights)
    frequencia = (impressoes / alcance) if alcance else 0.0
    view_content = sum(i.total_view_content() for i in insights)
    add_to_cart = sum(i.total_add_to_cart() for i in insights)
    initiate_checkout = sum(i.total_initiate_checkout() for i in insights)

    return Metricas(
        impressoes=impressoes,
        cliques=cliques,
        gasto=gasto,
        conversoes=conversoes,
        receita=receita,
        alcance=alcance,
        frequencia=frequencia,
        view_content=view_content,
        add_to_cart=add_to_cart,
        initiate_checkout=initiate_checkout,
    )
