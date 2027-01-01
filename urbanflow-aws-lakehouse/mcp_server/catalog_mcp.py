"""Servidor MCP de catalogo (catalog_mcp): metadados read-only de Nessie e tabelas Iceberg na main.""" # Docstring do modulo descrevendo a tool catalog_mcp

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

from typing import Any # Importa Any para anotar dicionarios de retorno dinamicos

import requests # Importa requests para consultar a API REST do Project Nessie

from mcp_server.audit import CloudWatchAuditLogger # Importa o logger de auditoria no CloudWatch Logs
from mcp_server.firewall import load_rules # Importa o carregador de regras RBAC do JSON
from mcp_server.runtime import build_mcp_readonly_context, load_main_iceberg_catalog # Importa helpers STS e PyIceberg na branch main
from mcp_server.sanitizer import sanitize_output # Importa o sanitizador de outputs contra PII/segredos/injecao


def inspect_catalog( # Funcao principal que inspeciona o catalogo Nessie e as tabelas Iceberg
    actor: str = "copilot", # Identificador de quem invocou a tool
    role: str = "analyst", # Perfil RBAC do chamador
    audit_logger: CloudWatchAuditLogger | None = None, # Logger de auditoria opcional (permite injecao em testes)
) -> dict[str, Any]: # Retorna um dicionario sanitizado com branches e metadados das tabelas
    """Lista branches no Nessie e metadados (colunas, particoes, snapshots) das tabelas Iceberg autorizadas.""" # Docstring da funcao
    logger = audit_logger or CloudWatchAuditLogger() # Usa o logger fornecido ou cria um padrao
    rules = load_rules() # Carrega as regras de seguranca e perfis RBAC
    role_key = role.strip().lower() # Normaliza o nome do perfil para minusculas e sem espacos

    if role_key not in rules.get("roles", {}): # Valida se o perfil RBAC existe nas regras
        logger.log_event( # Registra o evento de bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="catalog_mcp", # Nome da tool MCP
            raw_input="inspect_catalog", # Entrada de referencia para o hash SHA-256
            reason="UNKNOWN_ROLE", # Codigo de erro de perfil desconhecido
        ) # Fim da gravacao do log de negacao
        return {"status": "DENIED", "error_code": "UNKNOWN_ROLE", "error": f"Perfil desconhecido: {role!r}"} # Retorna resposta de acesso negado

    ctx = build_mcp_readonly_context("urbanflow-catalog-mcp") # Cria o contexto STS somente leitura

    resp = requests.get(f"{ctx.nessie_base_url}/api/v2/trees", timeout=10) # Consulta a API v2 do Nessie para listar branches
    resp.raise_for_status() # Levanta excecao caso a resposta HTTP indique erro
    branches = [ # Extrai nome e hash resumido de cada branch retornada
        {"name": ref["name"], "hash": ref["hash"][:12]} # Mantem apenas os 12 primeiros caracteres do hash
        for ref in resp.json().get("references", []) # Percorre a lista de referencias do JSON
    ] # Fim da lista de branches

    tables_info: list[dict[str, Any]] = [] # Inicializa a lista de metadados das tabelas Iceberg
    for warehouse in ("silver", "gold"): # Percorre apenas os warehouses autorizados (silver e gold)
        cat = load_main_iceberg_catalog(ctx, warehouse=warehouse) # Carrega o catalogo Iceberg na branch 'main'
        for ns_tuple in cat.list_namespaces(): # Lista todos os namespaces do warehouse
            ns = ns_tuple[0] # Extrai o nome do namespace
            if ns != warehouse: # Ignora namespaces pertencentes a outros warehouses (evita duplicacao)
                continue # Pula para o proximo namespace
            for tbl_ident in cat.list_tables(ns): # Lista todas as tabelas dentro do namespace
                fq_name = f"{tbl_ident[0]}.{tbl_ident[1]}" # Monta o nome qualificado namespace.tabela
                tbl = cat.load_table(fq_name) # Carrega os metadados da tabela Iceberg
                snap = tbl.current_snapshot() # Obtem o snapshot atual da tabela (ou None se vazia)
                tables_info.append( # Adiciona os metadados estruturados da tabela na lista
                    { # Inicio do dicionario da tabela
                        "warehouse": warehouse, # Nome do warehouse (silver ou gold)
                        "table": fq_name, # Nome qualificado da tabela
                        "branch": "main", # Branch consultada (sempre main)
                        "columns": [ # Lista de colunas com nome e tipo de dado
                            {"name": f.name, "type": str(f.field_type)} # Nome e tipo convertido para string
                            for f in tbl.schema().fields # Percorre os campos do schema Iceberg
                        ], # Fim da lista de colunas
                        "partition_fields": [pf.name for pf in tbl.spec().fields], # Nomes dos campos de particionamento
                        "current_snapshot_id": snap.snapshot_id if snap else None, # ID do snapshot atual, se existir
                    } # Fim do dicionario da tabela
                ) # Fim do append

    raw_result = {"status": "ALLOWED", "branches": branches, "tables": tables_info} # Monta o payload bruto de resposta
    sanitized, stats = sanitize_output(raw_result) # Sanitiza a resposta contra PII/segredos/injecao
    logger.log_event( # Registra o evento de sucesso na trilha de auditoria
        decision="ALLOW", # Decisao de permissao
        actor=actor, # Ator da chamada
        role=role_key, # Perfil RBAC utilizado
        tool="catalog_mcp", # Nome da tool MCP
        raw_input="inspect_catalog", # Entrada de referencia para o hash SHA-256
        reason="OK", # Motivo de aprovacao
        redactions=stats["redactions"], # Total de mascaramentos aplicados
        injection_flags=stats["injection_flags"], # Total de alertas de prompt injection
    ) # Fim da gravacao do log de permissao
    return sanitized # Retorna o resultado sanitizado ao chamador
