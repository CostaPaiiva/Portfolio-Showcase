import os
from decimal import Decimal

import pytest

# Variáveis dummy apenas para permitir o import da função pura aggregate_windows no CI
os.environ.setdefault("MINIO_APP_USER", "test_user")
os.environ.setdefault("MINIO_APP_PASSWORD", "test_pass")
os.environ.setdefault("POSTGRES_CONSUMER_PASSWORD", "test_pass")

from src.consumer import aggregate_windows  # noqa: E402
from src.contracts import (  # noqa: E402
    MAX_PAYLOAD_BYTES,
    DataContractError,
    parse_and_validate_trade,
)


def test_valid_trade_passes_contract():
    """Verifica se um trade válido é aceito, normalizado (maiúsculas) e tem o notional calculado."""
    raw = (
        b'{"e":"trade","s":"btcusdt","t":101,"p":"50000.50",'
        b'"q":"0.10","T":1733000005000,"m":false}'
    )
    trade = parse_and_validate_trade(raw)
    assert trade.symbol == "BTCUSDT"
    assert trade.price == Decimal("50000.50")
    assert trade.notional_value == Decimal("5000.0500")


def test_negative_price_is_blocked():
    """Garante que trades com preço negativo sejam bloqueados pelo contrato de dados."""
    raw = b'{"e":"trade","s":"BTCUSDT","t":102,"p":"-10","q":"0.1","T":1733000005000,"m":false}'
    with pytest.raises(DataContractError, match="Violação de contrato"):
        parse_and_validate_trade(raw)


def test_symbol_outside_whitelist_is_blocked():
    """Garante que símbolos fora da whitelist (ALLOWED_SYMBOLS) sejam rejeitados."""
    raw = b'{"e":"trade","s":"SCAMCOIN","t":103,"p":"1.5","q":"10","T":1733000005000,"m":true}'
    with pytest.raises(DataContractError, match="whitelist"):
        parse_and_validate_trade(raw)


def test_oversized_payload_is_blocked():
    """Garante que payloads maiores que MAX_PAYLOAD_BYTES (4096 bytes) sejam bloqueados."""
    huge_payload = b"A" * (MAX_PAYLOAD_BYTES + 1)
    with pytest.raises(DataContractError, match="limite de segurança"):
        parse_and_validate_trade(huge_payload)


def test_malformed_json_is_blocked():
    """Garante que JSONs malformados lancem DataContractError em vez de quebrar o consumer."""
    with pytest.raises(DataContractError, match="JSON inválido"):
        parse_and_validate_trade(b"{broken-json")


def test_aggregate_windows_calculates_ohlcv_and_vwap():
    """Valida o cálculo de OHLCV, volume total e VWAP mesmo com trades recebidos fora de ordem."""
    t1 = parse_and_validate_trade(
        b'{"e":"trade","s":"ETHUSDT","t":1,"p":"100.00","q":"2.0","T":1733000001000,"m":false}'
    )
    t2 = parse_and_validate_trade(
        b'{"e":"trade","s":"ETHUSDT","t":2,"p":"120.00","q":"1.0","T":1733000010000,"m":false}'
    )
    t3 = parse_and_validate_trade(
        b'{"e":"trade","s":"ETHUSDT","t":3,"p":"110.00","q":"1.0","T":1733000020000,"m":true}'
    )

    rows = aggregate_windows([t3, t1, t2])  # fora de ordem propositalmente
    assert len(rows) == 1

    symbol, _window, open_p, high_p, low_p, close_p, total_vol, vwap, count = rows[0]
    assert symbol == "ETHUSDT"
    assert open_p == Decimal("100.00")
    assert high_p == Decimal("120.00")
    assert low_p == Decimal("100.00")
    assert close_p == Decimal("110.00")
    assert total_vol == Decimal("4.0")
    # VWAP = (100*2 + 120*1 + 110*1) / 4 = 430 / 4 = 107.50
    assert vwap == Decimal("107.50")
    assert count == 3
