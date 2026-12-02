# Importa biblioteca para converter strings/bytes JSON em objetos Python
import json
# Importa classes para trabalhar com data/hora e fuso horário UTC
from datetime import datetime, timezone
# Importa Decimal para cálculos financeiros exatos (sem erros de ponto flutuante)
from decimal import Decimal

# Importa componentes do Pydantic para validação rigorosa de dados (Data Contract)
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

# Limite máximo permitido para o tamanho de cada mensagem (4 KB) contra payloads maliciosos
MAX_PAYLOAD_BYTES = 4096
# Lista branca (whitelist) dos únicos símbolos de criptomoedas aceitos pelo pipeline
ALLOWED_SYMBOLS = {"BTCUSDT", "ETHUSDT", "SOLUSDT"}


# Exceção personalizada lançada quando um evento viola o contrato de dados ou segurança
class DataContractError(Exception):
    """Lançada quando um evento viola o Data Contract ou regras de segurança."""


# Modelo Pydantic que define o contrato de dados (schema) de um evento de trade da Binance
class TradeEvent(BaseModel):
    # Permite preencher campos tanto pelo nome Python quanto pelo alias da Binance e ignora campos extras
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    # Tipo do evento (campo "e" no JSON da Binance)
    event_type: str = Field(alias="e")
    # Símbolo do par negociado, ex: BTCUSDT (campo "s")
    symbol: str = Field(alias="s")
    # ID único do trade, obrigatório ser maior que 0 (campo "t")
    trade_id: int = Field(alias="t", gt=0)
    # Preço unitário do trade em Decimal, obrigatório ser maior que 0 (campo "p")
    price: Decimal = Field(alias="p", gt=0)
    # Quantidade negociada em Decimal, obrigatória ser maior que 0 (campo "q")
    quantity: Decimal = Field(alias="q", gt=0)
    # Timestamp do trade em milissegundos, obrigatório ser maior que 0 (campo "T")
    trade_time_ms: int = Field(alias="T", gt=0)
    # Indica se o comprador foi o formador de mercado (maker) (campo "m")
    is_buyer_maker: bool = Field(alias="m")
    # Timestamp opcional de quando o producer ingeriu o evento em UTC
    ingested_at_utc: datetime | None = None

    # Validador que garante que o evento recebido é exclusivamente do tipo "trade"
    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        if value != "trade":
            raise ValueError(f"Tipo de evento não suportado: {value}")
        return value

    # Validador que normaliza o símbolo (maiúsculo/sem espaços) e verifica se está na whitelist
    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in ALLOWED_SYMBOLS:
            raise ValueError(f"Símbolo fora da whitelist: {normalized}")
        return normalized

    # Propriedade calculada que converte o timestamp em milissegundos para datetime UTC
    @property
    def trade_timestamp(self) -> datetime:
        return datetime.fromtimestamp(self.trade_time_ms / 1000, tz=timezone.utc)

    # Propriedade calculada que retorna o valor financeiro total do trade (preço x quantidade)
    @property
    def notional_value(self) -> Decimal:
        return self.price * self.quantity


# Função principal que valida tamanho, formato JSON e contrato de dados de um trade bruto
def parse_and_validate_trade(raw_bytes: bytes) -> TradeEvent:
    """Valida tamanho, formato JSON e contrato de dados de um trade."""
    # Rejeita payloads vazios
    if not raw_bytes:
        raise DataContractError("Payload vazio")

    # Rejeita payloads maiores que 4096 bytes para evitar ataques ou dados corrompidos
    if len(raw_bytes) > MAX_PAYLOAD_BYTES:
        raise DataContractError(
            f"Payload excede limite de segurança ({len(raw_bytes)} > {MAX_PAYLOAD_BYTES} bytes)"
        )

    # Tenta decodificar os bytes em UTF-8 e fazer o parse do JSON
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataContractError(f"JSON inválido: {exc}") from exc

    # Garante que o JSON raiz seja um objeto (dicionário), e não lista/número/texto
    if not isinstance(data, dict):
        raise DataContractError("Payload JSON precisa ser um objeto")

    # Valida o dicionário contra o modelo TradeEvent e retorna o objeto tipado
    try:
        return TradeEvent.model_validate(data)
    except ValidationError as exc:
        # Formata os erros de validação do Pydantic em uma mensagem única e legível
        errors = "; ".join(f"{err['loc']}: {err['msg']}" for err in exc.errors())
        raise DataContractError(f"Violação de contrato: {errors}") from exc
