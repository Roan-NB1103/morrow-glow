// Downloads the DuckDB extensions that dbt's docs site needs in the browser
// into public/build/duckdb-extensions, checked against the hashes below
// (ADR-0031). Run after the build, which empties public/build:
// `npm run duckdb-extensions`. Behind a proxy set NODE_USE_ENV_PROXY=1.
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

// The DuckDB version inside @duckdb/duckdb-wasm 1.32.0, and its build for
// WebAssembly with exceptions. Downloaded and hashed on 2027-01-02.
const DIRECTORY = 'v1.4.3/wasm_eh';
const SHA256 = {
    json: 'b997276c8e15cc3ebdeda340d73d15dc1c4f4755ad281280451cb0a2f79302e9',
    parquet: '22765c8f7dc741cda2b571a66ac7bb355295d7d69a6c37e5315b265672984f55',
};

const target = new URL('../public/build/duckdb-extensions/', import.meta.url);
for (const [name, expected] of Object.entries(SHA256)) {
    const file = `${DIRECTORY}/${name}.duckdb_extension.wasm`;
    const answer = await fetch(`https://extensions.duckdb.org/${file}`);
    if (!answer.ok) throw new Error(`${file}: ${answer.status}`);
    const content = Buffer.from(await answer.arrayBuffer());
    const found = createHash('sha256').update(content).digest('hex');
    if (found !== expected) throw new Error(`${file}: sha256 ${found}, expected ${expected}`);
    const path = fileURLToPath(new URL(file, target));
    await mkdir(dirname(path), { recursive: true });
    await writeFile(path, content);
}
console.log(`DuckDB extensions: ${Object.keys(SHA256).join(', ')}`);
