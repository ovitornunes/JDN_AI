"""
Testes do Laboratorio de Publicos e Criativos (Etapa 7.7).

Dados sinteticos, sem rede. Cobre: nota de desempenho 0-100 (com e sem
amostra suficiente de conversoes), classificacao automatica de publicos e
criativos, sugestao de novos publicos (nunca inventando o que ja existe),
ranking de campanhas e o Plano Estrategico final.
"""

from __future__ import annotations

from datetime import date, datetime

from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.core.models import Criativo, Publico
from jdn_ai_manager.recommendations.lab import (
    AnaliseCriativo,
    AnalisePublico,
    VariacaoDiaria,
    calcular_nota_desempenho,
    diagnosticar_campanha,
    gerar_proximos_testes,
    montar_analise_criativos,
    montar_analise_publicos,
    montar_plano_estrategico,
    montar_ranking_campanhas,
    sugerir_novos_publicos,
)

KPIS = {"cpa_maximo_aceitavel": 15.0, "roas_minimo_aceitavel": 3.0, "ctr_minimo_aceitavel": 1.0, "frequencia_maxima_aceitavel": 3.0}


class TestCalcularNotaDesempenho:
    def test_sem_gasto_retorna_none(self):
        nota, comp = calcular_nota_desempenho(Metricas(), KPIS)
        assert nota is None
        assert comp == {}

    def test_bom_ctr_boa_frequencia_sem_conversao_nota_parcial(self):
        m = Metricas(gasto=100.0, cliques=30, impressoes=1000, frequencia=1.0)  # ctr=3%
        nota, comp = calcular_nota_desempenho(m, KPIS)
        assert nota is not None
        assert comp["amostra_suficiente"] is False
        assert comp["retorno"] is None
        assert nota > 50  # bom CTR e frequencia fresca, mesmo sem venda

    def test_frequencia_no_limite_derruba_nota(self):
        m_fresco = Metricas(gasto=100.0, cliques=20, impressoes=1000, frequencia=1.0)
        m_saturado = Metricas(gasto=100.0, cliques=20, impressoes=1000, frequencia=3.0)
        nota_fresco, _ = calcular_nota_desempenho(m_fresco, KPIS)
        nota_saturado, _ = calcular_nota_desempenho(m_saturado, KPIS)
        assert nota_fresco > nota_saturado

    def test_amostra_suficiente_com_roas_bom_nota_alta(self):
        m = Metricas(gasto=100.0, cliques=20, impressoes=1000, frequencia=1.0, conversoes=5, receita=500.0)  # roas=5
        nota, comp = calcular_nota_desempenho(m, KPIS)
        assert comp["amostra_suficiente"] is True
        assert comp["retorno"] == 35.0
        assert nota >= 80

    def test_amostra_suficiente_com_roas_ruim_nota_baixa(self):
        m = Metricas(gasto=100.0, cliques=5, impressoes=1000, frequencia=1.0, conversoes=5, receita=50.0)  # roas=0.5, abaixo do equilibrio
        nota, comp = calcular_nota_desempenho(m, KPIS)
        assert comp["amostra_suficiente"] is True
        assert comp["retorno"] == 0.0

    def test_cpm_acima_da_media_reduz_pontos_de_custo(self):
        # cpm e propriedade calculada (gasto/impressoes*1000) — 100/5000*1000 = 20.0
        m = Metricas(gasto=100.0, cliques=20, impressoes=5000, frequencia=1.0)
        nota_sem_benchmark, _ = calcular_nota_desempenho(m, KPIS, cpm_medio_conta=None)
        nota_caro, _ = calcular_nota_desempenho(m, KPIS, cpm_medio_conta=10.0)
        nota_barato, _ = calcular_nota_desempenho(m, KPIS, cpm_medio_conta=30.0)
        assert nota_barato >= nota_sem_benchmark >= nota_caro


class TestMontarAnalisePublicos:
    def test_classificacao_e_motivo_gerados(self):
        publico = Publico(id="p1", nome="RMKT LISTA", tipo="Remarketing / Publico personalizado")
        d = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=100.0, cliques=20, impressoes=1000, frequencia=1.0), publico, campanha_nome="Campanha X")
        analises = montar_analise_publicos([d], KPIS)
        assert len(analises) == 1
        a = analises[0]
        assert a.nome == "RMKT LISTA"
        assert a.tipo == "Remarketing / Publico personalizado"
        assert a.campanhas == ["Campanha X"]
        assert a.classificacao in {"excelente", "bom", "promissor", "atencao", "fraco"}
        assert a.motivo

    def test_sem_publico_usa_nome_do_conjunto(self):
        d = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=50.0, cliques=5, impressoes=500))
        analises = montar_analise_publicos([d], KPIS)
        assert analises[0].nome == "Conjunto A"
        assert analises[0].tipo == "Personalizado"

    def test_publico_saturado_classificado_com_motivo_de_saturacao(self):
        publico = Publico(id="p1", nome="Lista", tipo="Remarketing / Publico personalizado")
        d = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=50.0, cliques=5, impressoes=500, frequencia=15.0), publico)
        analises = montar_analise_publicos([d], KPIS)
        assert "satura" in analises[0].motivo.lower()


class TestMontarAnaliseCriativos:
    def test_criativo_com_dados_gera_diagnostico(self):
        criativo = Criativo(id="cr1", nome="Video Top", tipo="VIDEO", url_preview="https://x.com/thumb.jpg")
        d = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=200.0, cliques=10, impressoes=2000, frequencia=1.0), criativo, campanha_nome="Campanha X", criado_em=datetime(2026, 7, 9))
        analises = montar_analise_criativos([d], KPIS, hoje=date(2026, 7, 11))
        assert len(analises) == 1
        a = analises[0]
        assert a.nome == "Video Top"
        assert a.url_preview == "https://x.com/thumb.jpg"
        assert a.tempo_uso_dias == 2
        assert a.diagnostico

    def test_criativo_zero_conversao_gasto_alto_classificado_trocar(self):
        criativo = Criativo(id="cr1", nome="Fraco", tipo="IMAGE")
        d = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=100.0, cliques=2, impressoes=5000, frequencia=1.0, conversoes=0), criativo)
        analises = montar_analise_criativos([d], KPIS)
        assert analises[0].classificacao == "trocar"
        assert any("gastos sem nenhuma compra" in linha.lower() for linha in analises[0].diagnostico)

    def test_criativo_saturado_classificado_saturando(self):
        # gasto abaixo do limiar de desperdicio (GASTO_MINIMO_PARA_DESPERDICIO*2=40) para isolar
        # a classificacao de saturacao — com gasto alto E zero conversao, "trocar" tem prioridade
        # (ver test_criativo_zero_conversao_gasto_alto_classificado_trocar).
        criativo = Criativo(id="cr1", nome="Cansado", tipo="VIDEO")
        d = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=30.0, cliques=10, impressoes=1000, frequencia=5.0), criativo)
        analises = montar_analise_criativos([d], KPIS)
        assert analises[0].classificacao == "saturando"

    def test_variacao_diaria_aparece_no_diagnostico(self):
        criativo = Criativo(id="cr1", nome="X", tipo="VIDEO")
        d = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=50.0, cliques=10, impressoes=1000, frequencia=1.0), criativo)
        variacao = VariacaoDiaria(ctr_ontem=5.0, ctr_hoje=2.0)  # queda forte
        analises = montar_analise_criativos([d], KPIS, tendencias_por_ad={"ad1": variacao})
        assert any("ctr caiu" in linha.lower() for linha in analises[0].diagnostico)


class TestSugerirNovosPublicos:
    def test_sem_lookalike_sugere_criar_lookalike(self):
        publico = Publico(id="p1", nome="RMKT", tipo="Remarketing / Publico personalizado")
        d = DesempenhoPublico("as1", "C1", Metricas(gasto=10), publico)
        analises = montar_analise_publicos([d], KPIS)
        sugestoes = sugerir_novos_publicos(analises, None)
        titulos = [s.nome for s in sugestoes]
        assert any("lookalike 1%" in t.lower() for t in titulos)

    def test_com_lookalike_sugere_expandir_percentuais(self):
        publico = Publico(id="p1", nome="Semelhante (BR, 1%) - RMKT", tipo="Lookalike")
        d = DesempenhoPublico("as1", "C1", Metricas(gasto=10), publico)
        analises = montar_analise_publicos([d], KPIS)
        sugestoes = sugerir_novos_publicos(analises, None)
        titulos = [s.nome for s in sugestoes]
        assert any("2% e 5%" in t for t in titulos)
        assert not any(t.startswith("Lookalike 1%") for t in titulos)

    def test_nunca_sugere_publico_de_compradores_pronto_sem_volume(self):
        sugestoes = sugerir_novos_publicos([], Metricas(gasto=100, conversoes=1))
        sugestao_compradores = next(s for s in sugestoes if "compradores" in s.nome.lower())
        assert "ainda nao disponivel" in sugestao_compradores.nome.lower()
        assert sugestao_compradores.prioridade == "Baixa"

    def test_sugere_publico_de_compradores_com_volume_suficiente(self):
        sugestoes = sugerir_novos_publicos([], Metricas(gasto=100, conversoes=5, receita=500))
        sugestao_compradores = next(s for s in sugestoes if "compradores" in s.nome.lower())
        assert "ainda nao disponivel" not in sugestao_compradores.nome.lower()

    def test_sugestoes_de_funil_so_aparecem_com_dado_real(self):
        sugestoes_sem_funil = sugerir_novos_publicos([], Metricas(gasto=10))
        assert not any("addtocart" in s.nome.lower() for s in sugestoes_sem_funil)

        sugestoes_com_funil = sugerir_novos_publicos([], Metricas(gasto=10, add_to_cart=50))
        assert any("addtocart" in s.nome.lower() for s in sugestoes_com_funil)

    def test_toda_sugestao_tem_todos_os_campos_preenchidos(self):
        sugestoes = sugerir_novos_publicos([], Metricas(gasto=10))
        for s in sugestoes:
            assert s.motivo and s.hipotese and s.impacto_esperado and s.risco and s.prioridade and s.confianca


class TestRankingCampanhas:
    def _campanha(self, nome, gasto, ctr, cpm, freq, conversoes=0, receita=0.0):
        m = Metricas(gasto=gasto, cliques=int(gasto), impressoes=int(gasto * 100 / max(ctr, 0.01)), frequencia=freq, conversoes=conversoes, receita=receita)
        return DesempenhoCampanha(nome, nome, m, Classificacao.NEUTRA)

    def test_ranking_ordena_por_gasto(self):
        campanhas = [self._campanha("A", 100, 2.0, 10, 1.0), self._campanha("B", 500, 2.0, 10, 1.0), self._campanha("C", 50, 2.0, 10, 1.0)]
        ranking = montar_ranking_campanhas(campanhas, limite=2)
        assert ranking.mais_gastam[0].nome == "B"
        assert ranking.menos_gastam[0].nome == "C"

    def test_desperdicio_identifica_zero_conversao_gasto_alto(self):
        campanhas = [self._campanha("Desperdicio", 100, 1.0, 10, 1.0, conversoes=0), self._campanha("OK", 100, 1.0, 10, 1.0, conversoes=5, receita=500)]
        ranking = montar_ranking_campanhas(campanhas)
        nomes = [i.nome for i in ranking.maior_desperdicio]
        assert "Desperdicio" in nomes
        assert "OK" not in nomes


class TestDiagnosticarCampanha:
    def test_campanha_com_desperdicio_recomenda_pausar(self):
        m = Metricas(gasto=100.0, conversoes=0, cliques=5, impressoes=5000)
        c = DesempenhoCampanha("c1", "Campanha X", m, Classificacao.PERDEDORA)
        diag = diagnosticar_campanha(c, None)
        assert diag.pausar == "Sim"

    def test_campanha_com_retorno_recomenda_escalar(self):
        m = Metricas(gasto=100.0, conversoes=5, receita=500.0, cliques=20, impressoes=1000, frequencia=1.0)
        c = DesempenhoCampanha("c1", "Campanha Boa", m, Classificacao.VENCEDORA)
        diag = diagnosticar_campanha(c, None)
        assert diag.escalar == "Sim, com cautela"
        assert diag.pausar == "Nao"

    def test_respeita_kpis_alvo_customizado_em_vez_do_padrao_global(self):
        """Regressao: a funcao ignorava kpis_alvo e usava sempre CTR_MINIMO_PADRAO/FREQUENCIA_MAXIMA_PADRAO, diferente do resto do modulo."""
        m = Metricas(gasto=100.0, conversoes=5, receita=500.0, cliques=20, impressoes=1000, frequencia=1.0)  # ctr=2%
        c = DesempenhoCampanha("c1", "Campanha X", m, Classificacao.VENCEDORA)

        diag_padrao = diagnosticar_campanha(c, None)
        assert diag_padrao.melhorar == "Manter e monitorar"  # 2% >= CTR_MINIMO_PADRAO (1.0%)

        diag_customizado = diagnosticar_campanha(c, None, {"ctr_minimo_aceitavel": 5.0})
        assert diag_customizado.melhorar == "Revisar segmentacao/criativo"  # 2% < 5% configurado


class TestGerarProximosTestes:
    def test_gargalo_addtocart_gera_sugestao_de_copy(self):
        testes = gerar_proximos_testes([], [], gargalo_funil="Pagina -> Carrinho (AddToCart) tem a menor taxa")
        assert any(t.categoria == "Copy" for t in testes)

    def test_todo_teste_tem_todos_os_campos(self):
        testes = gerar_proximos_testes([], [], gargalo_funil="sem gargalo identificado")
        for t in testes:
            assert t.objetivo and t.hipotese and t.resultado_esperado and t.impacto_esperado and t.prioridade and t.confianca

    def test_todo_teste_tem_plano_operacional_completo(self):
        """orcamento inicial, tempo minimo, indicadores, quando encerrar e criterios de escalar — pedido explicitamente."""
        testes = gerar_proximos_testes([], [], gargalo_funil="sem gargalo identificado")
        for t in testes:
            assert t.orcamento_inicial_recomendado
            assert t.tempo_minimo_teste
            assert t.indicadores_avaliacao
            assert t.quando_encerrar
            assert t.criterios_escalar

    def test_teste_de_segmentacao_sugere_publico_e_aponta_para_ideias_de_interesses(self):
        publico_fraco = AnalisePublico(nome="Interesses amplos", tipo="Interesses", campanhas=[], conjuntos=[], metricas=Metricas(gasto=100), nota=20, classificacao="fraco", tendencia="Estavel", motivo="fraco")
        testes = gerar_proximos_testes([publico_fraco], [], gargalo_funil="sem gargalo identificado")
        teste_segmentacao = next(t for t in testes if t.categoria == "Segmentacao")
        assert teste_segmentacao.publico_sugerido
        assert "Interesses amplos" in teste_segmentacao.publico_sugerido


class TestMontarPlanoEstrategico:
    def test_campanha_com_desperdicio_vai_para_fazer_hoje_e_cortar(self):
        m = Metricas(gasto=100.0, conversoes=0, cliques=5, impressoes=5000)
        c = DesempenhoCampanha("c1", "Campanha Ruim", m, Classificacao.PERDEDORA)
        plano = montar_plano_estrategico([c], [], [], [])
        assert any("Campanha Ruim" in linha for linha in plano.fazer_hoje)
        assert any("Campanha Ruim" in linha for linha in plano.cortar)

    def test_campanha_boa_vai_para_investir_mais(self):
        m = Metricas(gasto=100.0, conversoes=5, receita=500.0, cliques=20, impressoes=1000)
        c = DesempenhoCampanha("c1", "Campanha Boa", m, Classificacao.VENCEDORA)
        plano = montar_plano_estrategico([c], [], [], [])
        assert any("Campanha Boa" in linha for linha in plano.investir_mais)

    def test_sem_dados_todas_as_secoes_tem_mensagem_padrao_em_vez_de_vazias(self):
        plano = montar_plano_estrategico([], [], [], [])
        assert plano.fazer_hoje and plano.fazer_semana and plano.evitar and plano.investir_mais and plano.cortar

    def test_nomes_de_campanha_com_apostrofo_nao_quebram_dedup_em_cortar(self):
        """
        Regressao: o dedup de `cortar` extraia o nome ja adicionado via
        `.split("'")[1]` em vez de usar o nome real do objeto. Para uma
        campanha em `desperdicio` chamada "Samba d'Elas", a extracao por
        posicao de aspas dava "Samba d" — fazendo uma campanha DIFERENTE,
        literalmente chamada "Samba d" (em `reduzir`), ser incorretamente
        tratada como duplicata e sumir de `cortar`.
        """
        m_desperdicio = Metricas(gasto=50.0, conversoes=0, cliques=5, impressoes=5000)
        m_reduzir = Metricas(gasto=100.0, conversoes=2, receita=50.0, cliques=20, impressoes=1000)  # roas 0.5
        c1 = DesempenhoCampanha("c1", "Samba d'Elas", m_desperdicio, Classificacao.PERDEDORA)
        c2 = DesempenhoCampanha("c2", "Samba d", m_reduzir, Classificacao.PERDEDORA)

        plano = montar_plano_estrategico([c1, c2], [], [], [])

        assert len(plano.cortar) == 2
        assert any("Samba d'Elas" in linha for linha in plano.cortar)
        assert any("reduzir orcamento" in linha and "Elas" not in linha for linha in plano.cortar)
