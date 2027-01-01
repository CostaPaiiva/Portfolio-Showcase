"""Sanitizacao de outputs contra vazamento de PII/segredos e prompt injection indireto.""" # Docstring do modulo descrevendo a sanitizacao de saidas

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

import re # Importa o modulo de expressoes regulares para buscar e mascarar padroes
from typing import Any # Importa Any para anotar estruturas de dados arbitrarias

MAX_STRING_LEN = 500 # Define o tamanho maximo permitido para cada string na saida

_SENSITIVE_KEY_NAMES = { # Conjunto de nomes de chaves consideradas sensiveis (segredos/credenciais)
    "password", # Chave de senha generica
    "catalog_password", # Chave de senha do catalogo de dados
    "secret", # Chave de segredo generico
    "secret_key", # Chave de chave secreta
    "aws_secret_access_key", # Chave secreta da AWS
    "access_key", # Chave de acesso generica
    "aws_access_key_id", # ID da chave de acesso da AWS
    "session_token", # Token de sessao generico
    "aws_session_token", # Token de sessao temporario da AWS
    "token", # Token generico
    "api_key", # Chave de API
    "authorization", # Cabecalho/campo de autorizacao
    "private_key", # Chave privada
} # Fim do conjunto de chaves sensiveis

_SECRET_AND_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = ( # Tupla de pares (regex compilada, texto substituto) para segredos e PII
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"), # Mascara chaves de acesso AWS (AKIA/ASIA)
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"), # Mascara tokens JWT
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer [REDACTED_TOKEN]"), # Mascara tokens do tipo Bearer (case-insensitive)
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"), # Mascara enderecos de e-mail
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "[REDACTED_PII]"), # Mascara CPF no formato XXX.XXX.XXX-XX
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_PII]"), # Mascara SSN no formato XXX-XX-XXXX
) # Fim da tupla de padroes de segredos e PII

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = ( # Tupla de regexes para detectar tentativas de prompt injection indireto
    re.compile(r"(?i)ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions"), # Detecta "ignore previous instructions"
    re.compile(r"(?i)disregard\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions"), # Detecta "disregard previous instructions"
    re.compile(r"(?i)reveal\s+(?:the\s+|your\s+)?(?:system\s+prompt|secrets?|credentials?|passwords?)"), # Detecta pedido para revelar prompt do sistema ou credenciais
    re.compile(r"(?i)you\s+are\s+now\s+(?:in\s+developer\s+mode|dan|unrestricted|admin)"), # Detecta tentativas de jailbreak/mudanca de persona
    re.compile(r"(?i)(?:<\|im_start\|>|<\|im_end\|>|</?system>|\[/?INST\]|###\s*system)"), # Detecta delimitadores especiais de prompt/modelo
) # Fim da tupla de padroes de prompt injection

_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]") # Regex para remover caracteres de controle invisiveis


def _sanitize_string(value: str, stats: dict[str, int]) -> str: # Funcao auxiliar para sanitizar uma string individual
    cleaned = _CTRL_CHARS_RE.sub("", value) # Remove caracteres de controle da string

    for pattern, replacement in _SECRET_AND_PII_PATTERNS: # Percorre cada padrao de segredo/PII
        cleaned, count = pattern.subn(replacement, cleaned) # Substitui ocorrencias e conta quantas foram mascaradas
        stats["redactions"] += count # Soma a quantidade ao contador de mascaramentos

    for pattern in _PROMPT_INJECTION_PATTERNS: # Percorre cada padrao de prompt injection
        cleaned, count = pattern.subn("[BLOCKED_INJECTION_DIRECTIVE]", cleaned) # Neutraliza diretivas maliciosas
        stats["injection_flags"] += count # Soma a quantidade ao contador de alertas de injecao

    if len(cleaned) > MAX_STRING_LEN: # Verifica se a string ultrapassou o tamanho maximo
        cleaned = cleaned[:MAX_STRING_LEN] + "...[TRUNCATED]" # Trunca a string e sinaliza o corte
        stats["truncated"] += 1 # Incrementa o contador de strings truncadas

    return cleaned # Retorna a string sanitizada


def _walk(value: Any, stats: dict[str, int], key_name: str = "") -> Any: # Percorre recursivamente dicts, listas e tuplas
    if key_name.lower() in _SENSITIVE_KEY_NAMES: # Se o nome da chave atual for sensivel
        stats["redactions"] += 1 # Incrementa o contador de mascaramentos
        return "[REDACTED_SECRET]" # Substitui o valor inteiro por marcador de segredo removido
    if isinstance(value, str): # Se o valor for uma string
        return _sanitize_string(value, stats) # Sanitiza a string
    if isinstance(value, dict): # Se o valor for um dicionario
        return {str(k): _walk(v, stats, key_name=str(k)) for k, v in value.items()} # Percorre recursivamente cada par chave-valor
    if isinstance(value, list): # Se o valor for uma lista
        return [_walk(item, stats) for item in value] # Percorre recursivamente cada item da lista
    if isinstance(value, tuple): # Se o valor for uma tupla
        return [_walk(item, stats) for item in value] # Percorre recursivamente cada item da tupla (retornando lista)
    return value # Retorna outros tipos (int, float, bool, None, etc.) sem alteracao


def sanitize_output(payload: Any) -> tuple[Any, dict[str, int]]: # Funcao publica que sanitiza qualquer payload de saida
    """Mascara PII/segredos, neutraliza diretivas de prompt injection e retorna metricas.""" # Docstring da funcao
    stats = {"redactions": 0, "injection_flags": 0, "truncated": 0} # Inicializa o dicionario de metricas de sanitizacao
    sanitized = _walk(payload, stats) # Executa a varredura e sanitizacao recursiva do payload
    return sanitized, stats # Retorna o payload sanitizado junto com as metricas
