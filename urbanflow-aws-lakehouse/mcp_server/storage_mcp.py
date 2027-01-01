"""Servidor MCP de storage (storage_mcp): inventario read-only e metadados SSE-KMS (silver/gold).""" # Docstring do modulo descrevendo a tool storage_mcp

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

from typing import Any # Importa Any para anotar dicionarios de retorno dinamicos

from mcp_server.audit import CloudWatchAuditLogger # Importa o logger de auditoria no CloudWatch Logs
from mcp_server.firewall import load_rules # Importa o carregador de regras RBAC do JSON
from mcp_server.runtime import build_mcp_readonly_context, get_readonly_s3_client # Importa helpers STS e cliente S3 read-only
from mcp_server.sanitizer import sanitize_output # Importa o sanitizador de saidas

ALLOWED_LAYERS = { # Mapeamento das camadas autorizadas para seus respectivos buckets S3
    "silver": "urbanflow-silver", # Bucket da camada silver
    "gold": "urbanflow-gold", # Bucket da camada gold
} # Fim do dicionario de camadas permitidas


def inspect_storage_layer( # Funcao principal para inspecionar metadados do S3
    layer: str, # Nome da camada Medallion (silver ou gold)
    prefix: str = "iceberg/", # Prefixo S3 para filtrar objetos
    actor: str = "copilot", # Identificador do ator que invocou a tool
    role: str = "analyst", # Perfil RBAC do chamador
    audit_logger: CloudWatchAuditLogger | None = None, # Logger de auditoria opcional (util para testes)
) -> dict[str, Any]: # Retorna o inventario sanitizado ou erro de bloqueio
    """Lista metadados de objetos (sem baixar conteudo) e valida criptografia SSE-KMS no S3.""" # Docstring da funcao
    logger = audit_logger or CloudWatchAuditLogger() # Usa o logger injetado ou cria o padrao do CloudWatch
    rules = load_rules() # Carrega as regras de seguranca e RBAC
    role_key = role.strip().lower() # Normaliza o nome do perfil para minusculas
    layer_key = layer.strip().lower() # Normaliza o nome da camada para minusculas

    if role_key not in rules.get("roles", {}): # Valida se o perfil RBAC existe nas regras
        logger.log_event( # Registra o bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="storage_mcp", # Nome da tool MCP
            raw_input=f"layer={layer_key},prefix={prefix}", # Entrada de referencia para o hash SHA-256
            reason="UNKNOWN_ROLE", # Codigo do motivo de bloqueio
        ) # Fim da gravacao do evento DENY
        return {"status": "DENIED", "error_code": "UNKNOWN_ROLE", "error": f"Perfil desconhecido: {role!r}"} # Retorna acesso negado

    if layer_key not in ALLOWED_LAYERS: # Garante que apenas as camadas silver e gold sejam acessadas
        logger.log_event( # Registra o bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="storage_mcp", # Nome da tool MCP
            raw_input=f"layer={layer_key},prefix={prefix}", # Entrada de referencia para o hash SHA-256
            reason="STORAGE_LAYER_DENIED", # Codigo do motivo de bloqueio
        ) # Fim da gravacao do evento DENY
        return { # Retorna erro informando quais camadas sao permitidas
            "status": "DENIED", # Status de bloqueio
            "error_code": "STORAGE_LAYER_DENIED", # Codigo do erro
            "error": f"Camada '{layer_key}' bloqueada no storage_mcp (permitidas apenas: silver, gold).", # Mensagem descritiva
        } # Fim do retorno de bloqueio

    # Impede path traversal no prefixo S3
    clean_prefix = prefix.lstrip("/") # Remove barras iniciais redundantes do prefixo
    if ".." in clean_prefix: # Bloqueia tentativas de path traversal com ".."
        logger.log_event( # Registra o bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="storage_mcp", # Nome da tool MCP
            raw_input=f"layer={layer_key},prefix={prefix}", # Entrada de referencia para o hash SHA-256
            reason="INVALID_PREFIX", # Codigo do motivo de bloqueio
        ) # Fim da gravacao do evento DENY
        return {"status": "DENIED", "error_code": "INVALID_PREFIX", "error": "Prefixo S3 invalido."} # Retorna acesso negado

    bucket = ALLOWED_LAYERS[layer_key] # Resolve o nome do bucket correspondente a camada
    ctx = build_mcp_readonly_context("urbanflow-storage-mcp") # Cria o contexto STS somente leitura
    s3 = get_readonly_s3_client(ctx) # Cria o cliente S3 usando credenciais temporarias STS

    resp = s3.list_objects_v2(Bucket=bucket, Prefix=clean_prefix, MaxKeys=50) # Lista ate 50 objetos sob o prefixo informado
    contents = resp.get("Contents", []) # Extrai a lista de objetos (ou lista vazia se nao houver)

    parquet_files = [o for o in contents if o["Key"].endswith(".parquet")] # Filtra apenas arquivos com extensao .parquet
    total_bytes = sum(int(o.get("Size", 0)) for o in contents) # Soma o tamanho total em bytes dos objetos listados

    sse_sample = None # Inicializa a amostra de verificacao SSE-KMS
    if contents: # Se houver pelo menos um objeto retornado
        head = s3.head_object(Bucket=bucket, Key=contents[0]["Key"]) # Consulta apenas os metadados (cabecalhos) do primeiro objeto
        sse_sample = { # Monta o dicionario com as informacoes de criptografia
            "sample_key": contents[0]["Key"], # Chave do objeto amostrado
            "sse_algorithm": head.get("ServerSideEncryption"), # Algoritmo de criptografia (ex: aws:kms)
            "kms_key_id": head.get("SSEKMSKeyId"), # ID/ARN da chave KMS utilizada
        } # Fim do dicionario sse_sample

    raw_payload = { # Monta o payload bruto de resposta
        "status": "ALLOWED", # Status de permissao
        "layer": layer_key, # Camada inspecionada
        "bucket": bucket, # Nome do bucket S3
        "prefix": clean_prefix, # Prefixo sanitizado utilizado
        "object_count": len(contents), # Quantidade de objetos listados
        "parquet_count": len(parquet_files), # Quantidade de arquivos Parquet
        "total_bytes": total_bytes, # Tamanho total em bytes
        "encryption_verification": sse_sample, # Resultado da verificacao SSE-KMS
        "sample_keys": [o["Key"] for o in contents[:10]], # Amostra com ate 10 chaves de objetos
    } # Fim do payload bruto
    sanitized, stats = sanitize_output(raw_payload) # Sanitiza a resposta contra PII/segredos/injecao
    logger.log_event( # Registra o evento de sucesso na trilha de auditoria
        decision="ALLOW", # Decisao de permissao
        actor=actor, # Ator da chamada
        role=role_key, # Perfil RBAC utilizado
        tool="storage_mcp", # Nome da tool MCP
        raw_input=f"layer={layer_key},prefix={clean_prefix}", # Entrada de referencia para o hash SHA-256
        reason="OK", # Motivo de aprovacao
        redactions=stats["redactions"], # Total de mascaramentos aplicados
        injection_flags=stats["injection_flags"], # Total de alertas de prompt injection
    ) # Fim da gravacao do evento ALLOW
    return sanitized # Retorna o resultado sanitizado ao chamador
