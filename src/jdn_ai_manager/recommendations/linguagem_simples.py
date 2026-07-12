"""
Traducao de metricas tecnicas para linguagem simples — Etapa 8 (JDN AI Manager 2.0).

O usuario nao precisa entender Meta Ads. Em vez de "CTR 1,4%", o sistema diz
"Poucas pessoas estao clicando. Seu anuncio provavelmente nao esta chamando
atencao." Cada funcao aqui recebe o numero JA CALCULADO por outro modulo
(nunca recalcula nada) e devolve uma frase pronta — sempre junto do numero
real entre parenteses, nunca escondendo o dado por tras da interpretacao.

*** So traduz para linguagem simples. Nao toma nenhuma decisao nova nem
calcula nada que os outros modulos (`analytics`, `recommendations.lab`,
`recommendations.vereditos`) ja nao tenham calculado. ***
"""

from __future__ import annotations

from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL
from jdn_ai_manager.recommendations.regras import GASTO_MINIMO_PARA_DESPERDICIO
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual


def interpretar_ctr(ctr: float, ctr_min: float = 1.0) -> str:
    if ctr <= 0:
        return f"Ninguem esta clicando no anuncio ainda ({formatar_percentual(ctr)})."
    if ctr < ctr_min * 0.5:
        return f"Poucas pessoas estao clicando ({formatar_percentual(ctr)}). Seu anuncio provavelmente nao esta chamando atencao."
    if ctr < ctr_min:
        return f"O clique esta um pouco abaixo do esperado ({formatar_percentual(ctr)})."
    if ctr < ctr_min * 2:
        return f"Boa quantidade de gente clicando ({formatar_percentual(ctr)})."
    return f"Muita gente esta clicando no anuncio ({formatar_percentual(ctr)}) — sinal forte de que ele chama atencao."


def interpretar_cpm(cpm: float, cpm_medio: float | None = None) -> str:
    if cpm_medio and cpm > cpm_medio * 1.3:
        return f"O Meta esta cobrando caro para mostrar seus anuncios ({formatar_moeda(cpm)} a cada mil pessoas). Isso pode indicar publico pequeno ou criativo saturado."
    if cpm_medio and cpm < cpm_medio * 0.8:
        return f"O Meta esta cobrando barato para mostrar seus anuncios ({formatar_moeda(cpm)} a cada mil pessoas) — bom momento para investir mais aqui."
    return f"O custo para mostrar seu anuncio para mil pessoas esta em {formatar_moeda(cpm)}, dentro do esperado."


def interpretar_cpa(cpa: float | None, cpa_max: float | None = None) -> str:
    if cpa is None:
        return "Ainda nao houve nenhuma venda para calcular quanto custa cada uma."
    texto = f"Cada venda esta custando {formatar_moeda(cpa)}."
    if cpa_max:
        if cpa <= cpa_max:
            return texto + " Ainda esta dentro da meta."
        return texto + f" Isso esta acima do que planejamos pagar por venda ({formatar_moeda(cpa_max)})."
    return texto


def interpretar_roas(roas: float | None, roas_min: float | None = None) -> str:
    if roas is None:
        return "Ainda nao ha receita confirmada suficiente para calcular o retorno do investimento."
    roas_br = f"{roas:.2f}".replace(".", ",")
    texto = f"Cada R$1 investido retornou R${roas_br}."
    if roas < 1.0:
        return texto + " Isso significa prejuizo — voce esta gastando mais do que recebendo de volta."
    if roas_min and roas < roas_min:
        return texto + f" Abaixo da meta de retorno ({roas_min:.2f})."
    return texto + " Um bom retorno."


def interpretar_frequencia(freq: float, freq_max: float = 3.0) -> str:
    if freq >= freq_max:
        return f"As mesmas pessoas ja viram esse anuncio muitas vezes ({freq:.1f} vezes, em media). Isso cansa o publico e derruba o resultado — hora de trocar o criativo ou ampliar quem ve o anuncio."
    if freq >= freq_max * 0.7:
        return f"O publico esta comecando a ver o anuncio repetidas vezes ({freq:.1f} vezes, em media) — vale ficar de olho."
    return f"O publico ainda nao esta cansado do anuncio ({freq:.1f} vezes, em media)."


def interpretar_gasto_vs_resultado(gasto: float, conversoes: int) -> str:
    if conversoes == 0 and gasto > 0:
        return f"Ja foram gastos {formatar_moeda(gasto)} aqui sem nenhuma venda confirmada."
    return f"{formatar_moeda(gasto)} investidos, {conversoes} venda(s) confirmada(s)."


def resumo_ia_campanha(nome: str, ctr: float, cpa: float | None, roas: float | None, frequencia: float, conversoes: int, gasto: float, kpis_alvo: dict, freq_max: float = 3.0) -> str:
    """Paragrafo em linguagem simples combinando os sinais de uma campanha — usado na Central de Campanhas."""
    cpa_max = kpis_alvo.get("cpa_maximo_aceitavel") or None
    roas_min = kpis_alvo.get("roas_minimo_aceitavel") or None
    ctr_min = kpis_alvo.get("ctr_minimo_aceitavel") or 1.0

    if gasto == 0:
        return "Essa campanha ainda nao gastou nada neste periodo — sem dados suficientes para avaliar."

    if conversoes == 0 and gasto >= GASTO_MINIMO_PARA_DESPERDICIO:
        return f"Essa campanha esta desperdicando orcamento — {formatar_moeda(gasto)} gastos sem nenhuma venda confirmada. " + (
            "O publico pode ter saturado. Troque o criativo antes de continuar investindo." if frequencia >= freq_max
            else "Vale revisar o criativo e a segmentacao antes de continuar investindo."
        )

    bate_cpa = cpa_max is None or (cpa is not None and cpa <= cpa_max)
    bate_roas = roas_min is None or (roas is not None and roas >= roas_min)

    if bate_cpa and bate_roas and conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        base = "Essa campanha continua excelente. "
        if ctr >= ctr_min:
            base += "O CTR esta bom. "
        if frequencia < freq_max * 0.7:
            base += "Ainda ha espaco para escalar."
        else:
            base += "Mas a frequencia esta subindo — considere criar uma variacao antes de aumentar muito o orcamento."
        return base

    if frequencia >= freq_max:
        return "O publico dessa campanha saturou (frequencia alta). Troque o criativo antes de aumentar investimento."

    if conversoes > 0 and conversoes < MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        return f"Essa campanha ja teve {conversoes} venda(s), mas ainda e cedo para confiar no custo por venda — aguarde mais alguns dias antes de decidir escalar ou reduzir."

    return "Essa campanha ainda esta em fase de aprendizado — continue monitorando antes de tomar uma decisao maior."
