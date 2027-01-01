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
- [`docker-compose.yml`](docker-compose.yml): orquestra o catálogo **Project Nessie** (`ghcr.io/projectnessie/nessie:0.99.0`, API Iceberg REST + branches Git-like, `IN_MEMORY`, limite `512m` e heap `-Xmx320m`, warehouses `silver` e `gold` no LocalStack com auth S3 `APPLICATION_GLOBAL` via `JAVA_TOOL_OPTIONS`) e o serviço opcional **`lakehouse`** (via `profiles: [lakehouse]`, limite `1024m`).
- [`__init__.py`](lakehouse/__init__.py): define `lakehouse` como pacote Python.
- [`requirements.txt`](lakehouse/requirements.txt): dependências do motor e pipeline (`boto3`, `requests`, `duckdb`, `pyiceberg[pyarrow]`, `dbt-duckdb`, `soda-core-duckdb`, `dagster`).
- [`Dockerfile`](lakehouse/Dockerfile): imagem enxuta `python:3.11-slim` que reutiliza `ingestion/aws_session.py` (STS/Secrets Manager) e executa como usuário não-root (`urbanflow`).
- [`catalog.py`](lakehouse/catalog.py): implementa `build_transformer_context()` (assume `urbanflow-transformer-role` via STS e lê o segredo no Secrets Manager), `NessieBranchClient` (API v2 para `create_branch`, `merge_branch` e `delete_branch` no padrão **Write-Audit-Publish**) e `load_iceberg_catalog()` (conexão PyIceberg + PyArrow ao warehouse e branch desejados).

### 5. Camada de Transformação (`lakehouse/bronze_loader.py` + `lakehouse/transformation/`)
- [`bronze_loader.py`](lakehouse/bronze_loader.py): lê arquivos NDJSON (`.jsonl`) da camada **Bronze** no S3 via credenciais temporárias STS (`urbanflow-transformer-role`) e materializa as tabelas `bronze.raw_station_status` e `bronze.raw_weather_hourly` no DuckDB usando `read_json_auto(..., union_by_name = true)`.
- [`dbt_project.yml`](lakehouse/transformation/dbt_project.yml): configuração principal do projeto dbt `urbanflow_lakehouse`, definindo materialização como tabela física nos schemas `silver` e `gold`.
- [`profiles.yml`](lakehouse/transformation/profiles.yml): configura o profile `urbanflow` com target `wap` conectando ao arquivo DuckDB definido em `URBANFLOW_DUCKDB_PATH` (padrão `/tmp/urbanflow_wap.duckdb`).
- [`generate_schema_name.sql`](lakehouse/transformation/macros/generate_schema_name.sql): macro que sobrescreve o padrão do dbt para manter os nomes exatos de schema (`silver`, `gold`) sem prefixar o `target.schema`.
- [`sources.yml`](lakehouse/transformation/models/sources.yml): declara as tabelas brutas da camada `bronze` consumidas pelos modelos Silver.
- [`stg_station_status.sql`](lakehouse/transformation/models/silver/stg_station_status.sql): modelo **Silver** que tipa, filtra registros inválidos, deduplica por `(station_id, trip_date)` e calcula `total_capacity` e `occupancy_rate`.
- [`stg_weather_hourly.sql`](lakehouse/transformation/models/silver/stg_weather_hourly.sql): modelo **Silver** que padroniza `city`, tipa e deduplica dados climáticos horários e classifica `weather_condition` (`rain`, `freezing`, `clear_or_cloudy`).
- [`mart_daily_mobility_weather.sql`](lakehouse/transformation/models/gold/mart_daily_mobility_weather.sql): modelo **Gold** que agrega mobilidade e clima por `trip_date` via `LEFT JOIN`, criando a flag `is_rainy_day`.
- [`schema.yml`](lakehouse/transformation/models/schema.yml): documentação e testes de qualidade de dados (`not_null` e `unique`) para os modelos Silver e Gold.

### 6. Qualidade de Dados com Soda Core (`lakehouse/quality/`)
- [`checks.yml`](lakehouse/quality/checks.yml): define **20 checks SodaCL** distribuídos entre `silver_stg_station_status` (7 checks), `silver_stg_weather_hourly` (6 checks) e `gold_mart_daily_mobility_weather` (7 checks) validando volume, nulidade, unicidade e faixas físicas/de negócio (`occupancy_rate` entre `0` e `1`, temperatura entre `-50` e `60 °C`, contagens não negativas).
- [`audit.py`](lakehouse/quality/audit.py): implementa `run_wap_soda_audit()`, que lê os snapshots **Apache Iceberg** diretamente da branch WAP via PyIceberg/Arrow, carrega em DuckDB em memória e executa o scan do Soda Core; em caso de falha, levanta `RuntimeError` para bloquear o merge na `main`. Suporta `simulate_failure=True` para testes negativos de bloqueio.

### 7. Orquestração Dagster Write–Audit–Publish (`lakehouse/orchestration/`)
- [`__init__.py`](lakehouse/orchestration/__init__.py): expõe `defs`, `wap_assets` e `wap_pipeline_job` como API pública do pacote.
- [`wap_assets.py`](lakehouse/orchestration/wap_assets.py): define os **6 assets Dagster** do pipeline WAP em cadeia:
  1. `wap_branch_setup`: prepara namespaces na `main` e cria a branch temporária `wap_<run_id>` no Nessie.
  2. `bronze_staged`: carrega os lotes NDJSON da Bronze no DuckDB via credenciais temporárias STS.
  3. `dbt_silver_gold`: executa os modelos e testes dbt gerando as camadas Silver e Gold no DuckDB.
  4. `iceberg_wap_write`: exporta `silver.stg_station_status`, `silver.stg_weather_hourly` e `gold.mart_daily_mobility_weather` em formato **Apache Iceberg** na branch WAP.
  5. `soda_quality_audit`: roda `run_wap_soda_audit()` sobre os snapshots Iceberg da branch WAP; em caso de reprovação, remove a branch temporária e interrompe o pipeline antes do publish (`WapAuditConfig.simulate_audit_failure` permite simular violação).
  6. `nessie_publish_main`: realiza o merge atômico da branch WAP na `main` somente após aprovação da auditoria.
- [`run_wap.py`](lakehouse/orchestration/run_wap.py): executor CLI em processo único (baixo consumo de RAM) com saída estruturada em JSON (`PUBLISHED` / `BLOCKED`) e flag `--simulate-audit-failure` (exit code `1` quando bloqueado).

### 8. Servidor MCP e Segurança de Consultas SQL (`mcp_server/` + `security/rules.json` + `prompts/`)
- [`security/rules.json`](security/rules.json): política centralizada de segurança, RBAC e FinOps definindo `max_sql_length` (`4096`), `max_limit` (`1000`), `required_partition_column` (`trip_date`), lista de `blocked_functions` (ex.: `read_csv`, `read_parquet`, `getenv`, `http_get`) e permissões `allowed_tables` / `denied_schemas` por perfil (`analyst`, `auditor`, `engineer`).
- [`__init__.py`](mcp_server/__init__.py): define `mcp_server` como pacote Python.
- [`firewall.py`](mcp_server/firewall.py): **Firewall SQL baseado em AST** (`sqlglot`, dialeto `duckdb`) que permite apenas uma instrução `SELECT` ou `EXPLAIN` estático (sem `ANALYZE`, compatível com `getattr(exp, "Explain", None)`), bloqueia DDL/DML/administrativos e funções perigosas, aplica RBAC estrito com nomes `schema.tabela`, exige filtro conjuntivo pela coluna de partição `trip_date` (impedindo bypasses como `OR 1=1`), impõe `LIMIT` máximo e retorna SQL canônico sem comentários.
- [`sanitizer.py`](mcp_server/sanitizer.py): sanitiza outputs recursivamente mascarando chaves sensíveis (`password`, `token`, `aws_secret_access_key`, etc.), detectando PII/credenciais via regex (AWS Keys, JWT, Bearer tokens, e-mails, CPF, SSN), neutralizando tentativas de *prompt injection* indireto, removendo caracteres de controle e truncando strings acima de `500` caracteres.
- [`audit.py`](mcp_server/audit.py): trilha de auditoria JSON estruturada no **AWS CloudWatch Logs** (`/urbanflow/mcp-audit`) autenticando via **STS (assume role)**; grava eventos `ALLOW`/`DENY` em streams diários (`mcp-audit-YYYY-MM-DD`) armazenando apenas o hash `SHA-256` da entrada (`query_sha256`), sem expor o payload bruto ou segredos.
- [`runtime.py`](mcp_server/runtime.py): cria o contexto `McpReadOnlyContext` assumindo a role `urbanflow-mcp-readonly-role` via STS, resolve apenas a URI do Nessie via Secrets Manager e conecta o PyIceberg exclusivamente à branch `main` (warehouses `silver` e `gold`).
- [`catalog_mcp.py`](mcp_server/catalog_mcp.py): tool somente leitura para listar branches no Project Nessie e metadados (colunas, tipos, partições e `current_snapshot_id`) das tabelas Iceberg na `main`.
- [`sql_mcp.py`](mcp_server/sql_mcp.py): tool SQL segura combinando firewall `sqlglot`, bloqueio explícito da camada `bronze` (*Defense in Depth*), materialização em DuckDB `:memory:` travado (`enable_external_access = false`, `lock_configuration = true`), sanitização e auditoria.
- [`storage_mcp.py`](mcp_server/storage_mcp.py): tool de inventário somente leitura dos buckets `urbanflow-silver` e `urbanflow-gold`, com proteção contra *path traversal* (`..`) e verificação de criptografia **SSE-KMS** via `head_object`.
- [`metrics_mcp.py`](mcp_server/metrics_mcp.py): tool de KPIs diários (`gold.mart_daily_mobility_weather`) e top 5 estações (`silver.stg_station_status`) com validação estrita de `trip_date` (`YYYY-MM-DD`) e cálculo de `ebike_share_ratio`.
- [`server.py`](mcp_server/server.py): entrypoint unificado do copiloto `urbanflow-secure-copilot` via protocolo MCP (`stdio`), expondo `catalog_mcp_inspect`, `sql_mcp_query`, `storage_mcp_inspect` e `metrics_mcp_daily_kpis`.
- [`prompts/urbanflow_system_prompt.md`](prompts/urbanflow_system_prompt.md): System Prompt do **UrbanFlow AI Operational Assistant** com regras obrigatórias de somente leitura, RBAC, branch `main`, FinOps, proteção contra *prompt injection* indireto e transparência de auditoria.
- [`requirements.txt`](mcp_server/requirements.txt) e [`Dockerfile`](mcp_server/Dockerfile): dependências pinadas (`boto3`, `requests`, `duckdb`, `pyiceberg[pyarrow]`, `sqlglot`, `mcp`, `pytest`) e imagem enxuta `python:3.11-slim` com `uv` e usuário não-root (`urbanflow`).
- [`docker-compose.yml`](docker-compose.yml): serviço opcional `mcp` (profile `mcp`, `512m` RAM, `1.0` CPU) conectado à rede `localstack_net` e dependente do `nessie`.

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

### Pipeline WAP (Dagster + dbt + Iceberg/Nessie + Soda Core)

```bash
# Execução normal (publica na branch main após aprovação dos 20 checks Soda Core)
docker compose run --rm lakehouse python -m lakehouse.orchestration.run_wap

# Teste negativo de bloqueio WAP (deve falhar com exit code 1, status BLOCKED,
# manter o hash da branch main inalterado e remover a branch temporária wap_*)
docker compose run --rm lakehouse python -m lakehouse.orchestration.run_wap --simulate-audit-failure
```

> **Status validado:** o teste negativo `--simulate-audit-failure` já foi executado e validado — o asset `soda_quality_audit` detectou a violação (`gold_mart_daily_mobility_weather: max(avg_occupancy_rate) <= 1 (fail)`), bloqueou a execução de `nessie_publish_main`, retornou `"status": "BLOCKED"` com exit code `1` e deixou apenas a branch `main` ativa no Nessie.
