# The screens

Open the address that `up` prints and sign in with the access token. The [tutorial](tutorial.md#1-start) shows how.

| Screen | What you can do |
|---|---|
| [Overview](overview.md) | See the state of the platform and the last dbt run |
| [Catalog](catalog-lineage.md) | List and find tables |
| [Lineage](catalog-lineage.md) | See how tables depend on each other |
| [Model editor](model-editor.md) | Run SQL and make tables |
| [Pipelines](pipelines.md) | Make and run pipelines, and read their logs |
| [Metrics](metrics.md) | Explore and define metrics, and save charts |
| [Ontology](agent-ontology.md) | Look at business concepts and their relations (preview) |
| [Agent audit](agent-ontology.md) | See what AI agents did (sample data) |
| dbt docs | Read the documentation that dbt generates (opens in a new tab) |

## dbt docs

**dbt docs** in the menu opens the documentation that dbt generates, in a new tab: the description, columns, tests, compiled SQL and lineage of each model.

- **When it is made:** `morrow-glow up` generates it. After that it is made again each time a pipeline ends or a model is saved or deleted, which can take some ten seconds to show.
- **Current data:** a tab that is open does not change by itself. Reload it in the browser.
- **Its look:** the page is dbt's own, so its colors and controls differ from the other screens.
- **Official documentation:** [Build and view your docs with dbt](https://docs.getdbt.com/docs/build/view-documentation)

## What all screens share

- **Runs do not depend on the page:** a pipeline or model keeps running when you move to another screen. Choose **Cancel** to stop it.
- **Running work stays visible:** it is shown at the top of every screen.
- **Current data:** **Refresh** or **Reload** reads the page again.
- **Dark and light:** the screens are dark at first. The round button at the top right switches to light, and the browser remembers it.
- **Window size:** the screens are made for desktop widths.
