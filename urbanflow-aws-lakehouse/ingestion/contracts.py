"""Contratos de dados estritos (Pydantic v2) para a fronteira de ingestao Bronze."""

# Permite usar anotações de tipo modernas (ex: dict[str, Any] e A | B)
from __future__ import annotations

# Importa os tipos date (data) e datetime (data e hora) da biblioteca padrão
from datetime import date, datetime
# Importa Any (qualquer tipo) e Literal (valores exatos permitidos)
from typing import Any, Literal

# Importa BaseModel (classe base), ConfigDict (configurações) e Field (regras de validação) do Pydantic v2
from pydantic import BaseModel, ConfigDict, Field


# Define a classe base com configurações rígidas de segurança e qualidade de dados
class StrictEventBase(BaseModel):
    """Base defensiva: rejeita campos extras e valores NaN/Inf antes de tocar o Lakehouse."""

    # Configuração global aplicada a todos os modelos que herdarem desta classe
    model_config = ConfigDict(
        # Rejeita qualquer campo que não esteja explicitamente declarado no contrato
        extra="forbid",
        # Remove espaços em branco extras no início e no fim de strings
        str_strip_whitespace=True,
        # Bloqueia valores numéricos inválidos como NaN, Inf ou -Inf
        allow_inf_nan=False,
    )


# Define o contrato de dados para eventos de status das estações Citi Bike NYC
class StationStatusEvent(StrictEventBase):
    """Contrato para eventos de disponibilidade de estacoes Citi Bike NYC (GBFS)."""

    # O tipo do evento deve ser exatamente a string "station_status"
    event_type: Literal["station_status"]
    # ID da estação: aceita apenas letras, números, underscore e hífen (1 a 64 caracteres)
    station_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    # Quantidade de bicicletas comuns disponíveis (inteiro entre 0 e 500)
    num_bikes_available: int = Field(ge=0, le=500)
    # Quantidade de bicicletas elétricas disponíveis (padrão 0, entre 0 e 500)
    num_ebikes_available: int = Field(default=0, ge=0, le=500)
    # Quantidade de docas vazias disponíveis (inteiro entre 0 e 500)
    num_docks_available: int = Field(ge=0, le=500)
    # Indica se a estação está fisicamente instalada
    is_installed: bool
    # Indica se a estação está alugando bicicletas no momento
    is_renting: bool
    # Indica se a estação está aceitando devoluções no momento
    is_returning: bool
    # Timestamp Unix do último reporte da estação (deve ser maior que 2020-01-01 UTC)
    last_reported: int = Field(gt=1577836800)  # Posterior a 2020-01-01 UTC
    # Data de referência da viagem/evento (formato YYYY-MM-DD)
    trip_date: date
    # Data e hora em que o evento foi ingerido no pipeline
    ingested_at: datetime


# Define o contrato de dados para eventos climáticos horários de Nova York
class WeatherEvent(StrictEventBase):
    """Contrato para eventos climaticos horarios de NYC (Open-Meteo)."""

    # O tipo do evento deve ser exatamente a string "weather_hourly"
    event_type: Literal["weather_hourly"]
    # A cidade deve ser exatamente "nyc"
    city: Literal["nyc"]
    # Latitude válida (entre -90.0 e 90.0 graus)
    latitude: float = Field(ge=-90.0, le=90.0)
    # Longitude válida (entre -180.0 e 180.0 graus)
    longitude: float = Field(ge=-180.0, le=180.0)
    # Temperatura em graus Celsius (faixa física esperada de -50 a 60)
    temperature_c: float = Field(ge=-50.0, le=60.0)
    # Precipitação em milímetros (entre 0 e 500)
    precipitation_mm: float = Field(ge=0.0, le=500.0)
    # Velocidade do vento em km/h (entre 0 e 300)
    wind_speed_kmh: float = Field(ge=0.0, le=300.0)
    # Código WMO da condição climática (inteiro entre 0 e 99)
    weather_code: int = Field(ge=0, le=99)
    # Data e hora da medição climática
    observed_at: datetime
    # Data de referência da partição/viagem
    trip_date: date


# Função roteadora que valida um payload JSON de acordo com seu event_type
def validate_event(payload: dict[str, Any]) -> StationStatusEvent | WeatherEvent:
    """Valida e tipa o payload conforme o event_type; levanta ValueError/ValidationError se invalido."""
    # Garante que o dado recebido seja um dicionário Python (objeto JSON)
    if not isinstance(payload, dict):
        # Levanta erro caso não seja um dict
        raise ValueError("Payload deve ser um objeto JSON (dict).")

    # Lê o campo event_type do payload sem quebrar caso não exista
    event_type = payload.get("event_type")
    # Se for evento de estação, valida usando StationStatusEvent
    if event_type == "station_status":
        # Executa validação estrita do Pydantic e retorna o objeto tipado
        return StationStatusEvent.model_validate(payload)
    # Se for evento climático, valida usando WeatherEvent
    if event_type == "weather_hourly":
        # Executa validação estrita do Pydantic e retorna o objeto tipado
        return WeatherEvent.model_validate(payload)

    # Caso o event_type não exista ou seja inválido, levanta erro explicativo
    raise ValueError(f"event_type desconhecido ou ausente: {event_type!r}")
