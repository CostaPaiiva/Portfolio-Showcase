# Crypto Stream Lakehouse

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Redpanda](https://img.shields.io/badge/Redpanda-Kafka_API-E24329?style=flat-square&logo=apachekafka&logoColor=white)](https://redpanda.com/)
[![MinIO](https://img.shields.io/badge/MinIO-S3_Lakehouse-C72C48?style=flat-square&logo=minio&logoColor=white)](https://min.io/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16_Alpine-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Hardened-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)
[![DevSecOps](https://img.shields.io/badge/DevSecOps-Ruff_%7C_Bandit_%7C_Gitleaks_%7C_Trivy-2EA44F?style=flat-square&logo=githubactions&logoColor=white)](../.github/workflows/ci-devsecops-crypto.yml)

<p align="center">
  <img src="docs/images/architecture-banner.gif" alt="Arquitetura do Crypto Stream Lakehouse" width="100%" />
</p>

> **Plataforma de Engenharia de Dados em Tempo Real + DevSecOps** que ingere trades ao vivo da Binance via WebSocket, aplica contratos de dados estritos (**Pydantic**), isola *poison pills* em **Quarentena + Dead Letter Queue (DLQ)**, persiste micro-batches colunares em **Parquet (Snappy)** no **MinIO** e serve janelas analíticas de 1 minuto (**OHLCV + VWAP**) no **PostgreSQL** — com infraestrutura *hardened* e esteira automatizada de segurança.

---

## Sumário

- [Visão Geral & Objetivo](#-visão-geral--objetivo)
- [Arquitetura do Pipeline](#-arquitetura-do-pipeline)
- [Resultados Reais Observados na VPS](#-resultados-reais-observados-na-vps)
- [Stack e Serviços](#-stack-e-serviços)
- [Estrutura do Projeto](#-estrutura-do-projeto)
- [Decisões de Arquitetura (ADRs)](#-decisões-de-arquitetura-adrs)
- [Segurança Aplicada (Defense in Depth & DevSecOps)](#-segurança-aplicada-defense-in-depth--devsecops)
- [Como Executar](#-como-executar)
- [Testes de Validação e Segurança](#-testes-de-validação-e-segurança)
- [Evidências em Produção (Screenshots)](#-evidências-em-produção-screenshots)

---

## Visão Geral & Objetivo

Em pipelines financeiros de alta frequência, receber dados externos em tempo real traz três desafios críticos:

1. **Confiabilidade e baixa latência:** ingerir milhares de eventos por minuto sem perder mensagens nem travar o banco analítico.
2. **Qualidade e integridade dos dados:** impedir que payloads malformados, símbolos desconhecidos ou valores negativos (*poison pills*) corrompam o Data Lake ou derrubem o consumidor.
3. **Segurança desde o design (*Security by Design*):** garantir que mesmo um eventual comprometimento de um container ou credencial não permita apagar o histórico do Lakehouse ou alterar/deletar tabelas no banco.

Este projeto resolve os três pontos em uma arquitetura enxuta, reproduzível via Docker Compose e validada por esteira de **CI & DevSecOps** no GitHub Actions.

---

## Arquitetura do Pipeline

```mermaid
flowchart LR
    A["Binance WebSocket<br/>(BTC, ETH, SOL)"] --> B["Producer Python<br/>(non-root, read-only)"]
    B -->|"key=symbol, acks=all<br/>LZ4 + Idempotência"| C["Redpanda<br/>(binance.trades)"]
    C --> D["Consumer Python<br/>(Data Contracts + Dedup)"]
    D -->|"Parquet em memória<br/>(svc_lakehouse)"| E["MinIO S3<br/>(crypto-lake / Append-Only)"]
    D -->|"UPSERT 1m OHLCV+VWAP<br/>(svc_consumer)"| F["PostgreSQL 16<br/>(analytics.trades_1m)"]
    D -->|"Payload inválido / Poison Pill"| G["DLQ + PostgreSQL<br/>(quarantine.invalid_trades)"]
    F -->|"SELECT<br/>(svc_readonly)"| H["BI / SQL Analytics"]
```

### Fluxo de Dados Ponta a Ponta
1. **Ingestão (`src/producer.py`)**: conecta ao stream WebSocket da Binance (`btcusdt@trade`, `ethusdt@trade`, `solusdt@trade`), adiciona `ingested_at_utc` e publica no Redpanda com `acks="all"`, `enable.idempotence=True`, compressão `lz4` e reconexão com *backoff* exponencial.
2. **Contrato de Dados (`src/contracts.py`)**: o `consumer` valida cada mensagem (limite máximo de `4096` bytes, JSON válido, *whitelist* de símbolos, tipo `"trade"` e valores estritamente positivos em `Decimal`).
3. **Isolamento de Erros (DLQ + Quarentena)**: qualquer evento que viole o contrato lança `DataContractError` e é roteado para o tópico `binance.trades.dlq` e para a tabela `quarantine.invalid_trades` sem interromper o pipeline.
4. **Camada Silver (MinIO S3)**: micro-batches deduplicados por `(symbol, trade_id)` são serializados **100% em memória** (compatível com container `read_only: true`) em **Apache Parquet** com compressão **Snappy** e particionamento Hive (`silver/trades/dt=YYYY-MM-DD/hour=HH/`).
5. **Camada Serving (PostgreSQL 16)**: os mesmos trades são agregados em janelas de 1 minuto (**OHLCV + VWAP**) e gravados via `UPSERT` idempotente em `analytics.trades_1m`. O offset do Kafka só é confirmado (`commit`) após persistência no MinIO e no PostgreSQL (*at-least-once delivery*).

---

## Resultados Reais Observados na VPS

- **Vazão real:** ~**20.000 trades/minuto** apenas em `BTCUSDT` (somados a `ETHUSDT` e `SOLUSDT`), superando **4,1 milhões de mensagens** processadas no tópico `binance.trades` e **17.212 objetos Parquet** (**85,1 MiB**) gravados na camada Silver do MinIO.
- **Detecção de Poison Pill:** payload malicioso com preço negativo (`p = -100`) bloqueado pelo Data Contract e registrado em `quarantine.invalid_trades` e `binance.trades.dlq` em **28 ms**, sem interromper o streaming.
- **Consumo enxuto:** stack completa (Redpanda, Redpanda Console, MinIO, PostgreSQL, Producer e Consumer) operando de forma estável dentro de limites explícitos de memória (`mem_limit`).

---

## Stack e Serviços

| Serviço | Container | Função | Porta Local (`127.0.0.1`) | Memória (`mem_limit`) |
| --- | --- | --- | --- | --- |
| **Redpanda** | `crypto-redpanda` | *Message broker* C++ compatível com Apache Kafka | `19092` | `700m` |
| **Redpanda Console** | `crypto-redpanda-console` | Interface web para inspeção de tópicos e *consumer groups* | `8085` | `128m` |
| **MinIO** | `crypto-minio` | Object Storage S3-compatível (camada Silver em Parquet) | `9000` (API) / `9001` (Console) | `256m` |
| **PostgreSQL 16** | `crypto-postgres` | Data Warehouse operacional (`analytics`) e auditoria (`quarantine`) | `5433` | `256m` |
| **Producer** | `crypto-producer` | Ingestão WebSocket Binance → Redpanda | — | `128m` |
| **Consumer** | `crypto-consumer` | Validação, Parquet/Snappy no MinIO, UPSERT 1m e DLQ | — | `256m` |

---

## Estrutura do Projeto

```text
crypto-stream-lakehouse/
├── docker/
│   ├── minio/
│   │   └── policy-lakehouse.json   # Política IAM restritiva (Append-Only) para o bucket crypto-lake
│   └── postgres/
│       └── init.sh                 # Criação de schemas, tabelas e roles (RBAC)
├── docs/
│   ├── adr/
│   │   ├── 001-redpanda-vs-kafka.md          # ADR-001: Escolha do Redpanda vs Kafka
│   │   └── 002-defense-in-depth-security.md  # ADR-002: Segurança em 4 camadas
│   └── images/                               # Evidências visuais do pipeline e segurança em produção
├── src/
│   ├── __init__.py
│   ├── contracts.py                # Data Contract (Pydantic), whitelist e limites de payload
│   ├── producer.py                 # Ingestão WebSocket -> Redpanda com backoff exponencial
│   └── consumer.py                 # Micro-batch, Parquet/Snappy no MinIO, UPSERT 1m e DLQ
├── tests/
│   └── test_pipeline.py            # Testes unitários (Data Contract, segurança e OHLCV/VWAP)
├── ../.github/workflows/
│   └── ci-devsecops-crypto.yml     # Esteira CI & DevSecOps (Ruff, Pytest, Bandit, Gitleaks, Trivy)
├── .env.example                    # Modelo de variáveis de ambiente
├── Dockerfile                      # Imagem Python 3.11-slim com usuário não-root
├── docker-compose.yml              # Orquestração com hardening de containers e rede isolada
├── pyproject.toml                  # Configurações do Ruff (linter) e Pytest
├── requirements.txt                # Dependências Python fixadas
└── README.md
```

---

## Decisões de Arquitetura (ADRs)

Para registrar o raciocínio técnico e os *trade-offs* das principais escolhas do projeto, mantemos *Architecture Decision Records* em `docs/adr/`:

- **[ADR-001: Redpanda em vez de Apache Kafka tradicional](docs/adr/001-redpanda-vs-kafka.md)** — por que o Redpanda foi escolhido para rodar com baixo consumo de memória mantendo 100% de compatibilidade Kafka.
- **[ADR-002: Arquitetura de Segurança em Camadas (Defense in Depth)](docs/adr/002-defense-in-depth-security.md)** — detalhamento das 4 camadas de proteção (containers/rede, RBAC PostgreSQL, MinIO Append-Only e Data Contracts + CI DevSecOps).

---

## Segurança Aplicada (Defense in Depth & DevSecOps)

Este projeto aplica defesa em profundidade em todas as camadas da aplicação e infraestrutura:

### 1. Hardening de Containers e Rede (`Dockerfile` e `docker-compose.yml`)
- **Usuário não-root (`Dockerfile`)**: os processos Python executam como `appuser` (`uid=1000`), evitando privilégios de `root` dentro do container.
- **Sistema de arquivos somente leitura (`read_only: true`)**: aplicado em `producer` e `consumer`; os arquivos Parquet são gerados em memória (`io.BytesIO`) sem escrita no disco do container.
- **Remoção de capacidades Linux (`cap_drop: [ALL]`) e `no-new-privileges:true`**: reduz drasticamente a superfície de ataque em caso de exploração.
- **Limites de memória (`mem_limit`)**: previne ataques de negação de serviço (DoS) por exaustão de RAM.
- **Bind exclusivo em `127.0.0.1` e rede isolada (`crypto_net`)**: nenhuma porta interna é exposta para a internet (`0.0.0.0`); em VPS, consoles web são acessados via **túnel SSH** (`ssh -L`).

### 2. Princípio do Menor Privilégio (RBAC e IAM)
- **PostgreSQL (`docker/postgres/init.sh`)**:
  - `REVOKE CREATE ON SCHEMA public FROM PUBLIC` impede criação indevida de objetos no schema padrão.
  - **`svc_consumer`**: possui apenas `SELECT, INSERT, UPDATE` em `analytics.trades_1m` e `INSERT` em `quarantine.invalid_trades` — **sem permissão de `DELETE` ou `DROP`**.
  - **`svc_readonly`**: conta isolada para BI/Analistas com permissão exclusiva de `SELECT` em `analytics.trades_1m`, sem acesso à tabela de quarentena.
- **MinIO (`docker/minio/policy-lakehouse.json`)**:
  - A conta `svc_lakehouse` possui permissão restrita a `s3:ListBucket`, `s3:GetBucketLocation`, `s3:PutObject` e `s3:GetObject` no bucket `crypto-lake` (sem `s3:DeleteObject` ou `s3:DeleteBucket`, garantindo imutabilidade *Append-Only* na camada Silver) sobre imagem *Chainguard* (`cgr.dev/chainguard/minio:latest`).

### 3. Data Contracts e Proteção contra Poison Pills (`src/contracts.py` e `src/consumer.py`)
- **Limite de payload (`MAX_PAYLOAD_BYTES = 4096`)**: bloqueia mensagens gigantes contra exaustão de memória.
- **Whitelist explícita (`ALLOWED_SYMBOLS`)**: aceita apenas eventos `"trade"` de `BTCUSDT`, `ETHUSDT` e `SOLUSDT`.
- **Tipagem estrita e precisão financeira (`Decimal`)**: rejeita preços, quantidades ou IDs `<= 0` (`gt=0`) e evita erros de ponto flutuante no cálculo do VWAP.
- **Quarentena + DLQ**: eventos inválidos são isolados em `binance.trades.dlq` e `quarantine.invalid_trades` para auditoria forense.

### 4. Esteira Automatizada de CI & DevSecOps (`ci-devsecops-crypto.yml`)
Pipeline no GitHub Actions executado em `push` e `pull_request` com `permissions: contents: read` (menor privilégio):
- **Lint & Qualidade (`Ruff`)**: verifica estilo, imports e boas práticas para Python 3.11.
- **Testes Unitários (`Pytest`)**: valida Data Contract, bloqueios de segurança e matemática OHLCV/VWAP.
- **SAST (`Bandit`)**: análise estática de vulnerabilidades no código-fonte (`bandit -r src/ -ll`).
- **Secret Scanning (`Gitleaks`)**: audita o histórico do Git em busca de credenciais vazadas.
- **Container Security (`Trivy`)**: constrói a imagem Docker e escaneia vulnerabilidades (`CRITICAL` CVEs).

### 5. Boas Práticas para Evolução em Produção
- Nunca versionar o arquivo `.env` no Git e sempre substituir senhas de exemplo por segredos fortes e aleatórios.
- Em ambientes distribuídos, habilitar **TLS/SASL** no Redpanda, **SSL/TLS** no PostgreSQL/MinIO e gerenciar segredos via cofre dedicado (Vault, AWS/GCP Secrets Manager).

---

## Como Executar

1. **Configure as variáveis de ambiente** a partir do modelo:
   ```bash
   cp .env.example .env
   ```
   > Preencha no `.env`: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_CONSUMER_PASSWORD`, `POSTGRES_READONLY_PASSWORD`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_APP_USER`, `MINIO_APP_PASSWORD` e `MINIO_BUCKET`.

2. **Garanta permissão de execução** no script de inicialização do PostgreSQL:
   ```bash
   chmod +x docker/postgres/init.sh
   ```

3. **Suba a infraestrutura e construa as imagens**:
   ```bash
   docker compose up -d --build
   docker compose ps
   ```

4. **Crie os tópicos no Redpanda (principal e DLQ)**:
   ```bash
   docker exec crypto-redpanda rpk topic create binance.trades --partitions 3
   docker exec crypto-redpanda rpk topic create binance.trades.dlq --partitions 1
   docker exec crypto-redpanda rpk topic list
   ```

5. **Configure o bucket e a conta de serviço (`svc_lakehouse`) no MinIO**:
   ```bash
   docker compose exec minio sh -c 'mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"'
   docker compose exec minio mc mb --ignore-existing local/crypto-lake
   docker compose exec minio mc admin user add local "$MINIO_APP_USER" "$MINIO_APP_PASSWORD"
   docker compose exec minio mc admin policy attach local readwrite --user "$MINIO_APP_USER"
   ```

6. **Acompanhe os logs em tempo real**:
   ```bash
   docker compose logs -f producer consumer
   ```

---

## Testes de Validação e Segurança

Carregue as variáveis de ambiente na sessão atual do terminal:
```bash
set -a && source .env && set +a
```

### 1. Consultar janelas OHLCV + VWAP com a conta somente leitura (`svc_readonly`)
```bash
docker exec -e PGPASSWORD="${POSTGRES_READONLY_PASSWORD}" crypto-postgres \
  psql -U svc_readonly -d "${POSTGRES_DB}" \
  -c "SELECT symbol, window_start, round(open_price,2) AS open, round(close_price,2) AS close, round(vwap,2) AS vwap, trade_count FROM analytics.trades_1m ORDER BY window_start DESC LIMIT 10;"
```

### 2. Testar o Data Contract + Quarentena/DLQ (injetando preço negativo)
```bash
echo '{"e":"trade","s":"BTCUSDT","t":999999,"p":"-100","q":"1.0","T":1733000000000,"m":false}' \
  | docker exec -i crypto-redpanda rpk topic produce binance.trades

sleep 2
docker exec -e PGPASSWORD="${POSTGRES_PASSWORD}" crypto-postgres \
  psql -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" \
  -c "SELECT id, error_reason, ingested_at FROM quarantine.invalid_trades ORDER BY id DESC LIMIT 5;"
```

### 3. Testar o RBAC (menor privilégio) no PostgreSQL
Deve retornar `ERROR: permission denied for table trades_1m`:
```bash
docker exec -e PGPASSWORD="${POSTGRES_CONSUMER_PASSWORD}" crypto-postgres \
  psql -U svc_consumer -d "${POSTGRES_DB}" \
  -c "DELETE FROM analytics.trades_1m;"
```

### 4. Rodar Testes Unitários, Linter e SAST localmente
```bash
ruff check src tests
pytest -v
bandit -r src/ -ll
```

---

## Evidências em Produção (Screenshots)

### 1. Streaming no Redpanda Console (`binance.trades` — >4,1 milhões de mensagens)
![Streaming de trades no Redpanda Console](docs/images/01-redpanda-trades-stream.png)

### 2. Dead Letter Queue no Redpanda (`binance.trades.dlq`)
![Payload inválido isolado na DLQ do Redpanda](docs/images/02-redpanda-dlq.png)

### 3. Camada Silver no MinIO S3 (`crypto-lake` — Parquet particionado)
![Arquivos Parquet particionados por data e hora no MinIO](docs/images/03-minio-silver-parquet.png)

### 4. Candles OHLCV + VWAP (`analytics.trades_1m`) e Quarentena (`quarantine.invalid_trades`)
![Candles reais de 1 minuto e registro bloqueado na quarentena](docs/images/04-postgres-ohlcv-quarantine.png)

### 5. Controle de Acesso RBAC no PostgreSQL (`svc_consumer` sem permissão de `DELETE`)
![Bloqueio de DELETE por menor privilégio no PostgreSQL](docs/images/05-postgres-rbac-permission-denied.png)

### 6. Esteira CI & DevSecOps no GitHub Actions (Ruff, Pytest, Bandit, Gitleaks e Trivy)
![Pipeline CI DevSecOps com todos os checks verdes](docs/images/06-github-actions-devsecops.png)
