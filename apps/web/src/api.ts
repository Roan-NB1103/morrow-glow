/** Client for the Control Plane API (crates/control-plane, /api/v1). */

export interface JobRun {
  key: string;
  attributes: Record<string, unknown>;
}

export interface Problem {
  source: string;
  dir?: string;
  artifact?: string;
  code: string;
  message: string;
}

export interface Overview {
  environment: string;
  layers: { name: string; tables: number }[];
  dbt: { runs: number; last_run: JobRun | null } | null;
  dlt: { loads: number; pipelines: string[]; last_load: JobRun | null } | null;
  problems: Problem[];
}

/** An RFC 9457 problem response, or a response the client cannot read. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

async function get(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(`/api/v1/${path}`, { signal, headers: { Accept: "application/json" } });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const code = isObject(body) && typeof body.code === "string" ? body.code : "unknown";
    const detail = isObject(body) && typeof body.detail === "string" ? body.detail : response.statusText;
    throw new ApiError(response.status, code, detail);
  }
  return body;
}

export async function getOverview(signal: AbortSignal): Promise<Overview> {
  const body = await get("overview", signal);
  if (!isObject(body) || typeof body.environment !== "string" || !Array.isArray(body.layers)) {
    throw new ApiError(200, "unexpected_response", "The overview response has an unexpected shape.");
  }
  return body as unknown as Overview;
}

/** A string attribute of a job run, if present. */
export function text(run: JobRun, name: string): string | undefined {
  const value = run.attributes[name];
  return typeof value === "string" ? value : undefined;
}

/** "2026-12-13 12:43 UTC" from an RFC 3339 timestamp. */
export function utc(timestamp: string | undefined): string {
  const date = timestamp === undefined ? NaN : Date.parse(timestamp);
  return Number.isNaN(date) ? "unknown" : `${new Date(date).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}
