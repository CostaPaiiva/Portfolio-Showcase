"""Servidor MCP SQL (sql_mcp): firewall AST sqlglot + sandbox DuckDB travado + auditoria CloudWatch.""" # Docstring do modulo descrevendo a tool sql_mcp

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

from datetime import date, datetime # Importa date e datetime para serializar datas em JSON
from typing import Any, Callable # Importa Any e Callable para anotacoes de tipo

import duckdb # Importa DuckDB para execucao analitica em memoria em sandbox

from mcp_server.audit import CloudWatchAuditLogger # Importa o logger de auditoria no CloudWatch Logs
from mcp_server.firewall import SqlFirewallError, validate_and_rewrite_sql # Importa o firewall AST e sua excecao
from mcp_server.runtime import build_mcp_readonly_context, load_main_iceberg_catalog # Importa helpers STS e PyIceberg na main
from mcp_server.sanitizer import sanitize_output # Importa o sanitizador de saidas

TableLoader = Callable[[duckdb.DuckDBPyConnection, tuple[str, ...]], None] # Alias de tipo para o carregador de tabelas no DuckDB


def _serialize_cell(value: Any) -> Any: # Converte tipos nao serializaveis diretamente em JSON
    if isinstance(value, (datetime, date)): # Se o valor for data ou data/hora
        return value.isoformat() # Converte para string no formato ISO 8601
    return value # Mantem os demais tipos inalterados


def _load_iceberg_tables_into_duckdb( # Carrega tabelas Iceberg da branch main para o DuckDB em memoria
    con: duckdb.DuckDBPyConnection, # Conexao DuckDB em memoria
    tables: tuple[str, ...], # Tupla de nomes qualificados (schema.tabela) aprovados pelo firewall
) -> None: # Nao retorna valor
    """Materializa apenas as tabelas Iceberg autorizadas da branch 'main' no DuckDB em memoria.""" # Docstring da funcao
    ctx = build_mcp_readonly_context("urbanflow-sql-mcp") # Cria o contexto STS somente leitura
    catalogs = {} # Cache local de catalogos PyIceberg por schema/warehouse

    for fq_name in tables: # Percorre cada tabela qualificada autorizada
        schema_name, table_name = fq_name.split(".", 1) # Separa schema e nome da tabela
        if schema_name not in catalogs: # Se o catalogo desse schema ainda nao foi aberto
            catalogs[schema_name] = load_main_iceberg_catalog(ctx, warehouse=schema_name) # Carrega o catalogo na branch 'main'

        arrow_tbl = catalogs[schema_name].load_table(fq_name).scan().to_arrow() # Le a tabela Iceberg como tabela PyArrow
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name};") # Garante que o schema exista no DuckDB em memoria
        tmp_view = f"_arrow_{schema_name}_{table_name}" # Define um nome temporario para a view Arrow
        con.register(tmp_view, arrow_tbl) # Registra a tabela Arrow como view temporaria no DuckDB
        con.execute(f"CREATE TABLE {schema_name}.{table_name} AS SELECT * FROM {tmp_view};") # Materializa a tabela fisica em memoria
        con.unregister(tmp_view) # Remove a view temporaria apos a copia


def execute_readonly_sql( # Funcao principal da tool sql_mcp
    sql: str, # Consulta SQL enviada pelo usuario/agente
    actor: str = "copilot", # Identificador do ator que executou a chamada
    role: str = "analyst", # Perfil RBAC utilizado
    audit_logger: CloudWatchAuditLogger | None = None, # Logger de auditoria opcional (util para testes)
    table_loader: TableLoader | None = None, # Carregador customizado opcional (util para testes)
) -> dict[str, Any]: # Retorna o resultado sanitizado ou erro de bloqueio
    """Valida via firewall sqlglot, executa em DuckDB travado (sem I/O externo) e sanitiza saida.""" # Docstring da funcao
    logger = audit_logger or CloudWatchAuditLogger() # Usa o logger injetado ou cria o padrao do CloudWatch
    role_key = role.strip().lower() # Normaliza o nome do perfil para minusculas e sem espacos

    try: # Tenta validar e reescrever a consulta no firewall SQL
        decision = validate_and_rewrite_sql(sql, role=role_key) # Executa todas as regras de AST, RBAC, particao e LIMIT
    except SqlFirewallError as exc: # Captura qualquer violacao detectada pelo firewall
        logger.log_event( # Registra o bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="sql_mcp", # Nome da tool MCP
            raw_input=sql, # SQL bruto (apenas o hash SHA-256 sera gravado)
            reason=exc.code, # Codigo da violacao retornada pelo firewall
        ) # Fim da gravacao do evento DENY
        return { # Retorna dicionario estruturado de erro
            "status": "DENIED", # Status de bloqueio
            "error_code": exc.code, # Codigo do erro
            "error": exc.message, # Mensagem explicativa
        } # Fim do retorno de bloqueio

    # Defense in Depth: mesmo que a role permita bronze no JSON, a IAM role do MCP nao acessa bronze
    if any(t.startswith("bronze.") for t in decision.tables): # Bloqueia qualquer acesso a camada bronze no MCP
        logger.log_event( # Registra o bloqueio de defesa em profundidade
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="sql_mcp", # Nome da tool MCP
            raw_input=sql, # SQL bruto (gravado apenas como hash)
            reason="MCP_READONLY_NO_BRONZE_ACCESS", # Motivo do bloqueio
        ) # Fim da gravacao do evento DENY
        return { # Retorna erro explicando a restricao da IAM role
            "status": "DENIED", # Status de bloqueio
            "error_code": "MCP_READONLY_NO_BRONZE_ACCESS", # Codigo do erro
            "error": "O servidor sql_mcp opera sob urbanflow-mcp-readonly-role (acesso restrito a silver/gold).", # Mensagem descritiva
        } # Fim do retorno de bloqueio

    loader = table_loader or _load_iceberg_tables_into_duckdb # Seleciona o carregador de tabelas (padrao ou injetado)
    con = duckdb.connect(":memory:") # Abre uma instancia isolada do DuckDB em memoria
    try: # Garante que a conexao sera fechada ao final
        loader(con, decision.tables) # Materializa apenas as tabelas autorizadas no sandbox

        # Trava o sandbox DuckDB antes de executar SQL de usuario (bloqueia I/O de disco, S3 e HTTP)
        con.execute("SET enable_external_access = false;") # Desabilita completamente acesso a arquivos externos, S3 e rede
        con.execute("SET lock_configuration = true;") # Impede que a consulta reative configuracoes de seguranca

        cursor = con.execute(decision.sql) # Executa apenas o SQL canonico e reescrito pelo firewall
        columns = [desc[0] for desc in (cursor.description or [])] # Extrai os nomes das colunas retornadas
        raw_rows = cursor.fetchall() # Busca todas as linhas do resultado (limitadas pelo LIMIT aplicado)
        rows = [ # Converte cada linha em dicionario coluna -> valor serializado
            {col: _serialize_cell(val) for col, val in zip(columns, row)} # Serializa datas/horas para ISO 8601
            for row in raw_rows # Percorre todas as linhas retornadas
        ] # Fim da montagem da lista de linhas
    finally: # Executado sempre, ocorrendo erro ou nao
        con.close() # Fecha e descarta o banco DuckDB em memoria

    raw_payload = { # Monta o payload bruto de sucesso
        "status": "ALLOWED", # Status de permissao
        "statement_type": decision.statement_type, # Tipo da instrucao (SELECT ou EXPLAIN)
        "executed_sql": decision.sql, # SQL canonico efetivamente executado
        "limit_applied": decision.limit_applied, # Limite de linhas aplicado
        "row_count": len(rows), # Quantidade de linhas retornadas
        "rows": rows, # Lista de registros da consulta
    } # Fim do payload bruto
    sanitized, stats = sanitize_output(raw_payload) # Sanitiza a resposta contra PII, segredos e prompt injection
    logger.log_event( # Registra o evento de aprovacao na trilha de auditoria
        decision="ALLOW", # Decisao de permissao
        actor=actor, # Ator da chamada
        role=role_key, # Perfil RBAC utilizado
        tool="sql_mcp", # Nome da tool MCP
        raw_input=decision.sql, # SQL canonico (gravado apenas como hash SHA-256)
        reason="OK", # Motivo de aprovacao
        redactions=stats["redactions"], # Total de mascaramentos aplicados
        injection_flags=stats["injection_flags"], # Total de alertas de prompt injection
    ) # Fim da gravacao do evento ALLOW
    return sanitized # Retorna o payload sanitizado
