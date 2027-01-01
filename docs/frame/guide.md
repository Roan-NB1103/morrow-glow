# Application frame: operating guide

> The first skeleton of the screens, from 2026-12-23, kept for developers who run the two servers without the stack. To use the product, read the [tutorial](../handbook/en/src/guide/tutorial.md).

The frame is the skeleton of the application (roadmap "Re-plan 2026-12-22"): six screens that show the layout and the feel of the product on the demo's committed data. It runs on one machine, on loopback, without sign-in. The visual design comes from the founder later; everything here is plain shadcn/ui.

## Start and stop

Needs Rust 1.99.0, Node.js 22.18 or later, `curl`, and ports 8090 and 8000 free.

```bash
tools/frame/open-ontologies.sh     # once, optional: builds the pinned Open Ontologies (about 20 minutes)
tools/frame/start.sh               # builds and starts the Control Plane (127.0.0.1:8090) and the web UI (127.0.0.1:8000)
```

Open http://127.0.0.1:8000. Ctrl-C stops both servers and removes the temporary sample directory. `APP_KEY` is generated for each start and never printed or written.

| Variable | Effect |
|---|---|
| `MG_DBT_RUNS`, `MG_DLT_RUNS` | Directories of exported Playground runs instead of the committed sample runs (both together). |
| `MG_OPEN_ONTOLOGIES` | Path of an `open-ontologies` binary; otherwise the cached build of `open-ontologies.sh` is used if present. |

## Screens and where their data comes from

| Screen | Shows | Data |
|---|---|---|
| Overview | Layers and table counts, the last dbt run (results per resource type as a chart and a table), dlt loads | `GET /api/v1/overview`: the dbt and dlt connector records of the sample runs |
| Catalog | Tables of the newest dbt run by layer, filter by layer and name | `GET /api/v1/catalog` |
| Lineage | Table-level lineage as a left-to-right graph; choosing a table follows it upstream and downstream | `GET /api/v1/catalog` (dbt `depends_on`) |
| Ontology | Class tree, each class's Gold table, properties with their Gold columns, each mapping checked against the dbt project's YAML (in catalog, not in catalog, unchecked) | `GET /api/v1/ontology`: `demo/ontology/retail.ttl` (draft) read by Open Ontologies over stdio |
| Metrics | Revenue metrics over all days, one metric per day, definitions | `GET /api/v1/metrics`: the **recorded golden result** of the demo data (labelled on the page) |
| Agent audit | Tool calls of agents with decision and reason | **Sample data** written by hand, labelled on the page; no API |

The Control Plane's API is described in its OpenAPI document: `GET /api/v1/openapi.json`.

## Screenshots

Taken from a clean clone with `tools/frame/start.sh` on 2026-12-23 (desktop 1280 px wide, full page; phone 393 px, first screen).

| Screen | Desktop | Phone |
|---|---|---|
| Overview | [desktop](screenshots/overview-desktop.png) | [phone](screenshots/overview-phone.png) |
| Catalog | [desktop](screenshots/catalog-desktop.png) | [phone](screenshots/catalog-phone.png) |
| Lineage | [desktop](screenshots/lineage-desktop.png) | [phone](screenshots/lineage-phone.png) |
| Ontology | [desktop](screenshots/ontology-desktop.png) | [phone](screenshots/ontology-phone.png) |
| Metrics | [desktop](screenshots/metrics-desktop.png) | [phone](screenshots/metrics-phone.png) |
| Agent audit | [desktop](screenshots/agent-audit-desktop.png) | [phone](screenshots/agent-audit-phone.png) |

## When something goes wrong

- **"Control Plane unavailable"** on a page: the web UI could not reach `CONTROL_PLANE_URL`; the start script's log names the reason.
- **"Ontology unavailable … not configured"**: no Open Ontologies binary was found; run `tools/frame/open-ontologies.sh` once and start again.
- **"port … is busy"**: another program listens on 8090 or 8000; the start script refuses rather than reusing it.
- A server that ends early makes the start script print both logs and stop the other.

## Limits of the frame

Not in the frame, left to the iterations (roadmap): the founder's design, live Playground data, the read-only MCP gateway and its real audit, sign-in (ADR-0011) and write operations, the ontology write lifecycle and hostile-RDF fixtures, MetricFlow (D004), column-level lineage. Keep both servers on loopback: there is no sign-in.
