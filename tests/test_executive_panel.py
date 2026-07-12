"""
Testes do painel executivo HTML (Etapa 7).

Dados sinteticos, sem rede. Foco: o HTML gerado e valido/autocontido, dados
sao escapados corretamente (protecao contra injecao), e estados vazios
(sem vendas, sem meta) sao tratados sem quebrar.
"""

from __future__ import annotations

from datetime import date, datetime

from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.core.models import Venda
from jdn_ai_manager.recommendations.models import Confianca, Decisao, Prioridade, RelatorioDiario
from jdn_ai_manager.reports.executive_panel import gerar_painel_html, salvar_painel_html
from jdn_ai_manager.sales.sales_tracker import SalesTracker

EVENTO = EventoConfig({
    "evento": {"nome": "Juntou Deu Nisso"},
    "meta_vendas": {"meta_ingressos": 100, "preco_medio_ingresso": 50.0},
})


def _decisao(tema="Tema X", diagnostico="Diagnostico X") -> Decisao:
    return Decisao(
        tema=tema, pergunta="Pergunta?", diagnostico=diagnostico,
        evidencias=["Evidencia 1"], hipoteses=["Hipotese 1"], plano_de_acao=["Acao 1"],
        prioridade=Prioridade.ALTA, impacto_esperado="Impacto 1", confianca=Confianca.MEDIA,
    )


def _relatorio_diario(decisoes=None) -> RelatorioDiario:
    return RelatorioDiario(
        data_referencia=date(2026, 7, 11),
        resumo_executivo=["[ALTA] Tema X: Acao 1"],
        decisoes=decisoes if decisoes is not None else [_decisao()],
    )


class TestGerarPainelHtml:
    def test_html_valido_e_autocontido(self):
        html_gerado = gerar_painel_html(_relatorio_diario(), None, None, SalesTracker([]), EVENTO, datetime(2026, 7, 11, 10, 0))
        assert html_gerado.startswith("<!doctype html>")
        assert "Juntou Deu Nisso" in html_gerado
        assert "<script src=" not in html_gerado  # nenhum recurso externo

    def test_escapa_conteudo_perigoso(self):
        decisao_maliciosa = _decisao(tema="<script>alert(1)</script>", diagnostico="Normal")
        html_gerado = gerar_painel_html(
            _relatorio_diario([decisao_maliciosa]), None, None, SalesTracker([]), EVENTO, datetime(2026, 7, 11)
        )
        assert "<script>alert(1)</script>" not in html_gerado
        assert "&lt;script&gt;" in html_gerado

    def test_sem_vendas_mostra_estado_vazio(self):
        html_gerado = gerar_painel_html(_relatorio_diario(), None, None, SalesTracker([]), EVENTO, datetime(2026, 7, 11))
        assert "Nenhuma venda importada ainda" in html_gerado

    def test_com_vendas_mostra_grafico(self):
        vendas = [Venda(id="1", data_hora="2026-07-01T10:00:00", quantidade_ingressos=5, valor_total=250.0)]
        html_gerado = gerar_painel_html(_relatorio_diario(), None, None, SalesTracker(vendas), EVENTO, datetime(2026, 7, 11))
        assert "chart-vendas" in html_gerado
        assert "Nenhuma venda importada" not in html_gerado

    def test_meter_mostra_percentual(self):
        vendas = [Venda(id="1", data_hora="2026-07-01T10:00:00", quantidade_ingressos=25, valor_total=1250.0)]
        html_gerado = gerar_painel_html(_relatorio_diario(), None, None, SalesTracker(vendas), EVENTO, datetime(2026, 7, 11))
        assert "25 / 100 ingressos" in html_gerado
        assert "25.0%" in html_gerado

    def test_meta_nao_configurada_mostra_aviso(self):
        evento_sem_meta = EventoConfig({"evento": {"nome": "Evento"}})
        html_gerado = gerar_painel_html(_relatorio_diario(), None, None, SalesTracker([]), evento_sem_meta, datetime(2026, 7, 11))
        assert "meta_ingressos nao configurada" in html_gerado


class TestSalvarPainelHtml:
    def test_salva_arquivo_no_caminho_informado(self, tmp_path):
        destino = tmp_path / "subpasta" / "painel.html"
        caminho = salvar_painel_html(
            _relatorio_diario(), None, None, SalesTracker([]), EVENTO, datetime(2026, 7, 11), caminho=destino
        )
        assert caminho == destino
        assert destino.exists()
        assert "Juntou Deu Nisso" in destino.read_text(encoding="utf-8")
