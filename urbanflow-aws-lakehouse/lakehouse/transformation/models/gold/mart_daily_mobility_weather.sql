-- CTE que agrega diariamente os dados de mobilidade (status das estações) da camada Silver
WITH daily_mobility AS (
    -- Inicia a seleção das métricas agregadas por dia
    SELECT
        -- Data de referência do agrupamento
        trip_date,
        -- Conta quantas estações distintas estavam ativas no dia
        COUNT(DISTINCT station_id) AS active_stations,
        -- Soma o total de bicicletas disponíveis em todas as estações
        SUM(num_bikes_available) AS total_bikes_available,
        -- Soma o total de bicicletas elétricas disponíveis em todas as estações
        SUM(num_ebikes_available) AS total_ebikes_available,
        -- Soma o total de docas disponíveis em todas as estações
        SUM(num_docks_available) AS total_docks_available,
        -- Calcula a taxa média de ocupação das estações, arredondada para 4 casas decimais
        ROUND(AVG(occupancy_rate), 4) AS avg_occupancy_rate
    -- Referencia o modelo Silver stg_station_status gerenciado pelo dbt
    FROM {{ ref('stg_station_status') }}
    -- Considera apenas estações efetivamente instaladas
    WHERE is_installed = TRUE
    -- Agrupa os resultados por data
    GROUP BY trip_date
-- Fecha a CTE daily_mobility
),
-- CTE que agrega diariamente os dados meteorológicos horários da camada Silver
daily_weather AS (
    -- Inicia a seleção das métricas climáticas agregadas por dia
    SELECT
        -- Data de referência do agrupamento
        trip_date,
        -- Obtém o nome da cidade para o dia (MAX usado como função de agregação)
        MAX(city) AS city,
        -- Temperatura média diária em °C arredondada para 2 casas decimais
        ROUND(AVG(temperature_c), 2) AS avg_temperature_c,
        -- Precipitação acumulada no dia em mm arredondada para 2 casas decimais
        ROUND(SUM(precipitation_mm), 2) AS total_precipitation_mm,
        -- Maior velocidade de vento registrada no dia em km/h arredondada para 2 casas decimais
        ROUND(MAX(wind_speed_kmh), 2) AS max_wind_speed_kmh
    -- Referencia o modelo Silver stg_weather_hourly gerenciado pelo dbt
    FROM {{ ref('stg_weather_hourly') }}
    -- Agrupa os resultados por data
    GROUP BY trip_date
-- Fecha a CTE daily_weather
)
-- Seleção final da tabela Gold unindo mobilidade diária e clima diário
SELECT
    -- Data do registro (vinda da mobilidade)
    m.trip_date,
    -- Nome da cidade; se não houver dado de clima para o dia, assume 'nyc' como padrão
    COALESCE(w.city, 'nyc') AS city,
    -- Quantidade de estações ativas no dia
    m.active_stations,
    -- Total de bicicletas disponíveis no dia
    m.total_bikes_available,
    -- Total de bicicletas elétricas disponíveis no dia
    m.total_ebikes_available,
    -- Total de docas disponíveis no dia
    m.total_docks_available,
    -- Taxa média de ocupação no dia
    m.avg_occupancy_rate,
    -- Temperatura média do dia (°C)
    w.avg_temperature_c,
    -- Precipitação total do dia (mm), assumindo 0.0 se não houver registro de clima
    COALESCE(w.total_precipitation_mm, 0.0) AS total_precipitation_mm,
    -- Velocidade máxima do vento no dia (km/h)
    w.max_wind_speed_kmh,
    -- Indicador booleano (TRUE/FALSE) se houve chuva no dia
    COALESCE(w.total_precipitation_mm, 0.0) > 0.0 AS is_rainy_day
-- Tabela base da consulta: métricas diárias de mobilidade (alias m)
FROM daily_mobility m
-- Junção à esquerda com os dados climáticos diários (mantém todos os dias de mobilidade)
LEFT JOIN daily_weather w
    -- Chave de junção: mesma data nos dois conjuntos
    ON m.trip_date = w.trip_date
