# Cloud DataLake Sentinel

Ambiente local de infraestrutura para simulação e desenvolvimento de pipelines de dados e segurança em nuvem utilizando **LocalStack** (emulação de serviços AWS), **Terraform** e **PostgreSQL**, orquestrados via Docker Compose.

## Estrutura do Projeto

```text
cloud-datalake-sentinel/
├── detection/           # Regras e scripts de detecção
├── infra/               # Infraestrutura como código (Terraform)
│   ├── outputs.tf       # Outputs do bucket S3 e da chave KMS
│   ├── providers.tf     # Configuração do provedor AWS para LocalStack
│   └── storage_kms.tf   # Chave CMK (KMS) e bucket S3 com 4 camadas de defesa
├── pipeline/            # Pipelines de ingestão e processamento
│   ├── Dockerfile       # Imagem Python 3.12-slim não-root para o pipeline ETL
│   ├── ingest.py        # Pipeline ETL com STS, Secrets Manager, Pydantic e quarentena
│   └── requirements.txt # Dependências Python do pipeline
├── security/            # Políticas e controles de segurança
├── sql/                 # Scripts e consultas SQL
│   └── 01_init_schema.sql # Modelagem inicial (schemas, tabelas, índices e role read-only)
├── .env.example         # Modelo de variáveis de ambiente
├── .gitignore
└── docker-compose.yml   # Definição dos serviços (LocalStack e PostgreSQL)
```

## Serviços Configurados

O arquivo [docker-compose.yml](docker-compose.yml) sobe os seguintes containers na rede `sentinel-net`:

| Serviço | Imagem | Porta Local | Descrição |
| :--- | :--- | :--- | :--- |
| `localstack` (`sentinel-localstack`) | `localstack/localstack:3.8.1` | `127.0.0.1:4567` | Emula serviços AWS (`s3`, `iam`, `sts`, `kms`, `secretsmanager`) |
| `postgres` (`sentinel-postgres`) | `postgres:16-alpine` | `127.0.0.1:5439` | Banco de dados relacional com volume persistente e *healthcheck* |
| `pipeline` (`sentinel-pipeline`) | `sentinel-pipeline:1.0` | — | Pipeline ETL containerizado (perfil `etl`), usuário não-root, `read_only` e `cap_drop: ALL` |

## Infraestrutura Provisionada (Terraform)

Os arquivos em [infra/](infra/) provisionam no LocalStack:

- **AWS KMS ([infra/storage_kms.tf](infra/storage_kms.tf)):** Chave CMK (`aws_kms_key.datalake_pii`) com rotação automática habilitada e alias `alias/sentinel-datalake-pii`.
- **AWS S3 ([infra/storage_kms.tf](infra/storage_kms.tf)):** Bucket `sentinel-datalake-core` com 4 camadas de defesa:
  1. **Block Public Access:** todas as 4 travas de acesso público ativadas.
  2. **Versionamento:** habilitado contra sobrescrita e ransomware.
  3. **Criptografia SSE-KMS:** padrão com a CMK criada e `bucket_key_enabled = true`.
  4. **Bucket Policy (`DenyInsecureTransport`):** bloqueia qualquer acesso ao bucket sem HTTPS/TLS (`aws:SecureTransport = false`).

## Modelagem SQL (PostgreSQL)

O script [sql/01_init_schema.sql](sql/01_init_schema.sql) inicializa o banco de forma idempotente com separação lógica em 3 camadas e controle de menor privilégio:

- **`analytics.market_events` (Camada Curated):** eventos de mercado validados com restrições `CHECK` (`price_usd > 0`, `volume_24h >= 0`), rastreabilidade via `s3_raw_key` e índice por ativo e timestamp.
- **`quarantine.rejected_events` (Dead-Letter / Quarentena):** payloads inválidos ou suspeitos armazenados em `JSONB` com `threat_category` e `rejection_reason` para perícia.
- **`security.cloudtrail_events` (Auditoria / SIEM):** eventos compatíveis com AWS CloudTrail, com índices para consultas por operação, índice parcial para erros (`error_code IS NOT NULL`) e índice `GIN` sobre `raw_event`.
- **`sentinel_analyst_ro` (Menor Privilégio):** *role* `NOLOGIN` com permissão apenas de `USAGE` e `SELECT` (incluindo tabelas futuras via `ALTER DEFAULT PRIVILEGES`) nos três *schemas*.

## Pipeline de Ingestão (`pipeline/ingest.py`)

O script [pipeline/ingest.py](pipeline/ingest.py) executa a ingestão de dados com controles de segurança aplicados de ponta a ponta:

1. **Credenciais temporárias (STS):** assume a IAM Role `sentinel-etl-pipeline-role` com sessão temporária de 15 minutos (`DurationSeconds=900`).
2. **Segredos em memória:** lê as credenciais do PostgreSQL no AWS Secrets Manager (`sentinel/postgres/etl`) sem gravar ou imprimir senhas.
3. **Coleta e teste de defesa:** busca cotações reais na API pública da Kraken (com *fallback* determinístico) e injeta 3 cenários controlados de falha/ataque (preço negativo, SQL Injection e SSRF).
4. **Contrato rígido (Pydantic):** valida tipos, formatos e bloqueia campos extras (`extra="forbid"`).
5. **Roteamento seguro:**
   - **Válidos:** gravados em `raw/` e `curated/` no S3 com criptografia **SSE-KMS** e inseridos de forma idempotente em `analytics.market_events`.
   - **Inválidos/Suspeitos:** classificados (`SSRF_PROBE`, `SQL_INJECTION_ATTEMPT`, `DATA_QUALITY_OR_POISONING`), isolados em `quarantine/` no S3 e registrados em `quarantine.rejected_events`.

## Pré-requisitos

- [Docker](https://www.docker.com/) e Docker Compose instalados.
- [Terraform](https://www.terraform.io/) `>= 1.5.0`.
- [AWS CLI](https://aws.amazon.com/cli/) e `jq` (opcional, para validação via terminal).

## Como Executar

1. **Configure as variáveis de ambiente:**
   Copie o arquivo de exemplo e defina uma senha segura para o PostgreSQL no `.env`:
   ```bash
   cp .env.example .env
   ```

2. **Suba os containers:**
   ```bash
   docker compose up -d
   ```

3. **Provisione a infraestrutura com Terraform:**
   ```bash
   cd infra
   terraform init
   terraform plan
   terraform apply -auto-approve
   ```

4. **Valide os recursos no LocalStack (opcional):**
   ```bash
   alias awssentinel='aws --profile localstack --endpoint-url=http://127.0.0.1:4567'

   awssentinel s3 ls
   awssentinel s3api get-bucket-encryption --bucket sentinel-datalake-core
   awssentinel s3api get-public-access-block --bucket sentinel-datalake-core
   awssentinel s3api get-bucket-policy --bucket sentinel-datalake-core | jq -r '.Policy' | jq .
   ```

5. **Aplique e valide o schema SQL no PostgreSQL:**
   ```bash
   set -a && source .env && set +a

   # Aplica o schema de forma idempotente
   docker exec -i sentinel-postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" < sql/01_init_schema.sql

   # Lista as tabelas criadas nos 3 schemas
   docker exec -i sentinel-postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt (analytics|quarantine|security).*"

   # Testa o bloqueio de escrita da role somente leitura (deve retornar permission denied)
   docker exec -i sentinel-postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SET ROLE sentinel_analyst_ro; SELECT current_user; DELETE FROM security.cloudtrail_events;"
   ```

6. **Execute o pipeline de ingestão (via Docker ou localmente):**
   - **Via Docker Compose (perfil `etl`, recomendado):**
     ```bash
     docker compose --profile etl run --rm --build pipeline
     ```
   - **Ou localmente com Python:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     pip install -r pipeline/requirements.txt
     python pipeline/ingest.py
     ```

7. **Para encerrar os serviços:**
   ```bash
   docker compose down
   ```

## Variáveis de Ambiente

Consulte [.env.example](.env.example) para a lista completa de variáveis:

- `POSTGRES_DB`: Nome do banco de dados (`sentinel_db` por padrão).
- `POSTGRES_USER`: Usuário do PostgreSQL (`sentinel_admin` por padrão).
- `POSTGRES_PASSWORD`: Senha do banco (deve ser alterada no `.env`).
- `AWS_ENDPOINT_URL`: Endpoint do LocalStack (`http://127.0.0.1:4567`).
- `AWS_DEFAULT_REGION`: Região AWS padrão (`us-east-1`).
