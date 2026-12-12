{#- Use the configured schema as the Iceberg namespace as is, instead of dbt's
    default "<target schema>_<custom schema>" (main_silver). -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
