"""
Testes do motor de vereditos por entidade (Head de Growth).

Dados sinteticos, sem rede. Cobre as duas lentes de decisao (orcamento e
curadoria de ativo) em todas as 7 decisoes possiveis, mais a integracao
`gerar_todos_vereditos` para as 5 camadas (campanha/conjunto/anuncio/
publico/criativo).
"""

from __future__ import annotations

from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import DesempenhoCampanha, Classificacao
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.core.models import Criativo, Publico
from jdn_ai_manager.recommendations.models import Confianca
from jdn_ai_manager.recommendations.vereditos import (
    Decisao7,
    _decidir_ativo,
    _decidir_orcamento,
    gerar_todos_vereditos,
    vereditos_anuncios,
    vereditos_campanhas,
    vereditos_conjuntos,
    vereditos_criativos,
    vereditos_publicos,
)

KPIS = {"cpa_maximo_aceitavel": 20.0, "roas_minimo_aceitavel": 3.0, "frequencia_maxima_aceitavel": 3.0}


class TestDecidirOrcamento:
    def test_sem_gasto_continuar(self):
        decisao, motivo, confianca = _decidir_orcamento(Metricas(), KPIS, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA
        assert motivo

    def test_zero_conversao_gasto_baixo_continuar(self):
        decisao, _, _ = _decidir_orcamento(Metricas(gasto=5.0, conversoes=0), KPIS, 3.0)
        assert decisao == Decisao7.CONTINUAR

    def test_zero_conversao_gasto_moderado_pausar(self):
        decisao, motivo, confianca = _decidir_orcamento(Metricas(gasto=25.0, conversoes=0), KPIS, 3.0)
        assert decisao == Decisao7.PAUSAR
        assert confianca == Confianca.MEDIA
        assert "25" in motivo or "conversao" in motivo

    def test_zero_conversao_gasto_alto_excluir(self):
        decisao, _, confianca = _decidir_orcamento(Metricas(gasto=60.0, conversoes=0), KPIS, 3.0)
        assert decisao == Decisao7.EXCLUIR
        assert confianca == Confianca.ALTA

    def test_sem_kpis_configurados_continuar_baixa_confianca(self):
        decisao, _, confianca = _decidir_orcamento(Metricas(gasto=50.0, conversoes=3, receita=100.0), {}, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA

    def test_bate_kpis_com_espaco_de_frequencia_escalar(self):
        m = Metricas(gasto=100.0, conversoes=10, receita=1000.0, frequencia=1.5)  # cpa=10, roas=10
        decisao, motivo, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.ESCALAR
        assert confianca == Confianca.ALTA
        assert "escalar" not in motivo.lower() or "aumente" in motivo.lower()

    def test_bate_kpis_mas_frequencia_no_limite_duplicar(self):
        m = Metricas(gasto=100.0, conversoes=10, receita=1000.0, frequencia=3.5)
        decisao, _, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.DUPLICAR
        assert confianca == Confianca.ALTA

    def test_bate_so_um_kpi_continuar_media(self):
        # cpa=25 (acima do max 20), roas=10 (acima do min 3) -> bate roas, nao bate cpa
        m = Metricas(gasto=250.0, conversoes=10, receita=2500.0)
        decisao, _, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.MEDIA

    def test_nao_bate_nenhum_kpi_severidade_critica_pausar(self):
        # cpa=50 (> 2x o max de 20), roas=0.4 (< min 3) -> critica; 3 compras (amostra suficiente)
        m = Metricas(gasto=150.0, conversoes=3, receita=60.0)
        decisao, _, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.PAUSAR
        assert confianca == Confianca.ALTA

    def test_nao_bate_nenhum_kpi_severidade_moderada_reduzir(self):
        # cpa=25 (> max 20 mas nao > 2x), roas=0.8 (< min 3) -> moderada; 3 compras (amostra suficiente)
        m = Metricas(gasto=75.0, conversoes=3, receita=60.0)
        decisao, _, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.REDUZIR_ORCAMENTO
        assert confianca == Confianca.MEDIA

    def test_uma_ou_duas_compras_amostra_insuficiente_continuar(self):
        m = Metricas(gasto=50.0, conversoes=1, receita=20.0)
        decisao, motivo, confianca = _decidir_orcamento(m, KPIS, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA
        assert "amostra insuficiente" in motivo.lower()


class TestDecidirAtivo:
    def test_sem_gasto_continuar(self):
        decisao, _, confianca = _decidir_ativo(Metricas(), 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA

    def test_frequencia_alta_criar_variacao(self):
        m = Metricas(gasto=50.0, frequencia=3.5)
        decisao, _, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.CRIAR_VARIACAO
        assert confianca == Confianca.ALTA

    def test_zero_conversao_gasto_alto_excluir(self):
        m = Metricas(gasto=60.0, conversoes=0, frequencia=1.0)
        decisao, _, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.EXCLUIR
        assert confianca == Confianca.MEDIA

    def test_com_retorno_duplicar(self):
        m = Metricas(gasto=50.0, conversoes=5, receita=500.0, frequencia=1.0)
        decisao, _, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.DUPLICAR
        assert confianca == Confianca.MEDIA

    def test_roas_abaixo_do_ponto_de_equilibrio_nao_duplica(self):
        """ROAS < 1.0 significa prejuizo mesmo com conversoes — nunca deve ser 'Duplicar'."""
        m = Metricas(gasto=468.98, conversoes=8, receita=360.01, frequencia=1.92)  # roas ~0.77
        decisao, motivo, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert "0.77" in motivo
        assert "abaixo do limiar" in motivo.lower()

    def test_roas_abaixo_do_minimo_configurado_nao_duplica(self):
        """Com roas_minimo_aceitavel configurado, um ROAS positivo mas abaixo dele tambem nao deve duplicar."""
        m = Metricas(gasto=100.0, conversoes=5, receita=150.0, frequencia=1.0)  # roas=1.5, abaixo do minimo 3.0
        decisao, motivo, confianca = _decidir_ativo(m, 3.0, roas_min=3.0)
        assert decisao == Decisao7.CONTINUAR
        assert "1.50" in motivo

    def test_sem_sinal_forte_continuar(self):
        m = Metricas(gasto=5.0, conversoes=0, frequencia=1.0)
        decisao, _, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA

    def test_uma_compra_amostra_insuficiente_nao_duplica(self):
        m = Metricas(gasto=50.0, conversoes=1, receita=500.0, frequencia=1.0)
        decisao, motivo, confianca = _decidir_ativo(m, 3.0)
        assert decisao == Decisao7.CONTINUAR
        assert confianca == Confianca.BAIXA
        assert "amostra insuficiente" in motivo.lower()


class TestGeradoresPorEntidade:
    def test_vereditos_campanhas_mapeia_tipo_e_nome(self):
        c = DesempenhoCampanha("c1", "Campanha X", Metricas(gasto=100, conversoes=10, receita=1000), Classificacao.VENCEDORA, ["ok"])
        vereditos = vereditos_campanhas([c], KPIS)
        assert len(vereditos) == 1
        assert vereditos[0].tipo_entidade == "campanha"
        assert vereditos[0].nome == "Campanha X"
        assert vereditos[0].motivo

    def test_vereditos_conjuntos_mapeia_nome_conjunto(self):
        p = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=100, conversoes=10, receita=1000))
        vereditos = vereditos_conjuntos([p], KPIS)
        assert vereditos[0].tipo_entidade == "conjunto"
        assert vereditos[0].nome == "Conjunto A"

    def test_vereditos_publicos_usa_nome_do_publico_quando_disponivel(self):
        publico = Publico(id="pub1", nome="Fas de Pagode 18-35")
        p = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=50, frequencia=1.0), publico=publico)
        vereditos = vereditos_publicos([p], KPIS)
        assert vereditos[0].tipo_entidade == "publico"
        assert vereditos[0].nome == "Fas de Pagode 18-35"

    def test_vereditos_anuncios_usa_nome_do_anuncio_e_criativos_usa_nome_do_criativo(self):
        criativo = Criativo(id="cr1", nome="Video Top")
        cr = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=100, conversoes=10, receita=1000), criativo=criativo)
        ver_anuncio = vereditos_anuncios([cr], KPIS)
        ver_criativo = vereditos_criativos([cr], KPIS)
        assert ver_anuncio[0].tipo_entidade == "anuncio"
        assert ver_anuncio[0].nome == "Anuncio 1"
        assert ver_criativo[0].tipo_entidade == "criativo"
        assert ver_criativo[0].nome == "Video Top"

    def test_todo_veredito_tem_motivo_nao_vazio(self):
        c = DesempenhoCampanha("c1", "C", Metricas(), Classificacao.NEUTRA, [])
        for v in vereditos_campanhas([c], KPIS):
            assert v.motivo.strip()
            assert v.metricas_resumo.strip()


class TestGerarTodosVereditos:
    def test_sem_analise_retorna_dict_vazio_com_5_chaves(self):
        resultado = gerar_todos_vereditos(None, KPIS)
        assert set(resultado.keys()) == {"campanha", "conjunto", "anuncio", "publico", "criativo"}
        assert all(v == [] for v in resultado.values())

    def test_com_analise_popula_as_5_camadas(self):
        campanha = DesempenhoCampanha("c1", "C1", Metricas(gasto=100, conversoes=5, receita=500), Classificacao.NEUTRA, [])
        publico = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=100, conversoes=5, receita=500))
        criativo = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=100, conversoes=5, receita=500))
        analise = RelatorioAnalise(
            periodo="last_30d", resumo_geral=Metricas(),
            campanhas=[campanha], todos_publicos=[publico], todos_criativos=[criativo],
        )
        resultado = gerar_todos_vereditos(analise, KPIS)
        assert len(resultado["campanha"]) == 1
        assert len(resultado["conjunto"]) == 1
        assert len(resultado["anuncio"]) == 1
        assert len(resultado["publico"]) == 1
        assert len(resultado["criativo"]) == 1
