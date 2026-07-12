"""
Testes da traducao de metricas para linguagem simples (Etapa 8 / JDN AI Manager 2.0).

Cobre as frases-exemplo pedidas explicitamente (CTR baixo, CPM alto, CPA
dentro/fora da meta, ROAS) e o resumo em paragrafo por campanha.
"""

from __future__ import annotations

from jdn_ai_manager.recommendations.linguagem_simples import (
    interpretar_cpa,
    interpretar_cpm,
    interpretar_ctr,
    interpretar_frequencia,
    interpretar_roas,
    resumo_ia_campanha,
)

KPIS = {"cpa_maximo_aceitavel": 15.0, "roas_minimo_aceitavel": 3.0, "ctr_minimo_aceitavel": 1.0, "frequencia_maxima_aceitavel": 3.0}


class TestInterpretarCtr:
    def test_ctr_baixo_mensagem_esperada(self):
        texto = interpretar_ctr(0.3, ctr_min=1.0)
        assert "Poucas pessoas estao clicando" in texto
        assert "0.3%" in texto

    def test_ctr_zero(self):
        texto = interpretar_ctr(0.0)
        assert "Ninguem esta clicando" in texto

    def test_ctr_alto_mensagem_positiva(self):
        texto = interpretar_ctr(5.0, ctr_min=1.0)
        assert "Muita gente" in texto


class TestInterpretarCpm:
    def test_cpm_acima_da_media_mensagem_esperada(self):
        texto = interpretar_cpm(30.0, cpm_medio=10.0)
        assert "Meta esta cobrando caro" in texto
        assert "publico pequeno ou criativo saturado" in texto

    def test_cpm_abaixo_da_media(self):
        texto = interpretar_cpm(5.0, cpm_medio=10.0)
        assert "cobrando barato" in texto


class TestInterpretarCpa:
    def test_cpa_dentro_da_meta(self):
        texto = interpretar_cpa(45.0, cpa_max=50.0)
        assert "Cada venda esta custando" in texto
        assert "R$ 45,00" in texto
        assert "dentro da meta" in texto

    def test_cpa_acima_da_meta(self):
        texto = interpretar_cpa(60.0, cpa_max=50.0)
        assert "acima do que planejamos pagar" in texto

    def test_sem_venda_ainda(self):
        texto = interpretar_cpa(None)
        assert "nao houve nenhuma venda" in texto


class TestInterpretarRoas:
    def test_roas_positivo(self):
        texto = interpretar_roas(3.1)
        assert "Cada R$1 investido retornou R$3,10" in texto

    def test_roas_abaixo_de_um_e_prejuizo(self):
        texto = interpretar_roas(0.5)
        assert "prejuizo" in texto

    def test_sem_receita(self):
        texto = interpretar_roas(None)
        assert "Ainda nao ha receita confirmada" in texto


class TestInterpretarFrequencia:
    def test_frequencia_saturada(self):
        texto = interpretar_frequencia(4.0, freq_max=3.0)
        assert "cansa o publico" in texto

    def test_frequencia_saudavel(self):
        texto = interpretar_frequencia(1.0, freq_max=3.0)
        assert "ainda nao esta cansado" in texto


class TestResumoIaCampanha:
    def test_campanha_excelente(self):
        texto = resumo_ia_campanha("X", ctr=2.0, cpa=10.0, roas=5.0, frequencia=1.0, conversoes=5, gasto=100.0, kpis_alvo=KPIS)
        assert "continua excelente" in texto
        assert "espaco para escalar" in texto

    def test_campanha_desperdicando(self):
        texto = resumo_ia_campanha("X", ctr=0.5, cpa=None, roas=None, frequencia=1.0, conversoes=0, gasto=100.0, kpis_alvo=KPIS)
        assert "desperdicando orcamento" in texto

    def test_campanha_saturada_recomenda_trocar_criativo(self):
        texto = resumo_ia_campanha("X", ctr=1.0, cpa=10.0, roas=1.5, frequencia=5.0, conversoes=1, gasto=100.0, kpis_alvo=KPIS)
        assert "saturou" in texto or "Troque o criativo" in texto

    def test_campanha_sem_gasto(self):
        texto = resumo_ia_campanha("X", ctr=0, cpa=None, roas=None, frequencia=0, conversoes=0, gasto=0.0, kpis_alvo=KPIS)
        assert "nao gastou nada" in texto

    def test_campanha_amostra_pequena_pede_cautela(self):
        texto = resumo_ia_campanha("X", ctr=2.0, cpa=10.0, roas=5.0, frequencia=1.0, conversoes=1, gasto=50.0, kpis_alvo=KPIS)
        assert "ainda e cedo" in texto
