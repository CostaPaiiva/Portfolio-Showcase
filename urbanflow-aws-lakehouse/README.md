# UrbanFlow AWS Lakehouse

Projeto de Lakehouse em arquitetura **Medallion** (`bronze`, `silver`, `gold`) com foco em **Defense in Depth**, **FinOps** e **Infraestrutura como Código (Terraform)** executando localmente sobre **LocalStack**.

---

## O que já foi implementado

### 1. Governança de Repositório e Segurança
- [`.gitignore`](.gitignore): bloqueia o versionamento de arquivos sensíveis (`*.tfstate`, `*.tfvars`, `.env`, caches Python).
- [`docs/adr/001-storage-kms-security.md`](docs/adr/001-storage-kms-security.md): **ADR 001** documentando as decisões de criptografia (CMK), FinOps (S3 Bucket Keys), hardening de S3 e limitações do LocalStack Community.
- [`docs/adr/002-lakehouse-engine-wap.md`](docs/adr/002-lakehouse-engine-wap.md): **ADR 002** documentando a escolha de **Project Nessie** (sem Hive Metastore), **DuckDB + PyIceberg** (em vez de Trino, respeitando `Swap: 0B`), warehouses separados (`silver`/`gold`), store `IN_MEMORY` e enforcement de RBAC + FinOps.
- [`security/.checkov.yaml`](security/.checkov.yaml): configuração de análise estática de segurança (SAST) com **Checkov** para o Terraform, com exceções documentadas para o laboratório descartável no LocalStack.

### 2. Infraestrutura Terraform (`infra/terraform/`)
- [`providers.tf`](infra/terraform/providers.tf): configura os providers `aws` (`~> 5.60`) e `random` (`~> 3.6`) apontando para o endpoint local do LocalStack (`http://127.0.0.1:4566`), com `s3_use_path_style = true` e `default_tags` padronizadas.
- [`kms.tf`](infra/terraform/kms.tf): provisiona uma **Customer Managed Key (CMK)** com rotação automática anual, alias `alias/urbanflow-data-key` e permissão com escopo restrito (`kms:EncryptionContext:aws:logs:arn`) para o CloudWatch Logs (prevenção de *Confused Deputy*).
- [`s3.tf`](infra/terraform/s3.tf): cria os 3 buckets Medallion (`urbanflow-bronze`, `urbanflow-silver`, `urbanflow-gold`) com:
  - `BucketOwnerEnforced` (ACLs legadas desativadas)
  - `Block Public Access` total
  - Versionamento habilitado
  - Criptografia padrão `SSE-KMS` com `bucket_key_enabled = true`
  - Bucket Policy negando tráfego sem TLS (`aws:SecureTransport = false`)
- [`streaming.tf`](infra/terraform/streaming.tf): provisiona o stream **Kinesis** (`urbanflow-events-stream`) e a **Dead Letter Queue SQS** (`urbanflow-dlq`, retenção de 14 dias), ambos criptografados com a CMK do projeto.
- [`secrets_logs.tf`](infra/terraform/secrets_logs.tf): gera senha aleatória em runtime via `random_password`, armazena as credenciais do catálogo no **AWS Secrets Manager** (`urbanflow/lakehouse/catalog-credentials`) e cria o log group `/urbanflow/mcp-audit` no **CloudWatch Logs** com retenção de 365 dias e criptografia KMS.
- [`iam.tf`](infra/terraform/iam.tf): define roles e políticas IAM de **menor privilégio** (`urbanflow-ingestor-role`, `urbanflow-transformer-role`, `urbanflow-mcp-readonly-role`) com trust policy restrita à própria conta via `sts:AssumeRole` e `sts:ExternalId` (anti-*Confused Deputy*).
- [`outputs.tf`](infra/terraform/outputs.tf): expõe os ARNs, nomes dos buckets Medallion, stream Kinesis, URL da DLQ SQS, nome do segredo e Log Group de auditoria para consumo pelos pipelines.

### 3. Pipeline de Ingestão (`ingestion/`)
- [`requirements.txt`](ingestion/requirements.txt): dependências pinadas (`boto3==1.35.99`, `pydantic==2.10.4`, `requests==2.32.3`).
- [`aws_session.py`](ingestion/aws_session.py): cria sessões AWS temporárias via `sts:AssumeRole` com `ExternalId` e faz leitura de segredos em runtime no Secrets Manager.
- [`contracts.py`](ingestion/contracts.py): contratos de dados estritos em **Pydantic v2** (`extra="forbid"`, bloqueio de `NaN`/`Inf`, regex e faixas de validação) para eventos `StationStatusEvent` (Citi Bike) e `WeatherEvent` (Open-Meteo).
- [`producer.py`](ingestion/producer.py): coleta dados reais da API **Citi Bike NYC (GBFS)** e clima de NYC via **Open-Meteo**, enviando os eventos ao Kinesis com credenciais temporárias STS.
- [`consumer.py`](ingestion/consumer.py): consome registros do Kinesis, valida via Pydantic e grava lotes NDJSON particionados no bucket **S3 Bronze** com **SSE-KMS**; payloads inválidos são encaminhados para a **SQS DLQ** com hash SHA-256.
- [`Dockerfile`](ingestion/Dockerfile): imagem enxuta `python:3.12-slim` executando como usuário não-root (`urbanflow`).

### 4. Lakehouse, Catálogo Nessie e WAP (`lakehouse/` + `docker-compose.yml`)
- [`docker-compose.yml`](docker-compose.yml): orquestra o catálogo **Project Nessie** (`ghcr.io/projectnessie/nessie:0.99.0`, API Iceberg REST + branches Git-like, `IN_MEMORY`, limite `512m` e heap `-Xmx320m`, warehouses `silver` e `gold` no LocalStack) e o serviço opcional **`lakehouse`** (via `profiles: [lakehouse]`, limite `1024m`).
- [`__init__.py`](lakehouse/__init__.py): define `lakehouse` como pacote Python.
- [`requirements.txt`](lakehouse/requirements.txt): dependências do motor e pipeline (`boto3`, `requests`, `duckdb`, `pyiceberg[pyarrow]`, `dbt-duckdb`, `soda-core-duckdb`, `dagster`).
- [`Dockerfile`](lakehouse/Dockerfile): imagem enxuta `python:3.11-slim` que reutiliza `ingestion/aws_session.py` (STS/Secrets Manager) e executa como usuário não-root (`urbanflow`).
- [`catalog.py`](lakehouse/catalog.py): implementa `build_transformer_context()` (assume `urbanflow-transformer-role` via STS e lê o segredo no Secrets Manager), `NessieBranchClient` (API v2 para `create_branch`, `merge_branch` e `delete_branch` no padrão **Write-Audit-Publish**) e `load_iceberg_catalog()` (conexão PyIceberg + PyArrow ao warehouse e branch desejados).

### 5. Camada de Transformação (`lakehouse/bronze_loader.py` + `lakehouse/transformation/`)
- [`bronze_loader.py`](lakehouse/bronze_loader.py): lê arquivos NDJSON (`.jsonl`) da camada **Bronze** no S3 via credenciais temporárias STS (`urbanflow-transformer-role`) e materializa as tabelas `bronze.raw_station_status` e `bronze.raw_weather_hourly` no DuckDB usando `read_json_auto(..., union_by_name = true)`.
- [`dbt_project.yml`](lakehouse/transformation/dbt_project.yml): configuração principal do projeto dbt `urbanflow_lakehouse`, definindo materialização como tabela física nos schemas `silver` e `gold`.
- [`generate_schema_name.sql`](lakehouse/transformation/macros/generate_schema_name.sql): macro que sobrescreve o padrão do dbt para manter os nomes exatos de schema (`silver`, `gold`) sem prefixar o `target.schema`.
- [`stg_station_status.sql`](lakehouse/transformation/models/silver/stg_station_status.sql): modelo **Silver** que tipa, filtra registros inválidos, deduplica por `(station_id, trip_date)` e calcula `total_capacity` e `occupancy_rate`.
- [`stg_weather_hourly.sql`](lakehouse/transformation/models/silver/stg_weather_hourly.sql): modelo **Silver** que padroniza `city`, tipa e deduplica dados climáticos horários e classifica `weather_condition` (`rain`, `freezing`, `clear_or_cloudy`).
- [`mart_daily_mobility_weather.sql`](lakehouse/transformation/models/gold/mart_daily_mobility_weather.sql): modelo **Gold** que agrega mobilidade e clima por `trip_date` via `LEFT JOIN`, criando a flag `is_rainy_day`.
- [`schema.yml`](lakehouse/transformation/models/schema.yml): documentação e testes de qualidade de dados (`not_null` e `unique`) para os modelos Silver e Gold.

---

## Como executar localmente (LocalStack)

### Infraestrutura

Com o LocalStack rodando na porta `4566`:

```bash
cd infra/terraform
terraform init -upgrade
terraform validate
terraform apply -auto-approve
```

### Ingestão (Produtor e Consumidor)

Na raiz do projeto, com as dependências de `ingestion/requirements.txt` instaladas:

```bash
# Enviar eventos (Citi Bike NYC + Open-Meteo) para o Kinesis
python -m ingestion.producer

# Consumir do Kinesis, validar contratos e persistir no S3 Bronze (ou SQS DLQ)
python -m ingestion.consumer
```

### Catálogo Nessie e Imagem Lakehouse

Com a rede externa `localstack_cloudsec-net` ativa:

```bash
# Subir o catalogo Project Nessie
docker compose up -d nessie

# Construir a imagem do servico opcional lakehouse
docker compose --profile lakehouse build lakehouse
```
