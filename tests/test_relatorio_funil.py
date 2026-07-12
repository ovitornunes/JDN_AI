"""
Testes do relatorio diario do funil (modo sem Purchase).

Dados sinteticos, sem rede. Cobre: montagem do relatorio a partir de
vereditos/tendencia/config ja calculados, roteamento de melhor/pior
entidade, deteccao de gargalo do funil, e o renderizador de texto.
"""

from __future__ import annotations

from datetime import date, datetime

from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.tendencia import VariacaoMetrica
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.recommendations.models import Confianca
from jdn_ai_manager.recommendations.relatorio_funil import montar_relatorio_funil, renderizar_relatorio_funil_texto
from jdn_ai_manager.recommendations.vereditos import Decisao7, Veredito

EVENTO_VAZIO = EventoConfig({})
EVENTO_COM_MANUAIS = EventoConfig({
    "meta_vendas": {"meta_ingressos": 3500, "data_limite_meta": "2026-08-15"},
    "vendas_manuais": {
        "vendas_acumuladas": 422,
        "vendas_hoje": 10,
        "faturamento_acumulado": 21100.0,
        "investimento_acumulado": 5000.0,
    },
    "orcamento": {"orcamento_total_ads": 31000.0},
})


def _veredito(tipo, nome, decisao, confianca=Confianca.MEDIA, motivo="motivo teste") -> Veredito:
    return Veredito(tipo_entidade=tipo, entidade_id=nome, nome=nome, decisao=decisao, motivo=motivo, confianca=confianca, metricas_resumo="resumo")


def _relatorio_vazio() -> RelatorioAnalise:
    return RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas())


class TestMontarRelatorioFunil:
    def test_sem_dados_gera_relatorio_degradado_mas_completo(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert r.melhor_campanha is None
        assert r.pior_campanha is None
        assert "insuficientes" in r.gargalo_funil.lower() or "conectada" in r.gargalo_funil.lower()
        assert r.ritmo is None
        assert r.comparacao_investimento is None

    def test_melhor_e_pior_campanha_roteadas_corretamente(self):
        vereditos = {
            "campanha": [
                _veredito("campanha", "Campanha Boa", Decisao7.ESCALAR, Confianca.ALTA),
                _veredito("campanha", "Campanha Ruim", Decisao7.EXCLUIR, Confianca.ALTA),
                _veredito("campanha", "Campanha Neutra", Decisao7.CONTINUAR),
            ],
            "conjunto": [], "anuncio": [], "publico": [], "criativo": [],
        }
        r = montar_relatorio_funil(_relatorio_vazio(), vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert "Campanha Boa" in r.melhor_campanha
        assert "Campanha Ruim" in r.pior_campanha

    def test_sinais_fadiga_e_saturacao_nao_se_misturam(self):
        vereditos = {
            "campanha": [], "conjunto": [], "anuncio": [],
            "publico": [_veredito("publico", "Publico Saturado", Decisao7.CRIAR_VARIACAO)],
            "criativo": [_veredito("criativo", "Criativo Cansado", Decisao7.CRIAR_VARIACAO)],
        }
        r = montar_relatorio_funil(_relatorio_vazio(), vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert any("Criativo Cansado" in s for s in r.sinais_fadiga)
        assert not any("Publico Saturado" in s for s in r.sinais_fadiga)
        assert any("Publico Saturado" in s for s in r.sinais_saturacao)
        assert not any("Criativo Cansado" in s for s in r.sinais_saturacao)

    def test_ritmo_e_comparacao_investimento_vem_do_config_manual(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_COM_MANUAIS, date(2026, 7, 11))
        assert r.ritmo is not None
        assert r.ritmo.vendidos == 422
        assert r.comparacao_investimento is not None
        assert r.comparacao_investimento.investimento_acumulado == 5000.0

    def test_gargalo_funil_identifica_pior_estagio(self):
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(cliques=1000, view_content=900, add_to_cart=100, initiate_checkout=90)
        # taxa clique->pagina = 90%, pagina->carrinho = 11.1%, carrinho->checkout = 90%
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(analise, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert "Pagina -> Carrinho" in r.gargalo_funil
        assert r.confianca_gargalo == Confianca.ALTA


class TestRenderizarRelatorioFunilTexto:
    def test_contem_todas_as_secoes_pedidas(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)

        secoes_esperadas = [
            "RELATORIO DIARIO DO FUNIL",
            "O que esta melhorando",
            "O que esta piorando",
            "Melhores e piores",
            "Sinais de fadiga",
            "Gargalo do funil",
            "O que escalar",
            "O que manter",
            "O que reduzir",
            "O que observar",
            "O que testar",
            "O que verificar no rastreamento",
            "Ritmo de vendas",
            "Investimento x resultado geral",
        ]
        for secao in secoes_esperadas:
            assert secao in texto, f"secao ausente: {secao}"

    def test_tendencia_aparece_no_texto(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        tendencia = [VariacaoMetrica("CPM", 10.0, 20.0, -50.0, "melhorando")]
        r = montar_relatorio_funil(None, vereditos, tendencia, EVENTO_VAZIO, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)
        assert "CPM" in texto
        assert "10.00" in texto and "20.00" in texto


class TestMetricasGeraisGastoEOrcamento:
    def test_metricas_gerais_vem_do_resumo_geral_da_analise(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(cliques=500, impressoes=10000, gasto=300.0, view_content=200, add_to_cart=50, initiate_checkout=20)
        r = montar_relatorio_funil(analise, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert r.metricas_gerais is not None
        assert r.metricas_gerais.view_content == 200
        assert r.metricas_gerais.add_to_cart == 50
        assert r.metricas_gerais.initiate_checkout == 20

    def test_metricas_gerais_none_sem_meta_ads_conectada(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert r.metricas_gerais is None

    def test_gasto_hoje_e_gasto_7_dias_repassados_ao_relatorio(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(
            None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11),
            gasto_hoje=123.45, gasto_ultimos_7_dias=987.65,
        )
        assert r.gasto_hoje == 123.45
        assert r.gasto_ultimos_7_dias == 987.65

    def test_orcamento_restante_vem_do_config(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_COM_MANUAIS, date(2026, 7, 11))
        assert r.orcamento_restante is not None
        assert r.orcamento_restante.orcamento_total_ads == 31000.0
        assert r.orcamento_restante.investimento_acumulado == 5000.0
        assert r.orcamento_restante.restante == 26000.0

    def test_orcamento_restante_none_sem_orcamento_configurado(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        assert r.orcamento_restante is None


class TestRenderizarMetricasGeraisGastoEOrcamento:
    def test_texto_mostra_gasto_hoje_e_7_dias(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(
            None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11),
            gasto_hoje=123.45, gasto_ultimos_7_dias=987.65,
        )
        texto = renderizar_relatorio_funil_texto(r)
        assert "Gasto hoje" in texto
        assert "123.45" in texto or "123,45" in texto
        assert "Gasto ultimos 7 dias" in texto
        assert "987.65" in texto or "987,65" in texto

    def test_texto_sem_gasto_mostra_nao_verificado(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)
        assert "nao verificado" in texto

    def test_texto_mostra_metricas_gerais_quando_conectado(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(cliques=500, impressoes=10000, gasto=300.0, view_content=200, add_to_cart=50, initiate_checkout=20)
        r = montar_relatorio_funil(analise, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)
        assert "CTR" in texto
        assert "ViewContent: 200" in texto
        assert "AddToCart: 50" in texto
        assert "InitiateCheckout: 20" in texto

    def test_texto_mostra_orcamento_restante_quando_configurado(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_COM_MANUAIS, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)
        assert "Orcamento total planejado" in texto
        assert "Orcamento restante" in texto

    def test_texto_pede_preenchimento_sem_orcamento_configurado(self):
        vereditos = {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}
        r = montar_relatorio_funil(None, vereditos, [], EVENTO_VAZIO, date(2026, 7, 11))
        texto = renderizar_relatorio_funil_texto(r)
        assert "orcamento.orcamento_total_ads" in texto
