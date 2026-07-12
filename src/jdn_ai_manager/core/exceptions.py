"""Excecoes centrais do JDN AI Manager."""


class JDNError(Exception):
    """Excecao base para todos os erros especificos do sistema."""


class ConfiguracaoInvalidaError(JDNError):
    """Levantada quando `config_evento.json` ou o `.env` estao ausentes ou invalidos."""


class IntegracaoNaoDisponivelError(JDNError):
    """
    Levantada quando uma funcionalidade que depende de integracao externa
    (ex.: Meta Ads API) e chamada antes dessa integracao estar implementada
    ou configurada. Usada pelos modulos placeholder desta etapa.
    """
