# 2026-12-23: Ontology mappings checked against the dbt catalog

Founder request in the session (2026-12-23): make the ontology screen's link to the data real, not just the annotations as written. Stacked on #107.

- dbt connector: each `dbt-model` record now carries `columns`, the column names the project declares in YAML (manifest `columns`), sorted. Additive; the recorded `*.expected.jsonl` were rewritten with `MG_WRITE_EXPECTED=1` and differ only by this attribute (14 models per run).
- `GET /api/v1/ontology`: each class with an `mg:table` and each property with an `mg:column` gets `check` (`found`, `missing`, `unchecked`) and `check_reason`; a property's table is its domain class's or the nearest ancestor's. `catalog_check` sums them up with the dbt run checked. The engine's answer stays cached; the check runs on every request against the current snapshot.
- `demo/ontology/retail.ttl`: `partOf` now states its domain (OrderLine) and range (Order) instead of leaving them to `owl:inverseOf`; the check showed it as unchecked. 145 triples.

Result on the demo's successful run, with the real Open Ontologies v2.2.0: tables 7 found of 7; columns 12 found, 0 missing, 1 unchecked: `placedAt` (Order → Store, `store_id`), because Order has no table of its own (orders live in the lines of `gold.fct_order_items`). Left as is: how Order maps is a modelling question for the founder's review of the draft ontology.

Limit: columns are the declared ones, not read from the tables; a column that exists but is not declared in YAML would show as missing. All Gold columns of the demo are declared.

Evidence: workspace `cargo test` 143 passed with `MG_OPEN_ONTOLOGIES` set (2 new tests on synthetic mappings: found, missing, inherited, each unchecked reason, no dbt run; the real-engine test checks the demo counts above); clippy clean.
