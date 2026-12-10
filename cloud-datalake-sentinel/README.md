# Cloud DataLake Sentinel

Ambiente local de infraestrutura para simulação e desenvolvimento de pipelines de dados e segurança em nuvem utilizando **LocalStack** (emulação de serviços AWS) e **PostgreSQL**, orquestrados via Docker Compose.

## Estrutura do Projeto

```text
cloud-datalake-sentinel/
├── detection/           # Regras e scripts de detecção
├── infra/               # Configurações de infraestrutura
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

## Pré-requisitos

- [Docker](https://www.docker.com/) e Docker Compose instalados.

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

3. **Verifique o status dos serviços:**
   ```bash
   docker compose ps
   ```

4. **Para encerrar os serviços:**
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
