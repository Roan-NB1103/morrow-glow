// DuckDB-WASM for dbt's docs site (ADR-0031), which reads its data with it in
// the browser. dbt would load it from a public CDN, and DuckDB its extensions
// from extensions.duckdb.org; here both come from this server. The site
// imports the names below from the module that its settings name
// (demo/dagster/scripts/dbt_docs.py); nothing in the web UI does.
import { type AsyncDuckDBConnection, AsyncDuckDB as Base } from '@duckdb/duckdb-wasm';
import mainWorker from '@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url';
import mainModule from '@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url';

export { ConsoleLogger, LogLevel } from '@duckdb/duckdb-wasm';

// Full addresses, because the site starts the worker from a blob URL.
const here = (path: string) => new URL(path, location.origin).href;

/** One build for every browser: all since 2021 have WebAssembly exceptions. */
export const selectBundle = () =>
    Promise.resolve({ mainModule: here(mainModule), mainWorker: here(mainWorker), pthreadWorker: null });

export class AsyncDuckDB extends Base {
    override async connect(): Promise<AsyncDuckDBConnection> {
        const connection = await super.connect();
        // Written there by scripts/duckdb-extensions.ts.
        await connection.query(`SET custom_extension_repository = '${here('/build/duckdb-extensions')}'`);
        return connection;
    }
}
