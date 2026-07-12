"""
Diretor de Marketing IA — Etapa 7.

Sintetiza tudo que o sistema ja calculou (analytics, previsao, vendas) em
DECISOES diarias completas, respondendo as perguntas fixas que guiam a
operacao do evento: onde investir, o que aumentar/diminuir/desligar, qual
publico/criativo priorizar, onde ha desperdicio, se a meta sera atingida e
quais riscos existem.

Regras inegociaveis deste modulo:
- NUNCA responde so com numeros. Toda `Decisao` sempre preenche as sete
  secoes (diagnostico, evidencias, hipoteses, plano de acao, prioridade,
  impacto esperado, grau de confianca) — mesmo quando o dado disponivel e
  insuficiente, caso em que a decisao explica o que falta e como resolver,
  em vez de inventar numeros ou omitir a secao.
- NUNCA executa nenhuma acao sobre a Meta. Este modulo so LE dados ja
  calculados por `analytics`/`prediction`/`sales` — toda sugestao no plano
  de acao e uma RECOMENDACAO para o usuario executar manualmente.
- Toda estimativa numerica (%, prazos) e uma heuristica transparente, nunca
  apresentada como certeza — por isso o campo `confianca` existe em toda
  decisao.
"""

from __future__ import annotations

from datetime import date

from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL, Metricas
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao
from jdn_ai_manager.prediction.lotes import StatusLote
from jdn_ai_manager.recommendations.models import Confianca, Decisao, Prioridade, RelatorioDiario
from jdn_ai_manager.recommendations.regras import GASTO_MINIMO_PARA_DESPERDICIO, severidade_perdedora
from jdn_ai_manager.recommendations.vereditos import gerar_todos_vereditos
from jdn_ai_manager.sales.sales_tracker import SalesTracker
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

# Reexportadas para nao quebrar codigo/imports existentes que buscavam estes
# nomes em `director` (agora vivem em `recommendations/regras.py`).
__all__ = ["DiretorMarketingIA", "GASTO_MINIMO_PARA_DESPERDICIO", "severidade_perdedora"]

# Heuristicas explicitas (documentadas aqui para nao ficarem "magicas" no meio do codigo):
PERCENTUAL_AUMENTO_SUGERIDO = 0.20
PERCENTUAL_ESCALA_SUGERIDO = 0.50
PERCENTUAL_REDUCAO_SUGERIDO = 0.30


def _fmt_cpa(m: Metricas) -> str:
    return formatar_moeda(m.cpa) if m.cpa is not None else "sem conversao registrada"


def _fmt_roas(m: Metricas) -> str:
    return f"{m.roas:.2f}" if m.roas is not None else "sem receita registrada"


def _retorno_comprovado(m: Metricas) -> bool:
    """
    True somente com compras suficientes (>= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL)
    para confiar no CPA/ROAS. Uma unica compra nao e "retorno comprovado" —
    e ruido estatistico ate acumular mais volume.
    """
    return m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL


def _motivo_amostra(m: Metricas) -> str:
    """Frase explicando por que o retorno ainda nao e confiavel (0 compras vs. amostra insuficiente)."""
    if m.conversoes == 0:
        return "nenhuma conversao registrada no periodo"
    return f"apenas {m.conversoes} compra(s) registrada(s) — amostra insuficiente (minimo recomendado: {MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL})"


class DiretorMarketingIA:
    """Gera o relatorio de decisoes diarias a partir dos dados ja calculados pelo sistema."""

    def __init__(
        self,
        relatorio_analise: RelatorioAnalise | None,
        cenarios_previsao: CenariosPrevisao | None,
        sales_tracker: SalesTracker,
        evento_config: EventoConfig,
        data_referencia: date,
        status_lotes: list[StatusLote] | None = None,
        correlacao_gasto_vendas: dict | None = None,
    ):
        self._analise = relatorio_analise
        self._cenarios = cenarios_previsao
        self._vendas = sales_tracker
        self._evento = evento_config
        self._hoje = data_referencia
        self._lotes = status_lotes or []
        self._correlacao = correlacao_gasto_vendas
        self._tem_kpis = bool(
            evento_config.kpis_alvo.get("cpa_maximo_aceitavel") or evento_config.kpis_alvo.get("roas_minimo_aceitavel")
        )

    # ------------------------------------------------------------------
    # Ponto de entrada
    # ------------------------------------------------------------------
    def gerar_relatorio_diario(self) -> RelatorioDiario:
        decisoes = [
            self._decisao_orcamento_diario(),
            self._decisao_campanhas_aumentar(),
            self._decisao_campanhas_diminuir(),
            self._decisao_campanhas_desligar(),
            self._decisao_publico_criar(),
            self._decisao_criativos_substituir(),
            self._decisao_criativos_repetir(),
            self._decisao_desperdicio(),
            self._decisao_campanhas_escalar(),
            self._decisao_atingimento_meta(),
            self._decisao_faturamento_previsto(),
            self._decisao_ingressos_previstos(),
            self._decisao_riscos(),
        ]
        resumo = self._montar_resumo_executivo(decisoes)
        vereditos = gerar_todos_vereditos(self._analise, self._evento.kpis_alvo)
        return RelatorioDiario(data_referencia=self._hoje, resumo_executivo=resumo, decisoes=decisoes, vereditos=vereditos)

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------
    def _confianca_geral(self) -> Confianca:
        """Heuristica de confianca: exige volume de gasto minimo e, idealmente, KPIs configurados."""
        if self._analise is None:
            return Confianca.BAIXA
        gasto = self._analise.resumo_geral.gasto
        if self._tem_kpis and gasto >= 100:
            return Confianca.ALTA
        if gasto >= 20:
            return Confianca.MEDIA
        return Confianca.BAIXA

    def _severidade_perdedora(self, m: Metricas) -> str:
        return severidade_perdedora(m, self._evento.kpis_alvo)

    def _decisao_sem_analise(self, tema: str, pergunta: str) -> Decisao:
        return Decisao(
            tema=tema,
            pergunta=pergunta,
            diagnostico="Nao e possivel responder ainda: a integracao com a Meta Ads nao foi conectada ou nao ha dados de campanha carregados.",
            evidencias=["Nenhum RelatorioAnalise disponivel (rode 'python main.py analisar' com o .env preenchido)."],
            hipoteses=["Sem dados da Meta, qualquer recomendacao de campanha seria especulativa."],
            plano_de_acao=[
                "Preencha META_ACCESS_TOKEN/META_AD_ACCOUNT_ID no .env e rode 'python main.py analisar' antes de pedir o relatorio do Diretor."
            ],
            prioridade=Prioridade.MEDIA,
            impacto_esperado="Desconhecido ate que os dados da Meta estejam disponiveis.",
            confianca=Confianca.BAIXA,
        )

    # ------------------------------------------------------------------
    # 2. Quanto devo investir hoje?
    # ------------------------------------------------------------------
    def _decisao_orcamento_diario(self) -> Decisao:
        tema, pergunta = "Orcamento diario", "Quanto devo investir hoje?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        orcamento_configurado = self._evento.raw.get("orcamento", {}).get("orcamento_diario_medio", 0.0)
        n_vencedoras = len(self._analise.campanhas_vencedoras)
        n_perdedoras = len(self._analise.campanhas_perdedoras)
        n_total = len(self._analise.campanhas)

        evidencias = [
            f"Gasto total no periodo analisado ({self._analise.periodo}): {formatar_moeda(self._analise.resumo_geral.gasto)}.",
            f"{n_vencedoras} campanha(s) vencedora(s), {n_perdedoras} perdedora(s), de {n_total} analisada(s).",
        ]
        if orcamento_configurado:
            evidencias.append(f"Orcamento diario medio configurado: {formatar_moeda(orcamento_configurado)}.")
        else:
            evidencias.append("orcamento.orcamento_diario_medio nao esta configurado em config_evento.json.")

        if n_vencedoras and not n_perdedoras:
            diagnostico = "Todas as campanhas com classificacao definida estao dentro da meta — momento favoravel para investir mais, nao menos."
            plano = ["Aumente o orcamento diario nas campanhas vencedoras (ver decisao 'Campanhas para aumentar orcamento')."]
            if orcamento_configurado:
                plano.append(f"Faixa sugerida de novo orcamento diario total: {formatar_moeda(orcamento_configurado * (1 + PERCENTUAL_AUMENTO_SUGERIDO))}.")
            prioridade = Prioridade.ALTA
            impacto = "Potencial de aumentar o volume de vendas proporcionalmente, mantendo CPA/ROAS — assumindo que a curva de aprendizado do Meta nao seja perturbada por mudancas bruscas."
        elif n_perdedoras and not n_vencedoras:
            diagnostico = "Nenhuma campanha vencedora identificada e ha campanhas perdedoras — nao e hora de aumentar o orcamento total."
            plano = ["Corrija o mix de campanhas primeiro (ver 'Campanhas para reduzir orcamento' e 'Campanhas candidatas a pausa') antes de investir mais."]
            prioridade = Prioridade.ALTA
            impacto = "Evita comprometer orcamento adicional em campanhas que ja nao performam."
        elif n_vencedoras and n_perdedoras:
            diagnostico = "Mix misto: ha campanhas vencedoras e perdedoras ao mesmo tempo. Priorize realocar orcamento das perdedoras para as vencedoras antes de aumentar o total."
            plano = ["Realoque orcamento das perdedoras para as vencedoras, mantendo o total investido estavel por ora."]
            prioridade = Prioridade.MEDIA
            impacto = "Melhora o CPA/ROAS medio da conta sem necessariamente aumentar o gasto total."
        else:
            diagnostico = "Nenhuma campanha foi classificada como vencedora ou perdedora — provavelmente porque kpis_alvo (cpa_maximo_aceitavel/roas_minimo_aceitavel) nao esta configurado em config_evento.json."
            plano = ["Preencha kpis_alvo em config_evento.json para habilitar recomendacoes de orcamento precisas."]
            prioridade = Prioridade.MEDIA
            impacto = "Sem essa configuracao, qualquer valor especifico recomendado seria um chute."

        hipoteses = [
            "O desempenho recente e representativo do desempenho nos proximos dias (pode nao ser, se houver sazonalidade ou fadiga de criativo).",
            "Mudancas de orcamento acima de ~20% de uma vez podem reiniciar a fase de aprendizado do Meta e piorar o desempenho temporariamente.",
        ]
        return Decisao(tema, pergunta, diagnostico, evidencias, hipoteses, plano, prioridade, impacto, self._confianca_geral())

    # ------------------------------------------------------------------
    # 3. Qual campanha aumentar?
    # ------------------------------------------------------------------
    def _decisao_campanhas_aumentar(self) -> Decisao:
        tema, pergunta = "Campanhas para aumentar orcamento", "Qual campanha aumentar?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        vencedoras = sorted(self._analise.campanhas_vencedoras, key=lambda d: d.metricas.roas or 0.0, reverse=True)
        if not vencedoras:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhuma campanha esta classificada como vencedora no periodo analisado.",
                evidencias=[f"{len(self._analise.campanhas)} campanha(s) analisada(s), 0 vencedora(s)."],
                hipoteses=["Os KPIs-alvo podem estar mal calibrados, ou nenhuma campanha esta performando bem o suficiente ainda."],
                plano_de_acao=["Nao aumente orcamento agora. Revise kpis_alvo em config_evento.json e/ou aguarde mais dados antes de investir mais."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="Aumentar orcamento sem uma vencedora clara tende a desperdicar verba.",
                confianca=Confianca.MEDIA,
            )

        candidatas = vencedoras[1:]  # a melhor vai para a decisao de "escalar"
        if not candidatas:
            return Decisao(
                tema, pergunta,
                diagnostico=f"Apenas uma campanha vencedora foi encontrada ('{vencedoras[0].nome}') — ela e tratada como candidata a ESCALAR, nao a um aumento incremental (ver decisao 'Campanhas para escalar').",
                evidencias=[f"Campanha vencedora: {vencedoras[0].nome}, ROAS {_fmt_roas(vencedoras[0].metricas)}."],
                hipoteses=["Com apenas uma vencedora, concentrar o teste de escala nela e mais eficiente do que dividir orcamento entre poucas opcoes."],
                plano_de_acao=["Veja a decisao 'Campanhas para escalar' para o plano de acao dessa campanha."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A — redirecionado para a decisao de escala.",
                confianca=self._confianca_geral(),
            )

        evidencias = [
            f"{d.nome}: gasto {formatar_moeda(d.metricas.gasto)}, CPA {_fmt_cpa(d.metricas)}, ROAS {_fmt_roas(d.metricas)}."
            for d in candidatas
        ]
        plano = [f"Aumente o orcamento diario de '{d.nome}' em ~{int(PERCENTUAL_AUMENTO_SUGERIDO * 100)}%." for d in candidatas]
        impacto_financeiro = sum(d.metricas.gasto * PERCENTUAL_AUMENTO_SUGERIDO * (d.metricas.roas or 0.0) for d in candidatas)

        return Decisao(
            tema, pergunta,
            diagnostico=f"{len(candidatas)} campanha(s) vencedora(s) (alem da melhor, ja endereçada na decisao de escala) tem espaco para receber mais orcamento.",
            evidencias=evidencias,
            hipoteses=["O desempenho se mantem proporcionalmente ao aumentar o orcamento (na pratica, retornos tendem a diminuir em algum ponto)."],
            plano_de_acao=plano,
            prioridade=Prioridade.ALTA,
            impacto_esperado="Mais volume de vendas nas campanhas que ja provam retorno, mantendo CPA/ROAS proximos do atual.",
            confianca=self._confianca_geral(),
            impacto_financeiro_estimado=impacto_financeiro,
        )

    # ------------------------------------------------------------------
    # 4. Qual campanha diminuir?
    # ------------------------------------------------------------------
    def _decisao_campanhas_diminuir(self) -> Decisao:
        tema, pergunta = "Campanhas para reduzir orcamento", "Qual campanha diminuir?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        moderadas = [d for d in self._analise.campanhas_perdedoras if self._severidade_perdedora(d.metricas) == "moderada"]
        if not moderadas:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhuma campanha perdedora com severidade moderada no momento (as perdedoras existentes, se houver, ja sao candidatas a desligar).",
                evidencias=[f"{len(self._analise.campanhas_perdedoras)} campanha(s) perdedora(s) no total."],
                hipoteses=["Se ha perdedoras, todas ja se enquadram como criticas (candidatas a pausa direta) em vez de reducao parcial."],
                plano_de_acao=["Nenhuma acao de reducao parcial necessaria agora — ver 'Campanhas candidatas a pausa' se houver perdedoras criticas."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=self._confianca_geral(),
            )

        evidencias = [
            f"{d.nome}: gasto {formatar_moeda(d.metricas.gasto)}, CPA {_fmt_cpa(d.metricas)}, ROAS {_fmt_roas(d.metricas)}, motivos: {'; '.join(d.motivos)}."
            for d in moderadas
        ]
        plano = [f"Reduza o orcamento diario de '{d.nome}' em ~{int(PERCENTUAL_REDUCAO_SUGERIDO * 100)}% e reavalie em poucos dias." for d in moderadas]

        return Decisao(
            tema, pergunta,
            diagnostico=f"{len(moderadas)} campanha(s) perdedora(s) com severidade moderada — reduzir orcamento antes de considerar desligar.",
            evidencias=evidencias,
            hipoteses=["O desempenho ruim persiste mesmo com menos orcamento (motivo para eventualmente desligar, se nao melhorar)."],
            plano_de_acao=plano,
            prioridade=Prioridade.MEDIA,
            impacto_esperado="Reduz o gasto desperdicado sem eliminar totalmente uma campanha que ainda pode se recuperar.",
            confianca=self._confianca_geral(),
        )

    # ------------------------------------------------------------------
    # 5. Qual campanha desligar?
    # ------------------------------------------------------------------
    def _decisao_campanhas_desligar(self) -> Decisao:
        tema, pergunta = "Campanhas candidatas a pausa", "Qual campanha desligar?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        criticas = [d for d in self._analise.campanhas_perdedoras if self._severidade_perdedora(d.metricas) == "critica"]
        if not criticas:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhuma campanha perdedora em nivel critico no momento.",
                evidencias=[f"{len(self._analise.campanhas_perdedoras)} campanha(s) perdedora(s) no total, nenhuma critica."],
                hipoteses=["Perdedoras existentes (se houver) ainda tem chance de recuperar com ajuste de orcamento, sem precisar de pausa."],
                plano_de_acao=["Nenhuma pausa recomendada agora."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=self._confianca_geral(),
            )

        evidencias = [
            f"{d.nome}: gasto {formatar_moeda(d.metricas.gasto)} com {d.metricas.conversoes} conversao(oes), CPA {_fmt_cpa(d.metricas)}."
            for d in criticas
        ]
        plano = [
            f"Pause manualmente '{d.nome}' pelo Gerenciador de Anuncios da Meta — este sistema e somente leitura e nao pausa campanhas automaticamente."
            for d in criticas
        ]
        impacto_financeiro = sum(d.metricas.gasto for d in criticas)

        return Decisao(
            tema, pergunta,
            diagnostico=f"{len(criticas)} campanha(s) com gasto significativo e nenhum retorno — candidatas fortes a pausa imediata.",
            evidencias=evidencias,
            hipoteses=["O criativo ou publico dessas campanhas nao ressoa com a audiencia, ou ha um problema de rastreamento (ver decisao 'Riscos identificados')."],
            plano_de_acao=plano,
            prioridade=Prioridade.ALTA,
            impacto_esperado="Interrompe o desperdicio continuo de orcamento nessas campanhas.",
            confianca=self._confianca_geral(),
            impacto_financeiro_estimado=impacto_financeiro,
        )

    # ------------------------------------------------------------------
    # 6. Qual publico criar?
    # ------------------------------------------------------------------
    def _decisao_publico_criar(self) -> Decisao:
        tema, pergunta = "Novo publico sugerido", "Qual publico criar?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        candidatos = [d for d in self._analise.melhores_publicos if d.metricas.gasto > 0]
        if not candidatos:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhum conjunto de anuncios com gasto registrado no periodo para basear uma sugestao de publico.",
                evidencias=["Lista de melhores publicos esta vazia ou sem gasto."],
                hipoteses=["Campanhas muito novas ou com pouco investimento ainda nao geraram dados suficientes por conjunto."],
                plano_de_acao=["Aguarde mais dados de veiculacao antes de criar novos publicos."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=Confianca.BAIXA,
            )

        top = max(candidatos, key=lambda d: d.metricas.roas or 0.0)
        sem_conversao = not _retorno_comprovado(top.metricas)
        evidencias = [
            f"Melhor conjunto: '{top.nome_conjunto}' — gasto {formatar_moeda(top.metricas.gasto)}, "
            f"CPA {_fmt_cpa(top.metricas)}, ROAS {_fmt_roas(top.metricas)}, CTR {formatar_percentual(top.metricas.ctr)}."
        ]
        if sem_conversao:
            evidencias.append(
                f"Nenhum conjunto analisado tem retorno comprovado ainda ({_motivo_amostra(top.metricas)}) — "
                "este e o de MELHOR CTR, nao um publico com retorno comprovado."
            )

        publico = top.publico
        tem_detalhe = publico and (publico.faixa_etaria_min or publico.localizacoes or publico.interesses)
        if tem_detalhe:
            detalhes = []
            if publico.faixa_etaria_min or publico.faixa_etaria_max:
                detalhes.append(f"idade {publico.faixa_etaria_min}-{publico.faixa_etaria_max}")
            if publico.localizacoes:
                detalhes.append(f"localizacoes: {', '.join(publico.localizacoes[:5])}")
            if publico.interesses:
                detalhes.append(f"interesses: {', '.join(publico.interesses[:5])}")
            evidencias.append("Perfil de segmentacao: " + "; ".join(detalhes))
            if sem_conversao:
                diagnostico = f"O conjunto '{top.nome_conjunto}' tem o melhor CTR entre os publicos analisados (sem conversao comprovada ainda) e tem segmentacao detalhada disponivel para replicar em um teste, com cautela."
            else:
                diagnostico = f"O conjunto '{top.nome_conjunto}' tem o melhor retorno entre os publicos analisados e tem segmentacao detalhada disponivel para replicar."
            plano = [
                f"Crie um novo conjunto com segmentacao semelhante a de '{top.nome_conjunto}' (mesma faixa etaria/interesses), para nao depender de um unico conjunto.",
                "Se houver dados de contato dos compradores (apos evoluir a integracao de vendas), teste um publico semelhante (lookalike) a partir da base de compradores reais.",
            ]
            confianca = Confianca.BAIXA if sem_conversao else self._confianca_geral()
        else:
            diagnostico = f"O conjunto '{top.nome_conjunto}' tem o melhor CTR, mas o detalhamento de segmentacao nao esta disponivel (ex.: segmentacao automatica/Advantage+, sem geo/interesses explicitos capturados)."
            plano = ["Verifique manualmente no Gerenciador de Anuncios qual segmentacao esse conjunto usa, para poder replicar em um novo teste."]
            confianca = Confianca.BAIXA

        return Decisao(
            tema, pergunta, diagnostico, evidencias,
            hipoteses=[
                "O publico que performou bem no periodo analisado ainda nao esta saturado (frequencia baixa)."
                if not sem_conversao else
                "A ausencia de conversoes pode ser falta de volume, ou um problema de rastreamento (ver decisao 'Riscos identificados') — nao necessariamente falta de interesse do publico."
            ],
            plano_de_acao=plano,
            prioridade=Prioridade.MEDIA if not sem_conversao else Prioridade.BAIXA,
            impacto_esperado="Cria capacidade de escala adicional sem diluir o desempenho do conjunto que ja funciona." if not sem_conversao else "Incerto ate haver conversoes reais para validar esse publico.",
            confianca=confianca,
        )

    # ------------------------------------------------------------------
    # 7. Qual criativo substituir?
    # ------------------------------------------------------------------
    def _decisao_criativos_substituir(self) -> Decisao:
        tema, pergunta = "Criativos para substituir", "Qual criativo substituir?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        fadiga = self._analise.criativos_com_fadiga
        piores = [d for d in self._analise.piores_criativos if d.metricas.gasto > 0]

        if not fadiga and not piores:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhum criativo com sinais claros de fadiga ou desempenho ruim no momento.",
                evidencias=["Sem criativos com frequencia alta nem CPA elevado detectados."],
                hipoteses=["Os criativos atuais ainda estao dentro da janela saudavel de exposicao ao publico."],
                plano_de_acao=["Nenhuma substituicao necessaria agora."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=self._confianca_geral(),
            )

        evidencias = []
        plano = []
        for d in fadiga:
            nome_cri = d.criativo.nome if d.criativo else d.nome_anuncio
            evidencias.append(f"'{nome_cri}': frequencia {d.metricas.frequencia:.2f} (fadiga de audiencia) — CTR {formatar_percentual(d.metricas.ctr)}.")
            plano.append(f"Substitua o criativo de '{nome_cri}' por uma variacao nova (mesmo formato/mensagem, arte diferente).")
        for d in piores:
            if d in fadiga:
                continue
            nome_cri = d.criativo.nome if d.criativo else d.nome_anuncio
            evidencias.append(f"'{nome_cri}': CPA {_fmt_cpa(d.metricas)}, gasto {formatar_moeda(d.metricas.gasto)} sem retorno proporcional.")
            plano.append(f"Considere pausar ou substituir o criativo de '{nome_cri}'.")

        return Decisao(
            tema, pergunta,
            diagnostico=f"{len(fadiga)} criativo(s) com fadiga de audiencia e {len(piores)} com desempenho fraco identificados.",
            evidencias=evidencias,
            hipoteses=["Frequencia alta reduz CTR ao longo do tempo (o mesmo publico ja viu o anuncio muitas vezes)."],
            plano_de_acao=plano,
            prioridade=Prioridade.MEDIA,
            impacto_esperado="Renovar criativos cansados tende a recuperar CTR e reduzir CPA.",
            confianca=self._confianca_geral(),
        )

    # ------------------------------------------------------------------
    # 8. Qual criativo repetir?
    # ------------------------------------------------------------------
    def _decisao_criativos_repetir(self) -> Decisao:
        tema, pergunta = "Criativos para repetir/escalar", "Qual criativo repetir?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        melhores = [d for d in self._analise.melhores_criativos if d.metricas.gasto > 0][:3]
        if not melhores:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhum criativo com gasto e desempenho suficiente para recomendar repeticao ainda.",
                evidencias=["Lista de melhores criativos vazia ou sem gasto registrado."],
                hipoteses=["Volume de veiculacao ainda baixo para distinguir criativos vencedores dos demais."],
                plano_de_acao=["Aguarde mais dados de veiculacao."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=Confianca.BAIXA,
            )

        sem_conversao = not any(_retorno_comprovado(d.metricas) for d in melhores)

        evidencias = []
        plano = []
        for d in melhores:
            nome_cri = d.criativo.nome if d.criativo else d.nome_anuncio
            tipo = f" (tipo: {d.criativo.tipo})" if d.criativo and d.criativo.tipo else ""
            evidencias.append(f"'{nome_cri}'{tipo}: CPA {_fmt_cpa(d.metricas)}, ROAS {_fmt_roas(d.metricas)}, CTR {formatar_percentual(d.metricas.ctr)}.")
            verbo = "teste variacoes de" if sem_conversao else "produza 1-2 variacoes de"
            plano.append(f"{verbo.capitalize()} '{nome_cri}' (mesmo estilo/gancho, pequenas mudancas de arte ou texto) para escalar sem repetir o anuncio identico.")

        if sem_conversao:
            evidencias.append(
                "Nenhum desses criativos tem retorno comprovado ainda (" +
                "; ".join(f"'{(d.criativo.nome if d.criativo else d.nome_anuncio)}': {_motivo_amostra(d.metricas)}" for d in melhores) +
                ") — o ranking usa CTR, nao retorno comprovado."
            )
            diagnostico = f"{len(melhores)} criativo(s) com melhor CTR do periodo — mas nenhum com retorno comprovado ainda (minimo {MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL} compras por criativo). Repetir sem cautela nao e recomendado."
            confianca = Confianca.BAIXA
            impacto = "Incerto ate haver conversoes reais para validar esses criativos."
            prioridade = Prioridade.BAIXA
        else:
            diagnostico = f"{len(melhores)} criativo(s) com desempenho comprovado — vale produzir variacoes para escalar sem depender de uma unica peca."
            confianca = self._confianca_geral()
            impacto = "Reduz o risco de fadiga futura e da mais volume aos criativos que ja provam retorno."
            prioridade = Prioridade.MEDIA

        return Decisao(
            tema, pergunta,
            diagnostico=diagnostico,
            evidencias=evidencias,
            hipoteses=["O estilo/gancho desses criativos e o que ressoa com o publico, nao apenas a peca especifica."],
            plano_de_acao=plano,
            prioridade=prioridade,
            impacto_esperado=impacto,
            confianca=confianca,
        )

    # ------------------------------------------------------------------
    # 9. Onde existe desperdicio?
    # ------------------------------------------------------------------
    def _decisao_desperdicio(self) -> Decisao:
        tema, pergunta = "Desperdicio de orcamento", "Onde existe desperdicio?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        # Nota: usa `campanhas` (todas), nao `campanhas_perdedoras` — a classificacao
        # VENCEDORA/PERDEDORA exige kpis_alvo configurado, mas "gasto relevante sem
        # nenhuma conversao" e um sinal de desperdicio valido mesmo sem kpis_alvo.
        campanhas_desperdicio = [
            d for d in self._analise.campanhas
            if d.metricas.conversoes == 0 and d.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO
        ]
        criativos_desperdicio = [
            d for d in self._analise.piores_criativos
            if d.metricas.conversoes == 0 and d.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO
        ]

        if not campanhas_desperdicio and not criativos_desperdicio:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhum desperdicio claro identificado (gasto relevante sem nenhuma conversao) no periodo analisado.",
                evidencias=[f"Gasto total: {formatar_moeda(self._analise.resumo_geral.gasto)}, conversoes totais: {self._analise.resumo_geral.conversoes}."],
                hipoteses=["O orcamento atual esta sendo direcionado a campanhas/anuncios com retorno comprovado ou volume ainda pequeno demais para avaliar."],
                plano_de_acao=["Nenhuma acao de corte necessaria agora."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=self._confianca_geral(),
            )

        # Nota: soma apenas o nivel de campanha para o total financeiro, para nao contar
        # duas vezes o mesmo gasto (um anuncio desperdicado normalmente pertence a uma
        # campanha ja contada, entao somar os dois niveis inflaria o total).
        total_desperdicado = sum(d.metricas.gasto for d in campanhas_desperdicio)
        evidencias = [f"Campanha '{d.nome}': {formatar_moeda(d.metricas.gasto)} gastos, 0 conversoes." for d in campanhas_desperdicio]
        evidencias += [f"Anuncio '{(d.criativo.nome if d.criativo else d.nome_anuncio)}': {formatar_moeda(d.metricas.gasto)} gastos, 0 conversoes." for d in criativos_desperdicio]

        plano = [f"Pause ou redirecione o orcamento de '{d.nome}' — {formatar_moeda(d.metricas.gasto)} sem retorno." for d in campanhas_desperdicio]

        return Decisao(
            tema, pergunta,
            diagnostico=f"Pelo menos {formatar_moeda(total_desperdicado)} foram gastos em campanhas sem nenhuma conversao registrada.",
            evidencias=evidencias,
            hipoteses=[
                "O publico/criativo dessas campanhas nao converte, ou",
                "existe um problema de rastreamento de conversao que impede a Meta de ver vendas que aconteceram (ver decisao 'Riscos identificados').",
            ],
            plano_de_acao=plano,
            prioridade=Prioridade.ALTA,
            impacto_esperado=f"Ate {formatar_moeda(total_desperdicado)} por periodo podem ser redirecionados para campanhas com retorno comprovado.",
            confianca=self._confianca_geral(),
            impacto_financeiro_estimado=total_desperdicado,
        )

    # ------------------------------------------------------------------
    # 10. Qual campanha pode escalar?
    # ------------------------------------------------------------------
    def _decisao_campanhas_escalar(self) -> Decisao:
        tema, pergunta = "Campanhas para escalar", "Qual campanha pode escalar?"
        if self._analise is None:
            return self._decisao_sem_analise(tema, pergunta)

        vencedoras = sorted(self._analise.campanhas_vencedoras, key=lambda d: d.metricas.roas or 0.0, reverse=True)
        if not vencedoras:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhuma campanha vencedora disponivel para escalar ainda.",
                evidencias=[f"0 de {len(self._analise.campanhas)} campanhas classificadas como vencedoras."],
                hipoteses=["Sem uma vencedora comprovada, escalar qualquer campanha agora seria prematuro."],
                plano_de_acao=["Nao ha campanha pronta para escala agressiva no momento."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=self._confianca_geral(),
            )

        melhor = vencedoras[0]
        m = melhor.metricas
        freq_max = self._evento.kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
        tem_espaco = m.frequencia < freq_max

        evidencias = [
            f"'{melhor.nome}': ROAS {_fmt_roas(m)}, CPA {_fmt_cpa(m)}, frequencia {m.frequencia:.2f} (limite considerado: {freq_max:.1f}).",
        ]

        if tem_espaco:
            diagnostico = f"'{melhor.nome}' e a campanha com melhor retorno e ainda tem frequencia baixa — espaco para escalar de forma agressiva."
            plano = [f"Aumente o orcamento diario de '{melhor.nome}' em ~{int(PERCENTUAL_ESCALA_SUGERIDO * 100)}%, em incrementos, monitorando CPA/ROAS a cada 2-3 dias."]
            prioridade = Prioridade.ALTA
            impacto = "Maior volume de vendas na campanha mais eficiente da conta."
        else:
            diagnostico = f"'{melhor.nome}' tem o melhor retorno, mas a frequencia ja esta proxima do limite — escalar agora arrisca fadiga rapida."
            plano = [f"Antes de aumentar o orcamento de '{melhor.nome}', amplie o publico (novo conjunto semelhante) para nao saturar a mesma audiencia."]
            prioridade = Prioridade.MEDIA
            impacto = "Evita queda de desempenho por saturacao de audiencia ao tentar escalar."

        impacto_financeiro = m.gasto * PERCENTUAL_ESCALA_SUGERIDO * (m.roas or 0.0) if tem_espaco else 0.0

        return Decisao(
            tema, pergunta, diagnostico, evidencias,
            hipoteses=["O desempenho se mantem ao aumentar o orcamento (retornos tendem a diminuir em algum ponto de escala)."],
            plano_de_acao=plano,
            prioridade=prioridade,
            impacto_esperado=impacto,
            confianca=self._confianca_geral(),
            impacto_financeiro_estimado=impacto_financeiro,
        )

    # ------------------------------------------------------------------
    # 11. Vou atingir a meta?
    # ------------------------------------------------------------------
    def _decisao_atingimento_meta(self) -> Decisao:
        tema, pergunta = "Atingimento da meta", "Vou atingir a meta?"
        if self._cenarios is None:
            return Decisao(
                tema, pergunta,
                diagnostico="Nao e possivel prever ainda: faltam vendas importadas e/ou meta_ingressos/data_limite_meta em config_evento.json.",
                evidencias=[f"{self._vendas.total_ingressos_vendidos()} ingresso(s) registrados no rastreador de vendas."],
                hipoteses=["Sem ritmo de vendas real e meta definida, qualquer previsao de atingimento seria um chute."],
                plano_de_acao=[
                    "Importe vendas com 'python main.py vendas importar --arquivo <csv>' e preencha meta_ingressos/data_limite_meta em config_evento.json."
                ],
                prioridade=Prioridade.MEDIA,
                impacto_esperado="Sem isso, o sistema nao consegue projetar o atingimento da meta.",
                confianca=Confianca.BAIXA,
            )

        c = self._cenarios
        evidencias = [
            f"Vendidos ate hoje: {c.ingressos_vendidos}/{c.meta_ingressos} ({formatar_percentual(c.ingressos_vendidos / c.meta_ingressos * 100 if c.meta_ingressos else 0)}).",
            f"Dias restantes ate {c.data_limite}: {c.dias_restantes}.",
            f"Cenario pessimista: {c.pessimista.ritmo_diario:.1f}/dia -> projecao {c.pessimista.projecao_ingressos_na_data_limite:.0f} ({'atinge' if c.pessimista.atingira_meta else 'nao atinge'}).",
            f"Cenario realista: {c.realista.ritmo_diario:.1f}/dia -> projecao {c.realista.projecao_ingressos_na_data_limite:.0f} ({'atinge' if c.realista.atingira_meta else 'nao atinge'}).",
            f"Cenario otimista: {c.otimista.ritmo_diario:.1f}/dia -> projecao {c.otimista.projecao_ingressos_na_data_limite:.0f} ({'atinge' if c.otimista.atingira_meta else 'nao atinge'}).",
        ]

        if c.pessimista.atingira_meta:
            diagnostico = "Mesmo no cenario mais conservador, a meta sera atingida no ritmo atual."
            prioridade = Prioridade.BAIXA
            plano = ["Mantenha o ritmo atual de investimento e vendas; monitore semanalmente."]
        elif c.otimista.atingira_meta:
            diagnostico = "A meta so sera atingida se o ritmo de vendas acelerar para o nivel do cenario otimista."
            prioridade = Prioridade.ALTA
            plano = [
                "Aumente investimento nas campanhas vencedoras (ver decisoes de orcamento) para tentar puxar o ritmo real para perto do cenario otimista.",
                "Acompanhe o ritmo diario de perto — se nao acelerar em poucos dias, a meta esta em risco.",
            ]
        else:
            diagnostico = "Nenhum dos tres cenarios atinge a meta no ritmo atual — acao corretiva e necessaria."
            prioridade = Prioridade.ALTA
            plano = [
                "Reavalie a meta_ingressos ou a data_limite_meta se elas nao forem mais realistas, e/ou",
                "aumente significativamente o investimento em campanhas vencedoras, e/ou",
                "abra um novo lote/promocao para acelerar vendas.",
            ]

        return Decisao(
            tema, pergunta, diagnostico, evidencias,
            hipoteses=["O ritmo de vendas historico e recente sao bons preditores do ritmo futuro (nao capturam picos proximos ao evento nem novas campanhas)."],
            plano_de_acao=plano,
            prioridade=prioridade,
            impacto_esperado="Define se e preciso agir agora ou apenas manter o curso.",
            confianca=Confianca.MEDIA if c.dias_restantes > 0 else Confianca.BAIXA,
        )

    # ------------------------------------------------------------------
    # 12. Qual faturamento previsto?
    # ------------------------------------------------------------------
    def _decisao_faturamento_previsto(self) -> Decisao:
        tema, pergunta = "Faturamento previsto", "Qual faturamento previsto?"
        if self._cenarios is None:
            return Decisao(
                tema, pergunta,
                diagnostico="Nao e possivel prever faturamento ainda: faltam vendas importadas e/ou meta/data_limite configuradas.",
                evidencias=[f"{formatar_moeda(self._vendas.total_arrecadado())} arrecadados ate agora, conforme vendas importadas."],
                hipoteses=["Sem ritmo de vendas real e meta definida, qualquer projecao de faturamento seria um chute."],
                plano_de_acao=["Importe vendas e configure meta_ingressos/data_limite_meta em config_evento.json."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="Sem isso, nao ha base para projetar receita.",
                confianca=Confianca.BAIXA,
            )

        vendidos = self._vendas.total_ingressos_vendidos()
        arrecadado = self._vendas.total_arrecadado()
        preco_medio_config = self._evento.raw.get("meta_vendas", {}).get("preco_medio_ingresso", 0.0)
        preco_medio_real = (arrecadado / vendidos) if vendidos else 0.0
        preco_medio = self._vendas.preco_medio_ingresso(preco_medio_config)

        if not preco_medio:
            return Decisao(
                tema, pergunta,
                diagnostico="Ha projecao de ingressos, mas nenhum preco medio disponivel (nem por vendas reais, nem configurado) para converter em faturamento.",
                evidencias=[f"{vendidos} ingresso(s) vendido(s) ate agora, {formatar_moeda(arrecadado)} arrecadados."],
                hipoteses=["O preco medio real so pode ser calculado apos as primeiras vendas serem importadas."],
                plano_de_acao=["Preencha meta_vendas.preco_medio_ingresso em config_evento.json, ou importe mais vendas para calcular um preco medio real."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="Sem preco medio, a projecao de faturamento fica indisponivel.",
                confianca=Confianca.BAIXA,
            )

        c = self._cenarios
        evidencias = [
            f"Arrecadado ate agora: {formatar_moeda(arrecadado)} ({vendidos} ingressos).",
            f"Preco medio usado na projecao: {formatar_moeda(preco_medio)} ({'calculado das vendas reais' if preco_medio_real else 'de config_evento.json'}).",
            f"Faturamento projetado (pessimista): {formatar_moeda(c.pessimista.projecao_ingressos_na_data_limite * preco_medio)}.",
            f"Faturamento projetado (realista): {formatar_moeda(c.realista.projecao_ingressos_na_data_limite * preco_medio)}.",
            f"Faturamento projetado (otimista): {formatar_moeda(c.otimista.projecao_ingressos_na_data_limite * preco_medio)}.",
        ]

        return Decisao(
            tema, pergunta,
            diagnostico=f"No cenario realista, o faturamento projetado ate {c.data_limite} e de {formatar_moeda(c.realista.projecao_ingressos_na_data_limite * preco_medio)}.",
            evidencias=evidencias,
            hipoteses=["O preco medio por ingresso se mantem estavel (pode mudar se os lotes de preco mais alto venderem mais/menos que os atuais)."],
            plano_de_acao=["Use o cenario realista para planejamento financeiro; o pessimista/otimista mostram a faixa de risco."],
            prioridade=Prioridade.BAIXA,
            impacto_esperado="Apoia decisoes financeiras (ex.: quanto reinvestir em ads) com base no faturamento esperado.",
            confianca=Confianca.MEDIA if preco_medio_real else Confianca.BAIXA,
        )

    # ------------------------------------------------------------------
    # 13. Quantos ingressos previstos?
    # ------------------------------------------------------------------
    def _decisao_ingressos_previstos(self) -> Decisao:
        tema, pergunta = "Ingressos previstos", "Quantos ingressos previstos?"
        if self._cenarios is None:
            return Decisao(
                tema, pergunta,
                diagnostico="Nao e possivel prever ainda: faltam vendas importadas e/ou meta/data_limite configuradas.",
                evidencias=[f"{self._vendas.total_ingressos_vendidos()} ingresso(s) vendido(s) ate agora."],
                hipoteses=["Sem ritmo de vendas real e meta definida, qualquer projecao de volume seria um chute."],
                plano_de_acao=["Importe vendas e configure meta_ingressos/data_limite_meta em config_evento.json."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="Sem isso, nao ha projecao de volume de ingressos.",
                confianca=Confianca.BAIXA,
            )

        c = self._cenarios
        evidencias = [
            f"Pessimista: {c.pessimista.projecao_ingressos_na_data_limite:.0f} ingressos (ritmo {c.pessimista.ritmo_diario:.1f}/dia).",
            f"Realista: {c.realista.projecao_ingressos_na_data_limite:.0f} ingressos (ritmo {c.realista.ritmo_diario:.1f}/dia).",
            f"Otimista: {c.otimista.projecao_ingressos_na_data_limite:.0f} ingressos (ritmo {c.otimista.ritmo_diario:.1f}/dia).",
        ]

        return Decisao(
            tema, pergunta,
            diagnostico=f"Projecao realista: {c.realista.projecao_ingressos_na_data_limite:.0f} ingressos vendidos ate {c.data_limite} (meta: {c.meta_ingressos}).",
            evidencias=evidencias,
            hipoteses=["O ritmo de vendas nao muda drasticamente por eventos externos (nova campanha, virada de lote, imprensa)."],
            plano_de_acao=["Use a projecao realista para planejamento operacional (ex.: producao, staff, logistica do evento)."],
            prioridade=Prioridade.BAIXA,
            impacto_esperado="Apoia decisoes operacionais que dependem do volume esperado de publico.",
            confianca=Confianca.MEDIA,
        )

    # ------------------------------------------------------------------
    # 14. Qual risco existe?
    # ------------------------------------------------------------------
    def _decisao_riscos(self) -> Decisao:
        tema, pergunta = "Riscos identificados", "Qual risco existe?"

        riscos: list[str] = []
        hipoteses: list[str] = []
        plano: list[str] = []

        if self._analise is not None:
            r = self._analise.resumo_geral
            if r.gasto > 0 and r.conversoes == 0:
                riscos.append(f"{formatar_moeda(r.gasto)} investidos no periodo sem NENHUMA conversao de Purchase atribuida pela Meta.")
                hipoteses.append("O evento de Purchase pode nao estar disparando corretamente na plataforma de ticketing (ver investigacao registrada em docs/PLANO_DESENVOLVIMENTO.md).")
                plano.append("Confirme no Events Manager da Meta se o evento Purchase esta sendo recebido; confirme com a plataforma de ticketing se o pixel dispara na pagina de confirmacao de pagamento.")

        if not self._tem_kpis:
            riscos.append("kpis_alvo (cpa_maximo_aceitavel/roas_minimo_aceitavel) nao configurados — classificacoes de campanha sao apenas orientativas.")
            plano.append("Preencha kpis_alvo em config_evento.json para decisoes mais precisas.")

        orcamento_configurado = self._evento.raw.get("orcamento", {}).get("orcamento_diario_medio", 0.0)
        if not orcamento_configurado:
            riscos.append("orcamento.orcamento_diario_medio nao configurado — recomendacoes de orcamento sao qualitativas, nao um valor exato.")
            plano.append("Preencha orcamento.orcamento_diario_medio em config_evento.json.")

        if self._cenarios is not None and not self._cenarios.pessimista.atingira_meta:
            riscos.append(f"No cenario pessimista, a meta de {self._cenarios.meta_ingressos} ingressos NAO sera atingida ate {self._cenarios.data_limite}.")
            plano.append("Veja a decisao 'Atingimento da meta' para o plano de acao detalhado.")

        for lote in self._lotes:
            if lote.esta_ativo and lote.dias_restantes_do_lote is not None and lote.dias_restantes_do_lote <= 3 and lote.percentual_esgotado < 80:
                riscos.append(f"Lote '{lote.nome}' fecha em {lote.dias_restantes_do_lote} dia(s) com apenas {formatar_percentual(lote.percentual_esgotado)} vendido.")
                plano.append(f"Considere uma acao de urgencia (comunicacao de 'ultimos dias do lote') para '{lote.nome}' antes do fechamento.")

        if self._correlacao and self._correlacao.get("correlacao") is not None and self._correlacao["correlacao"] < 0.2:
            riscos.append(f"Correlacao entre gasto diario em ads e vendas diarias e baixa ({self._correlacao['correlacao']:.2f}) — o investimento em ads pode nao estar sendo o principal motor das vendas.")
            hipoteses.append("Vendas podem estar vindo predominantemente de outros canais (organico, lista de contatos, boca a boca).")

        if not riscos:
            return Decisao(
                tema, pergunta,
                diagnostico="Nenhum risco critico identificado com os dados disponiveis no momento.",
                evidencias=["Nenhum dos sinais de risco monitorados (desperdicio, KPIs ausentes, meta em risco, lote proximo do fim) foi detectado."],
                hipoteses=["A ausencia de sinais de risco tambem pode refletir dados insuficientes, nao necessariamente uma operacao sem riscos."],
                plano_de_acao=["Continue monitorando diariamente."],
                prioridade=Prioridade.BAIXA,
                impacto_esperado="N/A",
                confianca=Confianca.MEDIA,
            )

        return Decisao(
            tema, pergunta,
            diagnostico=f"{len(riscos)} risco(s) identificado(s) que merecem atencao.",
            evidencias=riscos,
            hipoteses=hipoteses or ["Ver hipoteses especificas de cada risco listado."],
            plano_de_acao=plano,
            prioridade=Prioridade.ALTA,
            impacto_esperado="Agir sobre esses riscos agora evita perdas maiores (orcamento desperdicado, meta nao atingida, oportunidade de lote perdida).",
            confianca=Confianca.MEDIA,
        )

    # ------------------------------------------------------------------
    # 1. O que devo fazer hoje? (resumo executivo, sintetizado por ultimo)
    # ------------------------------------------------------------------
    def _montar_resumo_executivo(self, decisoes: list[Decisao]) -> list[str]:
        ordenadas = sorted(decisoes, key=lambda d: d.chave_ordenacao())
        principais = [d for d in ordenadas if d.prioridade == Prioridade.ALTA][:3]
        if not principais:
            principais = ordenadas[:3]

        resumo = []
        for d in principais:
            primeira_acao = d.plano_de_acao[0] if d.plano_de_acao else d.diagnostico
            resumo.append(f"[{d.prioridade.value}] {d.tema}: {primeira_acao}")

        if not resumo:
            resumo = [
                "Nenhuma decisao pode ser gerada com confianca ainda — conecte a Meta Ads, importe vendas "
                "e configure kpis_alvo/orcamento/meta em config_evento.json para recomendacoes completas."
            ]
        return resumo
