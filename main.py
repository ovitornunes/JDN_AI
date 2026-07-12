"""
Ponto de entrada do JDN AI Manager.

Comando `status`: valida a configuracao estrutural do sistema (settings +
config_evento.json), sem chamar a Meta Ads API.

Comandos `meta *`: usam a integracao somente-leitura com a Meta Marketing
API (ver `jdn_ai_manager.integrations.meta_ads`). So funcionam depois que o
arquivo `.env` for preenchido com META_ACCESS_TOKEN e META_AD_ACCOUNT_ID.
Nenhum desses comandos altera nada na Meta — todos sao apenas consultas.

Comando `analisar`: roda o motor de analise (Etapa 4) — busca insights de
campanhas/conjuntos/anuncios e classifica desempenho contra os KPIs-alvo de
`config_evento.json`. Tambem somente leitura.

Comandos `vendas *`: importam e consolidam vendas de ingressos a partir de
CSV (Etapa 5). Nao ha integracao automatica com a plataforma de ticketing
ainda — a entrada e manual, por arquivo.

Comando `prever`: roda o motor de previsao (Etapa 6) — cenarios pessimista/
realista/otimista de atingimento da meta, a partir do ritmo real de vendas
importadas, mais status dos lotes. Com `--incluir-ads`, tambem correlaciona
gasto diario em ads (Meta, somente leitura) com vendas diarias reais.

Comando `diretor`: roda o Diretor de Marketing IA (Etapa 7) — sintetiza
analytics + previsao + vendas em decisoes diarias completas (diagnostico,
evidencias, hipoteses, plano de acao, prioridade, impacto esperado,
confianca), impressas no terminal. Nunca executa nenhuma acao sobre a Meta.

Comando `painel`: gera o painel executivo HTML (reports/painel_executivo.html)
com o mesmo relatorio do Diretor, para abrir no navegador todos os dias.

Comando `plano-de-acao`: Centro de Decisoes — o mesmo relatorio do Diretor,
consolidado no formato fixo "GESTOR IA - PLANO DE ACAO" (status geral,
chance de bater a meta, prioridades ordenadas por impacto financeiro,
campanhas/criativos/publicos a ajustar, alertas, previsao em multiplos
horizontes, resumo executivo). Saida em texto simples, pensada para no
futuro ser enviada por WhatsApp/Telegram/E-mail — nada disso e enviado
automaticamente ainda, so o texto e gerado.

Uso:
    python main.py status
    python main.py meta testar-conexao
    python main.py meta campanhas
    python main.py meta conjuntos --campanha-id 123
    python main.py meta anuncios --conjunto-id 456
    python main.py meta insights --nivel campaign --date-preset last_7d
    python main.py analisar --date-preset last_30d
    python main.py vendas importar --arquivo data/raw/vendas/export.csv
    python main.py vendas resumo
    python main.py prever
    python main.py prever --incluir-ads
    python main.py diretor
    python main.py painel --abrir
    python main.py plano-de-acao
    python main.py plano-de-acao --salvar relatorio.txt
"""

from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from jdn_ai_manager.analytics import MotorAnalise, agregar, montar_vendas_automaticas
from jdn_ai_manager.config import get_settings, get_evento_config
from jdn_ai_manager.core.exceptions import ConfiguracaoInvalidaError
from jdn_ai_manager.integrations.meta_ads import MetaAdsClient, MetaAdsError
from jdn_ai_manager.prediction import GoalPredictor, analisar_lotes, correlacionar_gasto_vendas
from jdn_ai_manager.recommendations import (
    NOMES_TIPO_ENTIDADE,
    DiretorMarketingIA,
    Prioridade,
    RelatorioDiario,
    Veredito,
    montar_plano_de_acao,
    montar_relatorio_funil,
    renderizar_plano_texto,
    renderizar_relatorio_funil_texto,
)
from jdn_ai_manager.recommendations.lab import (
    VariacaoDiaria,
    gerar_proximos_testes,
    montar_analise_criativos,
    montar_analise_publicos,
    montar_plano_estrategico,
    sugerir_novos_publicos,
)
from jdn_ai_manager.reports import salvar_dashboard_html, salvar_painel_html
from jdn_ai_manager.sales import SalesTracker, VendaImportError, VendasStore, importar_csv
from jdn_ai_manager.recommendations.aprendizado import Aprendizado, carregar_aprendizados, registrar_aprendizado
from jdn_ai_manager.recommendations.ideias_publico import carregar_catalogo, montar_catalogo_ideias, salvar_catalogo
from jdn_ai_manager.server import GerenciadorAtualizacao, ResultadoGeracao, montar_servidor
from jdn_ai_manager.utils import get_logger

# Forca UTF-8 na saida padrao. Sem isso, em consoles Windows com codepage
# legado (cp1252), qualquer texto com emoji (ex.: o Plano de Acao) ou acento
# fora do cp1252 derruba o comando com UnicodeEncodeError, em vez de so
# exibir errado — isto evita o crash, nao apenas a exibicao mojibake.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

app = typer.Typer(help="JDN AI Manager — gestor inteligente do evento Juntou Deu Nisso.")
meta_app = typer.Typer(help="Consultas somente-leitura a Meta Marketing API.")
app.add_typer(meta_app, name="meta")
vendas_app = typer.Typer(help="Importacao e consolidacao de vendas de ingressos.")
app.add_typer(vendas_app, name="vendas")
aprendizado_app = typer.Typer(help="Registro de aprendizado continuo entre testes de publico/criativo.")
app.add_typer(aprendizado_app, name="aprendizado")

console = Console()
logger = get_logger()


@app.command()
def status() -> None:
    """Exibe o status atual da configuracao do projeto (sem conectar a nenhuma API)."""
    settings = get_settings()
    evento = get_evento_config()

    logger.info("Verificando status da configuracao do JDN AI Manager.")

    table = Table(title="JDN AI Manager — Status da configuracao")
    table.add_column("Item")
    table.add_column("Valor")

    table.add_row("Ambiente", settings.app_env)
    table.add_row("Evento", evento.nome_evento or "(nao definido)")
    table.add_row("Meta de ingressos", str(evento.meta_ingressos))
    table.add_row("Ingressos vendidos (config)", str(evento.ingressos_vendidos))
    table.add_row("Credenciais Meta configuradas", "sim" if settings.has_meta_credentials() else "nao")

    console.print(table)
    console.print(
        "\n[yellow]Nenhuma integracao com a Meta Ads API esta ativa nesta etapa.[/yellow]"
    )


def _cliente_meta_ads() -> MetaAdsClient | None:
    """Instancia o MetaAdsClient, exibindo uma mensagem amigavel se o .env nao estiver pronto."""
    try:
        return MetaAdsClient()
    except ConfiguracaoInvalidaError as exc:
        console.print(f"[red]{exc}[/red]")
        return None


@meta_app.command("testar-conexao")
def meta_testar_conexao() -> None:
    """Verifica se o token e a conta configurados no .env sao validos (nao altera nada)."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)
    try:
        conta = cliente.testar_conexao()
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao conectar na Meta Ads API: {exc}[/red]")
        raise typer.Exit(code=1)

    console.print(f"[green]Conexao OK.[/green] Conta: {conta.get('name')} ({conta.get('id')})")


@meta_app.command("campanhas")
def meta_campanhas() -> None:
    """Lista as campanhas da conta configurada (somente leitura)."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)
    try:
        campanhas = cliente.listar_campanhas()
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao buscar campanhas: {exc}[/red]")
        raise typer.Exit(code=1)

    table = Table(title="Campanhas")
    table.add_column("ID")
    table.add_column("Nome")
    table.add_column("Status")
    table.add_column("Objetivo")
    for c in campanhas:
        table.add_row(c.id, c.nome, c.status.value, c.objetivo)
    console.print(table)


@meta_app.command("conjuntos")
def meta_conjuntos(campanha_id: str = typer.Option(None, "--campanha-id")) -> None:
    """Lista conjuntos de anuncios, opcionalmente filtrando por campanha (somente leitura)."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)
    try:
        conjuntos = cliente.listar_conjuntos(campanha_id=campanha_id)
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao buscar conjuntos: {exc}[/red]")
        raise typer.Exit(code=1)

    table = Table(title="Conjuntos de anuncios")
    table.add_column("ID")
    table.add_column("Nome")
    table.add_column("Status")
    table.add_column("Orcamento diario")
    for c in conjuntos:
        table.add_row(c.id, c.nome, c.status.value, str(c.orcamento_diario))
    console.print(table)


@meta_app.command("anuncios")
def meta_anuncios(conjunto_id: str = typer.Option(None, "--conjunto-id")) -> None:
    """Lista anuncios, opcionalmente filtrando por conjunto (somente leitura)."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)
    try:
        anuncios = cliente.listar_anuncios(conjunto_id=conjunto_id)
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao buscar anuncios: {exc}[/red]")
        raise typer.Exit(code=1)

    table = Table(title="Anuncios")
    table.add_column("ID")
    table.add_column("Nome")
    table.add_column("Status")
    table.add_column("Criativo")
    for a in anuncios:
        table.add_row(a.id, a.nome, a.status.value, a.criativo.nome if a.criativo else "-")
    console.print(table)


@meta_app.command("insights")
def meta_insights(
    nivel: str = typer.Option("campaign", "--nivel", help="account, campaign, adset ou ad"),
    date_preset: str = typer.Option("last_7d", "--date-preset"),
    object_id: str = typer.Option(None, "--object-id"),
) -> None:
    """Busca metricas/insights no nivel informado (somente leitura)."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)
    try:
        insights = cliente.buscar_insights(nivel=nivel, object_id=object_id, date_preset=date_preset)
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao buscar insights: {exc}[/red]")
        raise typer.Exit(code=1)

    table = Table(title=f"Insights ({nivel}, {date_preset})")
    table.add_column("Periodo")
    table.add_column("Nome")
    table.add_column("Impressoes")
    table.add_column("Cliques")
    table.add_column("Gasto")
    table.add_column("CTR")
    for i in insights:
        nome = i.ad_name or i.adset_name or i.campaign_name or "-"
        table.add_row(f"{i.date_start} a {i.date_stop}", nome, str(i.impressions), str(i.clicks), str(i.spend), str(i.ctr))
    console.print(table)


@app.command("analisar")
def analisar(date_preset: str = typer.Option("last_30d", "--date-preset")) -> None:
    """Roda o motor de analise (somente leitura): classifica campanhas e ranqueia publicos/criativos."""
    cliente = _cliente_meta_ads()
    if cliente is None:
        raise typer.Exit(code=1)

    evento = get_evento_config()
    if not any(evento.kpis_alvo.get(chave) for chave in ("cpa_maximo_aceitavel", "roas_minimo_aceitavel")):
        console.print(
            "[yellow]Aviso: kpis_alvo (cpa_maximo_aceitavel/roas_minimo_aceitavel) nao definidos em "
            "config_evento.json — campanhas serao classificadas como NEUTRA ate voce preencher esses valores.[/yellow]\n"
        )

    try:
        relatorio = MotorAnalise(cliente).analisar(date_preset=date_preset)
    except MetaAdsError as exc:
        console.print(f"[red]Falha ao rodar o motor de analise: {exc}[/red]")
        raise typer.Exit(code=1)

    r = relatorio.resumo_geral
    console.print(
        f"[bold]Resumo geral ({date_preset}):[/bold] gasto R$ {r.gasto:.2f} | "
        f"receita R$ {r.receita:.2f} | conversoes {r.conversoes} | "
        f"ROAS {r.roas if r.roas is not None else '-'} | CPA {r.cpa if r.cpa is not None else '-'}\n"
    )

    tabela_campanhas = Table(title="Campanhas (ordenadas por ROAS)")
    for coluna in ["Nome", "Classificacao", "Gasto", "Conversoes", "CPA", "ROAS", "CTR"]:
        tabela_campanhas.add_column(coluna)
    for d in relatorio.campanhas:
        m = d.metricas
        tabela_campanhas.add_row(
            d.nome,
            d.classificacao.value,
            f"R$ {m.gasto:.2f}",
            str(m.conversoes),
            f"{m.cpa:.2f}" if m.cpa is not None else "-",
            f"{m.roas:.2f}" if m.roas is not None else "-",
            f"{m.ctr:.2f}%",
        )
    console.print(tabela_campanhas)

    tabela_publicos = Table(title="Melhores publicos (conjuntos de anuncios)")
    for coluna in ["Conjunto", "Gasto", "Conversoes", "CPA", "ROAS", "CTR"]:
        tabela_publicos.add_column(coluna)
    for d in relatorio.melhores_publicos:
        m = d.metricas
        tabela_publicos.add_row(
            d.nome_conjunto,
            f"R$ {m.gasto:.2f}",
            str(m.conversoes),
            f"{m.cpa:.2f}" if m.cpa is not None else "-",
            f"{m.roas:.2f}" if m.roas is not None else "-",
            f"{m.ctr:.2f}%",
        )
    console.print(tabela_publicos)

    tabela_criativos = Table(title="Melhores criativos (anuncios)")
    for coluna in ["Anuncio", "Gasto", "Conversoes", "CPA", "ROAS", "CTR"]:
        tabela_criativos.add_column(coluna)
    for d in relatorio.melhores_criativos:
        m = d.metricas
        tabela_criativos.add_row(
            d.nome_anuncio,
            f"R$ {m.gasto:.2f}",
            str(m.conversoes),
            f"{m.cpa:.2f}" if m.cpa is not None else "-",
            f"{m.roas:.2f}" if m.roas is not None else "-",
            f"{m.ctr:.2f}%",
        )
    console.print(tabela_criativos)


@vendas_app.command("importar")
def vendas_importar(
    arquivo: str = typer.Option(..., "--arquivo", help="Caminho do CSV de vendas"),
    separador: str = typer.Option(",", "--separador"),
) -> None:
    """Importa um CSV de vendas e mescla com o consolidado local (deduplicado por id)."""
    try:
        novas_vendas = importar_csv(arquivo, separador=separador)
    except VendaImportError as exc:
        console.print(f"[red]Falha ao importar '{arquivo}': {exc}[/red]")
        raise typer.Exit(code=1)

    store = VendasStore()
    consolidado = store.mesclar(novas_vendas)

    console.print(
        f"[green]{len(novas_vendas)} vendas lidas de '{arquivo}'.[/green] "
        f"Consolidado local agora tem {len(consolidado)} vendas (deduplicadas por id)."
    )


@vendas_app.command("resumo")
def vendas_resumo() -> None:
    """Mostra o resumo consolidado de vendas: totais, por lote, por dia, por origem e progresso da meta."""
    store = VendasStore()
    vendas = store.carregar()
    if not vendas:
        console.print(
            "[yellow]Nenhuma venda importada ainda. Use 'python main.py vendas importar --arquivo <csv>'.[/yellow]"
        )
        return

    tracker = SalesTracker(vendas)
    evento = get_evento_config()

    console.print(
        f"[bold]Total:[/bold] {tracker.total_ingressos_vendidos()} ingressos | "
        f"R$ {tracker.total_arrecadado():.2f} arrecadados\n"
    )

    if evento.meta_ingressos:
        progresso = tracker.progresso_meta(evento.meta_ingressos)
        console.print(
            f"[bold]Progresso da meta:[/bold] {progresso.vendidos}/{progresso.meta_ingressos} "
            f"({progresso.percentual:.1f}%) — faltam {progresso.faltam} ingressos\n"
        )
    else:
        console.print(
            "[yellow]meta_ingressos nao definida em config_evento.json — progresso nao calculado.[/yellow]\n"
        )

    def _tabela(titulo: str, coluna_chave: str, grupos) -> Table:
        tabela = Table(title=titulo)
        tabela.add_column(coluna_chave)
        tabela.add_column("Ingressos")
        tabela.add_column("Valor")
        for g in grupos:
            tabela.add_row(g.chave, str(g.quantidade_ingressos), f"R$ {g.valor_total:.2f}")
        return tabela

    console.print(_tabela("Vendas por lote", "Lote", tracker.por_lote()))
    console.print(_tabela("Vendas por dia", "Dia", tracker.por_dia()))
    console.print(_tabela("Vendas por origem", "Origem", tracker.por_origem()))


@app.command("prever")
def prever(
    incluir_ads: bool = typer.Option(
        False, "--incluir-ads", help="Correlaciona gasto diario em ads (Meta, somente leitura) com vendas diarias reais"
    ),
) -> None:
    """Roda o motor de previsao: cenarios pessimista/realista/otimista + status dos lotes."""
    evento = get_evento_config()
    vendas = VendasStore().carregar()

    if not vendas:
        console.print(
            "[yellow]Nenhuma venda importada ainda. Use 'python main.py vendas importar --arquivo <csv>'.[/yellow]"
        )
        return
    if not evento.meta_ingressos:
        console.print("[red]meta_ingressos nao definida em config_evento.json — nao e possivel prever.[/red]")
        raise typer.Exit(code=1)
    if not evento.data_limite_meta:
        console.print("[red]data_limite_meta nao definida em config_evento.json — nao e possivel prever.[/red]")
        raise typer.Exit(code=1)

    tracker = SalesTracker(vendas)
    data_referencia = date.today()
    cenarios = GoalPredictor(tracker, meta_ingressos=evento.meta_ingressos).prever_cenarios(
        data_limite=evento.data_limite_meta, data_referencia=data_referencia
    )

    console.print(
        f"[bold]Vendidos ate hoje ({data_referencia}):[/bold] {cenarios.ingressos_vendidos}/{cenarios.meta_ingressos} "
        f"| faltam {cenarios.dias_restantes} dias ate {cenarios.data_limite}\n"
    )

    tabela = Table(title="Cenarios de previsao")
    for coluna in ["Cenario", "Ritmo/dia", "Projecao na data limite", "Atinge a meta?", "Data projetada da meta"]:
        tabela.add_column(coluna)
    for cenario in (cenarios.pessimista, cenarios.realista, cenarios.otimista):
        tabela.add_row(
            cenario.nome,
            f"{cenario.ritmo_diario:.2f}",
            f"{cenario.projecao_ingressos_na_data_limite:.0f}",
            "sim" if cenario.atingira_meta else "nao",
            str(cenario.data_projetada_meta) if cenario.data_projetada_meta else "-",
        )
    console.print(tabela)

    if evento.lotes:
        tabela_lotes = Table(title="Status dos lotes")
        for coluna in ["Lote", "Preco", "Vendidos", "Disponivel", "% esgotado", "Ativo?", "Dias restantes do lote"]:
            tabela_lotes.add_column(coluna)
        for lote in analisar_lotes(evento.lotes, tracker, data_referencia):
            tabela_lotes.add_row(
                lote.nome,
                f"R$ {lote.preco:.2f}",
                str(lote.vendidos),
                str(lote.quantidade_disponivel),
                f"{lote.percentual_esgotado:.1f}%",
                "sim" if lote.esta_ativo else "nao",
                str(lote.dias_restantes_do_lote) if lote.dias_restantes_do_lote is not None else "-",
            )
        console.print(tabela_lotes)

    if incluir_ads:
        cliente = _cliente_meta_ads()
        if cliente is None:
            raise typer.Exit(code=1)
        try:
            primeira_venda = min(v.data_hora.date() for v in vendas)
            insights_diarios = cliente.buscar_metricas_por_periodo(
                nivel="account", desde=primeira_venda.isoformat(), ate=data_referencia.isoformat(), quebrar_por_dia=True
            )
        except MetaAdsError as exc:
            console.print(f"[red]Falha ao buscar gasto diario para correlacao: {exc}[/red]")
            raise typer.Exit(code=1)

        resultado = correlacionar_gasto_vendas(insights_diarios, tracker)
        if resultado["correlacao"] is None:
            console.print(
                f"\n[yellow]Correlacao gasto x vendas: dados insuficientes "
                f"({resultado['dias_com_dados_em_comum']} dias em comum).[/yellow]"
            )
        else:
            console.print(
                f"\n[bold]Correlacao gasto diario x vendas diarias:[/bold] "
                f"{resultado['correlacao']:.2f} ({resultado['dias_com_dados_em_comum']} dias em comum). "
                "Correlacao nao implica causalidade — e usa vendas reais da ticketing, nao conversoes atribuidas pela Meta."
            )


_PRESET_DIAS = {"today": 0, "yesterday": 1, "last_3d": 2, "last_7d": 6, "last_14d": 13, "last_28d": 27, "last_30d": 29, "last_90d": 89}


def _resolver_intervalo_explicito(date_preset: str, hoje: date) -> tuple[date, date] | None:
    """
    Traduz presets 'rolantes' comuns da Meta (last_7d/last_30d/etc.) em um
    intervalo de datas explicito. Necessario porque esses presets tem atraso
    de consolidacao e podem EXCLUIR o gasto/conversoes de HOJE mesmo que ja
    tenham acontecido de verdade (bug real encontrado em producao nesta
    conta — ver docs/PLANO_DESENVOLVIMENTO.md: `date_preset="today"` mostrava
    16 compras reais no dia, mas `date_preset="last_30d"` mostrava 0). Um
    intervalo de datas explicito nao sofre esse atraso. Presets nao mapeados
    (ex.: "this_month") continuam usando o preset da Meta normalmente.
    """
    dias = _PRESET_DIAS.get(date_preset)
    if dias is None:
        return None
    if date_preset == "yesterday":
        d = hoje - timedelta(days=1)
        return d, d
    return hoje - timedelta(days=dias), hoje


def _montar_relatorio_diario(date_preset: str):
    """
    Monta tudo que o Diretor de Marketing IA precisa: analise da Meta (se
    conectada), previsao de meta (se vendas/meta configuradas), status dos
    lotes e o rastreador de vendas. Degrada graciosamente quando alguma
    fonte de dados nao esta disponivel — o Diretor sempre responde as 14
    perguntas, explicando o que falta quando for o caso.
    """
    # get_evento_config() e @lru_cache — sem limpar, um processo de vida longa
    # (modo --server/--watch) nunca veria edicoes feitas em config_evento.json
    # depois da primeira leitura (bug real: editar vendas_manuais.vendas_acumuladas
    # com o servidor ja rodando nao tinha efeito ate reiniciar o processo).
    get_evento_config.cache_clear()
    evento = get_evento_config()
    vendas = VendasStore().carregar()
    tracker = SalesTracker(vendas)
    data_referencia = date.today()

    relatorio_analise = None
    try:
        cliente = MetaAdsClient()
    except ConfiguracaoInvalidaError:
        cliente = None

    if cliente is not None:
        try:
            intervalo = _resolver_intervalo_explicito(date_preset, data_referencia)
            if intervalo:
                relatorio_analise = MotorAnalise(cliente).analisar(date_preset=date_preset, desde=intervalo[0], ate=intervalo[1])
            else:
                relatorio_analise = MotorAnalise(cliente).analisar(date_preset=date_preset)
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar dados da Meta ({exc}). Prosseguindo sem analise de campanhas.[/yellow]")

    cenarios = None
    if vendas and evento.meta_ingressos and evento.data_limite_meta:
        cenarios = GoalPredictor(tracker, meta_ingressos=evento.meta_ingressos).prever_cenarios(
            data_limite=evento.data_limite_meta, data_referencia=data_referencia
        )

    status_lotes = analisar_lotes(evento.lotes, tracker, data_referencia) if evento.lotes else []

    diretor = DiretorMarketingIA(
        relatorio_analise=relatorio_analise,
        cenarios_previsao=cenarios,
        sales_tracker=tracker,
        evento_config=evento,
        data_referencia=data_referencia,
        status_lotes=status_lotes,
    )
    relatorio_diario = diretor.gerar_relatorio_diario()
    return relatorio_diario, relatorio_analise, cenarios, tracker, evento, cliente


def _imprimir_relatorio_diario(relatorio: RelatorioDiario) -> None:
    console.print(f"\n[bold]Diretor de Marketing IA — {relatorio.data_referencia}[/bold]\n")

    console.print("[bold underline]O que fazer hoje[/bold underline]")
    for item in relatorio.resumo_executivo:
        console.print(f"  - {item}")
    console.print()

    cores = {Prioridade.ALTA: "red", Prioridade.MEDIA: "yellow", Prioridade.BAIXA: "green"}
    for d in relatorio.decisoes_por_prioridade():
        cor = cores[d.prioridade]
        titulo = f"[{cor}]{d.prioridade.value}[/{cor}] {d.tema} — {d.pergunta}"

        linhas = [f"[bold]Diagnostico:[/bold] {d.diagnostico}", "", "[bold]Evidencias:[/bold]"]
        linhas += [f"  - {e}" for e in d.evidencias]
        linhas += ["", "[bold]Hipoteses:[/bold]"]
        linhas += [f"  - {h}" for h in d.hipoteses]
        linhas += ["", "[bold]Plano de acao:[/bold]"]
        linhas += [f"  {i + 1}. {a}" for i, a in enumerate(d.plano_de_acao)]
        linhas += ["", f"[bold]Impacto esperado:[/bold] {d.impacto_esperado}"]
        linhas += [f"[bold]Confianca:[/bold] {d.confianca.value}"]

        console.print(Panel("\n".join(linhas), title=titulo, expand=True))


_CORES_VEREDITO = {
    "Escalar": "green",
    "Duplicar": "green",
    "Continuar": "cyan",
    "Reduzir orcamento": "yellow",
    "Criar variacao": "yellow",
    "Pausar": "red",
    "Excluir": "red",
}


def _imprimir_vereditos(vereditos: dict[str, list[Veredito]]) -> None:
    """Head de Growth: um veredito (Continuar/Escalar/.../Excluir) para CADA campanha, conjunto, anuncio, publico e criativo."""
    console.print("\n[bold underline]Vereditos por entidade (Head de Growth)[/bold underline]\n")
    for tipo, lista in vereditos.items():
        nome_tipo = NOMES_TIPO_ENTIDADE.get(tipo, tipo)
        if not lista:
            console.print(f"[dim]{nome_tipo}: sem dados no periodo.[/dim]\n")
            continue
        tabela = Table(title=nome_tipo)
        tabela.add_column("Nome")
        tabela.add_column("Decisao")
        tabela.add_column("Motivo")
        tabela.add_column("Confianca")
        for v in lista:
            cor = _CORES_VEREDITO.get(v.decisao.value, "white")
            tabela.add_row(v.nome, f"[{cor}]{v.decisao.value}[/{cor}]", v.motivo, v.confianca.value)
        console.print(tabela)


@app.command("diretor")
def diretor_cmd(date_preset: str = typer.Option("last_30d", "--date-preset")) -> None:
    """Roda o Diretor de Marketing IA: decisoes diarias completas + veredito por entidade (Head de Growth), no terminal (somente leitura)."""
    relatorio_diario, _, _, _, _, _ = _montar_relatorio_diario(date_preset)
    _imprimir_relatorio_diario(relatorio_diario)
    _imprimir_vereditos(relatorio_diario.vereditos)


@app.command("painel")
def painel_cmd(
    date_preset: str = typer.Option("last_30d", "--date-preset"),
    abrir: bool = typer.Option(False, "--abrir", help="Abre o painel no navegador padrao apos gerar"),
) -> None:
    """Gera o painel executivo HTML local (reports/painel_executivo.html), para abrir todos os dias."""
    relatorio_diario, relatorio_analise, cenarios, tracker, evento, _ = _montar_relatorio_diario(date_preset)
    caminho = salvar_painel_html(relatorio_diario, relatorio_analise, cenarios, tracker, evento, datetime.now())
    console.print(f"[green]Painel executivo gerado em:[/green] {caminho.resolve()}")
    if abrir:
        webbrowser.open(caminho.resolve().as_uri())


def _gerar_dashboard_uma_vez(
    date_preset: str, dias_tendencia: int,
    servidor_ativo: bool = False, proxima_atualizacao: datetime | None = None, intervalo_atualizacao_seg: int = 300,
) -> ResultadoGeracao:
    """
    Monta e salva o dashboard uma vez. Busca dados novos da Meta (campanhas/
    conjuntos/anuncios/insights/pixels/tendencia — tudo refeito do zero a
    cada chamada, nunca reaproveitado de uma rodada anterior), recalcula
    rankings/vereditos/previsoes/recomendacoes via os mesmos modulos do
    resto do sistema, e regenera o HTML. Usado pela geracao unica, por
    --watch e pelo loop do --server.
    """
    relatorio_diario, relatorio_analise, cenarios, tracker, evento, cliente = _montar_relatorio_diario(date_preset)

    pixels = None
    tendencia = []
    gasto_hoje = None
    gasto_ultimos_7_dias = None
    gasto_diario: list[tuple[str, float]] = []
    metricas_diarias: list = []
    if cliente is not None:
        try:
            pixels = cliente.listar_pixels()
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel verificar pixels ({exc}).[/yellow]")
        try:
            tendencia = MotorAnalise(cliente).analisar_tendencia(dias=dias_tendencia)
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel calcular tendencia ({exc}).[/yellow]")
        try:
            gasto_hoje = agregar(cliente.buscar_insights(nivel="account", date_preset="today")).gasto
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar o gasto de hoje ({exc}).[/yellow]")
        try:
            # date_preset="last_7d" tem atraso de consolidacao e pode excluir o
            # gasto de HOJE (bug real encontrado nesta conta — ver
            # docs/PLANO_DESENVOLVIMENTO.md). Intervalo de datas explicito nao
            # sofre esse atraso.
            _hoje = date.today()
            gasto_ultimos_7_dias = agregar(cliente.buscar_metricas_por_periodo(
                nivel="account", desde=(_hoje - timedelta(days=6)).isoformat(), ate=_hoje.isoformat(), quebrar_por_dia=False
            )).gasto
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar o gasto dos ultimos 7 dias ({exc}).[/yellow]")
        try:
            # Intervalo de datas explicito (nao date_preset) para nao perder o
            # gasto de hoje por atraso de consolidacao do preset rolante.
            _hoje = date.today()
            insights_diarios = cliente.buscar_metricas_por_periodo(
                nivel="account", desde=(_hoje - timedelta(days=13)).isoformat(), ate=_hoje.isoformat(), quebrar_por_dia=True
            )
            registros_por_dia: dict[str, list] = {}
            for i in insights_diarios:
                if i.date_start:
                    registros_por_dia.setdefault(i.date_start, []).append(i)
            gasto_diario = sorted((data, sum(r.spend for r in regs)) for data, regs in registros_por_dia.items())
            # Mesma serie dia-a-dia, reaproveitada (sem chamada extra) para achar
            # a data do ultimo Purchase confirmado — ver montar_vendas_automaticas.
            metricas_diarias = sorted((data, agregar(regs)) for data, regs in registros_por_dia.items())
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar o gasto diario ({exc}).[/yellow]")

    tendencias_adset: dict[str, VariacaoDiaria] = {}
    tendencias_ad: dict[str, VariacaoDiaria] = {}
    historico: list[tuple[str, "Metricas"]] = []
    if cliente is not None:
        try:
            tendencias_adset = _montar_tendencias_diarias(cliente, nivel="adset")
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel calcular tendencia diaria por publico ({exc}).[/yellow]")
        try:
            tendencias_ad = _montar_tendencias_diarias(cliente, nivel="ad")
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel calcular tendencia diaria por criativo ({exc}).[/yellow]")
        try:
            historico = _montar_historico_janelas(cliente)
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel montar o historico multi-janela ({exc}).[/yellow]")

    agora = datetime.now()
    funil = montar_relatorio_funil(
        relatorio_analise, relatorio_diario.vereditos, tendencia, evento, date.today(),
        pixels=pixels, agora=agora, gasto_hoje=gasto_hoje, gasto_ultimos_7_dias=gasto_ultimos_7_dias,
    )
    plano = montar_plano_de_acao(relatorio_diario, relatorio_analise, cenarios, tracker, evento, date.today(), pixels=pixels, agora=agora)

    vendas_diarias: list[tuple[str, float]] = [(g.chave, float(g.quantidade_ingressos)) for g in tracker.por_dia()] if tracker.vendas else []

    kpis_alvo = evento.kpis_alvo
    campanhas = relatorio_analise.campanhas if relatorio_analise else []
    campanhas_com_gasto = [c for c in campanhas if c.metricas.gasto > 0]
    cpm_medio_conta = (sum(c.metricas.cpm for c in campanhas_com_gasto) / len(campanhas_com_gasto)) if campanhas_com_gasto else None

    todos_publicos = relatorio_analise.todos_publicos if relatorio_analise else []
    todos_criativos = relatorio_analise.todos_criativos if relatorio_analise else []
    analises_publicos = montar_analise_publicos(todos_publicos, kpis_alvo, cpm_medio_conta, tendencias_adset)
    analises_criativos = montar_analise_criativos(todos_criativos, kpis_alvo, cpm_medio_conta, tendencias_ad, date.today())
    sugestoes_publicos = sugerir_novos_publicos(analises_publicos, funil.metricas_gerais)
    sugestoes_testes = gerar_proximos_testes(analises_publicos, analises_criativos, funil.gargalo_funil)
    plano_estrategico = montar_plano_estrategico(campanhas, analises_publicos, analises_criativos, sugestoes_testes)
    vendas_automaticas = montar_vendas_automaticas(historico, metricas_diarias, agora)
    catalogo_ideias = carregar_catalogo()  # gerado por 'python main.py ideias-publico' — nao pesquisado a cada regeneracao
    aprendizados = carregar_aprendizados()

    pixel_status = plano.alertas.get("pixel", "Nao verificado.")
    purchase_status = plano.alertas.get("purchase", "Nao verificado.")
    caminho = salvar_dashboard_html(
        evento, agora, plano, funil, relatorio_analise,
        meta_online=cliente is not None, pixel_status=pixel_status,
        gasto_diario=gasto_diario, vendas_diarias=vendas_diarias,
        purchase_status=purchase_status, proxima_atualizacao=proxima_atualizacao,
        servidor_ativo=servidor_ativo, intervalo_atualizacao_seg=intervalo_atualizacao_seg,
        analises_publicos=analises_publicos, analises_criativos=analises_criativos,
        sugestoes_publicos=sugestoes_publicos, sugestoes_testes=sugestoes_testes,
        plano_estrategico=plano_estrategico, historico=historico, cpm_medio_conta=cpm_medio_conta,
        vendas_automaticas=vendas_automaticas, catalogo_ideias=catalogo_ideias, aprendizados=aprendizados,
    )
    return ResultadoGeracao(caminho=caminho, meta_online=cliente is not None, pixel_status=pixel_status, purchase_status=purchase_status)


def _montar_tendencias_diarias(cliente: MetaAdsClient, nivel: str) -> dict[str, VariacaoDiaria]:
    """
    Busca insights quebrados por dia (ontem + hoje) no nivel de adset/ad, em
    UMA chamada bruta (nao uma por entidade), e monta a comparacao dia-a-dia
    usada nos diagnosticos do Laboratorio de Publicos e Criativos.
    """
    hoje = date.today()
    ontem = hoje - timedelta(days=1)
    registros = cliente.buscar_metricas_por_periodo(nivel=nivel, desde=ontem.isoformat(), ate=hoje.isoformat(), quebrar_por_dia=True)

    chave_id = "adset_id" if nivel == "adset" else "ad_id"
    por_entidade_e_dia: dict[str, dict[str, "InsightRecord"]] = {}
    for r in registros:
        entidade_id = getattr(r, chave_id, None)
        if not entidade_id or not r.date_start:
            continue
        por_entidade_e_dia.setdefault(entidade_id, {})[r.date_start] = r

    resultado: dict[str, VariacaoDiaria] = {}
    for entidade_id, por_dia in por_entidade_e_dia.items():
        rec_ontem = por_dia.get(ontem.isoformat())
        rec_hoje = por_dia.get(hoje.isoformat())
        m_ontem = agregar([rec_ontem]) if rec_ontem else None
        m_hoje = agregar([rec_hoje]) if rec_hoje else None
        resultado[entidade_id] = VariacaoDiaria(
            ctr_ontem=m_ontem.ctr if m_ontem and m_ontem.gasto else None,
            ctr_hoje=m_hoje.ctr if m_hoje and m_hoje.gasto else None,
            frequencia_ontem=m_ontem.frequencia if m_ontem else None,
            frequencia_hoje=m_hoje.frequencia if m_hoje else None,
            cpm_ontem=m_ontem.cpm if m_ontem and m_ontem.gasto else None,
            cpm_hoje=m_hoje.cpm if m_hoje and m_hoje.gasto else None,
        )
    return resultado


_JANELAS_HISTORICO = [
    ("Hoje", 0, 0), ("Ontem", 1, 1), ("3 dias", 2, 0), ("7 dias", 6, 0), ("14 dias", 13, 0), ("30 dias", 29, 0),
]


def _montar_historico_janelas(cliente: MetaAdsClient) -> list[tuple[str, "Metricas"]]:
    """Compara Hoje/Ontem/3/7/14/30 dias em nivel de conta, sempre com intervalo de datas explicito (nunca date_preset, que tem atraso de consolidacao para o dia corrente)."""
    hoje = date.today()
    resultado = []
    for nome, dias_atras, dias_ate in _JANELAS_HISTORICO:
        desde = hoje - timedelta(days=dias_atras)
        ate = hoje - timedelta(days=dias_ate)
        insights = cliente.buscar_metricas_por_periodo(nivel="account", desde=desde.isoformat(), ate=ate.isoformat(), quebrar_por_dia=False)
        resultado.append((nome, agregar(insights)))
    return resultado


def _rodar_modo_servidor(date_preset: str, dias_tendencia: int, intervalo: int, porta: int, abrir: bool) -> None:
    """
    Serve reports/index.html em http://localhost:{porta} (nao depende de
    file://), com endpoints /api/status, /api/dados e /api/atualizar (ver
    `jdn_ai_manager.server`). Uma thread em segundo plano busca dados novos
    da Meta e regenera o dashboard a cada `intervalo` segundos; o botao
    "ATUALIZAR AGORA" no navegador dispara o mesmo ciclo sob demanda, com o
    `GerenciadorAtualizacao` garantindo que nunca haja duas coletas
    simultaneas. Somente leitura — o servidor nunca executa nenhuma acao de
    escrita sobre a Meta. Ctrl+C encerra servidor + thread de atualizacao.
    """
    pasta = Path("reports")
    pasta.mkdir(parents=True, exist_ok=True)
    indice = pasta / "index.html"
    pid_file = pasta / "server.pid"
    pid_file.write_text(str(os.getpid()), encoding="utf-8")

    def _gerar_e_publicar() -> ResultadoGeracao:
        proxima = datetime.now() + timedelta(seconds=intervalo)
        resultado = _gerar_dashboard_uma_vez(
            date_preset, dias_tendencia, servidor_ativo=True, proxima_atualizacao=proxima, intervalo_atualizacao_seg=intervalo
        )
        # so publica em index.html (o que o servidor serve) DEPOIS de gerar com sucesso —
        # uma falha em _gerar_dashboard_uma_vez propaga antes de chegar aqui, entao o
        # ultimo index.html bom nunca e sobrescrito por um ciclo com erro.
        indice.write_text(resultado.caminho.read_text(encoding="utf-8"), encoding="utf-8")
        return resultado

    gerenciador = GerenciadorAtualizacao(_gerar_e_publicar, intervalo_seg=intervalo)
    console.print("[dim]Buscando dados iniciais da Meta...[/dim]")
    if not gerenciador.disparar():  # primeira geracao, sincrona na pratica (nada mais concorre ainda)
        console.print("[red]Nao foi possivel iniciar a primeira coleta.[/red]")
        raise typer.Exit(code=1)
    while gerenciador.snapshot()["status_coleta"] == "em_andamento":
        time.sleep(0.1)
    estado_inicial = gerenciador.snapshot()
    if estado_inicial["status_coleta"] == "erro":
        console.print(f"[red]Falha na coleta inicial: {estado_inicial['ultimo_erro']}[/red]")
        raise typer.Exit(code=1)

    parar = threading.Event()
    thread_loop = threading.Thread(target=gerenciador.loop_periodico, args=(parar,), daemon=True)
    thread_loop.start()

    httpd = montar_servidor(pasta, gerenciador, porta)
    url = f"http://localhost:{porta}"
    console.print(f"[green]Servidor local rodando em:[/green] {url}  (Ctrl+C para parar)")
    console.print(f"[dim]Atualizando automaticamente a cada {intervalo}s, mais o botao ATUALIZAR AGORA no painel. Somente leitura — nenhuma campanha e alterada.[/dim]")
    if abrir:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[yellow]Servidor interrompido.[/yellow]")
    finally:
        parar.set()
        httpd.server_close()
        pid_file.unlink(missing_ok=True)


@app.command("dashboard")
def dashboard_cmd(
    date_preset: str = typer.Option("last_30d", "--date-preset"),
    dias_tendencia: int = typer.Option(7, "--dias-tendencia"),
    nao_abrir: bool = typer.Option(False, "--nao-abrir", help="Nao abre o navegador automaticamente ao final"),
    watch: bool = typer.Option(False, "--watch", help="Regenera o dashboard automaticamente em loop (Ctrl+C para parar) — sem --server, o arquivo e local (file://) e so mostra dado novo se recarregado depois da regeneracao"),
    intervalo: int = typer.Option(1800, "--intervalo", help="Segundos entre atualizacoes automaticas no modo --watch/--server (padrao 1800 = 30 min)"),
    server: bool = typer.Option(False, "--server", help="Sobe um servidor HTTP local (http://localhost:8000 por padrao) em vez de abrir o arquivo direto — inclui atualizacao automatica, botao ATUALIZAR AGORA e endpoints /api/status, /api/dados, /api/atualizar"),
    porta: int = typer.Option(8000, "--porta", help="Porta do servidor local, usada com --server"),
) -> None:
    """
    Dashboard executivo visual (reports/dashboard.html): KPIs, graficos,
    tabela de campanhas, criativos/publicos/alertas e resumo executivo —
    tudo em um painel, no estilo Power BI/GA4/Meta Ads Manager. Somente
    leitura. Abre automaticamente no navegador ao terminar.
    """
    if server:
        _rodar_modo_servidor(date_preset, dias_tendencia, intervalo, porta, abrir=not nao_abrir)
        return

    resultado = _gerar_dashboard_uma_vez(date_preset, dias_tendencia)
    console.print(f"[green]Dashboard executivo gerado em:[/green] {resultado.caminho.resolve()}")
    if not nao_abrir:
        webbrowser.open(resultado.caminho.resolve().as_uri())

    if not watch:
        return

    console.print(f"[cyan]Modo --watch ativo: regenerando a cada {intervalo}s. Deixe a aba do navegador aberta — ela recarrega sozinha e vai mostrar os dados novos a cada ciclo. Ctrl+C para parar.[/cyan]")
    try:
        while True:
            time.sleep(intervalo)
            resultado = _gerar_dashboard_uma_vez(date_preset, dias_tendencia)
            console.print(f"[dim]{datetime.now().strftime('%H:%M:%S')} — dashboard regenerado.[/dim]")
    except KeyboardInterrupt:
        console.print("\n[yellow]Modo --watch interrompido.[/yellow]")


@app.command("plano-de-acao")
def plano_de_acao_cmd(
    date_preset: str = typer.Option("last_30d", "--date-preset"),
    salvar: str = typer.Option(None, "--salvar", help="Salva o texto tambem em um arquivo (ex.: relatorio.txt)"),
) -> None:
    """Centro de Decisoes: GESTOR IA - PLANO DE ACAO, no formato fixo de texto (pronto para WhatsApp/Telegram/E-mail no futuro)."""
    relatorio_diario, relatorio_analise, cenarios, tracker, evento, cliente = _montar_relatorio_diario(date_preset)

    pixels = None
    if cliente is not None:
        try:
            pixels = cliente.listar_pixels()
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel verificar pixels ({exc}). Alerta de Pixel ficara como 'nao verificado'.[/yellow]")

    agora = datetime.now()
    plano = montar_plano_de_acao(relatorio_diario, relatorio_analise, cenarios, tracker, evento, date.today(), pixels=pixels, agora=agora)
    texto = renderizar_plano_texto(plano)

    print(texto)

    if salvar:
        caminho = Path(salvar)
        caminho.write_text(texto, encoding="utf-8")
        console.print(f"\n[green]Tambem salvo em:[/green] {caminho.resolve()}")


@app.command("relatorio-funil")
def relatorio_funil_cmd(
    date_preset: str = typer.Option("last_30d", "--date-preset"),
    dias_tendencia: int = typer.Option(7, "--dias-tendencia", help="Tamanho da janela para comparar tendencia (ex.: 7 = ultimos 7 dias vs os 7 anteriores)"),
    salvar: str = typer.Option(None, "--salvar", help="Salva o texto tambem em um arquivo (ex.: relatorio.txt)"),
) -> None:
    """
    Relatorio diario do funil (modo sem Purchase): opera so com Meta Ads,
    Meta Pixel, eventos do Gerenciador de Eventos (ViewContent/AddToCart/
    InitiateCheckout) e dados manuais de vendas — nunca trata InitiateCheckout
    como venda nem calcula ROAS sem receita confirmada.
    """
    relatorio_diario, relatorio_analise, _, _, evento, cliente = _montar_relatorio_diario(date_preset)

    pixels = None
    tendencia = []
    gasto_hoje = None
    gasto_ultimos_7_dias = None
    if cliente is not None:
        try:
            pixels = cliente.listar_pixels()
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel verificar pixels ({exc}).[/yellow]")
        try:
            tendencia = MotorAnalise(cliente).analisar_tendencia(dias=dias_tendencia)
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel calcular tendencia ({exc}).[/yellow]")
        try:
            gasto_hoje = agregar(cliente.buscar_insights(nivel="account", date_preset="today")).gasto
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar o gasto de hoje ({exc}).[/yellow]")
        try:
            # date_preset="last_7d" tem atraso de consolidacao e pode excluir o
            # gasto de HOJE (bug real encontrado nesta conta — ver
            # docs/PLANO_DESENVOLVIMENTO.md). Intervalo de datas explicito nao
            # sofre esse atraso.
            _hoje = date.today()
            gasto_ultimos_7_dias = agregar(cliente.buscar_metricas_por_periodo(
                nivel="account", desde=(_hoje - timedelta(days=6)).isoformat(), ate=_hoje.isoformat(), quebrar_por_dia=False
            )).gasto
        except MetaAdsError as exc:
            console.print(f"[yellow]Aviso: nao foi possivel buscar o gasto dos ultimos 7 dias ({exc}).[/yellow]")

    agora = datetime.now()
    relatorio = montar_relatorio_funil(
        relatorio_analise, relatorio_diario.vereditos, tendencia, evento, date.today(),
        pixels=pixels, agora=agora, gasto_hoje=gasto_hoje, gasto_ultimos_7_dias=gasto_ultimos_7_dias,
    )
    texto = renderizar_relatorio_funil_texto(relatorio)

    print(texto)

    if salvar:
        caminho = Path(salvar)
        caminho.write_text(texto, encoding="utf-8")
        console.print(f"\n[green]Tambem salvo em:[/green] {caminho.resolve()}")


@app.command("ideias-publico")
def ideias_publico_cmd() -> None:
    """
    Pesquisa (via API real, somente leitura) o catalogo de interesses para
    eventos de samba/pagode/show e salva em data/ideias_publicos.json — o
    dashboard le esse arquivo (nao pesquisa de novo a cada regeneracao, ja
    que o catalogo muda pouco e cada termo custa uma chamada de API).
    Rode de novo quando quiser atualizar a lista.
    """
    try:
        cliente = MetaAdsClient()
    except ConfiguracaoInvalidaError as exc:
        console.print(f"[red]Nao foi possivel conectar a Meta: {exc}[/red]")
        raise typer.Exit(code=1)

    console.print("[cyan]Pesquisando interesses reais na Meta (isso faz varias chamadas pequenas, pode levar um tempo)...[/cyan]")
    catalogo = montar_catalogo_ideias(cliente)
    caminho = salvar_catalogo(catalogo)

    total = sum(len(v) for v in catalogo.interesses_por_categoria.values())
    confirmados = sum(1 for v in catalogo.interesses_por_categoria.values() for s in v if s.encontrado)
    console.print(f"[green]Catalogo salvo em:[/green] {caminho.resolve()}")
    console.print(f"{confirmados}/{total} interesses confirmados na Meta. Rode 'python main.py dashboard' para ver no painel.")


@aprendizado_app.command("registrar")
def aprendizado_registrar_cmd(
    titulo: str = typer.Option(..., "--titulo", help="Nome curto do teste (ex.: 'Lookalike 1% vs interesses')"),
    funcionou: str = typer.Option(..., "--funcionou", help="O que funcionou"),
    nao_funcionou: str = typer.Option(..., "--nao-funcionou", help="O que nao funcionou"),
    melhor_publico: str = typer.Option(None, "--melhor-publico"),
    melhor_interesse: str = typer.Option(None, "--melhor-interesse"),
    melhor_criativo: str = typer.Option(None, "--melhor-criativo"),
) -> None:
    """
    Registra o aprendizado de um teste ja concluido (decisao humana — o
    sistema nao decide sozinho quando um teste 'terminou'). Acrescenta ao
    historico em data/aprendizados.json, usado para dar contexto as
    proximas sugestoes no dashboard.
    """
    aprendizado = Aprendizado(
        data=datetime.now().isoformat(), titulo=titulo, o_que_funcionou=funcionou, o_que_nao_funcionou=nao_funcionou,
        melhor_publico=melhor_publico, melhor_interesse=melhor_interesse, melhor_criativo=melhor_criativo,
    )
    caminho = registrar_aprendizado(aprendizado)
    console.print(f"[green]Aprendizado registrado em:[/green] {caminho.resolve()}")


@aprendizado_app.command("listar")
def aprendizado_listar_cmd() -> None:
    """Lista todos os aprendizados registrados ate agora."""
    aprendizados = carregar_aprendizados()
    if not aprendizados:
        console.print("[dim]Nenhum aprendizado registrado ainda.[/dim]")
        return
    for a in aprendizados:
        console.print(f"[bold]{a.data} — {a.titulo}[/bold]")
        console.print(f"  Funcionou: {a.o_que_funcionou}")
        console.print(f"  Nao funcionou: {a.o_que_nao_funcionou}")
        if a.melhor_publico:
            console.print(f"  Melhor publico: {a.melhor_publico}")
        if a.melhor_interesse:
            console.print(f"  Melhor interesse: {a.melhor_interesse}")
        if a.melhor_criativo:
            console.print(f"  Melhor criativo: {a.melhor_criativo}")
        console.print()


if __name__ == "__main__":
    app()
