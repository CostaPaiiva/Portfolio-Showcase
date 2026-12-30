"""Carrega arquivos NDJSON cifrados (SSE-KMS) da Bronze S3 para o DuckDB de trabalho via STS."""

# Permite usar anotações de tipo modernas (ex: dict[str, int]) como strings sem erro em versões antigas do Python
from __future__ import annotations

# Módulo padrão para acessar variáveis de ambiente do sistema operacional
import os
# Módulo padrão para criar e limpar diretórios temporários com segurança
import tempfile
# Classe para manipulação orientada a objetos de caminhos de arquivos e diretórios
from pathlib import Path

# SDK oficial da AWS para Python (usado aqui para interagir com o S3)
import boto3
# Biblioteca do banco de dados analítico embutido DuckDB
import duckdb

# Importa o contexto de execução do lakehouse contendo credenciais STS e configurações AWS
from lakehouse.catalog import LakehouseRuntimeContext

# Define o nome do bucket da camada Bronze a partir da variável de ambiente ou usa "urbanflow-bronze" como padrão
BRONZE_BUCKET = os.getenv("URBANFLOW_BRONZE_BUCKET", "urbanflow-bronze")

# Mapeia o nome da tabela no schema bronze para o prefixo (pasta) correspondente no S3
BRONZE_DATASETS = {
    # Tabela de status das estações e seu prefixo no S3
    "raw_station_status": "raw/station_status/",
    # Tabela de dados climáticos horários e seu prefixo no S3
    "raw_weather_hourly": "raw/weather_hourly/",
}


# Função principal que baixa os arquivos da camada Bronze e carrega como tabelas no DuckDB
def load_bronze_to_duckdb(
    # Contexto com endpoint, região e credenciais temporárias (STS) da AWS
    ctx: LakehouseRuntimeContext,
    # Caminho do arquivo do banco de dados DuckDB onde as tabelas serão criadas
    duckdb_path: str,
    # Nome do bucket S3 da camada Bronze (opcional, usa BRONZE_BUCKET por padrão)
    bronze_bucket: str = BRONZE_BUCKET,
# Tipo de retorno: dicionário com nome da tabela e quantidade de linhas carregadas
) -> dict[str, int]:
    """Lê a camada Bronze usando a role STS urbanflow-transformer-role e materializa no DuckDB."""
    # Cria o cliente S3 usando as credenciais temporárias e endpoint definidos no contexto
    s3 = boto3.client(
        # Serviço AWS que será acessado
        "s3",
        # URL do endpoint (útil para LocalStack ou S3 compatível)
        endpoint_url=ctx.aws_endpoint,
        # Região da AWS onde o bucket está hospedado
        region_name=ctx.aws_region,
        # Chave de acesso temporária da role STS
        aws_access_key_id=ctx.access_key,
        # Chave secreta temporária da role STS
        aws_secret_access_key=ctx.secret_key,
        # Token de sessão gerado pelo STS
        aws_session_token=ctx.session_token,
    )

    # Inicializa o dicionário que guardará a contagem de linhas por tabela
    row_counts: dict[str, int] = {}

    # Cria um diretório temporário com prefixo específico, que será removido automaticamente ao sair do bloco
    with tempfile.TemporaryDirectory(prefix="urbanflow_bronze_") as tmp_dir:
        # Converte o caminho do diretório temporário para um objeto Path
        tmp_root = Path(tmp_dir)
        # Abre a conexão com o banco DuckDB no caminho especificado
        con = duckdb.connect(duckdb_path)
        # Bloco try/finally para garantir que a conexão com o DuckDB seja sempre fechada
        try:
            # Cria o schema 'bronze' no DuckDB caso ele ainda não exista
            con.execute("CREATE SCHEMA IF NOT EXISTS bronze;")

            # Itera sobre cada par (nome da tabela, prefixo no S3) definido em BRONZE_DATASETS
            for table_name, prefix in BRONZE_DATASETS.items():
                # Define o subdiretório temporário onde os arquivos desse dataset serão salvos
                dataset_dir = tmp_root / table_name
                # Cria o subdiretório temporário (e pais, se necessário) sem falhar se já existir
                dataset_dir.mkdir(parents=True, exist_ok=True)

                # Cria um paginador para listar todos os objetos no S3 (mesmo se houver mais de 1000)
                paginator = s3.get_paginator("list_objects_v2")
                # Contador de arquivos .jsonl baixados para esse dataset
                downloaded = 0

                # Percorre cada página de resultados retornada pela listagem do S3
                for page in paginator.paginate(Bucket=bronze_bucket, Prefix=prefix):
                    # Percorre cada objeto (arquivo) presente na página (ou lista vazia se não houver)
                    for obj in page.get("Contents", []):
                        # Obtém a chave (caminho completo) do arquivo no bucket S3
                        key = obj["Key"]
                        # Ignora qualquer objeto que não termine com a extensão .jsonl
                        if not key.endswith(".jsonl"):
                            # Pula para o próximo objeto
                            continue
                        # Define o nome do arquivo local sequencial com 5 dígitos (ex: part_00000.jsonl)
                        local_file = dataset_dir / f"part_{downloaded:05d}.jsonl"
                        # Baixa o objeto do S3 e lê todo o conteúdo em bytes
                        body = s3.get_object(Bucket=bronze_bucket, Key=key)["Body"].read()
                        # Grava os bytes baixados no arquivo local temporário
                        local_file.write_bytes(body)
                        # Incrementa o contador de arquivos baixados
                        downloaded += 1

                # Verifica se nenhum arquivo .jsonl foi encontrado no prefixo informado
                if downloaded == 0:
                    # Lança um erro informando que o bucket/prefixo não contém arquivos .jsonl
                    raise RuntimeError(
                        # Mensagem detalhando o caminho S3 vazio
                        f"Nenhum arquivo .jsonl encontrado em s3://{bronze_bucket}/{prefix}"
                    )

                # Monta o padrão glob apontando para todos os arquivos .jsonl baixados do dataset
                glob_path = str(dataset_dir / "*.jsonl")
                # Executa a query no DuckDB para criar ou substituir a tabela na camada bronze
                con.execute(
                    # Query SQL usando read_json_auto com union_by_name=true para unir esquemas diferentes
                    f"""
                    CREATE OR REPLACE TABLE bronze.{table_name} AS
                    SELECT * FROM read_json_auto(?, union_by_name = true)
                    """,
                    # Passa o padrão glob como parâmetro seguro para o placeholder '?'
                    [glob_path],
                )
                # Conta quantas linhas foram carregadas na tabela recém-criada
                count = con.execute(f"SELECT COUNT(*) FROM bronze.{table_name}").fetchone()[0]
                # Armazena a contagem convertida para inteiro no dicionário de retorno
                row_counts[table_name] = int(count)
        # Executado sempre, ocorrendo erro ou não
        finally:
            # Fecha a conexão com o DuckDB para liberar o arquivo e recursos
            con.close()

    # Retorna o dicionário contendo o total de linhas carregadas por tabela
    return row_counts
