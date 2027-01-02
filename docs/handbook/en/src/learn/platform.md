# 12. Building the platform: Docker Compose

> Exercises in which you build each service yourself are planned for v1.0.0. This chapter explains the present setup and the ideas behind it.

## Purpose

This step makes the tools of the earlier chapters work together as one environment. With Docker Compose, one configuration describes many containers.

## Place in the whole

Docker Compose starts every service of the earlier chapters. The arrows show who calls whom.

```mermaid
flowchart TB
  B((Browser)) -->|127.0.0.1:8000| WEB[Web UI]
  subgraph C[Docker Compose]
    WEB --> CP[Control Plane]
    CP --> DW[dagster-webserver-ops]
    CP --> ME[Model editor]
    DW --> DC[dagster-code]
    DD[dagster-daemon] --> DC
    DW --> PG[(PostgreSQL)]
    DD --> PG
    DC --> PO[Polaris]
    ME --> PO
    PO --> PG
    DC --> RF[(RustFS)]
    ME --> RF
  end
```

## Basics

| Term | Meaning |
|---|---|
| Image | An application together with what it needs to run |
| Container | A running instance of an image |
| Volume | Storage that stays when a container is removed |
| Network | The way containers reach each other |
| Health check | A check that a service works |

Good designs pay attention to

- **start order:** a service starts after the ones it needs are healthy,
- **data:** what must stay is stored in volumes,
- **exposure:** as few published ports as possible,
- **credentials:** never written into images or configuration files, and
- **fixed versions:** so that the same environment can be made again.

## Use in morrow-glow

| Service | Role |
|---|---|
| PostgreSQL | Keeps the records of Polaris and Dagster |
| RustFS | Stores the data files |
| Polaris | The catalog of Iceberg tables |
| Dagster | Manages runs |
| Model editor | Runs SQL, and manages models and metrics |
| Control Plane | The API in front of all services |
| Web UI | The screens |

Only the web UI publishes a port, and it accepts connections from the same computer only.

## Try it

- **Where:** your clone of morrow-glow
- **Data:** none
- **Changes:** none (it only checks)

While morrow-glow is running, look at its services and settings.

```sh
cargo run -q -p morrow-glow-cli -- status
cargo run -q -p morrow-glow-cli -- doctor
```

## The code

[Services](../implement/compose.md)

## Official documentation

- [Docker Compose](https://docs.docker.com/compose/)
- [Kubernetes: Overview](https://kubernetes.io/docs/concepts/overview/) (planned for the Full edition)
