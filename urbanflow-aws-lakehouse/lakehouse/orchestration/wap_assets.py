"""Assets Dagster orquestrando o fluxo Write-Audit-Publish (WAP) no Lakehouse UrbanFlow."""

# Permite anotações de tipo modernas como strings (compatibilidade entre versões do Python)
from __future__ import annotations

# Módulo para acessar/copiar variáveis de ambiente do sistema operacional
import os
# Módulo para executar comandos externos (como o CLI do dbt)
import subprocess
# Manipulação orientada a objetos de caminhos de arquivos (usado para apagar o .duckdb temporário)
from pathlib import Path
# Tipo genérico Any para dicionários de metadados trafegados entre assets
from typing import Any

# Banco de dados analítico DuckDB
import duckdb
# Importa os componentes principais do Dagster para definição de assets, config e jobs
from dagster import (
    # Contexto de execução do asset (fornece run_id, logger, etc.)
    AssetExecutionContext,
    # Seleciona um conjunto específico de assets para compor um job
    AssetSelection,
    # Classe base para configurações tipadas passadas em tempo de execução
    Config,
    # Objeto raiz de registro de assets e jobs para o Dagster
    Definitions,
    # Decorator que transforma uma função Python em um asset do Dagster
    asset,
    # Cria um job executável a partir de uma seleção de assets
    define_asset_job,
)

# Função que carrega os arquivos NDJSON da Bronze S3 para o DuckDB via STS
from lakehouse.bronze_loader import load_bronze_to_duckdb
# Utilitários de catálogo Nessie/Iceberg e obtenção de credenciais STS
from lakehouse.catalog import (
    # Cliente REST v2 do Nessie para criar, mergear e deletar branches
    NessieBranchClient,
    # Constrói o contexto com credenciais temporárias da role transformer
    build_transformer_context,
    # Abre o catálogo PyIceberg conectado ao warehouse e branch desejados
    load_iceberg_catalog,
)
# Função que executa a auditoria Soda Core diretamente sobre a branch WAP
from lakehouse.quality.audit import run_wap_soda_audit

# Caminho fixo do projeto dbt dentro do container lakehouse
DBT_DIR = "/app/lakehouse/transformation"

# Tupla com as exportações DuckDB -> Apache Iceberg: (warehouse, table_id, query_sql)
ICEBERG_EXPORTS = (
    # Exportação da tabela Silver stg_station_status
    (
        "silver",
        "silver.stg_station_status",
        """
        SELECT
            station_id,
            trip_date,
            CAST(num_bikes_available AS INTEGER) AS num_bikes_available,
            CAST(num_ebikes_available AS INTEGER) AS num_ebikes_available,
            CAST(num_docks_available AS INTEGER) AS num_docks_available,
            CAST(total_capacity AS INTEGER) AS total_capacity,
            CAST(occupancy_rate AS DOUBLE) AS occupancy_rate,
            CAST(is_installed AS BOOLEAN) AS is_installed,
            CAST(is_renting AS BOOLEAN) AS is_renting,
            CAST(is_returning AS BOOLEAN) AS is_returning,
            last_reported_at,
            ingested_at
        FROM silver.stg_station_status
        """,
    ),
    # Exportação da tabela Silver stg_weather_hourly
    (
        "silver",
        "silver.stg_weather_hourly",
        """
        SELECT
            city,
            trip_date,
            CAST(latitude AS DOUBLE) AS latitude,
            CAST(longitude AS DOUBLE) AS longitude,
            CAST(temperature_c AS DOUBLE) AS temperature_c,
            CAST(precipitation_mm AS DOUBLE) AS precipitation_mm,
            CAST(wind_speed_kmh AS DOUBLE) AS wind_speed_kmh,
            CAST(weather_code AS INTEGER) AS weather_code,
            weather_condition,
            observed_at
        FROM silver.stg_weather_hourly
        """,
    ),
    # Exportação da tabela Gold mart_daily_mobility_weather
    (
        "gold",
        "gold.mart_daily_mobility_weather",
        """
        SELECT
            trip_date,
            city,
            CAST(active_stations AS BIGINT) AS active_stations,
            CAST(total_bikes_available AS BIGINT) AS total_bikes_available,
            CAST(total_ebikes_available AS BIGINT) AS total_ebikes_available,
            CAST(total_docks_available AS BIGINT) AS total_docks_available,
            CAST(avg_occupancy_rate AS DOUBLE) AS avg_occupancy_rate,
            CAST(avg_temperature_c AS DOUBLE) AS avg_temperature_c,
            CAST(total_precipitation_mm AS DOUBLE) AS total_precipitation_mm,
            CAST(max_wind_speed_kmh AS DOUBLE) AS max_wind_speed_kmh,
            CAST(is_rainy_day AS BOOLEAN) AS is_rainy_day
        FROM gold.mart_daily_mobility_weather
        """,
    ),
)


# Configuração opcional do asset de auditoria Soda Core
class WapAuditConfig(Config):
    """Permite simular falha na auditoria Soda Core para validar bloqueio do merge."""

    # Quando True, injeta dado corrompido na auditoria para testar bloqueio do WAP
    simulate_audit_failure: bool = False


# Asset 1: prepara namespaces na branch main e cria a branch WAP isolada no Nessie
@asset(description="Assume role STS transformer, garante namespaces na main e cria branch WAP isolada no Nessie.")
def wap_branch_setup(context: AssetExecutionContext) -> dict[str, Any]:
    # Obtém credenciais STS temporárias identificadas pelo prefixo do run_id
    ctx = build_transformer_context(f"wap-setup-{context.run_id[:8]}")

    # Bootstrap idempotente dos namespaces na main (evita merge sobre noAncestorHash vazio)
    load_iceberg_catalog(ctx, warehouse="silver", branch="main").create_namespace_if_not_exists("silver")
    load_iceberg_catalog(ctx, warehouse="gold", branch="main").create_namespace_if_not_exists("gold")

    # Instancia o cliente REST do Nessie
    nessie = NessieBranchClient(ctx.nessie_base_url)
    # Define o nome único da branch WAP com os primeiros 8 caracteres do run_id
    branch = f"wap_{context.run_id[:8]}"
    # Cria a branch WAP a partir da main e captura o hash base
    branch_hash = nessie.create_branch(branch, from_branch="main")
    # Define o caminho do arquivo DuckDB temporário exclusivo dessa execução
    duckdb_path = f"/tmp/urbanflow_{branch}.duckdb"

    # Registra no log a criação da branch e o hash base resumido
    context.log.info(f"Branch WAP criada no Nessie: {branch} (hash base: {branch_hash[:12]})")
    # Retorna os metadados necessários para os próximos assets
    return {"branch": branch, "duckdb_path": duckdb_path, "base_hash": branch_hash}


# Asset 2: baixa arquivos NDJSON da Bronze S3 e carrega no DuckDB temporário
@asset(description="Carrega NDJSON cifrados (SSE-KMS) do bucket urbanflow-bronze via STS para o DuckDB temporario.")
def bronze_staged(
    # Contexto de execução do Dagster
    context: AssetExecutionContext,
    # Saída recebida do asset anterior (wap_branch_setup)
    wap_branch_setup: dict[str, Any],
) -> dict[str, Any]:
    # Assume a role transformer via STS para leitura da Bronze
    ctx = build_transformer_context(f"wap-bronze-{context.run_id[:8]}")
    # Carrega os datasets Bronze no arquivo DuckDB da execução atual
    counts = load_bronze_to_duckdb(ctx, wap_branch_setup["duckdb_path"])
    # Registra no log a contagem de linhas carregadas
    context.log.info(f"Bronze carregada via STS: {counts}")
    # Propaga os metadados anteriores adicionando bronze_counts
    return {**wap_branch_setup, "bronze_counts": counts}


# Asset 3: executa dbt build (modelos Silver, Gold e testes) no DuckDB
@asset(description="Executa dbt build (modelos Silver/Gold + 10 data_tests) no DuckDB de trabalho.")
def dbt_silver_gold(
    # Contexto de execução do Dagster
    context: AssetExecutionContext,
    # Saída recebida do asset anterior (bronze_staged)
    bronze_staged: dict[str, Any],
) -> dict[str, Any]:
    # Copia as variáveis de ambiente atuais
    env = os.environ.copy()
    # Informa ao profiles.yml qual arquivo DuckDB deve ser usado
    env["URBANFLOW_DUCKDB_PATH"] = bronze_staged["duckdb_path"]

    # Monta o comando dbt build apontando diretórios de projeto, profile, target e logs
    cmd = [
        "dbt",
        "build",
        "--project-dir",
        DBT_DIR,
        "--profiles-dir",
        DBT_DIR,
        "--target-path",
        "/tmp/dbt_target",
        "--log-path",
        "/tmp/dbt_logs",
    ]
    # Executa o dbt capturando stdout e stderr como texto
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    # Se o dbt falhar (exit code != 0), registra os logs e interrompe o pipeline
    if proc.returncode != 0:
        context.log.error(proc.stdout)
        context.log.error(proc.stderr)
        raise RuntimeError(f"dbt build falhou com exit code {proc.returncode}")

    # Registra sucesso no log do Dagster
    context.log.info("dbt build concluido com sucesso (Silver + Gold + data_tests).")
    # Propaga os metadados adicionando o status do dbt
    return {**bronze_staged, "dbt_status": "passed"}


# Asset 4 (WRITE): grava as tabelas Silver e Gold como Apache Iceberg na branch temporária
@asset(description="WRITE (WAP): grava tabelas Apache Iceberg particionadas por trip_date apenas na branch temporaria.")
def iceberg_wap_write(
    # Contexto de execução do Dagster
    context: AssetExecutionContext,
    # Saída recebida do asset anterior (dbt_silver_gold)
    dbt_silver_gold: dict[str, Any],
) -> dict[str, Any]:
    # Recupera o nome da branch WAP e o caminho do DuckDB
    branch = dbt_silver_gold["branch"]
    duckdb_path = dbt_silver_gold["duckdb_path"]
    # Assume a role transformer via STS para gravação no S3/Nessie
    ctx = build_transformer_context(f"wap-write-{context.run_id[:8]}")

    # Dicionário para guardar a quantidade de linhas escritas por tabela
    written: dict[str, int] = {}
    # Abre o DuckDB em modo somente leitura para extrair os dados tratados
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        # Percorre cada exportação configurada em ICEBERG_EXPORTS
        for warehouse, table_id, sql in ICEBERG_EXPORTS:
            # Executa o SELECT e obtém os dados em formato Apache Arrow
            arrow_tbl = con.execute(sql).fetch_arrow_table()
            # Carrega o catálogo Iceberg apontando para o warehouse e branch WAP
            catalog = load_iceberg_catalog(ctx, warehouse=warehouse, branch=branch)

            # Se a tabela Iceberg já existir, carrega ela; senão, cria particionada por trip_date
            if catalog.table_exists(table_id):
                iceberg_tbl = catalog.load_table(table_id)
            else:
                iceberg_tbl = catalog.create_table(table_id, schema=arrow_tbl.schema)
                with iceberg_tbl.update_spec() as spec_update:
                    spec_update.add_identity("trip_date")

            # Sobrescreve os dados na branch WAP (sem afetar a branch main)
            iceberg_tbl.overwrite(arrow_tbl)
            # Registra o número de linhas gravadas
            written[table_id] = arrow_tbl.num_rows
            # Registra no log o destino S3, branch e contagem de linhas
            context.log.info(
                f"[WRITE] {table_id} -> s3://urbanflow-{warehouse}/iceberg "
                f"(branch={branch}, rows={arrow_tbl.num_rows})"
            )
    finally:
        # Fecha a conexão DuckDB
        con.close()
        # Remove o arquivo .duckdb temporário do disco (sem erro se já tiver sido apagado)
        Path(duckdb_path).unlink(missing_ok=True)

    # Propaga os metadados adicionando iceberg_rows
    return {**dbt_silver_gold, "iceberg_rows": written}


# Asset 5 (AUDIT): executa Soda Core nos snapshots Iceberg da branch WAP
@asset(description="AUDIT (WAP): valida os snapshots Iceberg da branch temporaria com Soda Core antes do merge.")
def soda_quality_audit(
    # Contexto de execução do Dagster
    context: AssetExecutionContext,
    # Configuração que permite simular falha de auditoria
    config: WapAuditConfig,
    # Saída recebida do asset anterior (iceberg_wap_write)
    iceberg_wap_write: dict[str, Any],
) -> dict[str, Any]:
    # Recupera o nome da branch WAP
    branch = iceberg_wap_write["branch"]
    # Assume a role transformer via STS para leitura da branch WAP
    ctx = build_transformer_context(f"wap-audit-{context.run_id[:8]}")

    try:
        # Executa todos os checks Soda Core na branch WAP
        summary = run_wap_soda_audit(
            ctx,
            branch=branch,
            simulate_failure=config.simulate_audit_failure,
        )
    except Exception:
        # Remove branch reprovada para não deixar lixo no catálogo; main permanece intacta
        NessieBranchClient(ctx.nessie_base_url).delete_branch(branch)
        context.log.error(
            f"[AUDIT BLOCKED] Branch '{branch}' descartada sem merge. Branch 'main' preservada."
        )
        # Relança a exceção para marcar o job como falho
        raise

    # Registra aprovação dos checks no log
    context.log.info(
        f"[AUDIT PASSED] {summary['passed_checks']}/{summary['total_checks']} checks Soda Core aprovados na branch '{branch}'."
    )
    # Propaga os metadados adicionando o resumo da auditoria
    return {**iceberg_wap_write, "audit": summary}


# Asset 6 (PUBLISH): promove a branch auditada via merge na branch main do Nessie
@asset(description="PUBLISH (WAP): promove a branch auditada via merge na main do Nessie e remove a branch temporaria.")
def nessie_publish_main(
    # Contexto de execução do Dagster
    context: AssetExecutionContext,
    # Saída recebida do asset anterior (soda_quality_audit)
    soda_quality_audit: dict[str, Any],
) -> dict[str, Any]:
    # Recupera o nome da branch WAP auditada e aprovada
    branch = soda_quality_audit["branch"]
    # Assume a role transformer via STS
    ctx = build_transformer_context(f"wap-publish-{context.run_id[:8]}")
    # Instancia o cliente REST do Nessie
    nessie = NessieBranchClient(ctx.nessie_base_url)

    # Realiza o merge atômico da branch WAP na branch main
    merge_result = nessie.merge_branch(source_branch=branch, target_branch="main")
    # Obtém o novo hash da branch main após o merge
    new_main_hash = nessie.get_branch_hash("main")
    # Remove a branch temporária já promovida
    nessie.delete_branch(branch)

    # Registra a publicação bem-sucedida no log
    context.log.info(
        f"[PUBLISHED] Merge '{branch}' -> 'main' concluido (novo hash main: {new_main_hash[:12]})."
    )
    # Retorna o resumo final da publicação
    return {
        "published_branch": "main",
        "merged_from": branch,
        "merge_successful": merge_result.get("wasSuccessful", True),
        "main_hash": new_main_hash,
        "iceberg_rows": soda_quality_audit["iceberg_rows"],
        "audit": soda_quality_audit["audit"],
    }


# Lista ordenada de todos os assets do pipeline WAP
wap_assets = [
    wap_branch_setup,
    bronze_staged,
    dbt_silver_gold,
    iceberg_wap_write,
    soda_quality_audit,
    nessie_publish_main,
]

# Define o job executável que materializa todos os assets do pipeline WAP
wap_pipeline_job = define_asset_job(
    name="urbanflow_wap_pipeline",
    selection=AssetSelection.assets(*wap_assets),
)

# Ponto de entrada de definições exposto para o Dagster
defs = Definitions(assets=wap_assets, jobs=[wap_pipeline_job])
