#!/bin/bash
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE SCHEMA IF NOT EXISTS analytics;
    CREATE SCHEMA IF NOT EXISTS quarantine;

    CREATE TABLE IF NOT EXISTS analytics.trades_1m (
        symbol VARCHAR(20) NOT NULL,
        window_start TIMESTAMPTZ NOT NULL,
        open_price NUMERIC(18, 8) NOT NULL,
        high_price NUMERIC(18, 8) NOT NULL,
        low_price NUMERIC(18, 8) NOT NULL,
        close_price NUMERIC(18, 8) NOT NULL,
        total_volume NUMERIC(18, 8) NOT NULL,
        vwap NUMERIC(18, 8) NOT NULL,
        trade_count INTEGER NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (symbol, window_start)
    );

    CREATE TABLE IF NOT EXISTS quarantine.invalid_trades (
        id BIGSERIAL PRIMARY KEY,
        raw_payload TEXT NOT NULL,
        error_reason TEXT NOT NULL,
        ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Hardening: impede criaÃ§Ã£o livre de objetos no schema public
    REVOKE CREATE ON SCHEMA public FROM PUBLIC;

    -- Conta do Consumer: escrita controlada, sem permissÃ£o de DELETE ou DROP
    CREATE ROLE svc_consumer WITH LOGIN PASSWORD '${POSTGRES_CONSUMER_PASSWORD}';
    GRANT USAGE ON SCHEMA analytics, quarantine TO svc_consumer;
    GRANT SELECT, INSERT, UPDATE ON TABLE analytics.trades_1m TO svc_consumer;
    GRANT INSERT ON TABLE quarantine.invalid_trades TO svc_consumer;
    GRANT USAGE, SELECT ON SEQUENCE quarantine.invalid_trades_id_seq TO svc_consumer;

    -- Conta somente leitura para BI / Analistas (sem acesso Ã  quarentena)
    CREATE ROLE svc_readonly WITH LOGIN PASSWORD '${POSTGRES_READONLY_PASSWORD}';
    GRANT USAGE ON SCHEMA analytics TO svc_readonly;
    GRANT SELECT ON TABLE analytics.trades_1m TO svc_readonly;
EOSQL
