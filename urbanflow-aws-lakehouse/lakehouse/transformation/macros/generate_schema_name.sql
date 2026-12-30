{# Declara a macro generate_schema_name, sobrescrevendo o comportamento padrão do dbt para nomear schemas #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {# Verifica se nenhum schema customizado (+schema) foi definido para o modelo #}
    {%- if custom_schema_name is none -%}
        {# Se não houver schema customizado, usa o schema padrão configurado no target (profiles.yml) #}
        {{ target.schema }}
    {# Caso contrário (quando há um +schema definido, como "silver" ou "gold") #}
    {%- else -%}
        {# Retorna exatamente o nome do schema customizado, removendo espaços extras nas pontas #}
        {{ custom_schema_name | trim }}
    {# Encerra o bloco condicional if/else #}
    {%- endif -%}
{# Encerra a definição da macro #}
{%- endmacro %}
