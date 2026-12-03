# Crypto Stream Lakehouse (Real-Time Data Engineering + DevSecOps)

Pipeline de **streaming em tempo real** que ingere trades reais da Binance via WebSocket, valida eventos com **Data Contracts (Pydantic)**, isola payloads inválidos em **Quarentena/DLQ**, persiste micro-batches em **Parquet (Snappy)** no **MinIO** e calcula janelas analíticas de 1 minuto (**OHLCV + VWAP**) no **PostgreSQL** — tudo rodando em containers *hardened* com foco prático em **segurança aplicada a dados (DevSecOps)**.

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

---

## Resultados Reais Observados na VPS

- **Vazão real:** ~20.000 trades/minuto apenas em `BTCUSDT` (somados a `ETHUSDT` e `SOLUSDT`), processados em micro-batches com commit manual de offset (*at-least-once delivery*).
- **Detecção de Poison Pill:** payload malicioso com preço negativo (`p = -100`) bloqueado e registrado na tabela `quarantine.invalid_trades` e no tópico `binance.trades.dlq` em **28 ms**, sem interromper o pipeline.
- **Consumo enxuto:** stack completa (Redpanda, Console, MinIO, PostgreSQL, Producer e Consumer) rodando dentro de limites explícitos de memória (`mem_limit`).

---

## Decisões de Arquitetura (ADRs)

Para registrar o raciocínio técnico e os *trade-offs* das principais escolhas do projeto, mantemos Architecture Decision Records em `docs/adr/`:

- **[ADR-001: Redpanda em vez de Apache Kafka tradicional](docs/adr/001-redpanda-vs-kafka.md)** — por que o Redpanda foi escolhido para rodar com baixo consumo de memória mantendo 100% de compatibilidade Kafka.
- **[ADR-002: Arquitetura de Segurança em Camadas (Defense in Depth)](docs/adr/002-defense-in-depth-security.md)** — detalhamento das 4 camadas de proteção (containers/rede, RBAC PostgreSQL, MinIO Append-Only e Data Contracts + CI DevSecOps).

---

## Stack e Serviços (`docker-compose.yml`)

| Serviço | Container | Função | Porta Local (`127.0.0.1`) |
| --- | --- | --- | --- |
| **Redpanda** | `crypto-redpanda` | *Message broker* compatível com Apache Kafka | `19092` |
| **Redpanda Console** | `crypto-redpanda-console` | Interface web para inspeção de tópicos e *consumer groups* | `8085` |
| **MinIO** | `crypto-minio` | Object Storage compatível com Amazon S3 (camada Silver em Parquet) | `9000` (API) / `9001` (Console) |
| **PostgreSQL 16** | `crypto-postgres` | Data Warehouse operacional (`analytics`) e auditoria (`quarantine`) | `5433` |
| **Producer** | `crypto-producer` | Conecta ao WebSocket da Binance e publica trades no Redpanda | — |
| **Consumer** | `crypto-consumer` | Valida contratos, grava Parquet no MinIO, agrega OHLCV/VWAP 1m no Postgres e isola erros na DLQ | — |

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

## Dicas e Controles de Segurança (AppSec / DevSecOps)

Este projeto aplica diversas camadas de defesa em profundidade (*Defense in Depth*) já implementadas no código e na infraestrutura:

### 1. Hardening de Containers (`Dockerfile` e `docker-compose.yml`)
- **Usuário não-root (`Dockerfile`)**: o container Python cria e executa os processos como `appuser` (UID `1000`), evitando que uma eventual falha na aplicação dê acesso `root` dentro do container.
- **Sistema de arquivos somente leitura (`read_only: true`)**: aplicado em `producer` e `consumer` para impedir escrita ou alteração maliciosa de arquivos no sistema do container.
- **Remoção de capacidades Linux (`cap_drop: [ALL]`) e `no-new-privileges:true`**: reduz drasticamente a superfície de ataque caso o processo seja comprometido.
- **Limites de recursos (`mem_limit`)**: todos os serviços possuem teto de memória (`128m` a `700m`), mitigando ataques de negação de serviço (DoS) por exaustão de RAM.
- **Bind restrito a `127.0.0.1` e rede privada (`crypto_net`)**: nenhuma porta de banco, broker ou storage é exposta diretamente para a rede externa (`0.0.0.0`). Em VPS, acesse consoles web via **túnel SSH** em vez de abrir portas no firewall.

### 2. Princípio do Menor Privilégio (RBAC e IAM)
- **PostgreSQL (`docker/postgres/init.sh`)**:
  - `REVOKE CREATE ON SCHEMA public FROM PUBLIC` impede criação indevida de objetos no schema padrão.
  - **`svc_consumer`**: possui apenas `SELECT, INSERT, UPDATE` em `analytics.trades_1m` e `INSERT` em `quarantine.invalid_trades` — **não tem permissão de `DELETE` nem `DROP`**.
  - **`svc_readonly`**: conta isolada para BI/Analistas com permissão apenas de `SELECT` em `analytics.trades_1m`, sem acesso à tabela de quarentena.
- **MinIO (`docker/minio/policy-lakehouse.json`)**:
  - A conta de serviço `svc_lakehouse` possui permissão restrita a `s3:ListBucket`, `s3:GetBucketLocation`, `s3:PutObject` e `s3:GetObject` no bucket `crypto-lake` (sem `s3:DeleteObject`, preservando a imutabilidade dos arquivos Parquet na camada Silver).

### 3. Data Contracts e Proteção contra Poison Pills (`src/contracts.py` e `src/consumer.py`)
- **Limite de tamanho de payload (`MAX_PAYLOAD_BYTES = 4096`)**: bloqueia mensagens gigantes que poderiam causar consumo excessivo de memória ou travar o parser JSON.
- **Whitelist de símbolos (`ALLOWED_SYMBOLS`) e tipo de evento**: aceita exclusivamente eventos `"trade"` dos pares `BTCUSDT`, `ETHUSDT` e `SOLUSDT`.
- **Validação estrita com Pydantic e `Decimal`**: rejeita preços, quantidades ou IDs menores/iguais a zero (`gt=0`) e evita erros de precisão financeira usando `Decimal` em vez de `float` nos cálculos de VWAP.
- **Quarentena + Dead Letter Queue (DLQ)**: payloads inválidos não derrubam o `consumer`; eles são desviados para o tópico `binance.trades.dlq` e registrados em `quarantine.invalid_trades` para auditoria forense.

### 4. Esteira Automatizada de CI & DevSecOps (`ci-devsecops-crypto.yml`)
O repositório conta com pipeline automatizado no GitHub Actions (executado em `push` e `pull_request` com `permissions: contents: read` por menor privilégio), aplicando *Shift-Left Security*:
- **Qualidade e Testes (`Ruff` + `Pytest`)**: verifica estilo de código e executa os testes unitários do Data Contract, bloqueios de segurança e matemática OHLCV/VWAP.
- **SAST (`Bandit`)**: análise estática de segurança no código Python em `src/` (`bandit -r src/ -ll`).
- **Secret Scanning (`Gitleaks`)**: varre o histórico completo do Git para identificar vazamento acidental de senhas, chaves ou tokens.
- **Container Security (`Trivy`)**: constrói a imagem Docker e escaneia vulnerabilidades (`CRITICAL` CVEs).

### 5. Boas Práticas para Evolução em Produção
- **Nunca versione o arquivo `.env`**: mantenha credenciais apenas fora do Git (recomendado adicionar `.env` ao `.gitignore` caso crie localmente) e **sempre substitua senhas de exemplo** (`troque_esta_senha_lakehouse`) por segredos fortes e aleatórios.
- **Criptografia em trânsito**: em ambientes multi-host/produção, habilite **TLS/SASL** no Redpanda e **SSL/TLS** nas conexões com PostgreSQL e MinIO.
- **Rotação e gestão de segredos**: prefira Docker Secrets ou um cofre de segredos (Vault, AWS Secrets Manager, GCP Secret Manager) em vez de variáveis de ambiente simples.

---

## Como Executar

1. **Configure as variáveis de ambiente** a partir do modelo:
   ```bash
   cp .env.example .env
   ```
   > Certifique-se de preencher também `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_CONSUMER_PASSWORD`, `POSTGRES_READONLY_PASSWORD`, `MINIO_ROOT_USER` e `MINIO_ROOT_PASSWORD` no `.env`.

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

5. **Configure o bucket e a conta de serviço (`svc_lakehouse`) no MinIO** (caso ainda não existam):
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
