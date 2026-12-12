import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3
import psycopg

# Configurações de ambiente para conexão com LocalStack/AWS, IAM Role, S3 e Secrets Manager
ENDPOINT_URL = os.getenv("AWS_ENDPOINT_URL", "http://127.0.0.1:4567")
AWS_REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
ROLE_ARN = os.getenv(
    "ETL_ROLE_ARN",
    "arn:aws:iam::000000000000:role/sentinel-etl-pipeline-role",
)
BUCKET_NAME = os.getenv("DATALAKE_BUCKET", "sentinel-datalake-core")
SECRET_NAME = os.getenv("POSTGRES_SECRET_NAME", "sentinel/postgres/etl")


def get_aws_and_db_cfg() -> tuple[dict[str, Any], dict[str, Any]]:
    """Assume a IAM Role do pipeline e busca credenciais do Postgres no Secrets Manager."""
    # Cria cliente STS para assumir a role do pipeline ETL
    sts = boto3.client(
        "sts",
        endpoint_url=ENDPOINT_URL,
        region_name=AWS_REGION,
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    )
    # Solicita credenciais temporárias (válidas por 15 minutos)
    creds = sts.assume_role(
        RoleArn=ROLE_ARN,
        RoleSessionName=f"sentinel-sim-{uuid.uuid4().hex[:8]}",
        DurationSeconds=900,
    )["Credentials"]

    # Monta o dicionário de autenticação temporária para reutilização nos demais clientes boto3
    aws_kwargs = {
        "endpoint_url": ENDPOINT_URL,
        "region_name": AWS_REGION,
        "aws_access_key_id": creds["AccessKeyId"],
        "aws_secret_access_key": creds["SecretAccessKey"],
        "aws_session_token": creds["SessionToken"],
    }
    # Busca as credenciais do banco PostgreSQL no Secrets Manager
    sm = boto3.client("secretsmanager", **aws_kwargs)
    db_cfg = json.loads(sm.get_secret_value(SecretId=SECRET_NAME)["SecretString"])
    return aws_kwargs, db_cfg


def make_event(
    *,
    event_time: datetime,
    event_source: str,
    event_name: str,
    user_arn: str,
    source_ip: str,
    user_agent: str,
    request_parameters: dict[str, Any],
    error_code: str | None = None,
) -> dict[str, Any]:
    """Monta um registro JSON no formato oficial do AWS CloudTrail."""
    # Gera um identificador único para o evento no padrão CloudTrail
    event_id = f"ct-{uuid.uuid4().hex[:20]}"
    return {
        "eventVersion": "1.09",
        "eventID": event_id,
        "eventTime": event_time.isoformat(),
        "eventSource": event_source,
        "eventName": event_name,
        "awsRegion": AWS_REGION,
        "sourceIPAddress": source_ip,
        "userAgent": user_agent,
        "userIdentity": {
            # Identifica se a chamada partiu de uma role assumida ou de um usuário IAM
            "type": "AssumedRole" if ":assumed-role/" in user_arn else "IAMUser",
            "arn": user_arn,
            "accountId": "000000000000",
        },
        "errorCode": error_code,
        "requestParameters": request_parameters,
    }


def build_attack_dataset() -> list[dict[str, Any]]:
    """Mistura trafego legitimo da VPC com 3 cenarios de ataque em nuvem."""
    now = datetime.now(timezone.utc)
    events: list[dict[str, Any]] = []

    # Identidades utilizadas na simulação (pipeline legítimo, atacante interno e conta de reconhecimento)
    etl_arn = "arn:aws:sts::000000000000:assumed-role/sentinel-etl-pipeline-role/prod-job"
    attacker_dev_arn = "arn:aws:iam::000000000000:user/dev-contractor"
    recon_arn = "arn:aws:iam::000000000000:user/svc-readonly-legacy"

    # 1. Baseline legitimo (dentro da VPC privada 10.0.2.15)
    events.extend(
        [
            make_event(
                event_time=now - timedelta(minutes=12),
                event_source="sts.amazonaws.com",
                event_name="AssumeRole",
                user_arn=etl_arn,
                source_ip="10.0.2.15",
                user_agent="Boto3/1.44 Python/3.12 Linux",
                request_parameters={"roleArn": ROLE_ARN},
            ),
            make_event(
                event_time=now - timedelta(minutes=11),
                event_source="secretsmanager.amazonaws.com",
                event_name="GetSecretValue",
                user_arn=etl_arn,
                source_ip="10.0.2.15",
                user_agent="Boto3/1.44 Python/3.12 Linux",
                request_parameters={"secretId": SECRET_NAME},
            ),
            make_event(
                event_time=now - timedelta(minutes=10),
                event_source="s3.amazonaws.com",
                event_name="PutObject",
                user_arn=etl_arn,
                source_ip="10.0.2.15",
                user_agent="Boto3/1.44 Python/3.12 Linux",
                request_parameters={
                    "bucketName": BUCKET_NAME,
                    "key": "raw/dt=2026-12-11/baseline.json",
                },
            ),
        ]
    )

    # 2. Cenario de Ataque A: Escalacao de privilegio no IAM
    events.extend(
        [
            make_event(
                event_time=now - timedelta(minutes=8),
                event_source="iam.amazonaws.com",
                event_name="AttachUserPolicy",
                user_arn=attacker_dev_arn,
                source_ip="185.220.101.42",
                user_agent="aws-cli/2.18.0 Linux",
                request_parameters={
                    "userName": "dev-contractor",
                    "policyArn": "arn:aws:iam::aws:policy/AdministratorAccess",
                },
            ),
            make_event(
                event_time=now - timedelta(minutes=7, seconds=40),
                event_source="iam.amazonaws.com",
                event_name="CreateAccessKey",
                user_arn=attacker_dev_arn,
                source_ip="185.220.101.42",
                user_agent="aws-cli/2.18.0 Linux",
                request_parameters={"userName": "admin-infra"},
            ),
        ]
    )

    # 3. Cenario de Ataque B: Enumeracao / Recon com rajada de AccessDenied
    recon_calls = [
        ("secretsmanager.amazonaws.com", "ListSecrets", {}),
        ("secretsmanager.amazonaws.com", "GetSecretValue", {"secretId": "prod/billing/db"}),
        ("iam.amazonaws.com", "ListUsers", {}),
        ("s3.amazonaws.com", "GetBucketPolicy", {"bucketName": BUCKET_NAME}),
        ("kms.amazonaws.com", "ListKeys", {}),
    ]
    for idx, (src, action, params) in enumerate(recon_calls):
        events.append(
            make_event(
                event_time=now - timedelta(minutes=5) + timedelta(seconds=idx * 8),
                event_source=src,
                event_name=action,
                user_arn=recon_arn,
                source_ip="45.155.205.99",
                user_agent="Pacu/1.5 aws-enum",
                request_parameters=params,
                error_code="AccessDenied",
            )
        )

    # 4. Cenario de Ataque C: Token STS do ETL roubado (usado de IP externo) + exfiltracao S3/KMS
    stolen_ip = "91.214.124.77"
    for idx in range(6):
        # Leitura sequencial de objetos na camada curated do Data Lake
        events.append(
            make_event(
                event_time=now - timedelta(minutes=2) + timedelta(seconds=idx * 5),
                event_source="s3.amazonaws.com",
                event_name="GetObject",
                user_arn=etl_arn,
                source_ip=stolen_ip,
                user_agent="aws-cli/2.18.0 kali-linux",
                request_parameters={
                    "bucketName": BUCKET_NAME,
                    "key": f"curated/dt=2026-12-11/part-000{idx}.json",
                },
            )
        )
        # Chamada ao KMS para descriptografar os dados lidos do S3
        events.append(
            make_event(
                event_time=now - timedelta(minutes=2) + timedelta(seconds=idx * 5 + 1),
                event_source="kms.amazonaws.com",
                event_name="Decrypt",
                user_arn=etl_arn,
                source_ip=stolen_ip,
                user_agent="aws-cli/2.18.0 kali-linux",
                request_parameters={"keyId": "alias/sentinel-datalake-pii"},
            )
        )

    # Tentativa destrutiva barrada pela nossa politica IAM (sem s3:DeleteObject)
    events.append(
        make_event(
            event_time=now - timedelta(minutes=1),
            event_source="s3.amazonaws.com",
            event_name="DeleteObject",
            user_arn=etl_arn,
            source_ip=stolen_ip,
            user_agent="aws-cli/2.18.0 kali-linux",
            request_parameters={
                "bucketName": BUCKET_NAME,
                "key": "curated/dt=2026-12-11/part-0000.json",
            },
            error_code="AccessDenied",
        )
    )
    return events


def main() -> None:
    """Gera os eventos simulados, arquiva no S3 (SSE-KMS) e grava no PostgreSQL."""
    aws_kwargs, db_cfg = get_aws_and_db_cfg()
    s3 = boto3.client("s3", **aws_kwargs)
    events = build_attack_dataset()

    # Arquiva o lote bruto no Data Lake S3 (SSE-KMS)
    date_part = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    s3_key = f"raw/cloudtrail/dt={date_part}/sim-{uuid.uuid4().hex[:8]}.json"
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=s3_key,
        Body=json.dumps({"Records": events}, indent=2).encode("utf-8"),
        ContentType="application/json",
        ServerSideEncryption="aws:kms",
    )
    print(f"[S3/KMS] Lote CloudTrail arquivado em s3://{BUCKET_NAME}/{s3_key}")

    # Carrega eventos estruturados na tabela de auditoria do PostgreSQL
    with psycopg.connect(
        host=db_cfg["host"],
        port=db_cfg["port"],
        dbname=db_cfg["dbname"],
        user=db_cfg["username"],
        password=db_cfg["password"],
    ) as conn:
        with conn.cursor() as cur:
            for ev in events:
                # Insere cada evento com tratamento de idempotência pelo event_id
                cur.execute(
                    """
                    INSERT INTO security.cloudtrail_events (
                        event_id, event_time, event_source, event_name,
                        user_identity_arn, source_ip, user_agent,
                        error_code, request_parameters, raw_event
                    )
                    VALUES (%s, %s, %s, %s, %s, %s::inet, %s, %s, %s::jsonb, %s::jsonb)
                    ON CONFLICT (event_id) DO NOTHING
                    """,
                    (
                        ev["eventID"],
                        ev["eventTime"],
                        ev["eventSource"],
                        ev["eventName"],
                        ev["userIdentity"]["arn"],
                        ev["sourceIPAddress"],
                        ev["userAgent"],
                        ev["errorCode"],
                        json.dumps(ev["requestParameters"]),
                        json.dumps(ev),
                    ),
                )
        conn.commit()

    print(f"[POSTGRES] {len(events)} eventos CloudTrail inseridos em security.cloudtrail_events.")


if __name__ == "__main__":
    main()
