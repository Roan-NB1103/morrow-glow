# Loading

The code behind the chapter [Loading: dlt](../learn/ingestion.md).

## How it works

```mermaid
flowchart LR
  A[Daily files<br/>JSON Lines] --> B[Check<br/>row count, SHA-256]
  M[Manifest] --> B
  B --> C[Leave out files<br/>loaded before]
  C --> D[Append with dlt]
  D --> E[(Bronze tables)]
  D --> F[Load records]
```

1. **Check:** compare the row count and checksum of each file with the manifest
2. **Leave out duplicates:** find files that were loaded before, by the file name and checksum recorded in bronze
3. **Append:** add the rows to the Iceberg tables with dlt's `append`
4. **Record:** write the number of rows, the time and the table structure to a file

If the check fails, nothing of that batch is loaded.

## Main files

| File | Content |
|---|---|
| [`ingest.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/ingest.py) | The load itself |
| [`bronze.toml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/bronze.toml) | The tables to load and how they arrive (rows with an update time, or a change history) |
| [`.dlt/config.toml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/.dlt/config.toml) | dlt's settings (no usage data is sent) |
| [`generate.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/generator/generate.py) | Makes the synthetic demo data |

## Worth reading

- **Values stay as they arrived:** dates and amounts are stored as text. Types are converted in silver, so the conversion can be changed later.
- **Origin of each row:** every row has `_mg_source_file` (file name), `_mg_source_line` (line number) and `_mg_batch_date` (date of the batch).
- **How it writes:** dlt writes to the Iceberg tables with PyIceberg, through Polaris. It does not use DuckDB.

## Details

[demo/ingestion/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/README.md)
