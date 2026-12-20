"""Produtor de ingestao: coleta Citi Bike NYC (GBFS) + Open-Meteo e envia ao Kinesis via STS."""

# Permite usar anotações de tipo modernas (ex: list[dict[str, Any]])
from __future__ import annotations

# Importa argparse para ler argumentos passados pela linha de comando
import argparse
# Importa json para serializar dicionários Python em texto JSON
import json
# Importa os para ler variáveis de ambiente
import os
# Importa datetime e timezone para gerar timestamps em UTC
from datetime import datetime, timezone
# Importa Any para tipar objetos genéricos (como clientes boto3)
from typing import Any

# Importa requests para fazer chamadas HTTP às APIs externas
import requests

# Importa os helpers de sessão temporária STS e criação de clientes AWS
from ingestion.aws_session import create_assumed_role_session, get_client

# URL pública do feed GBFS de status das estações Citi Bike NYC
CITIBIKE_STATUS_URL = "https://gbfs.citibikenyc.com/gbfs/en/station_status.json"
# URL pública da API Open-Meteo para clima atual em Nova York (sem necessidade de API key)
OPEN_METEO_NYC_URL = (
    # Endpoint base de previsão/condições atuais
    "https://api.open-meteo.com/v1/forecast"
    # Coordenadas de Nova York (latitude e longitude)
    "?latitude=40.7128&longitude=-74.0060"
    # Campos climáticos atuais solicitados
    "&current=temperature_2m,precipitation,wind_speed_10m,weather_code"
    # Define o fuso horário da resposta como UTC
    "&timezone=UTC"
)

# ARN da role IAM de ingestão (lido do ambiente ou fallback para LocalStack)
ROLE_ARN = os.getenv(
    "URBANFLOW_INGESTOR_ROLE_ARN",
    "arn:aws:iam::000000000000:role/urbanflow-ingestor-role",
)
# Nome do stream Kinesis de destino
STREAM_NAME = os.getenv("URBANFLOW_KINESIS_STREAM", "urbanflow-events-stream")
# Cabeçalho HTTP User-Agent identificador do pipeline
HTTP_HEADERS = {"User-Agent": "urbanflow-aws-lakehouse/1.0"}


# Função que coleta o snapshot atual das estações Citi Bike NYC
def fetch_citibike_events(max_stations: int) -> list[dict[str, Any]]:
    """Coleta snapshot real de estacoes Citi Bike NYC (GBFS)."""
    # Faz requisição GET com cabeçalho e timeout de 20 segundos
    resp = requests.get(CITIBIKE_STATUS_URL, headers=HTTP_HEADERS, timeout=20)
    # Lança exceção caso a resposta HTTP indique erro (4xx/5xx)
    resp.raise_for_status()
    # Extrai a lista de estações e limita à quantidade definida em max_stations
    stations = resp.json().get("data", {}).get("stations", [])[:max_stations]

    # Captura o horário atual em UTC
    now = datetime.now(timezone.utc)
    # Formata apenas a data (YYYY-MM-DD) para particionamento
    trip_date = now.date().isoformat()
    # Formata data e hora completas em ISO 8601
    ingested_at = now.isoformat()

    # Inicializa a lista de eventos normalizados
    events: list[dict[str, Any]] = []
    # Percorre cada estação retornada pela API
    for st in stations:
        # Monta o evento no formato esperado pelo contrato StationStatusEvent
        events.append(
            {
                # Tipo fixo do evento
                "event_type": "station_status",
                # ID da estação convertido para string
                "station_id": str(st.get("station_id", "")),
                # Quantidade de bikes comuns disponíveis
                "num_bikes_available": st.get("num_bikes_available", 0),
                # Quantidade de e-bikes disponíveis
                "num_ebikes_available": st.get("num_ebikes_available", 0),
                # Quantidade de docas vazias disponíveis
                "num_docks_available": st.get("num_docks_available", 0),
                # Flag booleana se a estação está instalada
                "is_installed": bool(st.get("is_installed", 0)),
                # Flag booleana se está alugando bikes
                "is_renting": bool(st.get("is_renting", 0)),
                # Flag booleana se está recebendo devoluções
                "is_returning": bool(st.get("is_returning", 0)),
                # Timestamp Unix do último reporte
                "last_reported": int(st.get("last_reported", 0)),
                # Data de referência do evento
                "trip_date": trip_date,
                # Momento exato da ingestão
                "ingested_at": ingested_at,
            }
        )
    # Retorna todos os eventos coletados
    return events


# Função que coleta a condição climática atual de Nova York
def fetch_weather_event() -> dict[str, Any]:
    """Coleta condicao climatica atual de NYC via Open-Meteo (sem API key)."""
    # Faz requisição GET à API Open-Meteo com timeout de 20 segundos
    resp = requests.get(OPEN_METEO_NYC_URL, headers=HTTP_HEADERS, timeout=20)
    # Lança exceção caso a resposta HTTP indique erro
    resp.raise_for_status()
    # Converte o corpo da resposta JSON em dicionário
    body = resp.json()
    # Extrai o bloco "current" com as medições atuais
    current = body["current"]

    # Obtém o texto de data/hora da medição
    raw_time = current["time"]
    # Converte para datetime garantindo timezone UTC
    observed_dt = datetime.fromisoformat(raw_time).replace(tzinfo=timezone.utc)

    # Retorna o evento no formato esperado pelo contrato WeatherEvent
    return {
        # Tipo fixo do evento
        "event_type": "weather_hourly",
        # Cidade fixa
        "city": "nyc",
        # Latitude em float
        "latitude": float(body["latitude"]),
        # Longitude em float
        "longitude": float(body["longitude"]),
        # Temperatura em graus Celsius
        "temperature_c": float(current["temperature_2m"]),
        # Precipitação em milímetros
        "precipitation_mm": float(current["precipitation"]),
        # Velocidade do vento em km/h
        "wind_speed_kmh": float(current["wind_speed_10m"]),
        # Código meteorológico WMO inteiro
        "weather_code": int(current["weather_code"]),
        # Timestamp ISO da observação climática
        "observed_at": observed_dt.isoformat(),
        # Data de referência da partição
        "trip_date": observed_dt.date().isoformat(),
    }


# Função que gera 3 registros inválidos/maliciosos para testar a fila DLQ
def build_poison_records() -> list[tuple[str, bytes]]:
    """Gera payloads invalidos/maliciosos controlados para validar a quarentena DLQ."""
    # Captura horário atual em UTC
    now = datetime.now(timezone.utc)
    # Data de hoje em formato ISO
    today = now.date().isoformat()

    # Evento malicioso simulando tentativa de SQL Injection no station_id
    sqli_event = {
        "event_type": "station_status",
        "station_id": "101; DROP TABLE gold.daily_mobility;--",
        "num_bikes_available": 5,
        "num_ebikes_available": 1,
        "num_docks_available": 10,
        "is_installed": True,
        "is_renting": True,
        "is_returning": True,
        "last_reported": int(now.timestamp()),
        "trip_date": today,
        "ingested_at": now.isoformat(),
    }
    # Evento inválido simulando temperatura absurda e campo extra (schema drift)
    schema_drift_event = {
        "event_type": "weather_hourly",
        "city": "nyc",
        "latitude": 40.71,
        "longitude": -74.00,
        "temperature_c": 999.9,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 12.0,
        "weather_code": 1,
        "observed_at": now.isoformat(),
        "trip_date": today,
        "unexpected_extra_field": "schema-drift-attempt",
    }
    # Retorna tuplas (PartitionKey, bytes) incluindo um JSON corrompido
    return [
        # Registro com SQL Injection
        ("poison-sqli", json.dumps(sqli_event).encode("utf-8")),
        # Registro com schema drift e valor fora do limite físico
        ("poison-drift", json.dumps(schema_drift_event).encode("utf-8")),
        # Registro com JSON malformado (sem chave de fechamento)
        ("poison-corrupt", b"{malformed_json_payload_without_closing_brace"),
    ]


# Função que publica uma lista de registros (PartitionKey, bytes) no Kinesis em lotes
def publish_records(kinesis_client: Any, records: list[tuple[str, bytes]]) -> dict[str, int]:
    """Envia registros em lotes ao Kinesis Data Streams."""
    # Contador de registros enviados com sucesso
    sent = 0
    # Contador de registros que falharam no envio
    failed = 0

    # Divide o envio em lotes de até 100 registros por chamada
    for i in range(0, len(records), 100):
        # Fatiamento do lote atual
        chunk = records[i : i + 100]
        # Chama put_records no Kinesis com o nome do stream e a lista formatada
        response = kinesis_client.put_records(
            # Nome do stream de destino
            StreamName=STREAM_NAME,
            # Converte cada tupla em {"PartitionKey": ..., "Data": ...}
            Records=[{"PartitionKey": pk, "Data": data} for pk, data in chunk],
        )
        # Lê quantos registros falharam dentro deste lote
        failed_in_chunk = response.get("FailedRecordCount", 0)
        # Soma ao total de falhas
        failed += failed_in_chunk
        # Soma ao total de sucessos
        sent += len(chunk) - failed_in_chunk

    # Retorna resumo estatístico do envio
    return {"sent": sent, "failed": failed}


# Função principal executada ao rodar o script/módulo
def main() -> None:
    # Cria parser de argumentos de linha de comando
    parser = argparse.ArgumentParser(description="Produtor UrbanFlow -> AWS Kinesis")
    # Argumento opcional para limitar quantas estações Citi Bike coletar (padrão: 30)
    parser.add_argument("--max-stations", type=int, default=30, help="Limite de estacoes Citi Bike")
    # Flag opcional para injetar os 3 payloads maliciosos/corrompidos de teste
    parser.add_argument(
        "--inject-poison",
        action="store_true",
        help="Injeta 3 payloads maliciosos/corrompidos para testar a SQS DLQ",
    )
    # Interpreta os argumentos recebidos
    args = parser.parse_args()

    # Assume a IAM Role temporária via STS
    session = create_assumed_role_session(ROLE_ARN, session_name="urbanflow-producer")
    # Cria o cliente do serviço AWS Kinesis usando a sessão temporária
    kinesis = get_client(session, "kinesis")

    # Coleta eventos das estações Citi Bike
    station_events = fetch_citibike_events(args.max_stations)
    # Coleta o evento climático atual de NYC
    weather_event = fetch_weather_event()

    # Converte eventos de estação em tuplas (partition_key, bytes_json)
    records: list[tuple[str, bytes]] = [
        (ev["station_id"] or "unknown", json.dumps(ev).encode("utf-8")) for ev in station_events
    ]
    # Adiciona o evento climático usando a cidade ("nyc") como partition key
    records.append((weather_event["city"], json.dumps(weather_event).encode("utf-8")))

    # Inicializa contador de registros poison injetados
    poison_count = 0
    # Se a flag --inject-poison foi passada, adiciona os 3 registros inválidos
    if args.inject_poison:
        # Gera os registros maliciosos/corrompidos
        poison_records = build_poison_records()
        # Acrescenta na lista que será enviada ao Kinesis
        records.extend(poison_records)
        # Atualiza o contador
        poison_count = len(poison_records)

    # Publica todos os registros no Kinesis Data Streams
    stats = publish_records(kinesis, records)
    # Imprime resumo estruturado em JSON no stdout
    print(
        json.dumps(
            {
                "stage": "producer",
                "stream": STREAM_NAME,
                "citibike_collected": len(station_events),
                "weather_collected": 1,
                "poison_injected": poison_count,
                "kinesis_sent": stats["sent"],
                "kinesis_failed": stats["failed"],
            },
            indent=2,
        )
    )


# Garante que main() só execute quando o arquivo for rodado diretamente (python -m ingestion.producer)
if __name__ == "__main__":
    main()
