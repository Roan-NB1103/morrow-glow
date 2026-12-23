import inertia from '@inertiajs/vite';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import laravel from 'laravel-vite-plugin';
import { fileURLToPath } from 'node:url';
import { defineConfig, lazyPlugins } from 'vite-plus';

export default defineConfig(({ isSsrBuild }) => ({
    lint: {
        ignorePatterns: ['public/**', 'bootstrap/ssr/**', 'storage/**', 'target/**'],
        options: { denyWarnings: true, typeAware: true, typeCheck: true },
    },
    fmt: {
        printWidth: 120,
        tabWidth: 4,
        singleQuote: true,
        // shadcn/ui components stay as its CLI wrote them (README).
        ignorePatterns: ['**/*.md', '**/*.toml', 'resources/views/**', 'resources/js/components/ui/**'],
    },
    plugins: lazyPlugins(() => [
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
