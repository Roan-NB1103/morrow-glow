import { useEffect, useState } from "react";
import { ApiError, getOverview, text, utc, type JobRun, type Overview } from "./api";

type State = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; data: Overview };

/** Counts from dbt's run results, such as "test: 116 pass". */
function results(run: JobRun): string[] {
  const all = run.attributes.results;
  if (typeof all !== "object" || all === null) return [];
  return Object.entries(all as Record<string, Record<string, number>>).map(
    ([kind, counts]) => `${kind}: ${Object.entries(counts).map(([status, n]) => `${String(n)} ${status}`).join(", ")}`,
  );
}

function seconds(from: string | undefined, to: string | undefined): string {
  const ms = Date.parse(to ?? "") - Date.parse(from ?? "");
  return Number.isNaN(ms) ? "unknown" : `${(ms / 1000).toFixed(1)} s`;
}

function DbtCard({ dbt }: { dbt: Overview["dbt"] }) {
  if (dbt === null) return <p>dbt run artifacts are not configured (<code>--dbt-runs</code>).</p>;
  const run = dbt.last_run;
  if (run === null) return <p>No dbt run yet.</p>;
  const elapsed = run.attributes.elapsed_time;
  return (
    <dl>
      <dt>Outcome</dt>
      <dd>{text(run, "outcome")}</dd>
      <dt>Command</dt>
      <dd>dbt {text(run, "command")}</dd>
      <dt>Finished</dt>
      <dd>{utc(text(run, "generated_at"))}</dd>
      <dt>Elapsed</dt>
      <dd>{typeof elapsed === "number" ? `${elapsed.toFixed(1)} s` : "unknown"}</dd>
      <dt>Results</dt>
      {results(run).map((line) => (
        <dd key={line}>{line}</dd>
      ))}
      <dt>Runs read</dt>
      <dd>{dbt.runs}</dd>
    </dl>
  );
}

function DltCard({ dlt }: { dlt: Overview["dlt"] }) {
  if (dlt === null) return <p>dlt load records are not configured (<code>--dlt-runs</code>).</p>;
  const load = dlt.last_load;
  if (load === null) return <p>No dlt load yet.</p>;
  return (
    <dl>
      <dt>Outcome</dt>
      <dd>{text(load, "outcome")}</dd>
      <dt>Pipeline</dt>
      <dd>{text(load, "pipeline")}</dd>
      <dt>Load id</dt>
      <dd>{text(load, "load_id")}</dd>
      <dt>Finished</dt>
      <dd>{utc(text(load, "finished_at"))}</dd>
      <dt>Duration</dt>
      <dd>{seconds(text(load, "started_at"), text(load, "finished_at"))}</dd>
      <dt>Loads read</dt>
      <dd>{dlt.loads}</dd>
    </dl>
  );
}

export function OverviewScreen() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getOverview(controller.signal).then(
      (data) => {
        setState({ kind: "ready", data });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof ApiError ? `${error.message} (${error.code})` : "The Control Plane cannot be reached.";
        setState({ kind: "error", message });
      },
    );
    return () => {
      controller.abort();
    };
  }, [reload]);

  const refresh = (
    <button type="button" onClick={() => { setReload((n) => n + 1); }}>
      Refresh
    </button>
  );
  if (state.kind === "loading") return <p role="status">Loading…</p>;
  if (state.kind === "error") return <div role="alert"><p>{state.message}</p>{refresh}</div>;
  const { data } = state;
  return (
    <>
      <p>
        Environment <strong>{data.environment}</strong> {refresh}
      </p>
      <section aria-labelledby="layers">
        <h2 id="layers">Tables per layer</h2>
        <ul className="layers">
          {data.layers.map((layer) => (
            <li key={layer.name}>
              <span className="layer">{layer.name}</span> {layer.tables} tables
            </li>
          ))}
        </ul>
      </section>
      <div className="cards">
        <section aria-labelledby="dbt">
          <h2 id="dbt">Latest dbt run</h2>
          <DbtCard dbt={data.dbt} />
        </section>
        <section aria-labelledby="dlt">
          <h2 id="dlt">Latest dlt load</h2>
          <DltCard dlt={data.dlt} />
        </section>
      </div>
      {data.problems.length > 0 && (
        <section aria-labelledby="problems">
          <h2 id="problems">Problems reading run artifacts</h2>
          <ul>
            {data.problems.map((p) => (
              <li key={`${p.source}/${p.dir ?? ""}/${p.artifact ?? ""}`}>
                {p.source} {p.dir} {p.artifact}: {p.message} ({p.code})
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
