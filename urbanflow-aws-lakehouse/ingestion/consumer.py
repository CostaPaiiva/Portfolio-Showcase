"""Consumidor Kinesis -> Validacao Pydantic -> S3 Bronze (SSE-KMS) ou SQS DLQ."""

# Permite usar anotações de tipo modernas (ex: dict[str, Any], list[str])
from __future__ import annotations

# Importa hashlib para calcular hash SHA-256 dos payloads enviados para quarentena
import hashlib
# Importa json para decodificar/codificar payloads e gerar arquivos NDJSON
import json
# Importa os para ler variáveis de ambiente
import os
# Importa uuid para gerar identificadores únicos de lote (batch_id)
import uuid
# Importa defaultdict para agrupar eventos automaticamente por (event_type, trip_date)
from collections import defaultdict
# Importa datetime e timezone para timestamps em UTC
from datetime import datetime, timezone
# Importa Any para tipar clientes boto3 e estruturas genéricas
from typing import Any
# Importa urlparse para ajustar o host da URL da fila SQS no Docker/LocalStack
from urllib.parse import urlparse

# Importa ValidationError do Pydantic para capturar falhas de contrato de dados
from pydantic import ValidationError

# Importa os helpers de sessão STS, leitura de segredos e clientes AWS
from ingestion.aws_session import (
    DEFAULT_ENDPOINT,
    create_assumed_role_session,
    fetch_json_secret,
    get_client,
)
# Importa a função que valida os contratos de dados Bronze
from ingestion.contracts import validate_event

# ARN da role IAM assumida pelo consumidor (via env ou fallback LocalStack)
ROLE_ARN = os.getenv(
    "URBANFLOW_INGESTOR_ROLE_ARN",
    "arn:aws:iam::000000000000:role/urbanflow-ingestor-role",
)
# Nome do stream Kinesis de origem
STREAM_NAME = os.getenv("URBANFLOW_KINESIS_STREAM", "urbanflow-events-stream")
# Nome do bucket S3 da camada Bronze de destino
BRONZE_BUCKET = os.getenv("URBANFLOW_BRONZE_BUCKET", "urbanflow-bronze")
# Nome da fila SQS Dead-Letter Queue (DLQ) para quarentena
DLQ_NAME = os.getenv("URBANFLOW_DLQ_NAME", "urbanflow-dlq")
# Nome do segredo no Secrets Manager que guarda o alias da chave KMS
SECRET_NAME = os.getenv("URBANFLOW_CATALOG_SECRET", "urbanflow/lakehouse/catalog-credentials")


# Resolve a URL da fila SQS mantendo o endpoint correto dentro do Docker/LocalStack
def resolve_queue_url(sqs_client: Any, queue_name: str, endpoint_url: str) -> str:
    """Resolve URL da fila SQS mantendo o host do endpoint quando rodando em Docker/LocalStack."""
    # Consulta a URL bruta da fila pelo nome
    raw_url = sqs_client.get_queue_url(QueueName=queue_name)["QueueUrl"]
    # Faz parse da URL para inspecionar o hostname e o caminho (path)
    parsed_raw = urlparse(raw_url)
    # Se o host apontar para localstack/localhost/127.0.0.1, troca pelo endpoint configurado
    if "localstack" in (parsed_raw.hostname or "") or parsed_raw.hostname in {"localhost", "127.0.0.1"}:
        # Concatena o endpoint base (sem barra final) com o path original da fila
        return f"{endpoint_url.rstrip('/')}{parsed_raw.path}"
    # Na AWS real, retorna a URL original sem alterações
    return raw_url


# Envia um registro inválido para a fila SQS DLQ com metadados de auditoria
def send_to_dlq(
    # Cliente boto3 do serviço SQS
    sqs_client: Any,
    # URL da fila DLQ já resolvida
    queue_url: str,
    # Bytes originais do registro rejeitado
    raw_bytes: bytes,
    # ID do shard do Kinesis de onde o registro veio
    shard_id: str,
    # Número de sequência único do registro no shard
    sequence_number: str,
    # Nome da classe da exceção (ex: ValidationError, JSONDecodeError)
    error_type: str,
    # Mensagem detalhada do erro
    error_details: str,
) -> None:
    """Desvia payload invalido para a SQS DLQ com metadados forenses e preview truncado."""
    # Monta o envelope forense com informações para investigação posterior
    envelope = {
        # Momento em que o registro foi colocado em quarentena (UTC)
        "quarantined_at": datetime.now(timezone.utc).isoformat(),
        # Nome do stream de origem
        "source_stream": STREAM_NAME,
        # Shard de origem
        "shard_id": shard_id,
        # Número de sequência no shard
        "sequence_number": sequence_number,
        # Tipo do erro ocorrido
        "error_type": error_type,
        # Detalhe do erro limitado a 500 caracteres
        "error_details": error_details[:500],
        # Hash SHA-256 do payload original para integridade/deduplicação
        "raw_payload_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        # Prévia do payload decodificado em UTF-8 (substituindo bytes inválidos) e truncado em 512 chars
        "raw_payload_preview": raw_bytes.decode("utf-8", errors="replace")[:512],
    }
    # Publica o envelope JSON na fila SQS DLQ
    sqs_client.send_message(QueueUrl=queue_url, MessageBody=json.dumps(envelope))


# Função principal que consome o Kinesis, valida e grava no S3 Bronze ou DLQ
def consume_stream() -> None:
    # Lê o endpoint configurado (LocalStack ou AWS)
    endpoint_url = os.getenv("AWS_ENDPOINT_URL", DEFAULT_ENDPOINT)
    # Assume a role IAM temporária via STS
    session = create_assumed_role_session(
        ROLE_ARN,
        session_name="urbanflow-consumer",
        endpoint_url=endpoint_url,
    )

    # Busca kms_key_alias do Secrets Manager em runtime (zero hardcoding de chave/segredo)
    secret = fetch_json_secret(session, SECRET_NAME, endpoint_url=endpoint_url)
    # Extrai o alias da chave KMS usada para criptografar objetos no S3
    kms_key_alias = secret["kms_key_alias"]

    # Cria o cliente Kinesis usando a sessão temporária
    kinesis = get_client(session, "kinesis", endpoint_url=endpoint_url)
    # Cria o cliente S3 usando a sessão temporária
    s3 = get_client(session, "s3", endpoint_url=endpoint_url)
    # Cria o cliente SQS usando a sessão temporária
    sqs = get_client(session, "sqs", endpoint_url=endpoint_url)
    # Resolve a URL correta da fila DLQ
    dlq_url = resolve_queue_url(sqs, DLQ_NAME, endpoint_url)

    # Lista todos os shards disponíveis no stream Kinesis
    shards = kinesis.list_shards(StreamName=STREAM_NAME).get("Shards", [])
    # Agrupa registros válidos em memória por (event_type, trip_date)
    valid_batches: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    # Contador total de registros lidos do stream
    total_read = 0
    # Contador total de registros que passaram na validação
    total_valid = 0
    # Contador total de registros desviados para a DLQ
    total_quarantined = 0

    # Percorre cada shard do stream
    for shard in shards:
        # Obtém o ID do shard atual
        shard_id = shard["ShardId"]
        # Obtém um iterador começando pelo registro mais antigo (TRIM_HORIZON)
        iterator = kinesis.get_shard_iterator(
            StreamName=STREAM_NAME,
            ShardId=shard_id,
            ShardIteratorType="TRIM_HORIZON",
        )["ShardIterator"]

        # Contador de leituras vazias consecutivas para saber quando parar
        empty_polls = 0
        # Continua lendo enquanto houver iterador válido e menos de 2 leituras vazias seguidas
        while iterator and empty_polls < 2:
            # Busca até 200 registros por chamada
            response = kinesis.get_records(ShardIterator=iterator, Limit=200)
            # Extrai a lista de registros retornados
            records = response.get("Records", [])

            # Se não vieram registros nesta leitura
            if not records:
                # Incrementa o contador de polls vazios
                empty_polls += 1
                # Se já alcançou o fim do shard (0 ms atrás do mais recente), encerra o loop
                if response.get("MillisBehindLatest", 0) == 0:
                    break
            # Se vieram registros, zera o contador de polls vazios
            else:
                empty_polls = 0

            # Processa cada registro retornado do Kinesis
            for rec in records:
                # Incrementa total de registros lidos
                total_read += 1
                # Bytes brutos do evento
                raw_bytes = rec["Data"]
                # Número de sequência único do evento
                seq_num = rec["SequenceNumber"]

                # Tenta decodificar UTF-8, fazer parse do JSON e validar o contrato Pydantic
                try:
                    # Decodifica bytes para string e converte JSON em dict
                    payload = json.loads(raw_bytes.decode("utf-8"))
                    # Valida contra StationStatusEvent ou WeatherEvent
                    validated = validate_event(payload)
                    # Converte o modelo Pydantic em dicionário compatível com JSON
                    clean_dict = validated.model_dump(mode="json")
                    # Chave de particionamento (tipo do evento e data)
                    key = (clean_dict["event_type"], clean_dict["trip_date"])
                    # Adiciona o registro limpo ao lote correspondente
                    valid_batches[key].append(clean_dict)
                    # Incrementa total de registros válidos
                    total_valid += 1
                # Captura erros de encoding, JSON inválido, contrato violado ou valor inválido
                except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
                    # Envia o registro inválido para a fila SQS DLQ
                    send_to_dlq(
                        sqs_client=sqs,
                        queue_url=dlq_url,
                        raw_bytes=raw_bytes,
                        shard_id=shard_id,
                        sequence_number=seq_num,
                        error_type=type(exc).__name__,
                        error_details=str(exc),
                    )
                    # Incrementa total de registros em quarentena
                    total_quarantined += 1

            # Atualiza o iterador para avançar para os próximos registros do shard
            iterator = response.get("NextShardIterator")

    # Lista para registrar os caminhos S3 gravados com sucesso
    written_objects: list[str] = []
    # Timestamp compacto em UTC para compor o nome do arquivo
    batch_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    # Sufixo aleatório curto (8 hex chars) para evitar colisão de nomes
    batch_id = uuid.uuid4().hex[:8]

    # Percorre cada partição (event_type, trip_date) acumulada
    for (event_type, trip_date), rows in valid_batches.items():
        # Serializa os registros no formato NDJSON (um JSON por linha)
        ndjson_body = "\n".join(json.dumps(row) for row in rows) + "\n"
        # Monta o caminho particionado no padrão Hive (trip_date=YYYY-MM-DD)
        object_key = f"raw/{event_type}/trip_date={trip_date}/batch_{batch_ts}_{batch_id}.jsonl"

        # Grava o arquivo no bucket S3 Bronze com criptografia SSE-KMS
        s3.put_object(
            Bucket=BRONZE_BUCKET,
            Key=object_key,
            Body=ndjson_body.encode("utf-8"),
            ContentType="application/x-ndjson",
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=kms_key_alias,
        )
        # Registra o objeto gravado e a quantidade de linhas para o relatório final
        written_objects.append(f"s3://{BRONZE_BUCKET}/{object_key} ({len(rows)} rows)")

    # Imprime resumo estruturado em JSON no stdout
    print(
        json.dumps(
            {
                "stage": "consumer",
                "stream": STREAM_NAME,
                "records_read": total_read,
                "records_valid": total_valid,
                "records_quarantined_dlq": total_quarantined,
                "bronze_objects_written": written_objects,
            },
            indent=2,
        )
    )


# Garante que consume_stream() só rode quando o arquivo for executado diretamente
if __name__ == "__main__":
    consume_stream()
