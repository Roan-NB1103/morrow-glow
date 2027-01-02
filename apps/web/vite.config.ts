import inertia from '@inertiajs/vite';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import laravel from 'laravel-vite-plugin';
import { appendFileSync, existsSync, readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, lazyPlugins, type Plugin } from 'vite-plus';
import { DEFAULTS_FILE, renderDefaults } from './scripts/defaults';

// Renders config/defaults.env into resources/js/generated/defaults.ts when the
// dev server or a build starts and whenever the file is saved (ADR-0022).
function sharedDefaults(): Plugin {
    return {
        name: 'morrow-glow-shared-defaults',
        buildStart() {
            this.addWatchFile(DEFAULTS_FILE);
            renderDefaults();
        },
        configureServer(server) {
            server.watcher.add(DEFAULTS_FILE);
            server.watcher.on('change', (file) => {
                if (resolve(file) === DEFAULTS_FILE) renderDefaults();
            });
        },
    };
}

// The license of each font goes with it, into the page of licenses that the
// build writes for the packages (ADR-0030).
function fontLicenses(): Plugin {
    const fonts = fileURLToPath(new URL('../../brand/fonts', import.meta.url));
    return {
        name: 'morrow-glow-font-licenses',
        writeBundle({ dir }) {
            const page = join(dir ?? '', 'licenses.md');
            if (!existsSync(page)) return; // the server build has none
            for (const file of readdirSync(fonts).filter((name) => name.endsWith('-OFL.txt'))) {
                appendFileSync(
                    page,
                    `\n## ${file.replace('-OFL.txt', '')} (OFL-1.1)\n\n${readFileSync(join(fonts, file), 'utf8')}`,
                );
            }
        },
    };
}

// What dbt's docs site imports (ADR-0031): a module of its own, at a fixed
// address that demo/dagster/scripts/dbt_docs.py writes into the site.
const DBT_DOCS = 'resources/js/dbt-docs.ts';

export default defineConfig(({ isSsrBuild }) => ({
    lint: {
        ignorePatterns: ['public/**', 'bootstrap/ssr/**', 'storage/**', 'target/**', 'resources/js/generated/**'],
        options: { denyWarnings: true, typeAware: true, typeCheck: true },
        // shadcn/ui components stay as its CLI writes them (README); its chart
        // component builds keys from Recharts' loosely typed payload.
        overrides: [
            {
                files: ['resources/js/components/ui/**'],
                rules: { 'typescript/restrict-template-expressions': 'off' },
            },
        ],
    },
    fmt: {
        printWidth: 120,
        tabWidth: 4,
        singleQuote: true,
        // shadcn/ui components stay as its CLI wrote them (README).
        ignorePatterns: [
            '**/*.md',
            '**/*.toml',
            'resources/views/**',
            'resources/js/components/ui/**',
            'resources/js/generated/**',
        ],
    },
    plugins: lazyPlugins(() => [
        sharedDefaults(),
        laravel({
            input: ['resources/js/app.tsx', DBT_DOCS],
            refresh: ['resources/views/**'],
            detectTls: false,
        }),
        inertia(),
        react(),
        tailwindcss(),
        fontLicenses(),
    ]),
    // `@/` as in tsconfig.json and components.json (shadcn/ui).
    resolve: { alias: { '@': fileURLToPath(new URL('./resources/js', import.meta.url)) } },
    ssr: isSsrBuild ? { noExternal: true } : undefined,
    build: {
        // The license texts of every package bundled into the pages, served at
        // /build/licenses.md and linked from the layout (ADR-0017).
        license: { fileName: 'licenses.md' },
        rolldownOptions: isSsrBuild
            ? undefined
            : {
                  // The site imports names from the module; a page's entry has none.
                  preserveEntrySignatures: 'exports-only',
                  output: {
                      entryFileNames: (chunk) =>
                          chunk.facadeModuleId?.endsWith(DBT_DOCS) ? 'dbt-docs.js' : 'assets/[name]-[hash].js',
                  },
              },
    },
    server: {
        // The dev server stays on loopback (ADR-0017).
        host: '127.0.0.1',
        fs: { allow: ['.', '../../brand'] },
        watch: { ignored: ['**/storage/**', '**/target/**'] },
    },
}));
