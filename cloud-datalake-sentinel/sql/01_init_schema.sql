-- ============================================================================
-- cloud-datalake-sentinel | Modelagem SQL (Engenharia de Dados + Seguranca)
-- ============================================================================

-- 1. Separacao logica por dominio (camadas do Data Lake / SIEM)
-- Cria os schemas para isolar dados analiticos, eventos rejeitados e logs de seguranca
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS quarantine;
CREATE SCHEMA IF NOT EXISTS security;

-- 2. Camada Curated (dados validos prontos para consumo analitico)
-- Armazena eventos de mercado ja validados, com restricoes de integridade (CHECK)
CREATE TABLE IF NOT EXISTS analytics.market_events (
    event_id         VARCHAR(64) PRIMARY KEY,                         -- Identificador unico do evento
    source_system    VARCHAR(50) NOT NULL,                            -- Sistema de origem do dado
    asset_symbol     VARCHAR(20) NOT NULL,                            -- Simbolo do ativo financeiro (ex: BTC, AAPL)
    price_usd        NUMERIC(18, 6) NOT NULL CHECK (price_usd > 0),   -- Preco em USD (deve ser positivo)
    volume_24h       NUMERIC(20, 4) NOT NULL CHECK (volume_24h >= 0), -- Volume negociado em 24h (nao negativo)
    event_timestamp  TIMESTAMPTZ NOT NULL,                            -- Data/hora em que o evento ocorreu
    s3_raw_key       TEXT NOT NULL,                                   -- Caminho do arquivo bruto no S3 (rastreabilidade)
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()               -- Data/hora da ingestao no banco
);

-- Indice composto para acelerar consultas por ativo ordenadas do evento mais recente ao mais antigo
CREATE INDEX IF NOT EXISTS idx_market_events_symbol_time
    ON analytics.market_events (asset_symbol, event_timestamp DESC);

-- 3. Camada de Quarentena / Dead-Letter (payloads invalidos ou maliciosos)
-- Isola registros que falharam na validacao de schema ou apresentaram comportamento suspeito
CREATE TABLE IF NOT EXISTS quarantine.rejected_events (
    id                 BIGSERIAL PRIMARY KEY,                                   -- ID sequencial interno da quarentena
    source_system      VARCHAR(50) NOT NULL,                                    -- Sistema de origem do payload rejeitado
    threat_category    VARCHAR(50) NOT NULL DEFAULT 'SCHEMA_VIOLATION',         -- Categoria da falha ou ameaca detectada
    rejection_reason   TEXT NOT NULL,                                           -- Motivo detalhado da rejeicao
    raw_payload        JSONB NOT NULL,                                          -- Payload original completo em JSONB para pericia
    s3_quarantine_key  TEXT,                                                    -- Caminho opcional do payload isolado no S3
    rejected_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()                       -- Data/hora em que foi colocado em quarentena
);

-- Indice para filtrar rapidamente incidentes por categoria de ameaca e data
CREATE INDEX IF NOT EXISTS idx_quarantine_threat_time
    ON quarantine.rejected_events (threat_category, rejected_at DESC);

-- 4. Camada de Auditoria e Detection Engineering (schema compativel com AWS CloudTrail)
-- Registra chamadas de API e eventos de infraestrutura para deteccao de ameacas e auditoria
CREATE TABLE IF NOT EXISTS security.cloudtrail_events (
    event_id            VARCHAR(64) PRIMARY KEY,            -- ID unico do evento no CloudTrail
    event_time          TIMESTAMPTZ NOT NULL,               -- Data/hora da acao registrada
    event_source        VARCHAR(100) NOT NULL,              -- Servico AWS acionado (ex: s3.amazonaws.com)
    event_name          VARCHAR(100) NOT NULL,              -- Nome da operacao/API (ex: GetObject, ConsoleLogin)
    user_identity_arn   TEXT NOT NULL,                      -- ARN da identidade (usuario/role) que executou a acao
    source_ip           INET NOT NULL,                      -- Endereco IP de origem da requisicao
    user_agent          TEXT,                               -- Cliente/navegador/SDK utilizado
    error_code          VARCHAR(100),                       -- Codigo de erro, caso a chamada tenha falhado (ex: AccessDenied)
    request_parameters  JSONB,                              -- Parametros enviados na requisicao
    raw_event           JSONB NOT NULL,                     -- Evento completo bruto em JSONB
    loaded_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()  -- Data/hora da carga na tabela
);

-- Indice para buscar rapidamente por tipo de operacao e ordem cronologica
CREATE INDEX IF NOT EXISTS idx_cloudtrail_name_time
    ON security.cloudtrail_events (event_name, event_time DESC);

-- Indice parcial: indexa apenas eventos com erro, otimizando alertas de falha/acesso negado
CREATE INDEX IF NOT EXISTS idx_cloudtrail_error_only
    ON security.cloudtrail_events (error_code)
    WHERE error_code IS NOT NULL;

-- Indice GIN para consultas flexiveis dentro do JSON bruto (raw_event)
CREATE INDEX IF NOT EXISTS idx_cloudtrail_raw_gin
    ON security.cloudtrail_events USING GIN (raw_event);

-- 5. Menor privilegio no banco: Role somente leitura para analistas e scripts de deteccao
-- Cria a role 'sentinel_analyst_ro' sem permissao de login direto caso ainda nao exista
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_analyst_ro') THEN
        CREATE ROLE sentinel_analyst_ro NOLOGIN;
    END IF;
END $$;

-- Concede acesso de uso nos tres schemas e permissao apenas de leitura (SELECT) nas tabelas atuais
GRANT USAGE ON SCHEMA analytics, quarantine, security TO sentinel_analyst_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics, quarantine, security TO sentinel_analyst_ro;

-- Garante que futuras tabelas criadas nesses schemas tambem herdem permissao somente leitura
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics, quarantine, security
    GRANT SELECT ON TABLES TO sentinel_analyst_ro;
