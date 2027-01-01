# 11. Ontologies and AI agents

> Access for AI agents through MCP is planned for v0.2.0. The Ontology screen is available as a preview.

## Purpose

Names of tables and columns do not tell you what the data means for the business. An ontology describes business concepts and their relations in a form that both people and programs can read. It also gives AI agents a basis for correct answers about your data.

## Place in the whole

The ontology connects business concepts with the gold tables.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  T[Ontology definition<br/>retail.ttl] --> O[Open Ontologies<br/>loads, reasons, checks]:::focus
  O --> CP[Control Plane<br/>compares with the tables] --> S[Ontology screen]
  G[(Columns of gold)] --> CP
  CP -. "planned for v0.2.0" .-> A[MCP<br/>AI agents]
```

## Basics

### Ontologies

| Term | Meaning | Example |
|---|---|---|
| Class | A business concept | Order line, store |
| Property | An attribute of a concept, or a relation between concepts | "An order line refers to a product" |
| RDF | Information written as subject, predicate and object | |
| OWL | A vocabulary for defining classes and relations | |
| SHACL | A language for conditions that data must meet | |

The [semantic layer](semantic-layer.md) defines how a metric is calculated; an ontology defines what concepts mean and how they relate.

### MCP

MCP (Model Context Protocol) is a standard for connecting AI applications to data and tools. When you offer data through it,

- make it read-only and limit the available operations,
- limit the number of rows and the time,
- record who read what, and
- make sure that text inside the data is not followed as an instruction to the AI.

## Use in morrow-glow

- There is an example ontology for retail, and its classes are checked against the tables.
- MCP will be read-only. [Agent audit](../guide/agent-ontology.md) shows sample data for now.

## Official documentation

- [RDF 1.1 Primer (W3C)](https://www.w3.org/TR/rdf11-primer/)
- [SHACL (W3C)](https://www.w3.org/TR/shacl/)
- [Model Context Protocol](https://modelcontextprotocol.io/docs/getting-started/intro)
