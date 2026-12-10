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
├── security/            # Políticas e controles de segurança
├── sql/                 # Scripts e consultas SQL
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

## Infraestrutura Provisionada (Terraform)

Os arquivos em [infra/](infra/) provisionam no LocalStack:

- **AWS KMS ([infra/storage_kms.tf](infra/storage_kms.tf)):** Chave CMK (`aws_kms_key.datalake_pii`) com rotação automática habilitada e alias `alias/sentinel-datalake-pii`.
- **AWS S3 ([infra/storage_kms.tf](infra/storage_kms.tf)):** Bucket `sentinel-datalake-core` com 4 camadas de defesa:
  1. **Block Public Access:** todas as 4 travas de acesso público ativadas.
  2. **Versionamento:** habilitado contra sobrescrita e ransomware.
  3. **Criptografia SSE-KMS:** padrão com a CMK criada e `bucket_key_enabled = true`.
  4. **Bucket Policy (`DenyInsecureTransport`):** bloqueia qualquer acesso ao bucket sem HTTPS/TLS (`aws:SecureTransport = false`).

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

5. **Para encerrar os serviços:**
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
