{#- One capture mode per load of a Bronze table (README.md, "Capture modes"):
    the ingestion applies the mode that bronze.toml declares for the table to
    every row of a load, so a load with two modes means a Bronze table written
    by something else, whose rows do not say how they were captured. Attached
    to the key column of the Silver table that reads the Bronze table `bronze`
    (the key has the same name in both). Returns those loads. #}
{% test one_capture_mode_per_load(model, column_name, bronze) %}
select _dlt_load_id, list(distinct _mg_capture order by _mg_capture) as modes
from ({{ recorded_rows(bronze, column_name) }})
group by _dlt_load_id
having count(distinct _mg_capture) > 1
{% endtest %}
