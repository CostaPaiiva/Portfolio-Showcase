# Crypto Stream Lakehouse

Pipeline de engenharia de dados em tempo real (**Streaming + Arquitetura Lakehouse**) para ingestão, validação por contrato de dados, armazenamento colunar em Object Storage e agregação analítica de trades de criptomoedas (Binance WebSocket), construído também com foco prático em **segurança aplicada a dados e containers (DevSecOps)**.

---

## Arquitetura do Pipeline

```mermaid
flowchart LR
    WS["Binance WebSocket<br/>(BTC, ETH, SOL)"] --> PROD["Python Producer<br/>(src/producer.py)"]
    PROD -->|"binance.trades<br/>(Idempotente / LZ4)"| RP["Redpanda<br/>(Broker Kafka)"]
    RP --> CONS["Python Consumer<br/>(src/consumer.py)"]
    CONS -->|"Validação Pydantic<br/>(src/contracts.py)"| VALID{"Válido?"}
    VALID -->|"Sim (Micro-batch)"| MINIO["MinIO S3 (Silver)<br/>Parquet + Snappy"]
    VALID -->|"Sim (Janela 1m)"| PG["PostgreSQL 16<br/>analytics.trades_1m"]
    VALID -->|"Não (Poison Pill)"| DLQ["DLQ + Quarentena<br/>binance.trades.dlq / quarantine.invalid_trades"]
```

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
