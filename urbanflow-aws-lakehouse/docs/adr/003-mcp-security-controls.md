# ADR 003 — Controles de Segurança em Runtime do Copiloto MCP (Defense in Depth)

- **Status:** Aceito
- **Data:** 2027-01-01

## Contexto
O Copiloto Operacional UrbanFlow expõe ferramentas MCP (`catalog_mcp`, `sql_mcp`, `storage_mcp`, `metrics_mcp`) para consultas analíticas assistidas por LLM. Como o LocalStack Community não impõe enforcement de IAM em runtime (`ENFORCE_IAM=1` é Pro) e LLMs são vulneráveis a *Prompt Injection* indireto vindo de dados externos, o controle de segurança não pode depender apenas do System Prompt nem apenas de IAM.

## Decisões (Defesa em Profundidade em 5 Camadas)
1. **Identidade STS segregada (`urbanflow-mcp-readonly-role`):** o servidor MCP assume role dedicada com permissão apenas em `urbanflow-silver`, `urbanflow-gold`, leitura do segredo do catálogo e escrita em `/urbanflow/mcp-audit` — sem acesso à camada `bronze` nem escrita em buckets.
2. **Firewall SQL baseado em AST (`sqlglot` no dialeto `duckdb`):** rejeita múltiplas instruções, DDL/DML, `EXPLAIN ANALYZE`, funções de I/O (`read_csv`, `read_parquet`, `getenv`, `duckdb_secrets`) e consultas sem filtro conjuntivo por `trip_date` (barrando `OR 1=1` e `trip_date = trip_date`), além de forçar `LIMIT <= 1000` e reescrever a SQL sem comentários.
3. **Sandbox DuckDB travado:** antes de executar SQL de usuário, a conexão aplica `SET enable_external_access = false` e `SET lock_configuration = true`, eliminando risco de leitura de arquivos locais ou SSRF mesmo diante de um bypass hipotético do parser.
4. **Sanitização de outputs (`sanitizer.py`):** mascara chaves sensíveis, credenciais AWS (`AKIA`/`ASIA`), JWTs, emails e PII (CPF/SSN) e neutraliza diretivas conhecidas de *prompt injection* indireto em dados retornados pelas tabelas antes de entregá-los ao LLM.
5. **Auditoria imutável sem vazamento (`audit.py`):** toda decisão `ALLOW`/`DENY` grava JSON estruturado em `/urbanflow/mcp-audit` contendo ator, perfil, ferramenta, motivo, contadores de redação/injeção e apenas o `query_sha256` (nunca o texto bruto ou segredos).
