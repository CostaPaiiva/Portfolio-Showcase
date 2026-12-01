# Crypto Stream Lakehouse

Pipeline de streaming e arquitetura Lakehouse para ingestão, processamento e armazenamento de dados de trades de criptomoedas em tempo real.

## Arquitetura e Serviços (`docker-compose.yml`)

A infraestrutura local é orquestrada via Docker Compose com os seguintes serviços:

- **Redpanda (`crypto-redpanda`)**: *Message broker* compatível com Apache Kafka para ingestão dos eventos de trades em tempo real (`127.0.0.1:19092`).
- **Redpanda Console (`crypto-redpanda-console`)**: Interface web para inspeção de tópicos, mensagens e *consumer groups* (`http://127.0.0.1:8085`).
- **MinIO (`crypto-minio`)**: Armazenamento de objetos compatível com Amazon S3 para o Data Lake (API em `127.0.0.1:9000` e console web em `http://127.0.0.1:9001`).
- **PostgreSQL 16 (`crypto-postgres`)**: Banco relacional para métricas agregadas e quarentena de registros inválidos (`127.0.0.1:5433`).

## Estrutura do Banco de Dados (`docker/postgres/init.sh`)

Na primeira inicialização do PostgreSQL, o script `docker/postgres/init.sh` configura:

- **Schemas**: `analytics` e `quarantine` (com revogação de `CREATE` no schema `public` para *hardening*).
- **Tabelas**:
  - `analytics.trades_1m`: agregações de 1 minuto por símbolo (`open_price`, `high_price`, `low_price`, `close_price`, `total_volume`, `vwap`, `trade_count`).
  - `quarantine.invalid_trades`: armazenamento de payloads inválidos com `error_reason` e `ingested_at`.
- **Papéis (Roles)**:
  - `svc_consumer`: escrita controlada em `analytics.trades_1m` e inserção em `quarantine.invalid_trades` (sem permissão de `DELETE` ou `DROP`).
  - `svc_readonly`: acesso somente leitura em `analytics.trades_1m` para BI/Analistas.

## Como Executar

1. Copie o arquivo de exemplo de variáveis de ambiente e preencha as credenciais (`MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_CONSUMER_PASSWORD`, `POSTGRES_READONLY_PASSWORD`):
   ```bash
   cp .env.example .env
   ```

2. Garanta permissão de execução no script de inicialização do PostgreSQL:
   ```bash
   chmod +x docker/postgres/init.sh
   ```

3. Suba os containers:
   ```bash
   docker compose up -d
   ```

4. Verifique o status dos serviços:
   ```bash
   docker compose ps
   ```

5. Crie os tópicos no Redpanda (principal e DLQ):
   ```bash
   docker exec crypto-redpanda rpk topic create binance.trades --partitions 3
   docker exec crypto-redpanda rpk topic create binance.trades.dlq --partitions 1
   docker exec crypto-redpanda rpk topic list
   ```

6. Teste o RBAC (menor privilégio) no PostgreSQL (deve retornar `ERROR: permission denied for table trades_1m`):
   ```bash
   source .env
   docker exec -e PGPASSWORD="$POSTGRES_CONSUMER_PASSWORD" crypto-postgres \
     psql -U svc_consumer -d "$POSTGRES_DB" -c "DELETE FROM analytics.trades_1m;"
   ```
