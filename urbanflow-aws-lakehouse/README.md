# UrbanFlow AWS Lakehouse — Secure WAP Lakehouse & Hardened MCP Copilot

Plataforma de dados analíticos ponta a ponta (mobilidade urbana **Citi Bike NYC GBFS** + clima **Open-Meteo**) arquitetada com **Security by Design**, padrão **Write-Audit-Publish (WAP)** em **Apache Iceberg / Project Nessie** e **Copiloto Operacional via MCP (Model Context Protocol)** protegido por defesa em profundidade.

> **Stack:** Terraform · AWS (LocalStack Community) · KMS / STS / Secrets Manager · Kinesis · SQS DLQ · S3 Medallion · Apache Iceberg · Project Nessie · Dagster · dbt-core · Soda Core · DuckDB · PyIceberg · sqlglot · MCP · CloudWatch Logs · Checkov · pytest

---

## Arquitetura

![Arquitetura animada UrbanFlow AWS Lakehouse — Secure WAP Lakehouse & Hardened MCP Copilot](docs/screenshots/architecture-demo.gif)

> Versão estática em alta resolução: [`architecture-banner.jpeg`](docs/screenshots/architecture-banner.jpeg)

<details>
<summary>Ver diagrama em Mermaid (código versionável)</summary>

```mermaid
flowchart LR
    subgraph Sources["Fontes Externas"]
        CB["Citi Bike NYC (GBFS)"]
        OM["Open-Meteo API"]
    end

    subgraph Ingestion["Camada 1 — Ingestão Segura (STS ingestor-role)"]
        PROD["producer.py"]
        KIN["AWS Kinesis Stream"]
        CONS["consumer.py + Pydantic v2"]
        DLQ["SQS DLQ (Quarentena + SHA-256)"]
        BRZ["S3 urbanflow-bronze (SSE-KMS)"]
    end

    subgraph Lakehouse["Camada 2 — Lakehouse WAP (STS transformer-role)"]
        DAG["Dagster WAP Pipeline"]
        DBT["dbt-core + DuckDB (Silver/Gold)"]
        NES["Project Nessie (Iceberg REST)"]
        SODA["Soda Core (20 Checks na branch WAP)"]
        SLV["S3 urbanflow-silver (Iceberg / KMS)"]
        GLD["S3 urbanflow-gold (Iceberg / KMS)"]
    end

    subgraph Copilot["Camada 3 — Copiloto MCP (STS mcp-readonly-role)"]
        MCP["MCP Server (catalog / sql / storage / metrics)"]
        FW["Firewall AST sqlglot + rules.json"]
        SAN["DuckDB Sandbox Travado + Sanitizer PII/Injection"]
        CW["CloudWatch Logs (/urbanflow/mcp-audit)"]
    end

    CB & OM --> PROD --> KIN --> CONS
    CONS -- "Inválidos / SQLi / Drift" --> DLQ
    CONS -- "Válidos (trip_date=...)" --> BRZ
    BRZ --> DAG --> DBT --> NES
    NES --> SLV & GLD
    NES -- "Branch wap_<run_id>" --> SODA
    SODA -- "20/20 PASS: Merge main" --> NES
    NES -- "Branch main apenas" --> MCP
    MCP --> FW
    FW -- "ALLOW" --> SAN --> CW
    FW -- "DENY (query_sha256)" --> CW
```

</details>

---

## Pilares de Engenharia e Segurança

| Pilar | Implementação |
|---|---|
| **IaC & Least Privilege (AWS/LocalStack)** | [`infra/terraform/`](infra/terraform/) provisiona buckets Medallion (`urbanflow-bronze`, `urbanflow-silver`, `urbanflow-gold`), CMK KMS (`alias/urbanflow-data-key`) com S3 Bucket Keys (`bucket_key_enabled = true`), Secrets Manager (`urbanflow/lakehouse/catalog-credentials`), Kinesis, SQS DLQ, CloudWatch Logs (`/urbanflow/mcp-audit`, retenção de 365 dias) e **3 roles STS segregadas** (`ingestor`, `transformer`, `mcp-readonly`) com `sts:ExternalId` (anti-*Confused Deputy*). |
| **SAST de Infraestrutura** | [`security/.checkov.yaml`](security/.checkov.yaml) configura análise estática **Checkov** sobre o Terraform, documentando exceções exclusivas do laboratório efêmero. |
| **Contratos na Borda & Quarentena** | [`ingestion/contracts.py`](ingestion/contracts.py) (**Pydantic v2**: `extra="forbid"`, `allow_inf_nan=False`, regex de `station_id` e limites físicos) valida eventos antes de gravar no S3. Payloads inválidos ou maliciosos são isolados na `urbanflow-dlq` por [`ingestion/consumer.py`](ingestion/consumer.py) com envelope forense (`raw_payload_sha256` + `raw_payload_preview` truncado em 512 chars). |
| **Write-Audit-Publish (WAP)** | [`lakehouse/orchestration/wap_assets.py`](lakehouse/orchestration/wap_assets.py) orquestra 6 assets **Dagster**: cria branch temporária `wap_<run_id>` no Project Nessie, transforma `bronze -> silver -> gold` via **dbt-core** (3 modelos + 10 `data_tests`), escreve tabelas **Apache Iceberg** particionadas por `trip_date` e roda **20 checks do Soda Core** ([`checks.yml`](lakehouse/quality/checks.yml)) diretamente sobre os snapshots da branch WAP antes do merge atômico na `main`. Em falha, a branch temporária é removida e a `main` permanece intacta. |
| **Firewall SQL AST & FinOps** | [`mcp_server/firewall.py`](mcp_server/firewall.py) (`sqlglot`, dialeto `duckdb`) permite apenas 1 instrução `SELECT` ou `EXPLAIN` estático (compatível com `exp.Command` e bloqueando `EXPLAIN ANALYZE`), barra DDL/DML e funções de I/O (`read_csv`, `read_parquet`, `getenv`, `duckdb_secrets`, etc.), aplica RBAC declarativo ([`security/rules.json`](security/rules.json)), exige filtro conjuntivo de partição `trip_date` (impedindo `OR 1=1` e `trip_date = trip_date`), impõe `LIMIT <= 1000` e remove comentários. |
| **Sandbox, Anti-Prompt Injection & Auditoria** | [`mcp_server/sql_mcp.py`](mcp_server/sql_mcp.py) executa consultas em DuckDB `:memory:` travado (`enable_external_access = false`, `lock_configuration = true`) e bloqueia acesso à camada `bronze` (*Defense in Depth*). [`sanitizer.py`](mcp_server/sanitizer.py) mascara chaves sensíveis, AWS Keys, JWT, Bearer tokens, e-mails, CPF/SSN e neutraliza diretivas de *prompt injection* indireto. [`audit.py`](mcp_server/audit.py) grava eventos JSON estruturados `ALLOW`/`DENY` no CloudWatch Logs apenas com `query_sha256` (sem payload bruto). |
| **Containers Hardened & FinOps de Runtime** | Imagens Python `slim` construídas com `uv` (em `lakehouse/` e `mcp_server/`), usuário não-root (`urbanflow`), `mem_limit` explícito compatível com host `Swap: 0B` (`512m` para `nessie` e `mcp`, `1024m` para `lakehouse`) e porta do Nessie restrita a `127.0.0.1:19120`. |

---

## Decisões de Arquitetura (ADRs)

- [`ADR 001 — Storage Medallion e Criptografia no LocalStack`](docs/adr/001-storage-kms-security.md): CMK KMS com rotação anual, S3 Bucket Keys (FinOps), hardening de S3 (`Block Public Access`, `BucketOwnerEnforced`, versionamento e negação de HTTP sem TLS) e compensação via Checkov.
- [`ADR 002 — Motor SQL, Catálogo Nessie e Padrão WAP`](docs/adr/002-lakehouse-engine-wap.md): escolha de Project Nessie + DuckDB + PyIceberg (em vez de Hive Metastore/Trino em host sem swap), warehouses separados (`silver`/`gold`) e store `IN_MEMORY` efêmero.
- [`ADR 003 — Controles de Segurança MCP em Runtime`](docs/adr/003-mcp-security-controls.md): estratégia de *Defense in Depth* em 5 camadas (STS dedicado, firewall AST `sqlglot`, sandbox DuckDB travado, sanitizador PII/*prompt injection* e auditoria imutável por `query_sha256`).

---

## Evidências de Validação (Laboratório LocalStack)

| Fase | Verificação Executada | Resultado Observado |
|---|---|---|
| **Fase 1 — Infra & SecOps** | `terraform apply` + validação STS / Secrets Manager / KMS | 3 roles STS (`ingestor`, `transformer`, `mcp-readonly`), CMK KMS ativa, segredo `urbanflow/lakehouse/catalog-credentials` e log group `/urbanflow/mcp-audit` provisionados. |
| **Fase 2 — Ingestão & DLQ** | Coleta ao vivo Citi Bike + Open-Meteo + `--inject-poison` | 3 payloads maliciosos (SQLi, schema drift, JSON corrompido) + anomalias reais da API (`last_reported: 86400`) desviados para `urbanflow-dlq`; válidos gravados em `urbanflow-bronze` com `SSE: aws:kms`. |
| **Fase 3 — Lakehouse WAP** | `dbt build` + `run_wap` (normal e `--simulate-audit-failure`) | dbt: `PASS=13 WARN=0 ERROR=0` (3 modelos + 10 `data_tests`). WAP normal: `20/20` checks Soda Core aprovados e merge na `main` com Parquet particionado em `trip_date`. Teste negativo (`avg_occupancy_rate = 5.0`): `BLOCKED` com exit code `1`, falha `gold_mart_daily_mobility_weather: max(avg_occupancy_rate) <= 1 (fail)`, hash da `main` inalterado e branch temporária removida. |
| **Fase 4 — MCP & Red Team** | 4 tools MCP + `pytest -v tests/security` + CloudWatch Logs | `catalog_mcp`, `sql_mcp`, `storage_mcp` e `metrics_mcp` validados na branch `main`; eventos `ALLOW`/`DENY` gravados em `/urbanflow/mcp-audit`; suíte Red Team **31 passed in 8.43s**. |

### Evidências Visuais (Capturas Reais de Execução)

| CloudWatch Audit Logs (`ALLOW`/`DENY` + `query_sha256`) & SQS DLQ | S3 Iceberg/Parquet, Criptografia `SSE-KMS` & Nessie (`main`) |
|---|---|
| ![CloudWatch Audit Logs e SQS DLQ](docs/screenshots/01-cloudwatch-audit-dlq.png) | ![Iceberg Parquet, SSE-KMS e Nessie](docs/screenshots/02-iceberg-kms-nessie.png) |
| **MCP Firewall — Bloqueio RBAC na Bronze (`RBAC_SCHEMA_DENIED`)** | **Suíte Red Team Automatizada (`31 passed in 8.43s`)** |
| ![Bloqueio RBAC no MCP Firewall](docs/screenshots/03-mcp-firewall-rbac.png) | ![Pytest Red Team 31 passed](docs/screenshots/04-mcp-redteam-pytest.png) |

---

## Limitações do Lab (LocalStack) vs. Produção AWS

| Aspecto | Laboratório Local (LocalStack) | Arquitetura de Produção AWS |
|---|---|---|
| **Enforcement de IAM / Bucket Policy** | LocalStack Community não aplica `ENFORCE_IAM=1` (recurso Pro); validado via Checkov + controles em runtime (`sql_mcp`, `firewall.py`). | IAM Policies, Trust Policies com `ExternalId` e Bucket Policy negando HTTP sem TLS aplicadas nativamente em runtime. |
| **Persistência do Project Nessie** | `NESSIE_VERSION_STORE_TYPE: "IN_MEMORY"` para teardown instantâneo. | Backend JDBC gerenciado (Amazon RDS PostgreSQL / Aurora) com backups e alta disponibilidade. |
| **Destruição de Buckets S3** | `force_destroy = true` no Terraform para facilitar limpeza do lab. | `force_destroy = false` com `lifecycle { prevent_destroy = true }`. |
| **Exceções SAST (Checkov)** | 5 checks pulados em [`security/.checkov.yaml`](security/.checkov.yaml) (`CKV_AWS_18`, `CKV_AWS_144`, `CKV2_AWS_61`, `CKV2_AWS_62`, `CKV2_AWS_57`). | Access logs S3, replicação cross-region, lifecycle policies, notificações e rotação automática via Lambda habilitados. |
| **Compute & Memória** | Containers locais com `mem_limit` explícito em VPS sem swap (`Swap: 0B`). | Amazon ECS Fargate / EKS com autoscaling e IAM Roles for Service Accounts (IRSA / Task Role). |

---

## Estrutura do Repositório

```text
urbanflow-aws-lakehouse/
├── docker-compose.yml                   # Nessie 0.99.0 + perfis lakehouse e mcp (rede externa localstack)
├── docs/
│   ├── adr/
│   │   ├── 001-storage-kms-security.md  # Storage Medallion, CMK KMS, S3 Bucket Keys e limitações LocalStack
│   │   ├── 002-lakehouse-engine-wap.md  # Decisão DuckDB + PyIceberg + Nessie WAP
│   │   └── 003-mcp-security-controls.md # Defesa em profundidade do Copiloto MCP (5 camadas)
│   └── screenshots/                     # Banner de arquitetura e capturas reais de execução
├── infra/terraform/                     # IaC AWS/LocalStack (S3 KMS, IAM/STS, Kinesis, SQS, Secrets, CW)
├── ingestion/
│   ├── aws_session.py                   # Sessão STS AssumeRole com ExternalId + Secrets Manager
│   ├── contracts.py                     # Contratos estritos Pydantic v2 (extra="forbid")
│   ├── producer.py                      # Coleta Citi Bike GBFS + Open-Meteo + --inject-poison -> Kinesis
│   ├── consumer.py                      # Validação -> S3 Bronze (SSE-KMS) ou SQS DLQ (envelope forense)
│   ├── requirements.txt
│   └── Dockerfile
├── lakehouse/
│   ├── catalog.py                       # Cliente STS + Secrets Manager + branching/merge Nessie WAP
│   ├── bronze_loader.py                 # Leitura Bronze NDJSON via STS para DuckDB
│   ├── transformation/                  # Projeto dbt-core (Silver/Gold + 10 data_tests)
│   ├── quality/                         # 20 checks SodaCL (checks.yml) + auditoria Iceberg (audit.py)
│   ├── orchestration/                   # 6 assets Dagster WAP (wap_assets.py) + CLI run_wap.py
│   ├── requirements.txt
│   └── Dockerfile
├── mcp_server/
│   ├── runtime.py                       # Contexto STS readonly + PyIceberg exclusivo da branch main
│   ├── firewall.py                      # Firewall SQL AST (sqlglot), RBAC, trip_date e LIMIT 1000
│   ├── sanitizer.py                     # Redação de segredos/PII e anti-prompt injection indireto
│   ├── audit.py                         # Auditoria JSON estruturada no CloudWatch Logs (query_sha256)
│   ├── catalog_mcp.py                   # Tool: branches Nessie e metadados Iceberg na main
│   ├── sql_mcp.py                       # Tool: SELECT/EXPLAIN em DuckDB travado (sem acesso à bronze)
│   ├── storage_mcp.py                   # Tool: inventário S3 e verificação SSE-KMS (silver/gold)
│   ├── metrics_mcp.py                   # Tool: KPIs diários Gold e Top 5 estações Silver
│   ├── server.py                        # Entrypoint unificado MCP (stdio)
│   ├── requirements.txt
│   └── Dockerfile
├── prompts/
│   └── urbanflow_system_prompt.md       # System Prompt endurecido do copiloto operacional
├── security/
│   ├── .checkov.yaml                    # Configuração SAST Checkov para o Terraform
│   └── rules.json                       # Matriz RBAC, allowlist, funções bloqueadas e limites FinOps
└── tests/security/
    └── test_mcp_security.py             # Suíte Red Team automatizada (31 testes pytest)
```

---

## Como Reproduzir

**Pré-requisitos:** Docker com rede externa `localstack_cloudsec-net` e container `localstack-lab` ativo na porta `4566`, além de Terraform CLI.

```bash
# 1. Provisionar infraestrutura AWS no LocalStack (e validar SAST opcionalmente com Checkov)
cd infra/terraform && terraform init -upgrade && terraform validate && terraform apply -auto-approve && cd ../..
# Opcional: checkov -d infra/terraform --config-file security/.checkov.yaml

# 2. Build e execução da ingestão (Citi Bike + Open-Meteo + 3 payloads poison para DLQ)
docker build -f ingestion/Dockerfile -t urbanflow-ingestion:local .
docker run --rm --memory=256m --cpus=1 --network localstack_cloudsec-net \
  -e AWS_ENDPOINT_URL=http://localstack-lab:4566 -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_ACCESS_KEY_ID=test -e AWS_SECRET_ACCESS_KEY=test \
  urbanflow-ingestion:local python -m ingestion.producer --max-stations 30 --inject-poison

docker run --rm --memory=256m --cpus=1 --network localstack_cloudsec-net \
  -e AWS_ENDPOINT_URL=http://localstack-lab:4566 -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_ACCESS_KEY_ID=test -e AWS_SECRET_ACCESS_KEY=test \
  urbanflow-ingestion:local python -m ingestion.consumer

# 3. Subir catálogo Nessie e rodar o pipeline Dagster WAP (Write-Audit-Publish)
docker compose up -d nessie
docker compose --profile lakehouse build lakehouse
docker compose run --rm lakehouse python -m lakehouse.orchestration.run_wap

# Teste negativo de bloqueio WAP (exit code 1, status BLOCKED, main intacta, branch temporária removida)
docker compose run --rm lakehouse python -m lakehouse.orchestration.run_wap --simulate-audit-failure

# 4. Build do Copiloto MCP e execução da suíte Red Team (31 testes pytest)
docker compose --profile mcp build mcp
docker compose run --rm -v "$(pwd)/tests:/app/tests:ro" mcp pytest -v /app/tests/security
```

> **Windows PowerShell:** no passo 4, substitua `$(pwd)` por `${PWD}` no bind mount (`-v "${PWD}/tests:/app/tests:ro"`).

---

## Teardown Limpo

```bash
# 1. Remove containers UrbanFlow (mantém localstack-lab e rede externa intactos)
docker compose --profile lakehouse --profile mcp down -v --remove-orphans

# 2. Destrói os recursos provisionados no LocalStack
cd infra/terraform && terraform destroy -auto-approve && cd ../..

# 3. Opcional: liberar disco removendo apenas as imagens locais do projeto
docker rmi -f urbanflow-ingestion:local urbanflow-lakehouse:local urbanflow-mcp:local ghcr.io/projectnessie/nessie:0.99.0
```
