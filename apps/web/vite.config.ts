import inertia from '@inertiajs/vite';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import laravel from 'laravel-vite-plugin';
import { resolve } from 'node:path';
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
            input: 'resources/js/app.tsx',
            refresh: ['resources/views/**'],
            detectTls: false,
        }),
        inertia(),
        react(),
        tailwindcss(),
    ]),
    // `@/` as in tsconfig.json and components.json (shadcn/ui).
    resolve: { alias: { '@': fileURLToPath(new URL('./resources/js', import.meta.url)) } },
    ssr: isSsrBuild ? { noExternal: true } : undefined,
    build: {
        // The license texts of every package bundled into the pages, served at
        // /build/licenses.md and linked from the layout (ADR-0017).
        license: { fileName: 'licenses.md' },
    },
    server: {
        // The dev server stays on loopback (ADR-0017).
        host: '127.0.0.1',
        watch: { ignored: ['**/storage/**', '**/target/**'] },
    },
}));
