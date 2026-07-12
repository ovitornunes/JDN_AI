"""
Testes do Dashboard Executivo visual (Etapa 7.5).

Dados sinteticos, sem rede. Foco: o HTML gerado e valido/autocontido
(nenhum recurso externo), dados sao escapados corretamente, KPIs/graficos/
tabela/cards degradam sem quebrar quando faltam dados, e o arquivo e salvo
corretamente em disco.
"""

from __future__ import annotations

from datetime import date, datetime

from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.vendas_meta import montar_vendas_automaticas
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.core.models import Criativo, Publico
from jdn_ai_manager.recommendations.aprendizado import Aprendizado
from jdn_ai_manager.recommendations.ideias_publico import CatalogoIdeias, SugestaoInteresse
from jdn_ai_manager.recommendations.lab import (
    montar_analise_criativos,
    montar_analise_publicos,
    montar_plano_estrategico,
    sugerir_novos_publicos,
)
from jdn_ai_manager.recommendations.plano_acao import PlanoDeAcao
from jdn_ai_manager.recommendations.relatorio_funil import RelatorioFunil
from jdn_ai_manager.reports.executive_dashboard import gerar_dashboard_html, salvar_dashboard_html

KPIS_LAB = {"cpa_maximo_aceitavel": 15.0, "roas_minimo_aceitavel": 3.0, "ctr_minimo_aceitavel": 1.0, "frequencia_maxima_aceitavel": 3.0}

EVENTO = EventoConfig({
    "evento": {"nome": "Juntou Deu Nisso"},
    "meta_vendas": {"meta_ingressos": 3500},
    "vendas_manuais": {"vendas_acumuladas": 422},
})


def _plano(**overrides) -> PlanoDeAcao:
    base = dict(
        data_referencia=date(2026, 7, 11), status_geral="Atencao", chance_meta_pct=None,
        ingressos_vendidos=422, meta_ingressos=3500, faltam=3078, receita=0.0, investimento=746.10,
        cpa_atual=373.05, roas_atual=0.24,
    )
    base.update(overrides)
    return PlanoDeAcao(**base)


def _funil(**overrides) -> RelatorioFunil:
    base = dict(data_referencia=date(2026, 7, 11))
    base.update(overrides)
    return RelatorioFunil(**base)


class TestGerarDashboardHtml:
    def test_html_valido_e_autocontido(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11, 10, 0), _plano(), _funil(), None,
            meta_online=True, pixel_status="OK — disparo recente.",
        )
        assert html_gerado.startswith("<!doctype html>")
        assert "JDN AI Manager" in html_gerado
        assert "Juntou Deu Nisso" in html_gerado
        assert "<script src=" not in html_gerado
        assert 'href="http' not in html_gerado

    def test_escapa_conteudo_perigoso(self):
        plano = _plano(campanhas_aumentar=["<script>alert(1)</script>"])
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), plano, _funil(), None, meta_online=True, pixel_status="OK",
        )
        assert "<script>alert(1)</script>" not in html_gerado
        assert "&lt;script&gt;" in html_gerado

    def test_meta_offline_mostra_status_critico(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
        )
        assert "Meta Offline" in html_gerado
        assert 'data-status="critical"' in html_gerado

    def test_meta_online_mostra_status_bom(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK — disparo recente.",
        )
        assert "Meta Online" in html_gerado

    def test_kpis_com_metricas_gerais(self):
        m = Metricas(gasto=200.0, conversoes=2, receita=180.0, cliques=1518, impressoes=57368, frequencia=1.77)
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(metricas_gerais=m), None,
            meta_online=True, pixel_status="OK",
        )
        # cpa vem de metricas_gerais.cpa (200/2=100.00), nao de plano.cpa_atual (373.05) — confirma que o
        # card de KPI le do funil, nao do plano (as duas fontes podem divergir por periodo/nivel diferentes).
        assert "R$ 100,00" in html_gerado
        assert "kpi-value" in html_gerado

    def test_sem_campanhas_tabela_mostra_estado_vazio(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
        )
        assert "sem campanhas no periodo analisado" in html_gerado

    def test_com_campanhas_mostra_tabela_e_status(self):
        campanhas = [
            DesempenhoCampanha("c1", "Campanha Boa", Metricas(gasto=100, conversoes=10, receita=1000, frequencia=1.0), Classificacao.VENCEDORA),
            DesempenhoCampanha("c2", "Campanha Ruim", Metricas(gasto=100, conversoes=0, frequencia=1.0), Classificacao.PERDEDORA),
        ]

        ra = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), ra, meta_online=True, pixel_status="OK",
        )
        assert "Campanha Boa" in html_gerado
        assert "Campanha Ruim" in html_gerado
        assert "🟢" in html_gerado
        assert "🔴" in html_gerado

    def test_funil_com_dados_mostra_estagios(self):
        m = Metricas(gasto=100, view_content=1000, add_to_cart=100, initiate_checkout=50, conversoes=5, receita=500)
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(metricas_gerais=m), None, meta_online=True, pixel_status="OK",
        )
        assert "ViewContent" in html_gerado
        assert "AddToCart" in html_gerado
        assert "InitiateCheckout" in html_gerado
        assert "Purchase" in html_gerado
        assert "funil-fill" in html_gerado

    def test_resumo_executivo_no_maximo_dez_linhas(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
        )
        inicio = html_gerado.index('<ol class="resumo-lista">')
        fim = html_gerado.index("</ol>", inicio)
        trecho = html_gerado[inicio:fim]
        assert trecho.count("<li>") <= 10

    def test_auto_refresh_e_theme_toggle_presentes(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
        )
        assert "theme-toggle" in html_gerado
        assert "countdown" in html_gerado
        assert "location.reload" in html_gerado


class TestLaboratorioDePublicosECriativos:
    def _publico_analise(self):
        publico = Publico(id="p1", nome="RMKT LISTA", tipo="Remarketing / Publico personalizado")
        d = DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=100.0, cliques=20, impressoes=1000, frequencia=1.0), publico, campanha_nome="Campanha X")
        return montar_analise_publicos([d], KPIS_LAB)

    def _criativo_analise(self):
        criativo = Criativo(id="cr1", nome="Video Top", tipo="VIDEO", url_preview="https://scontent.example.com/thumb.jpg")
        d = DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=200.0, cliques=10, impressoes=2000, frequencia=1.0), criativo, campanha_nome="Campanha X")
        return montar_analise_criativos([d], KPIS_LAB)

    def test_central_campanhas_mostra_todas_as_metricas_e_nota(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha X", Metricas(gasto=100, conversoes=5, receita=500, cliques=20, impressoes=1000, frequencia=1.0, view_content=100, add_to_cart=20, initiate_checkout=10), Classificacao.VENCEDORA)]
        analise = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 11), _plano(), _funil(), analise, meta_online=True, pixel_status="OK")
        assert "Central de Campanhas" in html_gerado
        assert "Campanha X" in html_gerado
        assert "Acao recomendada" in html_gerado

    def test_central_publicos_mostra_analises_com_nota_e_tipo(self):
        analises = self._publico_analise()
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            analises_publicos=analises,
        )
        assert "RMKT LISTA" in html_gerado
        assert "Remarketing" in html_gerado

    def test_central_criativos_mostra_thumbnail_e_diagnostico(self):
        analises = self._criativo_analise()
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            analises_criativos=analises,
        )
        assert "Video Top" in html_gerado
        assert "scontent.example.com/thumb.jpg" in html_gerado
        assert "criativo-diagnostico" in html_gerado

    def test_sugestoes_de_publicos_nunca_afirmam_publico_existente_como_pronto_sem_volume(self):
        sugestoes = sugerir_novos_publicos([], Metricas(gasto=10, conversoes=1))
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            sugestoes_publicos=sugestoes,
        )
        assert "ainda nao disponivel" in html_gerado.lower()

    def test_resumo_diretor_no_topo_da_pagina(self):
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK")
        assert "Diretor de Marketing IA" in html_gerado
        assert html_gerado.index("Diretor de Marketing IA") < html_gerado.index("Central de Campanhas")

    def test_plano_estrategico_alimenta_resumo_diretor(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha Ruim", Metricas(gasto=100, conversoes=0, cliques=5, impressoes=5000), Classificacao.PERDEDORA)]
        plano_estrategico = montar_plano_estrategico(campanhas, [], [], [])
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            plano_estrategico=plano_estrategico,
        )
        assert "Campanha Ruim" in html_gerado

    def test_historico_mostra_tabela_de_janelas(self):
        janelas = [("Hoje", Metricas(gasto=100, cliques=10, impressoes=1000)), ("Ontem", Metricas(gasto=80, cliques=8, impressoes=900))]
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            historico=janelas,
        )
        assert "Historico" in html_gerado
        assert ">Hoje<" in html_gerado
        assert ">Ontem<" in html_gerado

    def test_alertas_inteligentes_mostram_campanha_vencedora(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha Boa", Metricas(gasto=100, conversoes=5, receita=500), Classificacao.VENCEDORA)]
        analise = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 11), _plano(), _funil(), analise, meta_online=True, pixel_status="OK")
        assert "Campanha vencedora" in html_gerado
        assert "Campanha Boa" in html_gerado

    def test_estrategias_ia_gera_frases_por_campanha(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha X", Metricas(gasto=100, cliques=20, impressoes=1000, conversoes=0), Classificacao.NEUTRA)]
        analise = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 11), _plano(), _funil(), analise, meta_online=True, pixel_status="OK")
        assert "Estrategias da IA" in html_gerado
        assert "Campanha X" in html_gerado

    def test_sem_dados_do_lab_secoes_degradam_sem_quebrar(self):
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.")
        assert html_gerado.startswith("<!doctype html>")
        assert "empty-state" in html_gerado


class TestIdeiasEAprendizado:
    def test_sem_catalogo_mostra_instrucao_de_como_gerar(self):
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK")
        assert "python main.py ideias-publico" in html_gerado

    def test_catalogo_mostra_interesse_confirmado_e_nao_encontrado(self):
        catalogo = CatalogoIdeias(
            gerado_em="2026-07-12T10:00:00",
            interesses_por_categoria={
                "Musica": [
                    SugestaoInteresse(categoria="Musica", termo_buscado="Pagode", encontrado=True, id="1", nome_confirmado="Pagode", tamanho_audiencia_min=1000, tamanho_audiencia_max=2000, nota="Confirmado na Meta."),
                    SugestaoInteresse(categoria="Musica", termo_buscado="TermoInventado", encontrado=False, nota="Nao encontrado — confirmar no Gerenciador de Anuncios."),
                ]
            },
        )
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            catalogo_ideias=catalogo,
        )
        assert "Pagode" in html_gerado
        assert "confirmado" in html_gerado.lower()
        assert "TermoInventado" in html_gerado
        assert "nao encontrado" in html_gerado.lower()

    def test_tipos_de_publico_sempre_presentes_no_catalogo(self):
        catalogo = CatalogoIdeias(gerado_em="2026-07-12T10:00:00", interesses_por_categoria={})
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            catalogo_ideias=catalogo,
        )
        assert "Lookalike 1%" in html_gerado
        assert "Advantage+" in html_gerado

    def test_sem_aprendizados_mostra_instrucao_de_como_registrar(self):
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK")
        assert "aprendizado registrar" in html_gerado

    def test_com_aprendizados_mostra_resumo(self):
        aprendizados = [Aprendizado(data="2026-07-10", titulo="Teste Lookalike", o_que_funcionou="CPA caiu", o_que_nao_funcionou="CTR igual", melhor_publico="Lookalike 1%")]
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            aprendizados=aprendizados,
        )
        assert "Teste Lookalike" in html_gerado
        assert "Lookalike 1%" in html_gerado

    def test_sugestao_de_teste_mostra_orcamento_tempo_e_criterios(self):
        from jdn_ai_manager.recommendations.lab import SugestaoTeste
        teste = SugestaoTeste(
            categoria="Publico", titulo="Testar Lookalike 1%", objetivo="obj", hipotese="hip",
            resultado_esperado="res", impacto_esperado="imp", prioridade="Alta", confianca="Media",
            publico_sugerido="Lookalike 1%", interesses_sugeridos=["Pagode"],
        )
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            sugestoes_testes=[teste],
        )
        assert "Orcamento inicial recomendado" in html_gerado
        assert "Criterios para escalar" in html_gerado
        assert "decisao final depende dos resultados" in html_gerado


class TestVendasAutomaticas:
    def test_indisponivel_mostra_mensagem_exata_e_conferencia_manual(self):
        vendas_auto = montar_vendas_automaticas([], [], datetime(2026, 7, 12))
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
            vendas_automaticas=vendas_auto,
        )
        assert "Vendas automaticas indisponiveis" in html_gerado
        assert "422" in html_gerado  # conferencia manual ainda aparece
        assert "MANUAL" in html_gerado

    def test_disponivel_mostra_vendas_hoje_ontem_7dias_e_badge_meta_purchase(self):
        historico = [
            ("Hoje", Metricas(gasto=100, conversoes=2, receita=180.0)),
            ("Ontem", Metricas(gasto=80, conversoes=0)),
            ("7 dias", Metricas(gasto=500, conversoes=5, receita=450.0)),
            ("30 dias", Metricas(gasto=700, conversoes=8, receita=720.0)),
        ]
        vendas_auto = montar_vendas_automaticas(historico, [], datetime(2026, 7, 12, 9, 30))
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            vendas_automaticas=vendas_auto,
        )
        assert "Vendas hoje" in html_gerado
        assert "Vendas ontem" in html_gerado
        assert "Vendas ultimos 7 dias" in html_gerado
        assert "META PURCHASE" in html_gerado
        assert "12/07/2026 09:30:00" in html_gerado

    def test_nunca_mostra_valor_antigo_como_atualizado_quando_indisponivel(self):
        """Sem Purchase, nenhum campo numerico de vendas automaticas (hoje/ontem/7d/periodo) deve aparecer preenchido."""
        vendas_auto = montar_vendas_automaticas([], [], datetime(2026, 7, 12))
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
            vendas_automaticas=vendas_auto,
        )
        assert "Vendas hoje" not in html_gerado
        assert "Vendas no periodo disponivel" not in html_gerado


class TestJDN2Ponto0:
    def test_home_hero_mostra_situacao_geral_e_12_fatos(self):
        campanhas = [
            DesempenhoCampanha("c1", "Campanha Boa", Metricas(gasto=100, conversoes=10, receita=1000, cliques=20, impressoes=1000, frequencia=1.0), Classificacao.VENCEDORA),
            DesempenhoCampanha("c2", "Campanha Ruim", Metricas(gasto=100, conversoes=0, cliques=5, impressoes=1000, frequencia=1.0), Classificacao.PERDEDORA),
        ]
        ra = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(status_geral="Bom"), _funil(), ra, meta_online=True, pixel_status="OK",
        )
        assert "Como estamos hoje" in html_gerado
        assert "home-status-geral" in html_gerado
        assert "Campanha Boa" in html_gerado
        assert "Principal problema" in html_gerado
        assert "Principal oportunidade" in html_gerado

    def test_home_hero_status_geral_desconhecido_nao_quebra(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(status_geral="Algo Novo"), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
        )
        assert 'data-status="warning"' in html_gerado

    def test_plano_conta_fosse_minha_usa_itens_do_plano_estrategico(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha Ruim", Metricas(gasto=100, conversoes=0, cliques=5, impressoes=5000), Classificacao.PERDEDORA)]
        plano_estrategico = montar_plano_estrategico(campanhas, [], [], [])
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=True, pixel_status="OK",
            plano_estrategico=plano_estrategico,
        )
        assert "O que eu faria se essa conta fosse minha" in html_gerado
        assert "08:00" in html_gerado

    def test_plano_conta_fosse_minha_sem_dados_mostra_estado_vazio(self):
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(), _funil(), None, meta_online=False, pixel_status="Nao verificado.",
        )
        assert "O que eu faria se essa conta fosse minha" in html_gerado
        assert "empty-state" in html_gerado

    def test_prioridades_do_dia_mostram_estrelas_de_confianca(self):
        from jdn_ai_manager.recommendations.plano_acao import ItemPrioridade
        prioridade = ItemPrioridade(
            numero=1, titulo="Pausar campanha ruim", descricao="Sem retorno ha 3 dias.",
            impacto_esperado="Economiza R$100/dia", urgencia="Imediata (hoje)", responsavel="Gestor de trafego",
            confianca="ALTA", impacto_financeiro_estimado=100.0,
        )
        html_gerado = gerar_dashboard_html(
            EVENTO, datetime(2026, 7, 12), _plano(prioridades=[prioridade]), _funil(), None, meta_online=True, pixel_status="OK",
        )
        assert "estrelas-confianca" in html_gerado
        assert "★★★" in html_gerado

    def test_tabela_de_campanhas_e_pesquisavel_e_ordenavel(self):
        campanhas = [DesempenhoCampanha("c1", "Campanha X", Metricas(gasto=100, conversoes=5, receita=500, cliques=20, impressoes=1000, frequencia=1.0), Classificacao.VENCEDORA)]
        ra = RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas(), campanhas=campanhas)
        html_gerado = gerar_dashboard_html(EVENTO, datetime(2026, 7, 12), _plano(), _funil(), ra, meta_online=True, pixel_status="OK")
        assert 'data-sortable="true"' in html_gerado
        assert 'class="tabela-busca"' in html_gerado
        assert "table[data-sortable=" in html_gerado  # JS de ordenacao presente


class TestSalvarDashboardHtml:
    def test_salva_arquivo_no_caminho_informado(self, tmp_path):
        destino = tmp_path / "subpasta" / "dashboard.html"
        caminho = salvar_dashboard_html(
            EVENTO, datetime(2026, 7, 11), _plano(), _funil(), None,
            meta_online=True, pixel_status="OK", caminho=destino,
        )
        assert caminho == destino
        assert destino.exists()
        assert "JDN AI Manager" in destino.read_text(encoding="utf-8")
