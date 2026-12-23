# 2026-12-23: Ontology mappings checked against the dbt catalog

Founder request in the session (2026-12-23): make the ontology screen's link to the data real, not just the annotations as written. Stacked on #107.

- dbt connector: each `dbt-model` record now carries `columns`, the column names the project declares in YAML (manifest `columns`), sorted. Additive; the recorded `*.expected.jsonl` were rewritten with `MG_WRITE_EXPECTED=1` and differ only by this attribute (14 models per run).
- `GET /api/v1/ontology`: each class with an `mg:table` and each property with an `mg:column` gets `check` (`found`, `missing`, `unchecked`) and `check_reason`; a property's table is its domain class's or the nearest ancestor's. `catalog_check` sums them up with the dbt run checked. The engine's answer stays cached; the check runs on every request against the current snapshot.
- `demo/ontology/retail.ttl`: `partOf` now states its domain (OrderLine) and range (Order) instead of leaving them to `owl:inverseOf`; the check showed it as unchecked. 145 triples.

Result on the demo's successful run, with the real Open Ontologies v2.2.0: tables 7 found of 7; columns 12 found, 0 missing, 1 unchecked: `placedAt` (Order → Store, `store_id`), because Order has no table of its own (orders live in the lines of `gold.fct_order_items`). Left as is: how Order maps is a modelling question for the founder's review of the draft ontology.

Reference: the dbt project's YAML (through the manifest), not the built tables. The models are the contract the data is built to, and Silver and Gold enforce it (`contract: enforced` in `dbt_project.yml`), so dbt fails any build whose table differs from the YAML; checking the ontology against the YAML needs no query engine and follows the founder's direction (2026-12-23) that a dbt-modelled platform is checked against its dbt YAML. A column not declared in YAML shows as missing, which is the intended result.

Evidence: workspace `cargo test` 143 passed with `MG_OPEN_ONTOLOGIES` set (2 new tests on synthetic mappings: found, missing, inherited, each unchecked reason, no dbt run; the real-engine test checks the demo counts above); clippy clean.
