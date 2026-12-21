{#- Use the configured schema as the Iceberg namespace as is, instead of dbt's
    default "<target schema>_<custom schema>" (main_silver). With the variable
    mg_schema_suffix (scripts/rebuild.sh), the models are built into
    silver<suffix> and gold<suffix> instead: a rebuild from Bronze that leaves
    the live namespaces alone. Sources (bronze) keep their namespace. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set suffix = var('mg_schema_suffix', '') -%}
    {%- if suffix and not modules.re.fullmatch('_[a-z0-9]{1,30}', suffix) -%}
        {{ exceptions.raise_compiler_error('mg_schema_suffix must be an underscore and 1 to 30 lower-case letters or digits') }}
    {%- endif -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}{{ suffix }}
    {%- endif -%}
{%- endmacro %}
