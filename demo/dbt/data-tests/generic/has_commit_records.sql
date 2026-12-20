{#- Every load of a Bronze table has a commit record (bronze.mg_load_commits;
    demo/ingestion/README.md, "Commit records"). Silver leaves out the rows of a
    load without one, because their record time is not known; the next `load`
    or `sync` of the ingestion fills a record that a crash left out. Attached
    to the Silver table that reads the Bronze table (models/silver/
    _silver_models.yml), whose rows are the ones left out, so that Dagster
    shows it there; `bronze` names the Bronze table. Returns the loads without
    a record. #}
{% test has_commit_records(model, bronze) %}
select bronze._dlt_load_id, count(*) as bronze_rows
from ({{ bronze_rows(bronze) }}) as bronze
left join ({{ commit_times(bronze) }}) as commits on commits.load_id = bronze._dlt_load_id
where commits.load_id is null
group by all
{% endtest %}
