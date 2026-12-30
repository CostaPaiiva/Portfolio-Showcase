-- CTE responsável por tipar, filtrar e ranquear registros para deduplicação por estação e data
WITH ranked AS (
    -- Inicia a seleção das colunas da tabela fonte da camada Bronze
    SELECT
        -- Identificador único da estação
        station_id,
        -- Converte a data da viagem/registro para o tipo DATE
        CAST(trip_date AS DATE) AS trip_date,
        -- Converte a quantidade de bicicletas disponíveis para inteiro
        CAST(num_bikes_available AS INTEGER) AS num_bikes_available,
        -- Converte a quantidade de bicicletas elétricas disponíveis para inteiro
        CAST(num_ebikes_available AS INTEGER) AS num_ebikes_available,
        -- Converte a quantidade de docas (vagas) disponíveis para inteiro
        CAST(num_docks_available AS INTEGER) AS num_docks_available,
        -- Converte o indicador de estação instalada para booleano
        CAST(is_installed AS BOOLEAN) AS is_installed,
        -- Converte o indicador de estação aceitando aluguel para booleano
        CAST(is_renting AS BOOLEAN) AS is_renting,
        -- Converte o indicador de estação aceitando devolução para booleano
        CAST(is_returning AS BOOLEAN) AS is_returning,
        -- Converte o timestamp Unix (epoch em segundos) para timestamp legível
        to_timestamp(CAST(last_reported AS DOUBLE)) AS last_reported_at,
        -- Converte o horário de ingestão para timestamp com fuso horário (TIMESTAMPTZ)
        CAST(ingested_at AS TIMESTAMPTZ) AS ingested_at,
        -- Numera as linhas de cada grupo para manter apenas o registro mais recente
        ROW_NUMBER() OVER (
            -- Agrupa os registros por estação e data
            PARTITION BY station_id, CAST(trip_date AS DATE)
            -- Ordena do mais recente para o mais antigo pela ingestão e pelo último reporte
            ORDER BY CAST(ingested_at AS TIMESTAMPTZ) DESC, last_reported DESC
        -- Apelida a coluna de numeração como rn
        ) AS rn
    -- Lê os dados brutos da fonte bronze.raw_station_status declarada no sources.yml
    FROM {{ source('bronze', 'raw_station_status') }}
    -- Descarta registros sem identificador de estação
    WHERE station_id IS NOT NULL
      -- Garante que o número de bicicletas disponíveis não seja negativo
      AND num_bikes_available >= 0
      -- Garante que o número de docas disponíveis não seja negativo
      AND num_docks_available >= 0
-- Fecha a CTE ranked
)
-- Seleção final já deduplicada e enriquecida com métricas derivadas
SELECT
    -- Identificador da estação
    station_id,
    -- Data do registro
    trip_date,
    -- Quantidade de bicicletas disponíveis
    num_bikes_available,
    -- Quantidade de bicicletas elétricas disponíveis
    num_ebikes_available,
    -- Quantidade de docas disponíveis
    num_docks_available,
    -- Capacidade total estimada da estação (bicicletas + docas disponíveis)
    (num_bikes_available + num_docks_available) AS total_capacity,
    -- Inicia o cálculo seguro da taxa de ocupação evitando divisão por zero
    CASE
        -- Se a capacidade total for maior que zero
        WHEN (num_bikes_available + num_docks_available) > 0
            -- Calcula a razão bikes / capacidade total e arredonda para 4 casas decimais
            THEN ROUND(
                -- Numerador convertido para DOUBLE para evitar divisão inteira
                CAST(num_bikes_available AS DOUBLE)
                -- Denominador convertido para DOUBLE
                / CAST(num_bikes_available + num_docks_available AS DOUBLE),
                -- Número de casas decimais do arredondamento
                4
            )
        -- Se a capacidade total for zero, retorna 0.0
        ELSE 0.0
    -- Apelida o resultado do CASE como occupancy_rate
    END AS occupancy_rate,
    -- Status: estação instalada
    is_installed,
    -- Status: estação permitindo aluguel
    is_renting,
    -- Status: estação permitindo devolução
    is_returning,
    -- Data/hora do último reporte da estação
    last_reported_at,
    -- Data/hora da ingestão do dado
    ingested_at
-- Lê da CTE ranked criada acima
FROM ranked
-- Mantém apenas o registro mais recente (rn = 1) de cada estação por data
WHERE rn = 1
