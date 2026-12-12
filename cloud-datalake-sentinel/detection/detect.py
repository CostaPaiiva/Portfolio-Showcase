import json
import os
import uuid
from typing import Any

import boto3
import psycopg

# Configurações de ambiente para conexão com LocalStack/AWS, IAM Role e Secrets Manager
ENDPOINT_URL = os.getenv("AWS_ENDPOINT_URL", "http://127.0.0.1:4567")
AWS_REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
ROLE_ARN = os.getenv(
    "ETL_ROLE_ARN",
    "arn:aws:iam::000000000000:role/sentinel-etl-pipeline-role",
)
SECRET_NAME = os.getenv("POSTGRES_SECRET_NAME", "sentinel/postgres/etl")

# Catálogo de regras de detecção SIEM executadas sobre as tabelas de auditoria do PostgreSQL
DETECTION_RULES: list[dict[str, str]] = [
    {
        "id": "RULE-001",
        "severity": "CRITICAL",
        "name": "Tentativa de Escalacao de Privilegio no IAM",
        "sql": """
            SELECT
                user_identity_arn,
                host(source_ip) AS ip_origem,
                event_name,
                COALESCE(
                    request_parameters ->> 'policyArn',
                    'target_user=' || (request_parameters ->> 'userName')
                ) AS detalhe,
                event_time
            FROM security.cloudtrail_events
            WHERE event_name IN (
                'AttachUserPolicy', 'PutUserPolicy',
                'CreatePolicyVersion', 'CreateAccessKey'
            )
            ORDER BY event_time DESC;
        """,
    },
    {
        "id": "RULE-002",
        "severity": "HIGH",
        "name": "Uso de Credencial STS Interna Fora da VPC (10.0.0.0/16)",
        "sql": """
            SELECT
                user_identity_arn,
                host(source_ip) AS ip_externo,
                COUNT(*) AS total_chamadas,
                COUNT(*) FILTER (WHERE event_name = 'GetObject') AS leituras_s3,
                COUNT(*) FILTER (WHERE event_name = 'Decrypt') AS chamadas_kms,
                COUNT(*) FILTER (WHERE event_name = 'DeleteObject') AS tentativas_delete
            FROM security.cloudtrail_events
            WHERE user_identity_arn LIKE '%:assumed-role/sentinel-etl-pipeline-role/%'
              AND NOT (source_ip <<= inet '10.0.0.0/16')
            GROUP BY user_identity_arn, host(source_ip);
        """,
    },
    {
        "id": "RULE-003",
        "severity": "HIGH",
        "name": "Rajada de AccessDenied (Reconhecimento / Enumeracao)",
        "sql": """
            SELECT
                user_identity_arn,
                host(source_ip) AS ip_origem,
                COUNT(*) AS erros_acesso_negado,
                STRING_AGG(DISTINCT event_name, ', ' ORDER BY event_name) AS acoes_tentadas
            FROM security.cloudtrail_events
            WHERE error_code IN ('AccessDenied', 'UnauthorizedOperation')
              AND event_time >= NOW() - INTERVAL '1 hour'
            GROUP BY user_identity_arn, host(source_ip)
            HAVING COUNT(*) >= 3
            ORDER BY erros_acesso_negado DESC;
        """,
    },
    {
        "id": "RULE-004",
        "severity": "MEDIUM",
        "name": "Correlacao de Ameaças Bloqueadas na Ingestao (Quarentena)",
        "sql": """
            SELECT
                threat_category,
                source_system,
                COUNT(*) AS total_bloqueios,
                MAX(rejected_at) AS ultimo_evento
            FROM quarantine.rejected_events
            GROUP BY threat_category, source_system
            ORDER BY total_bloqueios DESC;
        """,
    },
]


def get_db_cfg() -> dict[str, Any]:
    """Assume a IAM Role e recupera as credenciais do PostgreSQL no Secrets Manager."""
    # Cria cliente STS para assumir a role do pipeline
    sts = boto3.client(
        "sts",
        endpoint_url=ENDPOINT_URL,
        region_name=AWS_REGION,
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    )
    # Obtém credenciais temporárias válidas por 15 minutos
    creds = sts.assume_role(
        RoleArn=ROLE_ARN,
        RoleSessionName=f"sentinel-detect-{uuid.uuid4().hex[:8]}",
        DurationSeconds=900,
    )["Credentials"]

    # Consulta o segredo do banco usando as credenciais temporárias
    sm = boto3.client(
        "secretsmanager",
        endpoint_url=ENDPOINT_URL,
        region_name=AWS_REGION,
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )
    return json.loads(sm.get_secret_value(SecretId=SECRET_NAME)["SecretString"])


def run_detections() -> None:
    """Executa todas as regras de detecção no PostgreSQL sob role somente leitura."""
    db_cfg = get_db_cfg()
    total_alerts = 0

    with psycopg.connect(
        host=db_cfg["host"],
        port=db_cfg["port"],
        dbname=db_cfg["dbname"],
        user=db_cfg["username"],
        password=db_cfg["password"],
    ) as conn:
        with conn.cursor() as cur:
            # Reduz privilegios da sessao para a role somente leitura antes das consultas
            cur.execute("SET ROLE sentinel_analyst_ro;")
            cur.execute("SELECT current_user;")
            active_role = cur.fetchone()[0]
            print(f"[SIEM/POSTGRES] Motor de deteccao ativo sob role read-only: {active_role}\n")

            # Itera sobre cada regra SIEM, executa a query e exibe os achados em JSON
            for rule in DETECTION_RULES:
                cur.execute(rule["sql"])
                rows = cur.fetchall()
                cols = [desc[0] for desc in cur.description]

                status = "ALERTA DISPARADO" if rows else "OK (sem ocorrencias)"
                print(f"[{rule['severity']}] {rule['id']} - {rule['name']} => {status}")

                for row in rows:
                    total_alerts += 1
                    record = dict(zip(cols, row))
                    print("   ->", json.dumps(record, default=str))
                print()

    print(f"[RESUMO SIEM] Total de achados de seguranca detectados: {total_alerts}")


if __name__ == "__main__":
    run_detections()
