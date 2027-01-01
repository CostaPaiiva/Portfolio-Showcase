# Portfolio Showcase

Technical portfolio for **Data Engineering**, **Streaming & Lakehouse Architectures**, **DevSecOps**, **Machine Learning**, and **Analytics** projects.

This repository is designed to give recruiters and engineering teams a fast, clear view of each deliverable: the problem solved, architecture decisions (ADRs), production evidence, and security practices.

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="SQL" src="https://img.shields.io/badge/SQL-PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white">
  <img alt="Data Engineering" src="https://img.shields.io/badge/Data_Engineering-Streaming_%26_Lakehouse-2EA44F?style=flat-square">
  <img alt="AWS" src="https://img.shields.io/badge/AWS-LocalStack_%7C_S3_%7C_Kinesis_%7C_KMS_%7C_IAM-232F3E?style=flat-square&logo=amazonaws&logoColor=white">
  <img alt="Terraform" src="https://img.shields.io/badge/Terraform-IaC-7B42BC?style=flat-square&logo=terraform&logoColor=white">
  <img alt="Lakehouse" src="https://img.shields.io/badge/Lakehouse-Iceberg_%7C_Nessie_%7C_DuckDB-00ADD8?style=flat-square">
  <img alt="Orchestration" src="https://img.shields.io/badge/Orchestration-Dagster_%7C_Airflow_%7C_dbt-4F43DD?style=flat-square">
  <img alt="Data Quality" src="https://img.shields.io/badge/Data_Quality-Soda_Core_%7C_Pydantic-E92063?style=flat-square">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white">
  <img alt="DevSecOps" src="https://img.shields.io/badge/DevSecOps-Checkov_%7C_Bandit_%7C_Gitleaks_%7C_Trivy-E24329?style=flat-square&logo=githubactions&logoColor=white">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-Hardened_AI_Copilot-8A2BE2?style=flat-square">
  <img alt="Machine Learning" src="https://img.shields.io/badge/Machine_Learning-AutoML-orange?style=flat-square">
</p>

---

## Overview

| Item | Description |
|---|---|
| **Focus** | Data Engineering (Batch & Real-Time Streaming), Data Lakehouse, DevSecOps, and Machine Learning |
| **Core Languages** | Python, SQL |
| **Data & Infra Stack** | AWS (S3, Kinesis, SQS, KMS, IAM, Secrets Manager, CloudWatch Logs), LocalStack, Terraform, Apache Iceberg, Project Nessie, DuckDB, Dagster, Soda Core, MCP (`sqlglot`), Redpanda (Kafka API), Apache Airflow, PySpark, dbt, MinIO (S3), Parquet, PostgreSQL, Docker |
| **Engineering Standards** | Data Contracts (Pydantic), ADRs, RBAC/IAM Least Privilege, Automated CI & Security Scanning |

---

## Projects

| Project | Area | Summary | Link |
|---|---|---|---|
| **urbanflow-aws-lakehouse** | AWS Lakehouse, DevSecOps & Agentic AI | End-to-end Medallion Lakehouse on AWS/LocalStack with Terraform IaC (KMS CMK, hardened S3 SSE-KMS/TLS/Bucket Keys, Kinesis, SQS DLQ, Secrets Manager, CloudWatch Logs, 3 least-privilege STS roles with `sts:ExternalId`), Checkov SAST, Citi Bike NYC & Open-Meteo ingestion with Pydantic v2 contracts, **Project Nessie + Apache Iceberg + DuckDB + dbt** (`10 data_tests`), **Soda Core** (20 quality checks), **Dagster Write–Audit–Publish (WAP)** pipeline with validated fail-closed blocking, and a **hardened MCP Copilot** (`catalog`, `sql`, `storage`, `metrics`) protected by a `sqlglot` AST firewall, locked DuckDB sandbox, PII/prompt-injection sanitizer, CloudWatch audit trail (`query_sha256`), and **31/31 Red Team pytest checks** | [Open project](./urbanflow-aws-lakehouse/README.md) |
| **CineLake-AI** | Data Engineering, MLOps & Agentic AI | End-to-end movie data platform (MovieLens & TMDb → MinIO Parquet → PostgreSQL + pgvector → dbt → Kafka + DLQ → 4 Recommenders + MLflow → FastAPI + Redis + RAG/MCP) with Prometheus/Grafana, Chaos Lab, Terraform, and CI/CD | [Open project](./CineLake-AI/README.md) |
| **crypto-stream-lakehouse** | Data Engineering & DevSecOps | Real-time streaming pipeline (Binance WebSocket → Redpanda → MinIO Parquet → PostgreSQL OHLCV/VWAP) with Pydantic Data Contracts, Quarantine/DLQ, RBAC, container hardening, and CI DevSecOps (Ruff, Pytest, Bandit, Gitleaks, Trivy) | [Open project](./crypto-stream-lakehouse/README.md) |
| **licitacoes-risk-intelligence-platform** | Data Engineering & Risk ML | End-to-end public procurement risk intelligence platform (PostgreSQL Star Schema, IsolationForest + KMeans, explainable risk drivers, Docker Compose, and Streamlit/Plotly dashboard) | [Open project](./licitacoes-risk-intelligence-platform/README.md) |
| **agro-data-intelligence** | Data Engineering | End-to-End Batch Data Lakehouse (Medallion Architecture) with real IBGE agricultural data using Airflow, PySpark, dbt, MinIO, PostgreSQL, and Apache Superset | [Open project](./agro-data-intelligence/README.md) |
| **AutoML** | Machine Learning | Automated training pipeline for classification and regression with Scikit-learn, XGBoost, LightGBM, CatBoost, and Streamlit UI | [Open project](./AutoML/README.md) |
| **plataforma-inteligencia-concursos** | Data Engineering & Analytics | ETL and analytics platform for public exam data with SQL layer and interactive dashboard | [Open project](./plataforma-inteligencia-concursos/README.md) |

---

## Why This Portfolio

- **Production-oriented delivery:** end-to-end pipelines running in containerized environments with real data volumes and visual evidence.
- **Security by Design (DevSecOps):** least-privilege RBAC/IAM, non-root `read_only` containers, secret scanning, SAST, and CVE checks.
- **Clear Architecture Documentation:** Architecture Decision Records (ADRs), Mermaid diagrams, and reproducible setup guides.

## Featured Value

| Strength | Why It Matters |
|---|---|
| **Clear Project Scope** | Understand architecture, stack, and business value in seconds |
| **Production Evidence** | Screenshots, real metrics, and validated test outputs included in project READMEs |
| **Modern Industry Stack** | Hands-on experience across streaming, batch lakehouse, SQL modeling, and ML |
| **Security & Reliability** | Built-in Data Contracts, DLQs, idempotent writes, and automated CI checks |

---

## Repository Structure

```text
Portfolio-showcase/
├── .github/workflows/                 # CI & DevSecOps pipelines (Ruff, Pytest, Bandit, Gitleaks, Trivy)
├── agro-data-intelligence/            # Batch Lakehouse (Airflow, PySpark, dbt, MinIO, Postgres, Superset)
├── AutoML/                            # Automated Machine Learning pipeline + Streamlit UI
├── CineLake-AI/                       # Data Platform, Kafka, dbt, MLflow, Recommender & RAG+MCP
├── crypto-stream-lakehouse/           # Real-Time Streaming Lakehouse + DevSecOps
├── licitacoes-risk-intelligence-platform/ # Public procurement risk intelligence (Postgres, ML, Streamlit)
├── plataforma-inteligencia-concursos/ # ETL & Analytics platform
└── urbanflow-aws-lakehouse/           # AWS/LocalStack WAP Lakehouse & Hardened MCP Copilot (Terraform, KMS, Kinesis, Nessie, Iceberg, dbt, Soda, Dagster, sqlglot)
```

---

## Core Technologies

| Category | Technologies |
|---|---|
| **Languages** | Python, SQL |
| **Cloud & AWS (LocalStack)** | S3 (SSE-KMS, Bucket Keys, TLS), Kinesis, SQS (DLQ), KMS (CMK), IAM (STS `AssumeRole` + `ExternalId`), Secrets Manager, CloudWatch Logs |
| **Streaming & Messaging** | AWS Kinesis, SQS, Apache Kafka, Redpanda (Kafka API), WebSockets, `confluent-kafka` |
| **Batch & Lakehouse** | Apache Iceberg, Project Nessie, DuckDB, Dagster (WAP), Apache Airflow, PySpark, dbt, MinIO (S3), Apache Parquet / PyArrow |
| **Data Quality & Analytics** | Soda Core, Pydantic (Data Contracts), Great Expectations, PostgreSQL 16 (`pgvector`), Pandas, NumPy |
| **Machine Learning & AI** | Scikit-learn, XGBoost, LightGBM, CatBoost, MLflow, Sentence Transformers, MCP, `sqlglot` (AST SQL Firewall) |
| **APIs, BI & Dashboards** | FastAPI, Redis, Apache Superset, Streamlit, Dash, Plotly, Power BI |
| **DevSecOps & Infra** | Terraform, Checkov, Docker, Docker Compose, Prometheus, Grafana, GitHub Actions, Ruff, Mypy, Pytest, Bandit, Gitleaks, Trivy |

---

## How to Navigate

1. Choose a project from the **Projects** table above.
2. Read the project `README.md` for architecture diagrams, ADRs, and setup instructions.
3. Review `src/`, `docker/`, `tests/`, and `docs/` to inspect implementation details and production screenshots.

---

## Contact

| Channel | Value |
|---|---|
| **GitHub** | [CostaPaiiva](https://github.com/CostaPaiiva) |
| **LinkedIn** | [thiagopaiiva](https://www.linkedin.com/in/thiagopaiiva/) |
| **Portfolio** | Active — continuously updated |
