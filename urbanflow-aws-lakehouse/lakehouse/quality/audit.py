"""Auditoria Soda Core executada diretamente sobre os snapshots Iceberg da branch WAP."""

# Permite usar anotações de tipo modernas como strings (compatibilidade entre versões do Python)
from __future__ import annotations

# Classe para manipulação orientada a objetos de caminhos de arquivos
from pathlib import Path
# Tipo genérico Any para valores dinâmicos no dicionário de resumo
from typing import Any

# Banco analítico embutido DuckDB (usado aqui em memória para rodar os checks do Soda)
import duckdb
# Classe principal do Soda Core para configurar e executar verificações de qualidade
from soda.scan import Scan

# Importa o contexto de execução STS e a função que carrega o catálogo Iceberg/Nessie
from lakehouse.catalog import LakehouseRuntimeContext, load_iceberg_catalog

# Caminho absoluto para o arquivo checks.yml localizado na mesma pasta deste script
CHECKS_FILE = Path(__file__).resolve().parent / "checks.yml"

# Tupla de tabelas auditadas: (warehouse, identificador_iceberg, nome_da_tabela_no_duckdb)
AUDIT_TABLES = (
    # Modelo Silver de status das estações
    ("silver", "silver.stg_station_status", "silver_stg_station_status"),
    # Modelo Silver de clima horário
    ("silver", "silver.stg_weather_hourly", "silver_stg_weather_hourly"),
    # Modelo Gold agregado diário de mobilidade e clima
    ("gold", "gold.mart_daily_mobility_weather", "gold_mart_daily_mobility_weather"),
)


# Executa a auditoria Soda Core diretamente sobre os dados da branch WAP no Nessie
def run_wap_soda_audit(
    # Contexto com credenciais STS e acesso ao catálogo Nessie
    ctx: LakehouseRuntimeContext,
    # Nome da branch WAP onde os dados recém-escritos estão isolados
    branch: str,
    # Flag opcional para simular corrupção de dado e testar o bloqueio do WAP
    simulate_failure: bool = False,
# Retorna um dicionário com o resumo dos checks executados
) -> dict[str, Any]:
    """Lê as tabelas Iceberg gravadas na branch WAP e executa todos os checks do Soda Core.

    Se qualquer check falhar, levanta RuntimeError para bloquear o merge na branch main.
    """
    # Cria uma instância DuckDB em memória para isolar a auditoria
    con = duckdb.connect(":memory:")
    # Garante o fechamento da conexão no bloco finally, mesmo em caso de erro
    try:
        # Percorre cada tabela que precisa ser auditada
        for warehouse, table_id, audit_table in AUDIT_TABLES:
            # Conecta ao catálogo Iceberg apontando para o warehouse e a branch WAP específicos
            catalog = load_iceberg_catalog(ctx, warehouse=warehouse, branch=branch)
            # Lê todos os dados da tabela Iceberg e converte para Apache Arrow (em memória)
            arrow_tbl = catalog.load_table(table_id).scan().to_arrow()
            # Registra a tabela Arrow temporariamente na conexão DuckDB
            con.register(f"_arrow_{audit_table}", arrow_tbl)
            # Materializa os dados em uma tabela DuckDB com o nome esperado pelo checks.yml
            con.execute(f"CREATE TABLE {audit_table} AS SELECT * FROM _arrow_{audit_table}")
            # Remove o registro temporário do Arrow para liberar memória
            con.unregister(f"_arrow_{audit_table}")

        # Se a simulação de falha estiver ativada (teste negativo do WAP)
        if simulate_failure:
            # Simula corrupção de dado (taxa de ocupação > 100%) para provar o bloqueio do WAP
            con.execute(
                # Atualiza a coluna avg_occupancy_rate para 5.0 (500%), valor inválido
                "UPDATE gold_mart_daily_mobility_weather SET avg_occupancy_rate = 5.0"
            )

        # Instancia o scanner do Soda Core
        scan = Scan()
        # Define o nome lógico da fonte de dados (deve bater com o checks.yml)
        scan.set_data_source_name("urbanflow")
        # Conecta o Soda Core diretamente à conexão DuckDB em memória
        scan.add_duckdb_connection(con, data_source_name="urbanflow")
        # Carrega o arquivo YAML com as regras SodaCL de qualidade
        scan.add_sodacl_yaml_file(str(CHECKS_FILE))
        # Executa todos os checks e captura o código de saída (0 = sucesso)
        exit_code = scan.execute()

        # Obtém o dicionário detalhado com os resultados da execução do Soda
        results = scan.get_scan_results()
        # Extrai a lista de checks executados (ou lista vazia se não houver)
        checks = results.get("checks", [])
        # Conta quantos checks passaram com resultado "pass"
        passed = sum(1 for c in checks if c.get("outcome") == "pass")
        # Monta uma lista legível com os checks que falharam ou geraram alerta
        failed = [
            # Formata como "tabela: nome_do_check (resultado)"
            f"{c.get('table')}: {c.get('name')} ({c.get('outcome')})"
            # Percorre todos os checks retornados
            for c in checks
            # Seleciona apenas os que não tiveram outcome == "pass"
            if c.get("outcome") != "pass"
        ]

        # Monta o resumo estruturado da auditoria
        summary = {
            # Nome da branch WAP auditada
            "branch": branch,
            # Código de saída retornado pelo Soda Core
            "exit_code": exit_code,
            # Quantidade total de checks executados
            "total_checks": len(checks),
            # Quantidade de checks aprovados
            "passed_checks": passed,
            # Lista de checks reprovados
            "failed_checks": failed,
        }

        # Se houve erro na execução ou qualquer check reprovado
        if exit_code != 0 or failed:
            # Lança exceção para interromper o pipeline e impedir o merge na branch main
            raise RuntimeError(
                # Mensagem clara indicando reprovação e quais checks falharam
                f"Auditoria Soda Core REPROVADA na branch '{branch}' — merge na main bloqueado: {failed}"
            )

        # Retorna o resumo quando todos os checks passam
        return summary
    # Sempre executado ao final do bloco try
    finally:
        # Fecha a conexão DuckDB em memória
        con.close()
