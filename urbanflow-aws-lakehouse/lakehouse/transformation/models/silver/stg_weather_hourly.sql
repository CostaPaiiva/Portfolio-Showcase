-- CTE responsável por padronizar, tipar, filtrar e deduplicar os dados climáticos horários
WITH ranked AS (
    -- Inicia a seleção das colunas da tabela fonte da camada Bronze
    SELECT
        -- Remove espaços extras e converte o nome da cidade para minúsculas (padronização)
        LOWER(TRIM(city)) AS city,
        -- Converte a data da viagem/observação para o tipo DATE
        CAST(trip_date AS DATE) AS trip_date,
        -- Converte a latitude para ponto flutuante (DOUBLE)
        CAST(latitude AS DOUBLE) AS latitude,
        -- Converte a longitude para ponto flutuante (DOUBLE)
        CAST(longitude AS DOUBLE) AS longitude,
        -- Converte a temperatura em graus Celsius para DOUBLE
        CAST(temperature_c AS DOUBLE) AS temperature_c,
        -- Converte a precipitação em milímetros para DOUBLE
        CAST(precipitation_mm AS DOUBLE) AS precipitation_mm,
        -- Converte a velocidade do vento em km/h para DOUBLE
        CAST(wind_speed_kmh AS DOUBLE) AS wind_speed_kmh,
        -- Converte o código meteorológico para inteiro (INTEGER)
        CAST(weather_code AS INTEGER) AS weather_code,
        -- Converte o timestamp da observação para TIMESTAMPTZ (com fuso horário)
        CAST(observed_at AS TIMESTAMPTZ) AS observed_at,
        -- Numera as linhas de cada grupo para remover eventuais duplicatas
        ROW_NUMBER() OVER (
            -- Agrupa por cidade padronizada, data e horário exato da observação
            PARTITION BY LOWER(TRIM(city)), CAST(trip_date AS DATE), CAST(observed_at AS TIMESTAMPTZ)
            -- Ordena do registro mais recente para o mais antigo pelo horário da observação
            ORDER BY CAST(observed_at AS TIMESTAMPTZ) DESC
        -- Apelida o número da linha como rn
        ) AS rn
    -- Lê os dados brutos da fonte bronze.raw_weather_hourly declarada no sources.yml
    FROM {{ source('bronze', 'raw_weather_hourly') }}
    -- Descarta registros onde o nome da cidade é nulo
    WHERE city IS NOT NULL
-- Fecha a CTE ranked
)
-- Seleção final deduplicada e enriquecida com a classificação climática
SELECT
    -- Nome padronizado da cidade
    city,
    -- Data da observação
    trip_date,
    -- Latitude da estação meteorológica
    latitude,
    -- Longitude da estação meteorológica
    longitude,
    -- Temperatura em °C
    temperature_c,
    -- Precipitação em mm
    precipitation_mm,
    -- Velocidade do vento em km/h
    wind_speed_kmh,
    -- Código meteorológico numérico
    weather_code,
    -- Classifica a condição climática em uma categoria textual legível
    CASE
        -- Se houve chuva (precipitação maior que 0 mm), classifica como 'rain'
        WHEN precipitation_mm > 0.0 THEN 'rain'
        -- Se a temperatura for menor ou igual a 0 °C, classifica como 'freezing'
        WHEN temperature_c <= 0.0 THEN 'freezing'
        -- Para os demais casos, classifica como 'clear_or_cloudy'
        ELSE 'clear_or_cloudy'
    -- Apelida a coluna derivada como weather_condition
    END AS weather_condition,
    -- Data e hora da observação meteorológica
    observed_at
-- Lê da CTE ranked criada acima
FROM ranked
-- Mantém apenas o registro único/mais recente (rn = 1) de cada grupo
WHERE rn = 1
