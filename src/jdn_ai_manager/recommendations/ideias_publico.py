"""
Central de Ideias de Publicos e Interesses — Etapa 8.2.

Gera hipoteses de segmentacao para eventos de samba/pagode/show, mas NUNCA
afirma que um interesse existe na Meta sem confirmar via busca real na API
(`MetaAdsClient.buscar_interesses`, endpoint `/search?type=adinterest`).
Cada termo do catalogo e efetivamente pesquisado; se a Meta nao retornar
nada com esse nome, a sugestao vem marcada "Nao encontrado — confirmar no
Gerenciador de Anuncios", nunca apresentada como se existisse.

*** Roda como comando separado (`python main.py ideias-publico`), NAO a
cada regeneracao do dashboard — o catalogo muda pouco e cada termo custa
uma chamada de API; rodar isso a cada 30 min desperdicaria chamadas por
nada. O dashboard le o resultado ja salvo em `data/ideias_publicos.json`. ***

Somente leitura — nenhuma escrita e feita na Meta (o endpoint de busca de
interesses e so consulta, igual todo o resto da integracao).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from jdn_ai_manager.config.settings import PROJECT_ROOT
from jdn_ai_manager.integrations.meta_ads.client import MetaAdsClient
from jdn_ai_manager.integrations.meta_ads.exceptions import MetaAdsError

# Ancorado em PROJECT_ROOT (nao relativo ao cwd do processo) — ver
# Settings._resolver_caminho para o mesmo problema ja corrigido em VendasStore.
CAMINHO_PADRAO = PROJECT_ROOT / "data" / "ideias_publicos.json"

CATALOGO_INTERESSES_EVENTO: dict[str, list[str]] = {
    "Musica": [
        "Pagode", "Samba", "Samba de raiz", "Pagode romantico", "Roda de samba",
        "Musica ao vivo", "Show ao vivo", "Eventos musicais", "Festival de musica", "Casa de shows",
    ],
    "Entretenimento": [
        "Baladas", "Vida noturna", "Happy Hour", "Bares", "Churrasco",
        "Eventos", "Festivais", "Open Bar", "Food Truck",
    ],
    "Comportamento (aproximado — confirmar categoria exata no Gerenciador)": [
        "Compra de ingressos online", "Eventos presenciais", "Casas de show", "Festivais",
        "Musica ao vivo", "Aplicativos de musica",
    ],
}

CATALOGO_TIPOS_PUBLICO: list[dict[str, str]] = [
    {"nome": "Publico amplo", "motivo": "Sem segmentacao manual, deixa o algoritmo encontrar quem converte."},
    {"nome": "Advantage+ audience", "motivo": "Segmentacao automatica da Meta, funciona melhor com volume de conversao."},
    {"nome": "Lookalike 1%", "motivo": "Publico mais parecido possivel com sua base de origem (maior qualidade, menor alcance)."},
    {"nome": "Lookalike 2%", "motivo": "Expande um pouco o alcance mantendo boa semelhanca."},
    {"nome": "Lookalike 5%", "motivo": "Maior alcance, semelhanca mais generica — bom para escalar depois que os menores validarem."},
    {"nome": "Remarketing 7 dias", "motivo": "Quem interagiu recentemente — maior intencao, menor volume."},
    {"nome": "Remarketing 30 dias", "motivo": "Janela intermediaria de remarketing, equilibra volume e intencao."},
    {"nome": "Remarketing 90 dias", "motivo": "Janela ampla, mais volume, intencao mais fria."},
    {"nome": "Engajamento Instagram", "motivo": "Quem interagiu com o perfil do Instagram (curtiu, comentou, salvou, visitou o perfil)."},
    {"nome": "Engajamento Facebook", "motivo": "Quem interagiu com a Pagina do Facebook."},
    {"nome": "Pessoas que assistiram videos", "motivo": "Quem assistiu uma % dos seus videos — sinal de interesse no conteudo."},
    {"nome": "Publico de ViewContent", "motivo": "Quem visitou a pagina do ingresso mas nao avancou."},
    {"nome": "Publico de AddToCart", "motivo": "Quem chegou a adicionar o ingresso ao carrinho — alta intencao."},
    {"nome": "Publico de InitiateCheckout", "motivo": "Quem iniciou o pagamento mas nao concluiu — o publico mais proximo da compra."},
    {"nome": "Publico de Purchase (quando houver volume)", "motivo": "Compradores reais — base para exclusao ou lookalike de compradores."},
    {"nome": "Clientes antigos", "motivo": "Se houver base de eventos anteriores, costuma converter melhor que publico frio."},
    {"nome": "Lista de compradores (upload)", "motivo": "Lista propria de compradores, se disponivel fora da Meta."},
    {"nome": "Lista de leads (upload)", "motivo": "Lista propria de interessados/leads, se disponivel fora da Meta."},
    {"nome": "Visitantes do site", "motivo": "Todo mundo que visitou o site — janela mais ampla de remarketing geral."},
]


@dataclass
class SugestaoInteresse:
    categoria: str
    termo_buscado: str
    encontrado: bool
    id: str | None = None
    nome_confirmado: str | None = None
    tamanho_audiencia_min: int | None = None
    tamanho_audiencia_max: int | None = None
    nota: str = ""


@dataclass
class CatalogoIdeias:
    gerado_em: str
    interesses_por_categoria: dict[str, list[SugestaoInteresse]] = field(default_factory=dict)
    tipos_publico: list[dict[str, str]] = field(default_factory=lambda: CATALOGO_TIPOS_PUBLICO)


def pesquisar_interesses_evento(client: MetaAdsClient, termos_extra: dict[str, list[str]] | None = None) -> dict[str, list[SugestaoInteresse]]:
    """
    Pesquisa CADA termo do catalogo via a busca real de interesses da Meta.
    Nunca afirma que um interesse existe sem essa confirmacao — se a busca
    nao encontrar nada, a sugestao fica marcada como nao encontrada.
    """
    catalogo = dict(CATALOGO_INTERESSES_EVENTO)
    if termos_extra:
        catalogo.update(termos_extra)

    resultado: dict[str, list[SugestaoInteresse]] = {}
    for categoria, termos in catalogo.items():
        lista = []
        for termo in termos:
            try:
                encontrados = client.buscar_interesses(termo, limit=1)
            except MetaAdsError:
                encontrados = []
            if encontrados:
                e = encontrados[0]
                lista.append(SugestaoInteresse(
                    categoria=categoria, termo_buscado=termo, encontrado=True,
                    id=e.id, nome_confirmado=e.nome,
                    tamanho_audiencia_min=e.tamanho_audiencia_min, tamanho_audiencia_max=e.tamanho_audiencia_max,
                    nota="Confirmado na Meta — pronto para testar.",
                ))
            else:
                lista.append(SugestaoInteresse(
                    categoria=categoria, termo_buscado=termo, encontrado=False,
                    nota="Nao encontrado com esse nome exato — confirmar no Gerenciador de Anuncios antes de usar.",
                ))
        resultado[categoria] = lista
    return resultado


def montar_catalogo_ideias(client: MetaAdsClient, termos_extra: dict[str, list[str]] | None = None) -> CatalogoIdeias:
    return CatalogoIdeias(
        gerado_em=datetime.now().isoformat(),
        interesses_por_categoria=pesquisar_interesses_evento(client, termos_extra),
        tipos_publico=CATALOGO_TIPOS_PUBLICO,
    )


def salvar_catalogo(catalogo: CatalogoIdeias, caminho: Path | None = None) -> Path:
    destino = caminho or CAMINHO_PADRAO
    destino.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "gerado_em": catalogo.gerado_em,
        "interesses_por_categoria": {
            cat: [asdict(s) for s in sugestoes] for cat, sugestoes in catalogo.interesses_por_categoria.items()
        },
        "tipos_publico": catalogo.tipos_publico,
    }
    # Escrita atomica (temp + replace) para nunca deixar o catalogo truncado/
    # corrompido se o processo for interrompido no meio da escrita.
    caminho_temporario = destino.with_suffix(".tmp")
    caminho_temporario.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(caminho_temporario, destino)
    return destino


def carregar_catalogo(caminho: Path | None = None) -> CatalogoIdeias | None:
    caminho = caminho or CAMINHO_PADRAO
    if not caminho.exists():
        return None
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    interesses = {
        cat: [SugestaoInteresse(**s) for s in sugestoes] for cat, sugestoes in dados.get("interesses_por_categoria", {}).items()
    }
    return CatalogoIdeias(gerado_em=dados["gerado_em"], interesses_por_categoria=interesses, tipos_publico=dados.get("tipos_publico", CATALOGO_TIPOS_PUBLICO))
