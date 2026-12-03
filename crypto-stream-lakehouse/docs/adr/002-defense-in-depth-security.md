# ADR-002: Arquitetura de Segurança em Camadas (Defense in Depth)

## Status
Aceita

## Contexto
Pipelines de dados em produção lidam com credenciais de banco, object storage e payloads externos não confiáveis. Em vez de tratar segurança como etapa posterior, ela foi desenhada desde a infraestrutura.

## Decisão
Aplicar 4 camadas complementares de segurança:
1. **Hardening de Rede e Containers:** portas expostas apenas em `127.0.0.1` (acesso remoto via túnel SSH), `no-new-privileges:true`, containers Python executando como usuário não-root (`appuser`, `uid=1000`), `cap_drop: [ALL]` e filesystem `read_only: true` (geração de Parquet 100% em memória).
2. **Menor Privilégio (RBAC) no PostgreSQL:** criação de `svc_consumer` (apenas `SELECT/INSERT/UPDATE` em `analytics.trades_1m` e `INSERT` em `quarantine.invalid_trades`, sem `DELETE/DROP`) e `svc_readonly` (somente `SELECT` em `analytics`).
3. **Lakehouse Append-Only no MinIO:** política IAM restrita ao bucket `crypto-lake` (`docker/minio/policy-lakehouse.json`) sem `s3:DeleteObject` ou `s3:DeleteBucket`, utilizando a imagem *Chainguard* `cgr.dev/chainguard/minio:latest` e conta de serviço dedicada (`svc_lakehouse`).
4. **Data Contracts & DevSecOps CI:** validação estrita com Pydantic (limite de `4096` bytes, whitelist de símbolos, valores positivos em `Decimal`) roteando *poison pills* para quarentena/DLQ, além de esteira CI automatizada com Ruff, Pytest, Bandit (SAST), Gitleaks (secrets) e Trivy (CVEs).

## Consequências
- **Positivas:** reduz drasticamente a superfície de ataque; mesmo um comprometimento do container do Consumer não permite apagar o histórico do Data Lake nem dropar tabelas no banco.
- **Trade-offs:** exige disciplina operacional no gerenciamento de variáveis de ambiente (`.env` fora do Git) e provisionamento inicial de roles e policies.
