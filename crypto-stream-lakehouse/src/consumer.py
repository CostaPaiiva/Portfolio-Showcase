import io
import json
import logging
import os
import signal
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

import boto3
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from confluent_kafka import Consumer, KafkaError, Producer

from src.contracts import DataContractError, TradeEvent, parse_and_validate_trade

# Configuração básica de logs para acompanhar o processamento do consumer
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("crypto-consumer")

# Variáveis de ambiente para conexão com Kafka/Redpanda
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "redpanda:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC_TRADES", "binance.trades")
KAFKA_DLQ_TOPIC = os.getenv("KAFKA_TOPIC_DLQ", "binance.trades.dlq")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "crypto-lakehouse-consumer-v1")

# Variáveis de ambiente para conexão com o MinIO (armazenamento S3 compatível)
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "http://minio:9000")
MINIO_ACCESS_KEY = os.environ["MINIO_APP_USER"]
MINIO_SECRET_KEY = os.environ["MINIO_APP_PASSWORD"]
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "crypto-lake")

# String de conexão (DSN) para o banco PostgreSQL
PG_DSN = (
    f"host={os.getenv('POSTGRES_HOST', 'postgres')} "
    f"port={os.getenv('POSTGRES_PORT', '5432')} "
    f"dbname={os.getenv('POSTGRES_DB', 'crypto_dw')} "
    f"user={os.getenv('POSTGRES_APP_USER', 'svc_consumer')} "
    f"password={os.environ['POSTGRES_CONSUMER_PASSWORD']}"
)

# Parâmetros de controle do micro-batch (quantidade máxima e intervalo máximo de envio)
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "200"))
FLUSH_INTERVAL_SEC = int(os.getenv("FLUSH_INTERVAL_SEC", "10"))

# Flag global para controlar o encerramento gracioso do loop principal
running = True


def handle_shutdown(signum, _frame):
    """Captura sinais do sistema (SIGINT/SIGTERM) para encerrar o consumer com segurança."""
    global running
    logger.info("Sinal %s recebido. Encerrando consumer com segurança...", signum)
    running = False


def build_s3_client():
    """Cria e retorna o cliente boto3 configurado para o MinIO."""
    return boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT,
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
        region_name="us-east-1",
    )


def aggregate_windows(trades: list[TradeEvent]) -> list[tuple]:
    """Agrega trades válidos em janelas de 1 minuto (OHLCV + VWAP)."""
    buckets: dict[tuple[str, datetime], list[TradeEvent]] = defaultdict(list)

    # Agrupa os trades por símbolo e minuto exato (zerando segundos e microssegundos)
    for trade in trades:
        ts = trade.trade_timestamp
        window_start = ts.replace(second=0, microsecond=0)
        buckets[(trade.symbol, window_start)].append(trade)

    rows = []
    for (symbol, window_start), items in buckets.items():
        # Ordena cronologicamente para garantir preços de abertura (open) e fechamento (close) corretos
        items.sort(key=lambda t: (t.trade_time_ms, t.trade_id))
        prices = [t.price for t in items]
        total_vol = sum((t.quantity for t in items), Decimal("0"))
        total_notional = sum((t.notional_value for t in items), Decimal("0"))
        vwap = (total_notional / total_vol) if total_vol > 0 else prices[-1]

        rows.append(
            (
                symbol,
                window_start,
                prices[0],      # Preço de abertura (open)
                max(prices),    # Preço máximo (high)
                min(prices),    # Preço mínimo (low)
                prices[-1],     # Preço de fechamento (close)
                total_vol,      # Volume total negociado
                vwap,           # Preço médio ponderado por volume (VWAP)
                len(items),     # Quantidade de trades na janela
            )
        )
    return rows


def write_parquet_to_minio(s3_client, trades: list[TradeEvent]) -> str:
    """Escreve o micro-batch em Parquet (Snappy) em memória e envia para o MinIO."""
    now = datetime.now(timezone.utc)
    # Particionamento estilo Hive por data (dt) e hora (hour) na camada Silver
    key = (
        f"silver/trades/dt={now.strftime('%Y-%m-%d')}/hour={now.strftime('%H')}/"
        f"part_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.parquet"
    )

    # Converte a lista de trades para uma tabela colunar PyArrow
    table = pa.table(
        {
            "trade_id": [t.trade_id for t in trades],
            "symbol": [t.symbol for t in trades],
            "price": [float(t.price) for t in trades],
            "quantity": [float(t.quantity) for t in trades],
            "notional_value": [float(t.notional_value) for t in trades],
            "is_buyer_maker": [t.is_buyer_maker for t in trades],
            "trade_timestamp_utc": [t.trade_timestamp.isoformat() for t in trades],
        }
    )

    # Serializa em memória com compressão Snappy antes de enviar ao S3/MinIO
    buffer = io.BytesIO()
    pq.write_table(table, buffer, compression="snappy")
    buffer.seek(0)

    s3_client.put_object(
        Bucket=MINIO_BUCKET,
        Key=key,
        Body=buffer.getvalue(),
        ContentType="application/octet-stream",
    )
    return key


def upsert_windows_to_postgres(conn: psycopg.Connection, rows: list[tuple]):
    """Faz UPSERT idempotente das janelas de 1m no PostgreSQL."""
    # Atualiza máxima, mínima, fechamento, VWAP ponderado e soma volumes/contagens em caso de conflito
    sql = """
        INSERT INTO analytics.trades_1m (
            symbol, window_start, open_price, high_price, low_price,
            close_price, total_volume, vwap, trade_count
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (symbol, window_start) DO UPDATE SET
            high_price   = GREATEST(analytics.trades_1m.high_price, EXCLUDED.high_price),
            low_price    = LEAST(analytics.trades_1m.low_price, EXCLUDED.low_price),
            close_price  = EXCLUDED.close_price,
            vwap         = (
                (analytics.trades_1m.vwap * analytics.trades_1m.total_volume)
                + (EXCLUDED.vwap * EXCLUDED.total_volume)
            ) / NULLIF(analytics.trades_1m.total_volume + EXCLUDED.total_volume, 0),
            total_volume = analytics.trades_1m.total_volume + EXCLUDED.total_volume,
            trade_count  = analytics.trades_1m.trade_count + EXCLUDED.trade_count,
            updated_at   = NOW();
    """
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()


def send_to_quarantine(
    dlq_producer: Producer,
    conn: psycopg.Connection,
    raw_bytes: bytes | None,
    reason: str,
):
    """Registra evento inválido na DLQ do Redpanda e na tabela de quarentena."""
    raw_text = (
        raw_bytes.decode("utf-8", errors="replace")[:4096]
        if raw_bytes
        else "<empty>"
    )

    # Envia o payload rejeitado para o tópico de Dead Letter Queue (DLQ)
    dlq_payload = json.dumps(
        {
            "error_reason": reason,
            "raw_payload": raw_text,
            "quarantined_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    ).encode("utf-8")
    dlq_producer.produce(topic=KAFKA_DLQ_TOPIC, value=dlq_payload)
    dlq_producer.poll(0)

    # Persiste também na tabela de quarentena do PostgreSQL para auditoria
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO quarantine.invalid_trades (raw_payload, error_reason) VALUES (%s, %s)",
            (raw_text, reason),
        )
    conn.commit()
    logger.warning("Evento enviado para QUARENTENA/DLQ: %s", reason)


def run_consumer():
    """Loop principal: consome eventos do Kafka, valida, agrupa em micro-batches e persiste."""
    consumer = Consumer(
        {
            "bootstrap.servers": KAFKA_BOOTSTRAP,
            "group.id": KAFKA_GROUP_ID,
            "auto.offset.reset": "latest",
            "enable.auto.commit": False,  # Commit manual após persistência garantida
        }
    )
    dlq_producer = Producer({"bootstrap.servers": KAFKA_BOOTSTRAP})
    s3_client = build_s3_client()
    pg_conn = psycopg.connect(PG_DSN)

    consumer.subscribe([KAFKA_TOPIC])
    logger.info("Consumer iniciado! Lendo '%s' (grupo: %s)...", KAFKA_TOPIC, KAFKA_GROUP_ID)

    batch: dict[tuple[str, int], TradeEvent] = {}
    last_flush = time.monotonic()

    def flush_batch():
        """Persiste o micro-batch atual no MinIO (Parquet) e PostgreSQL (janelas 1m)."""
        nonlocal batch, last_flush
        if not batch:
            last_flush = time.monotonic()
            return

        trades = list(batch.values())
        parquet_key = write_parquet_to_minio(s3_client, trades)
        windows = aggregate_windows(trades)
        upsert_windows_to_postgres(pg_conn, windows)
        consumer.commit(asynchronous=False)

        logger.info(
            "Batch confirmado: %d trades únicos | %d janelas 1m no Postgres | Parquet: s3://%s/%s",
            len(trades),
            len(windows),
            MINIO_BUCKET,
            parquet_key,
        )
        batch = {}
        last_flush = time.monotonic()

    try:
        while running:
            msg = consumer.poll(timeout=1.0)
            if msg is not None:
                if msg.error():
                    if msg.error().code() != KafkaError._PARTITION_EOF:
                        logger.error("Erro Kafka: %s", msg.error())
                else:
                    try:
                        trade = parse_and_validate_trade(msg.value())
                        # Deduplicação por (symbol, trade_id) dentro do micro-batch
                        batch[(trade.symbol, trade.trade_id)] = trade
                    except DataContractError as exc:
                        send_to_quarantine(dlq_producer, pg_conn, msg.value(), str(exc))
                        consumer.commit(message=msg, asynchronous=False)

            # Descarrega o batch se atingir o tamanho máximo ou o tempo limite
            time_elapsed = time.monotonic() - last_flush
            if len(batch) >= BATCH_SIZE or (batch and time_elapsed >= FLUSH_INTERVAL_SEC):
                flush_batch()
    finally:
        logger.info("Descarregando último batch e encerrando conexões...")
        flush_batch()
        dlq_producer.flush(5)
        consumer.close()
        pg_conn.close()
        logger.info("Consumer encerrado com segurança.")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)
    run_consumer()
