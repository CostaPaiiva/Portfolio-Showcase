"""Servidor MCP de metricas (metrics_mcp): KPIs operacionais diarios da camada Gold/Silver.""" # Docstring do modulo descrevendo a tool metrics_mcp

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

from datetime import datetime # Importa datetime para validar estritamente o formato de data YYYY-MM-DD
from typing import Any # Importa Any para anotar dicionarios de retorno dinamicos

from mcp_server.audit import CloudWatchAuditLogger # Importa o logger de auditoria no CloudWatch Logs
from mcp_server.sql_mcp import TableLoader, execute_readonly_sql # Reutiliza a execucao SQL segura e o tipo TableLoader


def get_daily_kpis( # Funcao principal que consolida KPIs diarios de mobilidade e clima
    trip_date: str, # Data alvo no formato YYYY-MM-DD
    actor: str = "copilot", # Identificador do ator que invocou a tool
    role: str = "analyst", # Perfil RBAC do chamador
    audit_logger: CloudWatchAuditLogger | None = None, # Logger de auditoria opcional (util para testes)
    table_loader: TableLoader | None = None, # Carregador customizado opcional (util para testes)
) -> dict[str, Any]: # Retorna um dicionario com resumo diario e top 5 estacoes
    """Retorna KPIs consolidados de mobilidade + clima e top 5 estacoes para uma data especifica.""" # Docstring da funcao
    logger = audit_logger or CloudWatchAuditLogger() # Usa o logger injetado ou cria o padrao do CloudWatch
    role_key = role.strip().lower() # Normaliza o nome do perfil para minusculas

    # Validacao estrita de data (YYYY-MM-DD) elimina qualquer risco de injecao
    try: # Tenta converter a string recebida em objeto date
        normalized_date = datetime.strptime(trip_date.strip(), "%Y-%m-%d").date().isoformat() # Garante formato canonico YYYY-MM-DD
    except ValueError: # Captura qualquer data invalida ou tentativa de injecao
        logger.log_event( # Registra o bloqueio na trilha de auditoria
            decision="DENY", # Decisao de negacao
            actor=actor, # Ator da chamada
            role=role_key, # Perfil informado
            tool="metrics_mcp", # Nome da tool MCP
            raw_input=f"trip_date={trip_date}", # Entrada de referencia para o hash SHA-256
            reason="INVALID_DATE_FORMAT", # Codigo do motivo de bloqueio
        ) # Fim da gravacao do evento DENY
        return { # Retorna erro estruturado de formato invalido
            "status": "DENIED", # Status de bloqueio
            "error_code": "INVALID_DATE_FORMAT", # Codigo do erro
            "error": "Formato de trip_date invalido; use YYYY-MM-DD.", # Mensagem orientando o formato correto
        } # Fim do retorno de erro

    gold_sql = ( # Monta a consulta de KPIs consolidados na camada Gold
        "SELECT trip_date, city, active_stations, total_bikes_available, " # Colunas de volume e estacoes ativas
        "total_ebikes_available, total_docks_available, avg_occupancy_rate, " # Colunas de ebikes, docas e ocupacao media
        "avg_temperature_c, total_precipitation_mm, max_wind_speed_kmh, is_rainy_day " # Colunas climaticas e flag de chuva
        f"FROM gold.mart_daily_mobility_weather WHERE trip_date = '{normalized_date}' LIMIT 10" # Filtro obrigatorio de particao e limite
    ) # Fim da query gold_sql
    top_stations_sql = ( # Monta a consulta das 5 estacoes com mais bicicletas disponiveis na Silver
        "SELECT station_id, num_bikes_available, num_ebikes_available, " # Colunas de identificacao e bicicletas
        "num_docks_available, occupancy_rate " # Colunas de docas e taxa de ocupacao
        f"FROM silver.stg_station_status WHERE trip_date = '{normalized_date}' " # Filtro obrigatorio de particao
        "ORDER BY num_bikes_available DESC LIMIT 5" # Ordenacao decrescente e limite de 5 estacoes
    ) # Fim da query top_stations_sql

    gold_res = execute_readonly_sql( # Executa a query Gold passando pelo firewall AST e sandbox DuckDB
        gold_sql, actor=actor, role=role_key, audit_logger=logger, table_loader=table_loader # Repassa contexto e dependencias
    ) # Fim da chamada Gold
    if gold_res.get("status") != "ALLOWED": # Se a consulta Gold for bloqueada
        return gold_res # Propaga o retorno de bloqueio diretamente

    stations_res = execute_readonly_sql( # Executa a query Silver passando pelo firewall AST e sandbox DuckDB
        top_stations_sql, actor=actor, role=role_key, audit_logger=logger, table_loader=table_loader # Repassa contexto e dependencias
    ) # Fim da chamada Silver
    if stations_res.get("status") != "ALLOWED": # Se a consulta Silver for bloqueada
        return stations_res # Propaga o retorno de bloqueio diretamente

    summary_row = gold_res["rows"][0] if gold_res["rows"] else None # Extrai a primeira linha do resumo diario, se existir
    ebike_share = None # Inicializa a proporcao de bicicletas eletricas
    if summary_row and summary_row.get("total_bikes_available", 0) > 0: # Evita divisao por zero caso nao haja bicicletas
        ebike_share = round( # Calcula e arredonda a razao para 4 casas decimais
            summary_row["total_ebikes_available"] / summary_row["total_bikes_available"], 4 # Ebikes dividido pelo total de bicicletas
        ) # Fim do calculo de ebike_share

    return { # Retorna o dicionario consolidado com os KPIs do dia
        "status": "ALLOWED", # Status de sucesso
        "trip_date": normalized_date, # Data normalizada consultada
        "daily_summary": summary_row, # Resumo diario vindo da camada Gold
        "ebike_share_ratio": ebike_share, # Proporcao de bicicletas eletricas
        "top_5_stations_by_bikes": stations_res["rows"], # Top 5 estacoes vindas da camada Silver
    } # Fim do retorno de get_daily_kpis
