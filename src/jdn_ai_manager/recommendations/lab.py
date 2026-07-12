"""
Laboratorio de Publicos e Criativos — Etapa 7.7.

Reune tudo que o sistema ja calcula (DesempenhoPublico/DesempenhoCriativo,
vereditos, breakdowns) em uma camada de consultor de trafego: nota de
desempenho 0-100 por publico/criativo, classificacao automatica, sugestoes
de novos publicos para testar (SO com base no que ja existe/falta na conta —
nunca inventa um publico que nao exista), diagnostico automatico de
criativos (funcionando/piorando/fadiga), ranking de campanhas por varias
dimensoes, e um Plano Estrategico final.

*** Este modulo APENAS ANALISA E RECOMENDA. Nao executa nenhuma acao sobre
a Meta — toda sugestao de publico/criativo/campanha aqui e texto para o
usuario avaliar e criar manualmente. Somente leitura, como todo o resto do
sistema. ***
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL, Metricas
from jdn_ai_manager.recommendations.regras import FREQUENCIA_MAXIMA_PADRAO, GASTO_MINIMO_PARA_DESPERDICIO
from jdn_ai_manager.recommendations.vereditos import GASTO_MULTIPLICADOR_EXCLUIR, ROAS_PONTO_DE_EQUILIBRIO
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

CTR_MINIMO_PADRAO = 1.0
"""Usado como piso de CTR quando `ctr_minimo_aceitavel` nao esta configurado — mesmo padrao usado em `plano_acao.py`."""

# Pesos da nota de desempenho (soma 100). Quando a amostra de conversoes e
# insuficiente (< MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL), o componente de
# retorno (ROAS/CPA) e OMITIDO — nunca calculado com ruido — e os 35 pontos
# dele sao redistribuidos proporcionalmente entre CTR/Frequencia/Custo, para
# a nota continuar em escala 0-100 mesmo sem venda comprovada ainda.
PESO_CTR = 25
PESO_FREQUENCIA = 20
PESO_CUSTO = 20
PESO_RETORNO = 35


def calcular_nota_desempenho(
    m: Metricas, kpis_alvo: dict, cpm_medio_conta: float | None = None, freq_max: float | None = None
) -> tuple[int | None, dict]:
    """
    Nota de 0 a 100, calculada por 4 componentes transparentes:

    - CTR (25 pts): 0 em CTR=0%, cheio a partir de 2x o ctr_minimo_aceitavel.
    - Frequencia (20 pts): cheio ate metade do limite de saturacao, zero no limite.
    - Custo/CPM (20 pts): cheio se o CPM esta na media da conta ou abaixo, cai proporcionalmente acima.
    - Retorno/ROAS (35 pts): SO contado com >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL
      compras (amostra confiavel) — caso contrario, redistribuido nos outros 3.

    Retorna (None, {}) se nao houve gasto (nada para avaliar ainda).
    """
    if not m.gasto:
        return None, {}

    freq_max = freq_max or kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    ctr_min = kpis_alvo.get("ctr_minimo_aceitavel") or CTR_MINIMO_PADRAO

    pct_ctr = min(m.ctr / (ctr_min * 2), 1.0) if ctr_min else min(m.ctr / 2.0, 1.0)
    pontos_ctr = pct_ctr * PESO_CTR

    if m.frequencia <= freq_max * 0.5:
        pct_freq = 1.0
    elif m.frequencia >= freq_max:
        pct_freq = 0.0
    else:
        pct_freq = 1.0 - (m.frequencia - freq_max * 0.5) / (freq_max * 0.5)
    pontos_freq = pct_freq * PESO_FREQUENCIA

    if cpm_medio_conta:
        pct_custo = 1.0 if m.cpm <= cpm_medio_conta else max(0.0, 1.0 - (m.cpm - cpm_medio_conta) / cpm_medio_conta)
    else:
        pct_custo = 0.5
    pontos_custo = pct_custo * PESO_CUSTO

    amostra_suficiente = m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL
    pontos_retorno = None
    if amostra_suficiente:
        roas_min = kpis_alvo.get("roas_minimo_aceitavel") or ROAS_PONTO_DE_EQUILIBRIO
        if m.roas is not None and m.roas >= roas_min:
            pct_retorno = 1.0
        elif m.roas is not None and m.roas >= ROAS_PONTO_DE_EQUILIBRIO:
            pct_retorno = (m.roas - ROAS_PONTO_DE_EQUILIBRIO) / max(roas_min - ROAS_PONTO_DE_EQUILIBRIO, 0.01)
        else:
            pct_retorno = 0.0
        pontos_retorno = pct_retorno * PESO_RETORNO
        total = pontos_ctr + pontos_freq + pontos_custo + pontos_retorno
    else:
        soma_parcial = pontos_ctr + pontos_freq + pontos_custo
        total = soma_parcial / (PESO_CTR + PESO_FREQUENCIA + PESO_CUSTO) * 100

    nota = round(max(0.0, min(100.0, total)))
    componentes = {
        "ctr": round(pontos_ctr, 1), "frequencia": round(pontos_freq, 1), "custo": round(pontos_custo, 1),
        "retorno": round(pontos_retorno, 1) if pontos_retorno is not None else None,
        "amostra_suficiente": amostra_suficiente,
    }
    return nota, componentes


LABEL_PUBLICO = {
    "excelente": "🟢 Excelente", "bom": "🟢 Bom", "promissor": "🟡 Promissor",
    "atencao": "🟠 Atencao", "fraco": "🔴 Fraco", "insuficiente": "⚫ Dados insuficientes",
}
LABEL_CRIATIVO = {
    "excelente": "🏆 Excelente", "bom": "🟢 Bom", "atencao": "🟡 Atencao",
    "saturando": "🟠 Saturando", "fraco": "🔴 Fraco", "trocar": "💀 Trocar imediatamente",
    "insuficiente": "⚫ Dados insuficientes",
}


def _classificar_publico(nota: int | None) -> str:
    if nota is None:
        return "insuficiente"
    if nota >= 85:
        return "excelente"
    if nota >= 70:
        return "bom"
    if nota >= 55:
        return "promissor"
    if nota >= 40:
        return "atencao"
    return "fraco"


def _classificar_criativo(nota: int | None, m: Metricas, freq_max: float) -> str:
    if nota is None:
        return "insuficiente"
    if m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO * GASTO_MULTIPLICADOR_EXCLUIR:
        return "trocar"
    if m.frequencia >= freq_max:
        return "saturando"
    if nota >= 80:
        return "excelente"
    if nota >= 60:
        return "bom"
    if nota >= 45:
        return "atencao"
    return "fraco"


@dataclass
class VariacaoDiaria:
    """Comparacao simples ontem -> hoje para um publico/criativo — so calculada quando ha dado nos dois dias."""

    ctr_ontem: float | None = None
    ctr_hoje: float | None = None
    frequencia_ontem: float | None = None
    frequencia_hoje: float | None = None
    cpm_ontem: float | None = None
    cpm_hoje: float | None = None

    @property
    def tendencia(self) -> str:
        if self.ctr_ontem is None or self.ctr_hoje is None:
            return "Dados insuficientes (conta muito nova ou sem veiculacao ontem)"
        if self.ctr_hoje > self.ctr_ontem * 1.1:
            return "Melhorando (CTR subindo)"
        if self.ctr_hoje < self.ctr_ontem * 0.9:
            return "Piorando (CTR caindo)"
        return "Estavel"


@dataclass
class AnalisePublico:
    nome: str
    tipo: str
    campanhas: list[str]
    conjuntos: list[str]
    metricas: Metricas
    nota: int | None
    classificacao: str
    tendencia: str
    motivo: str


@dataclass
class AnaliseCriativo:
    nome: str
    campanha: str
    conjunto: str
    tipo: str
    url_preview: str | None
    tempo_uso_dias: int | None
    metricas: Metricas
    nota: int | None
    classificacao: str
    diagnostico: list[str]


def _resumo_metricas(m: Metricas) -> str:
    cpa_txt = formatar_moeda(m.cpa) if m.cpa is not None else "sem compra"
    roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita"
    return f"gasto {formatar_moeda(m.gasto)}, {m.conversoes} compra(s), CPA {cpa_txt}, ROAS {roas_txt}, CTR {formatar_percentual(m.ctr)}, freq {m.frequencia:.2f}"


def _motivo_publico(m: Metricas, classificacao: str, freq_max: float) -> str:
    if classificacao == "insuficiente":
        return "Sem gasto registrado ainda neste periodo — nada para avaliar."
    if m.frequencia >= freq_max:
        return f"Frequencia {m.frequencia:.2f} no limite ({freq_max:.1f}) — publico saturado, precisa de variacao de criativo ou ampliacao de alcance."
    if m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        if m.roas is not None and m.roas >= ROAS_PONTO_DE_EQUILIBRIO:
            return f"Retorno comprovado com amostra confiavel ({_resumo_metricas(m)})."
        return f"Amostra confiavel mas retorno abaixo do ponto de equilibrio ({_resumo_metricas(m)})."
    if m.conversoes > 0:
        return f"Sinal inicial positivo, mas amostra pequena para confiar ({_resumo_metricas(m)})."
    if m.ctr >= CTR_MINIMO_PADRAO * 1.5:
        return f"Engajamento acima da media, ainda sem conversao comprovada ({_resumo_metricas(m)})."
    return f"Sem sinal forte ainda ({_resumo_metricas(m)})."


def montar_analise_publicos(
    todos_publicos: list[DesempenhoPublico], kpis_alvo: dict, cpm_medio_conta: float | None = None,
    tendencias_por_adset: dict[str, VariacaoDiaria] | None = None,
) -> list[AnalisePublico]:
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    tendencias_por_adset = tendencias_por_adset or {}
    resultado = []
    for p in todos_publicos:
        nota, _ = calcular_nota_desempenho(p.metricas, kpis_alvo, cpm_medio_conta, freq_max)
        classificacao = _classificar_publico(nota)
        tipo = p.publico.tipo if p.publico and p.publico.tipo else "Personalizado"
        nome = p.publico.nome if p.publico else p.nome_conjunto
        variacao = tendencias_por_adset.get(p.adset_id, VariacaoDiaria())
        resultado.append(AnalisePublico(
            nome=nome, tipo=tipo, campanhas=[p.campanha_nome] if p.campanha_nome else [],
            conjuntos=[p.nome_conjunto], metricas=p.metricas, nota=nota, classificacao=classificacao,
            tendencia=variacao.tendencia, motivo=_motivo_publico(p.metricas, classificacao, freq_max),
        ))
    return resultado


def _diagnostico_criativo(m: Metricas, classificacao: str, freq_max: float, variacao: VariacaoDiaria) -> list[str]:
    linhas = []
    if classificacao == "insuficiente":
        return ["Sem gasto registrado ainda neste periodo."]

    if m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL and m.roas is not None and m.roas >= ROAS_PONTO_DE_EQUILIBRIO:
        linhas.append(f"Funcionando: {m.conversoes} compra(s) com ROAS {m.roas:.2f} — retorno comprovado com amostra confiavel.")
    elif m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO:
        linhas.append(f"Piorando: {formatar_moeda(m.gasto)} gastos sem nenhuma compra registrada ate agora.")

    if m.frequencia >= freq_max:
        linhas.append(f"Fadiga: frequencia {m.frequencia:.2f} ja no limite ({freq_max:.1f}) — mesma audiencia vendo repetidas vezes.")
    elif m.frequencia >= freq_max * 0.7:
        linhas.append(f"Fadiga proxima: frequencia {m.frequencia:.2f} se aproximando do limite ({freq_max:.1f}).")

    if variacao.ctr_ontem is not None and variacao.ctr_hoje is not None:
        if variacao.ctr_hoje < variacao.ctr_ontem * 0.85:
            linhas.append(f"CTR caiu de {formatar_percentual(variacao.ctr_ontem)} para {formatar_percentual(variacao.ctr_hoje)} de ontem para hoje.")
        elif variacao.ctr_hoje > variacao.ctr_ontem * 1.15:
            linhas.append(f"CTR subiu de {formatar_percentual(variacao.ctr_ontem)} para {formatar_percentual(variacao.ctr_hoje)} de ontem para hoje.")
    if variacao.cpm_ontem is not None and variacao.cpm_hoje is not None and variacao.cpm_hoje > variacao.cpm_ontem * 1.15:
        linhas.append(f"CPM aumentou de {formatar_moeda(variacao.cpm_ontem)} para {formatar_moeda(variacao.cpm_hoje)} de ontem para hoje — ficando mais caro alcancar a mesma pessoa.")
    if variacao.frequencia_ontem is not None and variacao.frequencia_hoje is not None and variacao.frequencia_hoje > variacao.frequencia_ontem * 1.2:
        linhas.append(f"Frequencia subiu rapido: {variacao.frequencia_ontem:.2f} para {variacao.frequencia_hoje:.2f} de ontem para hoje.")

    if not linhas:
        linhas.append(f"Sem sinal forte de melhora ou piora ainda ({_resumo_metricas(m)}).")
    return linhas


def montar_analise_criativos(
    todos_criativos: list[DesempenhoCriativo], kpis_alvo: dict, cpm_medio_conta: float | None = None,
    tendencias_por_ad: dict[str, VariacaoDiaria] | None = None, hoje: date | None = None,
) -> list[AnaliseCriativo]:
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    tendencias_por_ad = tendencias_por_ad or {}
    hoje = hoje or date.today()
    resultado = []
    for c in todos_criativos:
        nota, _ = calcular_nota_desempenho(c.metricas, kpis_alvo, cpm_medio_conta, freq_max)
        classificacao = _classificar_criativo(nota, c.metricas, freq_max)
        variacao = tendencias_por_ad.get(c.ad_id, VariacaoDiaria())
        nome = c.criativo.nome if c.criativo else c.nome_anuncio
        tipo = c.criativo.tipo if c.criativo else "DESCONHECIDO"
        url_preview = c.criativo.url_preview if c.criativo else None
        tempo_uso = (hoje - c.criado_em.date()).days if c.criado_em else None
        resultado.append(AnaliseCriativo(
            nome=nome, campanha=c.campanha_nome, conjunto=c.nome_anuncio, tipo=tipo, url_preview=url_preview,
            tempo_uso_dias=tempo_uso, metricas=c.metricas, nota=nota, classificacao=classificacao,
            diagnostico=_diagnostico_criativo(c.metricas, classificacao, freq_max, variacao),
        ))
    return resultado


# ----------------------------------------------------------------------
# Sugestao de novos publicos — SO com base no que existe/falta na conta
# ----------------------------------------------------------------------

@dataclass
class SugestaoPublico:
    nome: str
    motivo: str
    hipotese: str
    impacto_esperado: str
    risco: str
    prioridade: str  # "Alta" | "Media" | "Baixa"
    confianca: str  # "Alta" | "Media" | "Baixa"


def sugerir_novos_publicos(analises: list[AnalisePublico], metricas_gerais: Metricas | None) -> list[SugestaoPublico]:
    """
    Compara os TIPOS de publico ja existentes na conta (nunca inventa nomes
    de publico que nao existem) contra um catalogo de estrategias comuns de
    trafego pago, e sugere os gaps reais. Cada sugestao e sobre um TIPO de
    publico a criar, nao a afirmacao de que ele ja existe.
    """
    tipos_existentes = {a.tipo for a in analises}
    tem_lookalike = any("lookalike" in t.lower() for t in tipos_existentes)
    tem_remarketing = any("remarketing" in t.lower() or "personalizado" in t.lower() for t in tipos_existentes)
    tem_amplo = any("amplo" in t.lower() or "advantage" in t.lower() for t in tipos_existentes)

    sugestoes: list[SugestaoPublico] = []

    if not tem_lookalike:
        sugestoes.append(SugestaoPublico(
            "Lookalike 1% a partir da lista de remarketing existente",
            "A conta ainda nao tem nenhum publico Lookalike.",
            "Um lookalike 1% da base que ja demonstrou interesse tende a ter qualidade parecida com o publico de origem.",
            "Amplia o alcance sem perder muita relevancia — normalmente e o proximo passo natural apos remarketing.",
            "Precisa de volume minimo na base de origem (a Meta exige um tamanho minimo de audiencia-fonte) — confirme se ha base suficiente antes de criar.",
            "Alta", "Media",
        ))
    else:
        sugestoes.append(SugestaoPublico(
            "Lookalike 2% e 5% (expandir a partir do 1% ja existente)",
            "Ja existe um Lookalike na conta — testar percentuais maiores amplia alcance mantendo a logica de semelhanca.",
            "Lookalikes maiores (2-5%) tendem a ter volume maior com qualidade um pouco menor — bom para escalar depois que o 1% validar.",
            "Mais volume de alcance disponivel para escalar investimento sem saturar o publico atual.",
            "Qualidade geralmente cai um pouco a cada faixa percentual maior — acompanhar CPA de perto.",
            "Media", "Media",
        ))

    if not tem_remarketing:
        sugestoes.append(SugestaoPublico(
            "Remarketing de visitantes do site (todos os visitantes, ultimos 30 dias)",
            "Nao ha publico de remarketing baseado em visitas ao site configurado ainda.",
            "Quem ja visitou o site tem mais chance de compra que trafego frio.",
            "Custo por resultado tende a ser menor que em publicos frios.",
            "Depende do Pixel estar instalado e coletando volume — confirme trafego minimo antes de esperar resultado.",
            "Alta", "Alta",
        ))

    if metricas_gerais and metricas_gerais.view_content:
        sugestoes.append(SugestaoPublico(
            "Remarketing de quem viu a pagina (ViewContent) mas nao avancou",
            f"Ha {metricas_gerais.view_content} ViewContent registrados no periodo — base ja existe para esse publico.",
            "Quem viu a pagina mas nao avancou pode ter tido duvida de preco/oferta, nao falta de interesse — vale um lembrete.",
            "Recupera parte do trafego que ja demonstrou interesse mas nao converteu.",
            "Se a base for pequena, o alcance efetivo do anuncio fica limitado.",
            "Media", "Media",
        ))
    if metricas_gerais and metricas_gerais.add_to_cart:
        sugestoes.append(SugestaoPublico(
            "Remarketing de quem adicionou ao carrinho mas nao comprou (AddToCart)",
            f"Ha {metricas_gerais.add_to_cart} AddToCart registrados — sinal de intencao de compra alta, ainda sem publico dedicado.",
            "Carrinho abandonado costuma converter melhor que remarketing generico — a pessoa ja decidiu o ingresso, so nao finalizou.",
            "Costuma ser o publico de remarketing com melhor custo por resultado, por estar mais perto da compra.",
            "Volume pode ser pequeno no inicio — confirme tamanho da base antes de esperar volume de veiculacao.",
            "Alta", "Alta",
        ))
    if metricas_gerais and metricas_gerais.initiate_checkout:
        sugestoes.append(SugestaoPublico(
            "Remarketing de checkout iniciado e nao concluido (InitiateCheckout)",
            f"Ha {metricas_gerais.initiate_checkout} InitiateCheckout sem compra confirmada — o publico mais proximo da conversao que existe.",
            "Quem iniciou o checkout so nao finalizou por algum atrito (preco, forma de pagamento, duvida) — um lembrete direto tende a converter melhor que qualquer outro publico.",
            "Maior chance de custo por resultado baixo entre todas as sugestoes.",
            "Base normalmente pequena — nao espere volume de veiculacao alto.",
            "Alta", "Alta",
        ))

    if metricas_gerais and metricas_gerais.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        sugestoes.append(SugestaoPublico(
            "Publico de compradores (para excluir de campanhas de aquisicao ou criar lookalike de compradores)",
            f"Ja ha {metricas_gerais.conversoes} compras confirmadas — volume possivelmente suficiente para um publico baseado em compradores reais.",
            "Excluir compradores de campanhas de captacao evita desperdicio; um lookalike de compradores reais tende a superar um lookalike de remarketing generico.",
            "Reduz desperdicio de orcamento mostrando anuncio pra quem ja comprou, e melhora a qualidade de novos testes de lookalike.",
            "A Meta pode exigir mais eventos de compra do que o disponivel agora para criar uma audiencia estavel — confirme o tamanho minimo antes de criar.",
            "Media", "Media",
        ))
    else:
        n = metricas_gerais.conversoes if metricas_gerais else 0
        sugestoes.append(SugestaoPublico(
            "Publico de compradores — ainda nao disponivel",
            f"Apenas {n} compra(s) confirmada(s) ate agora — normalmente abaixo do minimo que a Meta exige para uma audiencia personalizada estavel de conversao.",
            "Nao aplicavel ainda.",
            "Nao aplicavel ainda.",
            "Criar a audiencia agora resultaria em um publico pequeno demais para veicular com volume.",
            "Baixa", "Baixa",
        ))

    if not tem_amplo:
        sugestoes.append(SugestaoPublico(
            "Publico Amplo / Advantage+ (sem segmentacao manual)",
            "Todos os publicos atuais usam segmentacao manual (interesses ou audiencias customizadas) — nenhum teste com segmentacao 100% automatica ainda.",
            "O algoritmo da Meta as vezes encontra combinacoes de publico que a segmentacao manual nao cobre, especialmente com volume de conversao.",
            "Pode reduzir CPA quando ha volume de conversao suficiente para o algoritmo aprender.",
            "Com pouco volume de conversao (caso atual da conta), o Advantage+ pode demorar mais para aprender que a segmentacao manual.",
            "Baixa" if not (metricas_gerais and metricas_gerais.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL) else "Media", "Baixa",
        ))

    sugestoes.append(SugestaoPublico(
        "Remarketing de engajamento com o Instagram (365 dias)",
        "Nenhum publico baseado em engajamento com o perfil do Instagram foi identificado na segmentacao atual.",
        "Quem curtiu/comentou/salvou posts do perfil tende a ter afinidade maior que trafego frio, mesmo sem ter visitado o site.",
        "Amplia o funil de remarketing alem de quem so visitou o site — mais alcance qualificado.",
        "Qualidade varia bastante dependendo do volume de engajamento organico da pagina.",
        "Baixa", "Baixa",
    ))

    if analises:
        publicos_frios_caros = [a for a in analises if "amplo" not in a.tipo.lower() and "lookalike" not in a.tipo.lower() and a.classificacao in ("fraco", "atencao") and a.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO]
        if publicos_frios_caros:
            nomes = ", ".join(a.nome for a in publicos_frios_caros[:3])
            sugestoes.append(SugestaoPublico(
                f"Exclusao recomendada: excluir de novos testes os interesses de baixo desempenho ({nomes})",
                f"Esses publicos ja gastaram o suficiente ({', '.join(formatar_moeda(a.metricas.gasto) for a in publicos_frios_caros[:3])}) sem sinal forte.",
                "Repetir a mesma segmentacao em novos conjuntos tende a repetir o mesmo resultado fraco.",
                "Evita desperdicar orcamento repetindo uma segmentacao que ja provou ser fraca.",
                "Se a amostra ainda for pequena, pode ser cedo demais para descartar de vez — considere so reduzir prioridade.",
                "Media", "Media",
            ))

    return sugestoes


# ----------------------------------------------------------------------
# Proximos testes recomendados
# ----------------------------------------------------------------------

_ORCAMENTO_INICIAL_PADRAO = "R$30 a R$50 por dia"
_TEMPO_MINIMO_PADRAO = "5 a 7 dias corridos, ou ate acumular pelo menos 1.000 impressoes — o que vier depois"
_INDICADORES_PADRAO = ["CTR", "CPM", "Frequencia"]
_INDICADORES_COM_CONVERSAO = ["CTR", "CPM", "CPA (quando houver 3+ compras)", "ROAS (quando houver 3+ compras)"]
_QUANDO_ENCERRAR_PADRAO = "Se nao gerar nenhuma melhora de CTR/CPM apos o orcamento e tempo minimos, encerrar e testar outra variacao."
_CRITERIOS_ESCALAR_PADRAO = "CTR acima da media da conta E pelo menos 3 compras confirmadas com ROAS acima da meta — so entao aumentar orcamento."


@dataclass
class SugestaoTeste:
    categoria: str  # "Publico" | "Criativo" | "Copy" | "Formato" | "Gancho" | "CTA" | "Posicionamento" | "Segmentacao"
    titulo: str
    objetivo: str
    hipotese: str
    resultado_esperado: str
    impacto_esperado: str
    prioridade: str
    confianca: str
    publico_sugerido: str = ""
    interesses_sugeridos: list[str] = field(default_factory=list)
    orcamento_inicial_recomendado: str = _ORCAMENTO_INICIAL_PADRAO
    tempo_minimo_teste: str = _TEMPO_MINIMO_PADRAO
    indicadores_avaliacao: list[str] = field(default_factory=lambda: list(_INDICADORES_PADRAO))
    quando_encerrar: str = _QUANDO_ENCERRAR_PADRAO
    criterios_escalar: str = _CRITERIOS_ESCALAR_PADRAO


def gerar_proximos_testes(
    analises_publicos: list[AnalisePublico], analises_criativos: list[AnaliseCriativo],
    gargalo_funil: str, melhor_posicionamento: str | None = None, pior_posicionamento: str | None = None,
) -> list[SugestaoTeste]:
    testes: list[SugestaoTeste] = []

    saturados = [a for a in analises_criativos if a.classificacao == "saturando"]
    if saturados:
        nomes = ", ".join(a.nome for a in saturados[:3])
        testes.append(SugestaoTeste(
            "Criativo", f"Produzir variacao dos criativos saturados ({nomes})",
            "Repor criativos com frequencia no limite antes que o desempenho caia mais.",
            "Mesma audiencia ja viu esses criativos repetidas vezes — um formato novo recupera atencao.",
            "CTR volta a subir e CPM tende a cair com a novidade.",
            "Evita queda de desempenho que ja esta a caminho.",
            "Alta", "Alta",
        ))

    fracos = [a for a in analises_criativos if a.classificacao in ("fraco", "trocar")]
    if fracos:
        testes.append(SugestaoTeste(
            "Formato", "Testar um formato diferente do que ja esta em uso (ex.: trocar imagem estatica por video curto, ou vice-versa)",
            "Os criativos de pior desempenho podem estar no formato errado para essa audiencia, nao so com copy ruim.",
            "Formatos diferentes engajam publicos diferentes — vale variar antes de descartar a segmentacao.",
            "Identifica se o problema e o formato ou a mensagem.",
            "Reduz o risco de descartar um bom publico por causa de um criativo ruim.",
            "Media", "Media",
        ))

    testes.append(SugestaoTeste(
        "Gancho", "Testar 2-3 ganchos diferentes nos primeiros segundos dos videos (pergunta, estatistica de vendas, urgencia de lote)",
        "Prender atencao nos primeiros 2-3 segundos e o que mais impacta retencao de video.",
        "Ganchos diferentes retem publicos diferentes — sem teste A/B nao da pra saber qual funciona melhor para este publico.",
        "Aumento na retencao de video (p25/p50) e possivelmente no CTR.",
        "Retencao de video maior tende a reduzir CPM (a Meta entrega mais barato para conteudo que prende atencao).",
        "Media", "Media",
    ))

    testes.append(SugestaoTeste(
        "CTA", "Testar CTAs diferentes (Comprar agora / Garanta seu ingresso / Ultimas unidades do lote)",
        "O CTA atual pode nao estar criando urgencia suficiente para conversao.",
        "CTAs com urgencia de lote tendem a converter melhor para eventos com lotes por tempo/quantidade limitada.",
        "Aumento na taxa de clique-para-pagina ou pagina-para-carrinho.",
        "CTA e um dos elementos mais baratos de testar e pode destravar conversao sem gastar mais.",
        "Media", "Media",
    ))

    if "carrinho" in gargalo_funil.lower() or "addtocart" in gargalo_funil.lower():
        testes.append(SugestaoTeste(
            "Copy", "Testar copy explicando o preco/lote de forma mais clara antes do clique (evitar 'susto' de preco na pagina)",
            f"O gargalo do funil identificado e '{gargalo_funil}' — o problema esta em quem chega na pagina mas nao avanca, nao no anuncio.",
            "Se a copy do anuncio nao prepara para o preco, o usuario abandona ao ver o valor na pagina.",
            "Mais pessoas avancando de visualizar a pagina para adicionar ao carrinho.",
            "Ataca diretamente o maior ponto de perda do funil atual.",
            "Alta", "Media",
        ))

    if melhor_posicionamento and pior_posicionamento and melhor_posicionamento != pior_posicionamento:
        testes.append(SugestaoTeste(
            "Posicionamento", f"Concentrar mais verba em '{melhor_posicionamento}' e reduzir/testar variacao em '{pior_posicionamento}'",
            "Posicionamentos diferentes tem CTR bem diferentes na conta atual.",
            f"'{melhor_posicionamento}' ja mostra engajamento melhor que '{pior_posicionamento}' com os dados disponiveis.",
            "Melhora do CTR medio da conta e possivel reducao de CPM.",
            "Realoca verba para onde ja ha sinal, sem custo adicional.",
            "Media", "Media",
        ))

    if analises_publicos:
        piores_publicos = [a for a in analises_publicos if a.classificacao == "fraco"]
        if piores_publicos:
            testes.append(SugestaoTeste(
                "Segmentacao", f"Testar uma segmentacao mais estreita (idade/interesse) a partir do publico '{piores_publicos[0].nome}'",
                "Publico atual com desempenho fraco pode estar amplo demais, diluindo a verba entre perfis muito diferentes.",
                "Uma segmentacao mais estreita pode concentrar verba em quem converte melhor dentro desse publico.",
                "CPA menor dentro do mesmo orcamento, mesmo com alcance reduzido.",
                "Reduz desperdicio dentro de um publico que ja provou ser fraco do jeito atual.",
                "Baixa", "Baixa",
                publico_sugerido=f"Segmentacao mais estreita de '{piores_publicos[0].nome}' (faixa etaria + 1-2 interesses especificos)",
                interesses_sugeridos=["Ver 'Ideias de Publicos para Testar' para interesses confirmados na Meta"],
                indicadores_avaliacao=list(_INDICADORES_COM_CONVERSAO),
            ))

    return testes


# ----------------------------------------------------------------------
# Ranking de campanhas
# ----------------------------------------------------------------------

@dataclass
class ItemRankingCampanha:
    nome: str
    valor: float
    formatado: str


@dataclass
class RankingCampanhas:
    mais_gastam: list[ItemRankingCampanha] = field(default_factory=list)
    menos_gastam: list[ItemRankingCampanha] = field(default_factory=list)
    maior_ctr: list[ItemRankingCampanha] = field(default_factory=list)
    menor_ctr: list[ItemRankingCampanha] = field(default_factory=list)
    melhor_cpm: list[ItemRankingCampanha] = field(default_factory=list)
    pior_cpm: list[ItemRankingCampanha] = field(default_factory=list)
    maior_frequencia: list[ItemRankingCampanha] = field(default_factory=list)
    menor_frequencia: list[ItemRankingCampanha] = field(default_factory=list)
    maior_cpa: list[ItemRankingCampanha] = field(default_factory=list)
    menor_cpa: list[ItemRankingCampanha] = field(default_factory=list)
    mais_avancam_funil: list[ItemRankingCampanha] = field(default_factory=list)
    maior_desperdicio: list[ItemRankingCampanha] = field(default_factory=list)


@dataclass
class DiagnosticoCampanha:
    nome: str
    funcionando: str
    errado: str
    melhorar: str
    testar: str
    escalar: str
    reduzir: str
    pausar: str


def montar_ranking_campanhas(campanhas: list[DesempenhoCampanha], limite: int = 3) -> RankingCampanhas:
    def _top(chave, reverso, formatador, filtro=lambda c: True):
        candidatos = [c for c in campanhas if filtro(c)]
        ordenados = sorted(candidatos, key=chave, reverse=reverso)[:limite]
        return [ItemRankingCampanha(c.nome, chave(c), formatador(chave(c))) for c in ordenados]

    com_gasto = lambda c: c.metricas.gasto > 0
    com_cpa = lambda c: c.metricas.cpa is not None

    return RankingCampanhas(
        mais_gastam=_top(lambda c: c.metricas.gasto, True, formatar_moeda),
        menos_gastam=_top(lambda c: c.metricas.gasto, False, formatar_moeda, com_gasto),
        maior_ctr=_top(lambda c: c.metricas.ctr, True, formatar_percentual, com_gasto),
        menor_ctr=_top(lambda c: c.metricas.ctr, False, formatar_percentual, com_gasto),
        melhor_cpm=_top(lambda c: c.metricas.cpm, False, formatar_moeda, com_gasto),
        pior_cpm=_top(lambda c: c.metricas.cpm, True, formatar_moeda, com_gasto),
        maior_frequencia=_top(lambda c: c.metricas.frequencia, True, lambda v: f"{v:.2f}", com_gasto),
        menor_frequencia=_top(lambda c: c.metricas.frequencia, False, lambda v: f"{v:.2f}", com_gasto),
        maior_cpa=_top(lambda c: c.metricas.cpa, True, formatar_moeda, com_cpa),
        menor_cpa=_top(lambda c: c.metricas.cpa, False, formatar_moeda, com_cpa),
        mais_avancam_funil=_top(lambda c: c.metricas.taxa_clique_para_pagina or 0.0, True, formatar_percentual, lambda c: c.metricas.cliques > 0),
        maior_desperdicio=_top(lambda c: c.metricas.gasto, True, formatar_moeda, lambda c: c.metricas.conversoes == 0 and c.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO),
    )


def diagnosticar_campanha(c: DesempenhoCampanha, veredito_motivo: str | None, kpis_alvo: dict | None = None) -> DiagnosticoCampanha:
    """
    `kpis_alvo` (config_evento.json) e opcional: quando ausente, usa os
    padroes globais (CTR_MINIMO_PADRAO/FREQUENCIA_MAXIMA_PADRAO) — mas quando
    fornecido, respeita `ctr_minimo_aceitavel`/`frequencia_maxima_aceitavel`
    configurados pelo usuario, como o resto deste modulo ja faz.
    """
    m = c.metricas
    kpis_alvo = kpis_alvo or {}
    ctr_min = kpis_alvo.get("ctr_minimo_aceitavel") or CTR_MINIMO_PADRAO
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    funcionando = f"CTR {formatar_percentual(m.ctr)}" + (f", ROAS {m.roas:.2f}" if m.roas is not None else "") if m.gasto > 0 else "Sem dados ainda."
    if m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO:
        errado = f"{formatar_moeda(m.gasto)} gastos sem nenhuma compra registrada."
    elif m.roas is not None and m.roas < ROAS_PONTO_DE_EQUILIBRIO:
        errado = f"ROAS {m.roas:.2f} abaixo do ponto de equilibrio — gastando mais do que retorna."
    else:
        errado = "Nada critico identificado."
    melhorar = "Revisar segmentacao/criativo" if m.ctr < ctr_min else "Manter e monitorar"
    testar = "Nova variacao de criativo" if m.frequencia >= freq_max * 0.7 else "Aguardar mais dados"
    escalar = "Sim, com cautela" if (m.roas is not None and m.roas >= ROAS_PONTO_DE_EQUILIBRIO and m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL) else "Ainda nao"
    reduzir = "Sim" if (m.roas is not None and m.roas < ROAS_PONTO_DE_EQUILIBRIO and m.conversoes > 0) else "Nao necessario agora"
    pausar = "Sim" if (m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO * GASTO_MULTIPLICADOR_EXCLUIR) else "Nao"
    return DiagnosticoCampanha(c.nome, funcionando, errado, melhorar, testar, escalar, reduzir, pausar)


# ----------------------------------------------------------------------
# Plano Estrategico
# ----------------------------------------------------------------------

@dataclass
class PlanoEstrategico:
    fazer_hoje: list[str] = field(default_factory=list)
    fazer_semana: list[str] = field(default_factory=list)
    proximos_testes: list[str] = field(default_factory=list)
    evitar: list[str] = field(default_factory=list)
    investir_mais: list[str] = field(default_factory=list)
    cortar: list[str] = field(default_factory=list)


def montar_plano_estrategico(
    campanhas: list[DesempenhoCampanha], analises_publicos: list[AnalisePublico],
    analises_criativos: list[AnaliseCriativo], testes: list[SugestaoTeste],
) -> PlanoEstrategico:
    plano = PlanoEstrategico()

    desperdicio = [c for c in campanhas if c.metricas.conversoes == 0 and c.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO * GASTO_MULTIPLICADOR_EXCLUIR]
    for c in desperdicio:
        plano.fazer_hoje.append(f"Pausar '{c.nome}' — {formatar_moeda(c.metricas.gasto)} gastos sem nenhuma compra.")

    saturados_criativo = [a for a in analises_criativos if a.classificacao == "saturando"]
    for a in saturados_criativo[:3]:
        plano.fazer_hoje.append(f"Criar variacao do criativo '{a.nome}' — frequencia ja no limite.")

    if not plano.fazer_hoje:
        plano.fazer_hoje.append("Nenhuma acao critica identificada hoje — manter o monitoramento.")

    reduzir = [c for c in campanhas if c.metricas.roas is not None and c.metricas.roas < ROAS_PONTO_DE_EQUILIBRIO and c.metricas.conversoes > 0]
    for c in reduzir:
        plano.fazer_semana.append(f"Reduzir orcamento de '{c.nome}' — ROAS {c.metricas.roas:.2f} abaixo do ponto de equilibrio.")
    publicos_atencao = [a for a in analises_publicos if a.classificacao == "atencao"]
    for a in publicos_atencao[:3]:
        plano.fazer_semana.append(f"Revisar segmentacao do publico '{a.nome}' — {a.motivo}")
    if not plano.fazer_semana:
        plano.fazer_semana.append("Nenhuma acao de media prioridade pendente — reavaliar em alguns dias com mais dados.")

    for t in testes[:6]:
        plano.proximos_testes.append(f"[{t.categoria}] {t.titulo} (prioridade {t.prioridade}, confianca {t.confianca}) — {t.objetivo}")

    fracos = [a for a in analises_criativos if a.classificacao == "trocar"]
    for a in fracos[:3]:
        plano.evitar.append(f"Nao repetir o formato/segmentacao do criativo '{a.nome}' sem alteracao — ja provou ser fraco.")
    if not plano.evitar:
        plano.evitar.append("Nenhum padrao especifico a evitar identificado ainda — poucos dados para generalizar.")

    escalar = [c for c in campanhas if c.metricas.roas is not None and c.metricas.roas >= ROAS_PONTO_DE_EQUILIBRIO and c.metricas.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL]
    for c in escalar:
        plano.investir_mais.append(f"'{c.nome}' — ROAS {c.metricas.roas:.2f} com {c.metricas.conversoes} compra(s) confirmada(s), retorno comprovado.")
    if not plano.investir_mais:
        plano.investir_mais.append("Nenhuma campanha com retorno comprovado (amostra suficiente) para escalar com confianca ainda.")

    for c in desperdicio:
        plano.cortar.append(f"'{c.nome}' — {formatar_moeda(c.metricas.gasto)} sem retorno, cortar ou pausar.")
    # Nomes ja adicionados a `cortar`, extraidos diretamente dos objetos (nao
    # reparseando o texto ja formatado com `.split("'")[1]`) — o parsing por
    # posicao de aspas quebrava silenciosamente para campanhas cujo nome
    # contivesse um apostrofo (ex.: "Samba d'Elas").
    nomes_ja_em_cortar = {c.nome for c in desperdicio}
    for c in reduzir:
        if c.nome not in nomes_ja_em_cortar:
            plano.cortar.append(f"'{c.nome}' — ROAS abaixo do ponto de equilibrio, reduzir orcamento.")
            nomes_ja_em_cortar.add(c.nome)
    if not plano.cortar:
        plano.cortar.append("Nenhum corte necessario com os dados atuais.")

    return plano
