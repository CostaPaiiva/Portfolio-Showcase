# ADR 002 — Motor SQL, Catálogo Nessie e Padrão Write-Audit-Publish (WAP)

- **Status:** Aceito
- **Data:** 2026-12-20

## Contexto
O Lakehouse UrbanFlow precisa transformar dados brutos da camada `bronze` (NDJSON no S3) em tabelas analíticas **Apache Iceberg** nas camadas `silver` e `gold`, garantindo isolamento de qualidade antes da publicação e respeitando uma VPS com **Swap: 0B** e demais serviços compartilhados.

## Decisões
1. **Catálogo Git-like com Project Nessie (sem Hive Metastore):** Nessie expõe nativamente a API **Iceberg REST Catalog** (`/iceberg`) e versionamento de catálogo via branches (`/api/v2/trees`), permitindo executar **Write-Audit-Publish (WAP)** sem manter um Hive Metastore legado.
2. **Motor SQL DuckDB + PyIceberg em vez de Trino:** em ambiente sem swap, uma JVM adicional de 2–3 GiB para o Trino aumenta o risco de OOM Killer. DuckDB + PyIceberg opera com baixo consumo de RAM, integra-se diretamente a `dbt-duckdb` e `soda-core-duckdb`, e mantém consultas do Copiloto MCP em milissegundos.
3. **Separação de warehouses por camada:** o Nessie gerencia dois warehouses dedicados (`silver` em `s3://urbanflow-silver/iceberg` e `gold` em `s3://urbanflow-gold/iceberg`), preservando o isolamento de permissões IAM definido na Fase 1.
4. **Store `IN_MEMORY` no Nessie:** escolhido conscientemente para este laboratório efêmero, evitando problemas de permissão de volume com container não-root e garantindo teardown instantâneo (`docker compose down -v`). Em produção, seria substituído por backend JDBC (PostgreSQL/Aurora) gerenciado.
5. **Enforcement de RBAC + FinOps:** as regras declarativas em `security/rules.json` e o firewall `sqlglot` aplicam RBAC, bloqueio da `bronze` para `analyst`, filtro obrigatório de `trip_date` e `LIMIT 1000` em runtime.
