<div align="center">

# CineLake AI

[![CI](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/ci.yml)
[![Deploy](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/deploy.yml/badge.svg)](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/deploy.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-APIs-009688?logo=fastapi&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-Dimensional%20Marts-FF694B?logo=dbt&logoColor=white)
![Kafka](https://img.shields.io/badge/Apache%20Kafka-Streaming-231F20?logo=apachekafka&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-Tracking-0194E2?logo=mlflow&logoColor=white)
![License](https://img.shields.io/badge/License-Apache%202.0-blue)

**Engenharia de Dados · Streaming & Lakehouse · Sistemas de Recomendação · RAG + MCP**

Plataforma de dados end-to-end construída sobre os catálogos do [MovieLens](https://grouplens.org/datasets/movielens/) e [TMDb](https://www.themoviedb.org/) — integrando ingestão idempotente, Data Lake em Parquet/MinIO, modelagem dimensional com **dbt**, streaming com **Kafka + DLQ**, cache **Redis**, **MLflow**, **RAG + pgvector + MCP**, observabilidade (**Prometheus + Grafana + Power BI**), **Chaos Lab** e CI/CD automatizado.

[Arquitetura](#arquitetura) · [Evidências Visuais](#evidências-visuais) · [Serviços Docker](#serviços-docker) · [Início Rápido](#início-rápido) · [CI/CD](#cicd-e-deploy) · [Documentação](#documentação)

</div>

---

## Destaques Técnicos

| Competência | Evidência no Projeto |
|---|---|
| **Engenharia de Dados** | Ingestão idempotente MovieLens (`ON CONFLICT`) e incremental TMDb (watermark + backoff), auditoria de execuções e camada Bronze em Parquet no **MinIO**. |
| **Streaming & Resiliência** | Pipeline **Apache Kafka + ZooKeeper** (`movie-events`) com validação de schema, commit manual de offsets, idempotência por `event_id` e **DLQ** (`movie-events-dlq`). |
| **Analytics Engineering** | Modelos dimensionais **dbt** (`dim_date`, `dim_movie`, `dim_user`, `fact_rating`), **Great Expectations**, **SQLFluff** e views analíticas para **Power BI**. |
| **Machine Learning & MLOps** | 4 estratégias de recomendação (Popularidade, Content-Based, Colaborativa e Híbrida), avaliação offline e tracking de experimentos no **MLflow** (PostgreSQL + MinIO). |
| **IA Aplicada (RAG + MCP)** | Busca vetorial no **PostgreSQL + pgvector** (embeddings 384d), servidor **MCP** autenticado, endpoint `POST /ask` e avaliação automatizada (Recall@k, MRR, Hit Rate@k). |
| **APIs, Cache & Operação** | API principal **FastAPI** com cache **Redis** (TTL 5 min), **Prometheus + Grafana**, **Chaos Lab** (7 cenários), **Terraform** (Hetzner) e proxy reverso **Nginx/TLS**. |
| **CI/CD & Qualidade** | GitHub Actions com **Ruff**, **Mypy** (strict), **Pytest** (unit + integration), **pip-audit**, **Trivy**, build no **GHCR** e deploy automatizado via SSH. |

---

## Arquitetura

```mermaid
flowchart LR
    RAGAPI["API RAG + MCP"]
    ML["MovieLens CSV"] --> ING["Ingestão Python"]
    TMDB["TMDb API"] --> ING
    ING --> PG[("PostgreSQL + pgvector")]
    ING --> RAW["JSON bruto"]
    ML --> BRONZE["Bronze - Parquet"]
    RAW --> BRONZE
    BRONZE --> MINIO[("MinIO / S3")]
    PG --> DBT["dbt (Staging & Marts)"]
    PG --> GE["Great Expectations"]
    KFK["Kafka Producer"] --> TOPIC["movie-events"]
    TOPIC --> CONS["Kafka Consumer"]
    CONS --> PG
    CONS --> DLQ["movie-events-dlq"]
    PG --> REC["Recomendadores (Pop / CB / CF / Híbrido)"]
    REC --> MLF["MLflow Tracking"]
    REC --> RECS[("Recomendações")]
    RECS --> MAINAPI["API Principal (FastAPI + Redis)"]
    RECS --> RAGAPI
    PG --> OBS["API de Observabilidade"]
    OBS --> MCP["MCP Server"]
    DOCS["ADRs - dbt - Contratos"] --> RAG["Indexação RAG (384d)"]
    RAG --> PG
    MCP --> RAGAPI
    RAGAPI --> RAGLOG[("Auditoria RAG")]
```

### Stack Tecnológica

`Python 3.10+` · `FastAPI` · `PostgreSQL + pgvector` · `Redis` · `Apache Kafka` · `MinIO (S3)` · `Apache Parquet` · `SQLAlchemy` · `Alembic` · `dbt` · `Great Expectations` · `SQLFluff` · `scikit-learn` · `scikit-surprise` · `MLflow` · `Sentence Transformers` · `MCP` · `Prometheus` · `Grafana` · `Docker Compose` · `Terraform` · `Nginx` · `GitHub Actions`

---

## Evidências Visuais

### Catálogo e Linhagem de Dados (dbt)

![Catálogo dbt da tabela bruta raw.movies](docs/assets/screenshots/dbt-raw-movies-catalog.png)
<p align="center"><em>Catálogo da tabela <code>raw.movies</code>: origem MovieLens, metadados e descrição da camada bruta.</em></p>

![Linhagem dos modelos dbt](docs/assets/screenshots/dbt-lineage.png)
<p align="center"><em>Linhagem dbt das fontes <code>raw</code>, modelos de staging e marts dimensionais consumidos pela camada analítica.</em></p>

### APIs da Plataforma (Swagger / OpenAPI)

![Documentação da API principal](docs/assets/screenshots/api-principal.png)
<p align="center"><em>API principal: catálogo, filmes em alta, avaliações e recomendações personalizadas com cache Redis.</em></p>

![Documentação da API RAG e MCP](docs/assets/screenshots/api-rag-mcp.png)
<p align="center"><em>API RAG + MCP: busca semântica em pgvector, recomendações e ferramentas de IA expostas via HTTP.</em></p>

![Documentação da API de observabilidade](docs/assets/screenshots/api-observabilidade.png)
<p align="center"><em>API de observabilidade: healthcheck, métricas operacionais e freshness das fontes de dados.</em></p>

### Observabilidade Analítica (Power BI)

![Dashboard DataOps no Power BI](docs/assets/screenshots/power-bi-dataops.png)
<p align="center"><em>Dashboard DataOps no Power BI: volume processado, pipelines monitorados, freshness, falhas, qualidade e histórico de execuções.</em></p>

---

## Serviços Docker

Todas as portas internas são vinculadas a `127.0.0.1` (acesso remoto seguro via túnel SSH), enquanto o **Nginx** expõe `80`/`443` para domínio público após configuração de TLS.

| Serviço | Descrição | Porta (Host) |
|---|---|---|
| **Nginx** | Proxy reverso HTTP/HTTPS | `80`, `443` |
| **API** | API principal FastAPI (`ghcr.io/costapaiiva/cinelake-ai`) | `127.0.0.1:8002` |
| **PostgreSQL** | Banco relacional + extensão `pgvector` (`pg16`) | `127.0.0.1:5432` |
| **MinIO** | Object Storage S3 (`quay.io/minio/minio:latest`) | `127.0.0.1:9000` / Console `9001` |
| **MLflow** | Tracking server de experimentos e artefatos | `127.0.0.1:5000` |
| **Redis** | Cache em memória (TTL 5 min para detalhes de filmes) | `127.0.0.1:6379` |
| **Kafka** | Broker de streaming de eventos | `127.0.0.1:9092` |
| **ZooKeeper** | Coordenação do cluster Kafka | `127.0.0.1:2181` |
| **Prometheus** | Coleta de métricas | `127.0.0.1:9090` |
| **Grafana** | Dashboards de observabilidade | `127.0.0.1:3000` |
| **Node Exporter** | Métricas de hardware/SO do host | `127.0.0.1:9100` |
| **PostgreSQL Exporter** | Métricas internas do PostgreSQL | `127.0.0.1:9187` |

> **Nota:** o servidor de ferramentas HTTP MCP (porta `8010`) e o Airflow (DAG externa em `airflow/dags/run_data_quality.py`) são executados fora do Compose.

---

## Início Rápido

### 1. Preparar o ambiente Python e variáveis

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

> Configure credenciais reais no `.env` apenas no ambiente de execução — nunca versione segredos.

### 2. Subir infraestrutura e aplicar migrações

```bash
docker compose up -d
alembic upgrade head
```

### 3. Executar o pipeline de dados, ML e RAG via CLI (`cinelake`)

```bash
# Ingestão MovieLens + TMDb + Camada Bronze (Parquet/MinIO)
python -m cinelake ingest-movielens
python -m cinelake ingest-tmdb --limit 50
python -m cinelake build-bronze

# Modelagem analítica (dbt) & Qualidade de Dados
cd dbt_project && dbt build && cd ..
python -m cinelake run-data-quality

# Indexação RAG (pgvector)
python -m cinelake collect-rag-context
python -m cinelake index-rag-documents

# Recomendação & Tracking MLflow
python -m cinelake generate-recommendations
python -m cinelake evaluate-recommenders

# Streaming Kafka (produtor e consumidor com DLQ)
python -m cinelake produce-events --quantidade 10
python -m cinelake consume-events --max-mensagens 100

# Subir API principal (Swagger em http://127.0.0.1:8002/docs)
python -m cinelake serve-main-api --host 127.0.0.1 --port 8002
```

---

## CI/CD e Deploy

O repositório conta com dois workflows em `.github/workflows/`:

- **CI (`ci.yml`)** — acionado em `push` e `pull_request` para `main`:
  - **Qualidade de código**: `Ruff` (lint) e `Mypy` (`strict = true`)
  - **Testes**: `Pytest` (unitários + integração com PostgreSQL e MinIO temporários) com relatório de cobertura
  - **Analytics & SQL**: `dbt compile/run/test` + `SQLFluff` (templater dbt)
  - **Segurança**: `pip-audit` nas dependências Python e scan **Trivy** na imagem Docker
- **Deploy (`deploy.yml`)** — publica a imagem em `ghcr.io/costapaiiva/cinelake-ai` (`latest` + SHA curto) e executa `scripts/deploy.sh` na VPS via SSH (`VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`), aplicando Alembic, dbt e validação de `/health`.

### Rodar testes e checks localmente

```bash
pytest -m "not integration"   # Testes unitários rápidos
pytest                        # Suite completa (requer Postgres/MinIO ativos)
ruff check src tests
mypy src
```

---

## Módulos Avançados & Operação

<details>
<summary><strong>Segurança, Proxy Reverso & Infraestrutura (Terraform)</strong></summary>

- **Terraform (`infrastructure/terraform/`)**: provisionamento na Hetzner Cloud com firewall e `cloud-init`.
- **Nginx & TLS (`infrastructure/nginx/`)**: configuração de proxy reverso e guias de hardening e credenciais em `docs/security/`.
- **Verificação pós-deploy na VPS**: `docker compose ps`, `curl http://127.0.0.1:8002/health` e `docker compose logs --tail=100 api`.

</details>

<details>
<summary><strong>Avaliação RAG + MCP, Benchmarks & Chaos Lab</strong></summary>

- **Avaliação RAG & Agente**: métricas de recuperação (`Recall@k`, `MRR`, `Hit Rate@k`) e avaliação HTTP ponta a ponta do endpoint `POST /ask` com datasets versionados em `data/rag/evaluation/` e `data/agent_evaluation/`.
- **Benchmarks (`src/cinelake/benchmarks/`)**: experimentos comparativos de formatos, índices, cache Redis e ingestão (`docs/benchmarks/`).
- **Chaos Lab (`src/cinelake/chaos/`)**: 7 cenários controlados de injeção de falhas (indisponibilidade, falha de pipeline, evento inválido e latência) documentados em `docs/chaos_lab/README.md`.

</details>

---

## Estrutura do Repositório

```text
CineLake-AI/
├── .github/workflows/       # CI (ci.yml) e Deploy SSH/GHCR (deploy.yml)
├── airflow/                 # DAGs externas de orquestração
├── alembic/                 # 8 migrações versionadas do PostgreSQL/pgvector
├── data/                    # Datasets versionados de avaliação (RAG e Agente)
├── dbt_project/             # Staging, Marts dimensionais e Great Expectations
├── docs/                    # Guia operacional, ADRs, segurança, screenshots e labs
├── infrastructure/          # Prometheus, Grafana, Nginx e Terraform (Hetzner)
├── scripts/                 # Deploy, rollback, CI e views Power BI
├── src/cinelake/
│   ├── agent_eval/          # Avaliação HTTP do agente RAG+MCP
│   ├── api/                 # API RAG + MCP e API principal
│   ├── benchmarks/          # Experimentos de desempenho
│   ├── chaos/               # Cenários e runner de injeção de falhas
│   ├── data_quality/        # Contratos de dados e Great Expectations
│   ├── datalake/            # Camada Bronze (Parquet) e cliente MinIO
│   ├── ingestion/           # Conectores MovieLens e TMDb
│   ├── mcp_server/          # Servidor MCP, auth, rate limit, audit e tools
│   ├── mlops/               # Tracking de experimentos no MLflow
│   ├── observability/       # API de observabilidade, health, JSON logs e métricas
│   ├── rag/                 # Coleta, indexação pgvector, retriever e avaliação
│   ├── recommender/         # Popularidade, Content-Based, Colaborativa e Híbrida
│   └── streaming/           # Produtor e consumidor Kafka com DLQ
├── tests/                   # Testes unitários e de integração (pytest)
├── Dockerfile               # Imagem de produção
├── docker-compose.yml       # Stack completa (12 serviços)
└── pyproject.toml           # Dependências, Ruff, Mypy e Pytest
```

---

## Documentação

- [Guia Operacional](docs/GUIA_OPERACIONAL.md)
- [Nginx e Certificados TLS](docs/security/nginx_tls.md) · [Hardening da VPS](docs/security/hardening.md) · [Credenciais](docs/security/credentials.md)
- [Benchmarks e Metodologia](docs/benchmarks/README.md) · [Guia de Avaliação do Agente](docs/agent_evaluation/README.md) · [Guia do Chaos Lab](docs/chaos_lab/README.md)
- **ADRs**:
  - [ADR-001 — Desenvolvimento em VPS remota](docs/adr/ADR-001-remote-vps-development.md)
  - [ADR-002 — RAG e MCP como camada de IA](docs/adr/ADR-002-rag-mcp-as-ai-layer.md)
  - [ADR-003 — Infraestrutura PostgreSQL em Docker](docs/adr/ADR-003-docker-postgresql-infra.md)
  - [ADR-004 — Ingestão idempotente](docs/adr/ADR-004-ingestion-pipeline-idempotency.md)

---

## Licença

Distribuído sob a [Apache License 2.0](LICENSE). Copyright 2026 CineLake AI Contributors.
