# 2026-12-23: Ontology screen

Frame day 4, third part. Stacked on the Metrics screen (#106); reads `GET /api/v1/ontology` (#107).

- `/ontology`: the class tree (rdfs:subClassOf) with each class's Gold table; the chosen class's description, IRI, Gold table, properties (relations link to their class, attributes show their type, both their Gold column) and the relations that point to it. A subclass shows its ancestors' table and properties marked "from <class>". On a phone the detail follows the tree.
- A failing or unconfigured engine shows "Ontology unavailable" with the Control Plane's reason.

Evidence: `cargo test` 14 passed (2 new); clippy, `vp check`, `vp build` clean. Playwright against the Control Plane of #107 with the real Open Ontologies v2.2.0, desktop and iPhone 15: 12 classes in the tree, Order line with 6 properties and "Referenced by Order · has line", the Product link opens Product (gold.dim_product), Refund shows gold.fct_payments from Payment and the inherited "for order"; no console errors, no external requests.
