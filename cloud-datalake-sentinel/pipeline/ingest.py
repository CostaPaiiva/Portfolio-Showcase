import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
import psycopg
import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

# Configuracoes de ambiente com valores padrao para execucao local no LocalStack
ENDPOINT_URL = os.getenv("AWS_ENDPOINT_URL", "http://127.0.0.1:4567")
AWS_REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
ROLE_ARN = os.getenv(
    "ETL_ROLE_ARN",
    "arn:aws:iam::000000000000:role/sentinel-etl-pipeline-role",
)
BUCKET_NAME = os.getenv("DATALAKE_BUCKET", "sentinel-datalake-core")
SECRET_NAME = os.getenv("POSTGRES_SECRET_NAME", "sentinel/postgres/etl")


class MarketEvent(BaseModel):
    """Contrato de dados rigido: bloqueia campos extras, tipos invalidos e payloads suspeitos."""

    # Rejeita qualquer campo nao previsto no contrato (ajuda a barrar payloads maliciosos)
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=8, max_length=64)
    source_system: str = Field(..., pattern=r"^[a-z0-9_-]{2,40}$")
    asset_symbol: str = Field(..., pattern=r"^[A-Z0-9]{2,12}$")
    price_usd: Decimal = Field(..., gt=0)   # Preco deve ser estritamente positivo
    volume_24h: Decimal = Field(..., ge=0)  # Volume nao pode ser negativo
    event_timestamp: datetime

    @field_validator("event_id")
    @classmethod
    def validate_event_id(cls, value: str) -> str:
        # Garante que event_id contenha apenas caracteres seguros
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
            raise ValueError("event_id contem caracteres nao permitidos")
        return value


def assume_etl_role() -> dict[str, Any]:
    """Solicita credenciais temporarias (STS) para a IAM Role de menor privilegio."""
    sts = boto3.client(
        "sts",
        endpoint_url=ENDPOINT_URL,
        region_name=AWS_REGION,
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    )
    # Assume a role com sessao temporaria de 15 minutos (900s)
    resp = sts.assume_role(
        RoleArn=ROLE_ARN,
        RoleSessionName=f"sentinel-etl-{uuid.uuid4().hex[:8]}",
        DurationSeconds=900,
    )
    creds = resp["Credentials"]
    print(f"[IAM/STS] Role assumida | Chave temporaria: {creds['AccessKeyId']}")
    return {
        "endpoint_url": ENDPOINT_URL,
        "region_name": AWS_REGION,
        "aws_access_key_id": creds["AccessKeyId"],
        "aws_secret_access_key": creds["SecretAccessKey"],
        "aws_session_token": creds["SessionToken"],
    }


def get_postgres_config(aws_kwargs: dict[str, Any]) -> dict[str, Any]:
    """Le a credencial do banco em memoria via Secrets Manager (nunca imprime a senha)."""
    sm = boto3.client("secretsmanager", **aws_kwargs)
    secret_str = sm.get_secret_value(SecretId=SECRET_NAME)["SecretString"]
    cfg = json.loads(secret_str)
    print(
        f"[SECRETS] Credencial carregada em memoria para "
        f"{cfg['username']}@{cfg['host']}:{cfg['port']}/{cfg['dbname']}"
    )
    return cfg


def fetch_market_events() -> list[dict[str, Any]]:
    """Coleta cotacoes reais via API publica da Kraken (com fallback deterministico)."""
    now = datetime.now(timezone.utc)
    minute_bucket = now.strftime("%Y%m%d%H%M")
    pair_map = {"XXBTZUSD": "BTCUSD", "XETHZUSD": "ETHUSD", "SOLUSD": "SOLUSD"}
    events: list[dict[str, Any]] = []

    try:
        # Consulta cotacoes em tempo real na API publica da Kraken
        resp = requests.get(
            "https://api.kraken.com/0/public/Ticker",
            params={"pair": "XBTUSD,ETHUSD,SOLUSD"},
            timeout=5,
        )
        resp.raise_for_status()
        result = resp.json().get("result", {})

        for raw_pair, symbol in pair_map.items():
            ticker = result.get(raw_pair)
            if not ticker:
                continue
            # Gera ID deterministico por ativo e minuto para manter idempotencia
            event_id = hashlib.sha256(
                f"kraken-{symbol}-{minute_bucket}".encode()
            ).hexdigest()[:24]
            events.append(
                {
                    "event_id": event_id,
                    "source_system": "kraken_public_api",
                    "asset_symbol": symbol,
                    "price_usd": ticker["c"][0],
                    "volume_24h": ticker["v"][1],
                    "event_timestamp": now.isoformat(),
                }
            )
        print(f"[INGEST] {len(events)} eventos reais coletados da API publica.")
    except Exception as exc:
        # Fallback deterministico caso a API externa esteja inacessivel
        print(f"[INGEST] API externa indisponivel ({exc}); usando lote fallback.")
        fallback = [
            ("BTCUSD", "95420.50", "18420.12"),
            ("ETHUSD", "3620.75", "112500.40"),
            ("SOLUSD", "218.30", "845000.00"),
        ]
        for symbol, price, vol in fallback:
            event_id = hashlib.sha256(
                f"fallback-{symbol}-{minute_bucket}".encode()
            ).hexdigest()[:24]
            events.append(
                {
                    "event_id": event_id,
                    "source_system": "synthetic_fallback",
                    "asset_symbol": symbol,
                    "price_usd": price,
                    "volume_24h": vol,
                    "event_timestamp": now.isoformat(),
                }
            )

    # Injeta 3 cenarios controlados de falha/ataque para validar contrato e quarentena
    events.extend(
        [
            {
                "event_id": f"bad-price-{uuid.uuid4().hex[:8]}",
                "source_system": "external_webhook",
                "asset_symbol": "BTCUSD",
                "price_usd": "-150.00",  # Preco negativo (violacao de qualidade)
                "volume_24h": "10.0",
                "event_timestamp": now.isoformat(),
            },
            {
                "event_id": f"bad-sqli-{uuid.uuid4().hex[:8]}",
                "source_system": "external_webhook",
                "asset_symbol": "BTC'; DROP TABLE analytics.market_events;--",  # Tentativa de SQLi
                "price_usd": "95000.00",
                "volume_24h": "5.0",
                "event_timestamp": now.isoformat(),
            },
            {
                "event_id": f"bad-ssrf-{uuid.uuid4().hex[:8]}",
                "source_system": "external_webhook",
                "asset_symbol": "ETHUSD",
                "price_usd": "3500.00",
                "volume_24h": "12.0",
                "event_timestamp": now.isoformat(),
                # Campo extra tentando acessar metadados da AWS (SSRF)
                "callback_url": "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
            },
        ]
    )
    return events


def classify_threat(payload: dict[str, Any]) -> str:
    """Classifica o tipo de ameaca antes de arquivar o payload na quarentena."""
    raw_text = json.dumps(payload, default=str).lower()
    if "169.254.169.254" in raw_text or "meta-data" in raw_text:
        return "SSRF_PROBE"
    if any(tok in raw_text for tok in ("drop table", "union select", "';", "--")):
        return "SQL_INJECTION_ATTEMPT"
    return "DATA_QUALITY_OR_POISONING"


def upload_json_kms(s3_client: Any, key: str, payload: dict[str, Any]) -> None:
    """Grava JSON no S3 exigindo criptografia SSE-KMS (usa a CMK padrao do bucket)."""
    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(payload, default=str).encode("utf-8"),
        ContentType="application/json",
        ServerSideEncryption="aws:kms",
    )


def run_pipeline() -> None:
    # 1. Autenticacao temporaria via STS e leitura de credenciais no Secrets Manager
    aws_kwargs = assume_etl_role()
    db_cfg = get_postgres_config(aws_kwargs)
    s3 = boto3.client("s3", **aws_kwargs)

    # 2. Coleta do lote de eventos (validos + cenarios de teste de seguranca)
    raw_batch = fetch_market_events()
    date_part = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    valid_count = 0
    quarantined_count = 0

    # Permite sobrescrever host/porta via env quando executado dentro da rede Docker
    pg_host = os.getenv("POSTGRES_HOST_OVERRIDE", db_cfg["host"])
    pg_port = int(os.getenv("POSTGRES_PORT_OVERRIDE", db_cfg["port"]))

    # 3. Conexao com PostgreSQL para gravar eventos validos ou isolar suspeitos
    with psycopg.connect(
        host=pg_host,
        port=pg_port,
        dbname=db_cfg["dbname"],
        user=db_cfg["username"],
        password=db_cfg["password"],
    ) as conn:
        with conn.cursor() as cur:
            for item in raw_batch:
                try:
                    # Valida o payload contra o contrato rigoroso do Pydantic
                    event = MarketEvent.model_validate(item)

                    # Camada Raw + Curated no Data Lake S3 (SSE-KMS)
                    raw_key = f"raw/dt={date_part}/{event.event_id}.json"
                    curated_key = f"curated/dt={date_part}/{event.event_id}.json"
                    upload_json_kms(s3, raw_key, item)
                    upload_json_kms(s3, curated_key, event.model_dump(mode="json"))

                    # Carga idempotente e parametrizada na camada Analytics do PostgreSQL
                    cur.execute(
                        """
                        INSERT INTO analytics.market_events (
                            event_id, source_system, asset_symbol,
                            price_usd, volume_24h, event_timestamp, s3_raw_key
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (event_id) DO NOTHING
                        """,
                        (
                            event.event_id,
                            event.source_system,
                            event.asset_symbol,
                            event.price_usd,
                            event.volume_24h,
                            event.event_timestamp,
                            raw_key,
                        ),
                    )
                    valid_count += 1

                except ValidationError as exc:
                    # Payload invalido/malicioso: classifica, salva no S3 e registra na quarentena
                    threat = classify_threat(item)
                    quarantine_key = (
                        f"quarantine/dt={date_part}/{threat.lower()}-{uuid.uuid4().hex[:8]}.json"
                    )
                    upload_json_kms(s3, quarantine_key, item)

                    reason = "; ".join(
                        f"{err['loc']}: {err['msg']}" for err in exc.errors()
                    )
                    cur.execute(
                        """
                        INSERT INTO quarantine.rejected_events (
                            source_system, threat_category, rejection_reason,
                            raw_payload, s3_quarantine_key
                        )
                        VALUES (%s, %s, %s, %s::jsonb, %s)
                        """,
                        (
                            str(item.get("source_system", "unknown"))[:50],
                            threat,
                            reason,
                            json.dumps(item, default=str),
                            quarantine_key,
                        ),
                    )
                    quarantined_count += 1

        conn.commit()

    print(
        f"[RESUMO] Pipeline concluido | Validos (analytics): {valid_count} | "
        f"Bloqueados (quarantine): {quarantined_count}"
    )


if __name__ == "__main__":
    run_pipeline()
