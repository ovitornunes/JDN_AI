"""
Funcoes de mapeamento entre o formato bruto da Meta Graph API e os modelos
de dominio do sistema (`jdn_ai_manager.core.models`).

Mantidas separadas dos servicos (`campaigns.py`, `adsets.py`, `ads.py`) para
que a logica de "traduzir JSON da Meta para os nossos modelos" fique em um
unico lugar, testavel isoladamente e sem nenhuma chamada de rede.
"""

from __future__ import annotations

from datetime import datetime

from jdn_ai_manager.core.models import Criativo, Publico, StatusEntidade
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()

# A Graph API usa `effective_status` com valores mais granulares que `status`.
# Mapeamos os principais para o enum simplificado do sistema.
_STATUS_MAP: dict[str, StatusEntidade] = {
    "ACTIVE": StatusEntidade.ATIVO,
    "PAUSED": StatusEntidade.PAUSADO,
    "CAMPAIGN_PAUSED": StatusEntidade.PAUSADO,
    "ADSET_PAUSED": StatusEntidade.PAUSADO,
    "DISAPPROVED": StatusEntidade.PAUSADO,
    "PENDING_REVIEW": StatusEntidade.PAUSADO,
    "IN_PROCESS": StatusEntidade.PAUSADO,
    "DELETED": StatusEntidade.ENCERRADO,
    "ARCHIVED": StatusEntidade.ENCERRADO,
    "COMPLETED": StatusEntidade.ENCERRADO,
}


def mapear_status(valor: str | None) -> StatusEntidade:
    """Converte o status textual da Meta (`status` ou `effective_status`) para `StatusEntidade`."""
    if not valor:
        return StatusEntidade.DESCONHECIDO
    return _STATUS_MAP.get(valor.upper(), StatusEntidade.DESCONHECIDO)


def parse_datetime_meta(valor: str | None) -> datetime | None:
    """
    Converte um timestamp ISO8601 retornado pela Meta (ex.: `2026-01-01T00:00:00-0300`) em `datetime`.

    Retorna None (em vez de propagar excecao) se o formato vier fora do
    esperado — um unico registro com data malformada nao deve derrubar a
    listagem inteira de campanhas/conjuntos/anuncios.
    """
    if not valor:
        return None
    texto = valor.replace("Z", "+00:00")
    if len(texto) >= 5 and texto[-5] in "+-" and texto[-3] != ":":
        texto = f"{texto[:-2]}:{texto[-2:]}"
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        logger.warning(f"parse_datetime_meta: formato de data inesperado da Meta, ignorando: {valor!r}")
        return None


def centavos_para_valor(valor_str: str | None) -> float | None:
    """
    Converte um orcamento retornado pela Meta (string, na menor unidade da moeda,
    ex.: centavos) para um valor decimal na unidade principal da moeda.
    """
    if valor_str is None:
        return None
    try:
        return float(valor_str) / 100.0
    except (TypeError, ValueError):
        return None


def _derivar_tipo_publico(nomes_custom: list[str], tem_interesses: bool, targeting: dict) -> str:
    """
    Classifica o tipo de publico a partir do que esta REALMENTE configurado no
    targeting — nunca inventa um tipo que a segmentacao nao sustenta. Uma
    audiencia customizada cujo nome sugere lookalike ("semelhante"/"lookalike")
    e classificada como Lookalike; caso contrario, publico customizado/
    remarketing; sem audiencia customizada mas com interesses, "Interesses";
    sem nenhum dos dois (so Advantage+/criterios amplos), "Amplo / Advantage+".
    """
    if any(("semelhante" in n.lower() or "lookalike" in n.lower()) for n in nomes_custom):
        return "Lookalike"
    if nomes_custom:
        return "Remarketing / Publico personalizado"
    if tem_interesses:
        return "Interesses"
    automacao = targeting.get("targeting_automation", {}) or {}
    if automacao.get("advantage_audience"):
        return "Amplo / Advantage+"
    return "Personalizado"


def publico_from_targeting(adset_id: str, targeting: dict | None) -> Publico | None:
    """
    Constroi um `Publico` a partir do objeto `targeting` de um conjunto de
    anuncios. A Meta nao expõe um "ID de publico" quando a segmentacao e feita
    diretamente por criterios (idade/geo/interesses) em vez de um publico
    salvo — por isso um ID sintetico e usado. Quando ha audiencia(s)
    customizada(s) (remarketing/lookalike), o nome real dela(s) e usado como
    nome do publico, em vez do rotulo generico "Segmentacao do conjunto X".
    """
    if not targeting:
        return None

    localizacoes = []
    geo = targeting.get("geo_locations", {}) or {}
    for pais in geo.get("countries", []) or []:
        localizacoes.append(pais)
    for cidade in geo.get("cities", []) or []:
        nome = cidade.get("name") if isinstance(cidade, dict) else None
        if nome:
            localizacoes.append(nome)

    interesses = []
    for spec in targeting.get("flexible_spec", []) or []:
        for interesse in spec.get("interests", []) or []:
            nome = interesse.get("name") if isinstance(interesse, dict) else None
            if nome:
                interesses.append(nome)

    nomes_custom = [c.get("name", "") for c in (targeting.get("custom_audiences") or []) if isinstance(c, dict) and c.get("name")]
    nomes_exclusao = [c.get("name", "") for c in (targeting.get("excluded_custom_audiences") or []) if isinstance(c, dict) and c.get("name")]
    tipo = _derivar_tipo_publico(nomes_custom, bool(interesses), targeting)

    if nomes_custom:
        nome_publico = " + ".join(nomes_custom)
    elif interesses:
        nome_publico = ", ".join(interesses[:3]) + (" e outros" if len(interesses) > 3 else "")
    else:
        nome_publico = f"Segmentacao do conjunto {adset_id}"

    return Publico(
        id=f"{adset_id}-targeting",
        nome=nome_publico,
        tipo=tipo,
        faixa_etaria_min=targeting.get("age_min"),
        faixa_etaria_max=targeting.get("age_max"),
        localizacoes=localizacoes,
        interesses=interesses,
        publicos_personalizados=nomes_custom,
        exclusoes=nomes_exclusao,
    )


def criativo_from_raw(raw: dict | None) -> Criativo | None:
    """
    Converte o objeto `creative` (expandido via field expansion) em um
    `Criativo`. Criativos de VIDEO nao tem `image_url` — usa `thumbnail_url`
    como alternativa nesse caso, para que a Central de Criativos sempre tenha
    uma imagem para mostrar quando a Meta fornecer uma.
    """
    if not raw or not raw.get("id"):
        return None
    return Criativo(
        id=raw["id"],
        nome=raw.get("name", ""),
        tipo=raw.get("object_type", ""),
        titulo=raw.get("title"),
        corpo_texto=raw.get("body"),
        url_preview=raw.get("image_url") or raw.get("thumbnail_url"),
    )
