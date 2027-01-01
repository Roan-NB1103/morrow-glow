# 2. Storage: RustFS, Iceberg and Polaris

## Purpose

Storage keeps large amounts of data at low cost and still lets you use it like the tables of a database. This combination is called a **lakehouse**.

## Place in the whole

These three tools store the tables of every layer. One tool can write a table and another can read it.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  DLT[dlt] --> P
  DBT[dbt + DuckDB] --> P
  ME[Model editor] --> P
  P[Polaris<br/>names and places]:::focus --> I[Iceberg<br/>list of files]:::focus --> R[RustFS<br/>Parquet files]:::focus
```

## Basics

A lakehouse has three layers.

| Layer | Job | Tool |
|---|---|---|
| Object storage | Stores the files | RustFS (S3 compatible) |
| Table format | Manages many files as one table | Apache Iceberg |
| Catalog | Knows where tables are and who may use them | Apache Polaris |

### What Iceberg solves

With plain files, a reader may see half of a write, and nobody knows which files are current. Iceberg keeps the list of a table's files as metadata. This gives you

- **transactions:** a write is visible completely or not at all,
- **snapshots:** every write is recorded, and you can read an earlier state, and
- **schema evolution:** you can add or change columns without rewriting files.

### What the catalog does

The catalog connects a table's name with its latest metadata. Because all engines ask the same catalog, DuckDB can read a table that dlt wrote.

## Use in morrow-glow

- Every table in bronze, silver and gold is stored in the Iceberg format.
- Each kind of work has its own permissions. Queries in the Model editor, for example, can only read.
- Polaris keeps its own records in PostgreSQL.

## The code

[Services](../implement/compose.md)

## Official documentation

Versions in use: RustFS 1.0.7, Apache Polaris 1.9.1

- [Iceberg documentation](https://iceberg.apache.org/docs/latest/)
- [Iceberg: Evolution](https://iceberg.apache.org/docs/latest/evolution)
- [Iceberg: Maintenance](https://iceberg.apache.org/docs/latest/maintenance/)
- [Iceberg table spec](https://iceberg.apache.org/spec)
- [Apache Polaris 1.9.1](https://polaris.apache.org/releases/1.9.1/)
- [Polaris with RustFS](https://polaris.apache.org/guides/rustfs)
- [RustFS documentation](https://docs.rustfs.com/)
