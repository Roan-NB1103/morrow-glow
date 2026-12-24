import { Head, useForm } from '@inertiajs/react';
import { type FormEvent } from 'react';

import { Button } from '@/components/ui/button';

interface Props {
    name: string;
    // Why the server has no token to check against (never the token itself).
    problem: string | null;
}

// Local mode sign-in (ADR-0011): the install's access token, entered once,
// becomes an HttpOnly session cookie; the token is not kept in the browser.
export default function SignIn({ name, problem }: Props) {
    const form = useForm({ token: '' });

    const submit = (event: FormEvent) => {
        event.preventDefault();
        form.post('/sign-in', { onFinish: () => form.reset('token') });
    };

    return (
        <main className="flex min-h-screen items-center justify-center bg-neutral-50 p-4 text-neutral-900">
            <Head title="Sign in" />
            <div className="w-full max-w-sm space-y-6 rounded-lg border border-neutral-200 bg-white p-6 shadow-sm">
                <div className="space-y-1">
                    <p className="text-sm text-neutral-500">{name}</p>
                    <h1 className="text-xl font-semibold">Sign in</h1>
                    <p className="text-sm text-neutral-600">
                        Enter this install's access token. tools/frame/start.sh names the file that holds it; on the
                        Playground,{' '}
                        <code className="rounded bg-neutral-100 px-1 text-xs">
                            deployments/compose/scripts/control-plane.sh token
                        </code>{' '}
                        prints it.
                    </p>
                </div>
                {problem && (
                    <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
                        Sign-in is not available: {problem}.
                    </p>
                )}
                <form onSubmit={submit} className="space-y-4" noValidate>
                    <div className="space-y-1.5">
                        <label htmlFor="token" className="text-sm font-medium">
                            Access token
                        </label>
                        <input
                            id="token"
                            name="token"
                            type="password"
                            autoComplete="current-password"
                            spellCheck={false}
                            required
                            autoFocus
                            value={form.data.token}
                            onChange={(event) => form.setData('token', event.target.value)}
                            aria-invalid={form.errors.token ? true : undefined}
                            aria-describedby={form.errors.token ? 'token-error' : undefined}
                            className="w-full rounded-md border border-neutral-300 px-3 py-2 font-mono text-sm focus:outline-2 focus:outline-neutral-900 aria-invalid:border-red-500"
                        />
                        {form.errors.token && (
                            <p id="token-error" className="text-sm text-red-700">
                                {form.errors.token}
                            </p>
                        )}
                    </div>
                    <Button type="submit" className="w-full" disabled={form.processing || !!problem}>
                        Sign in
                    </Button>
                </form>
            </div>
        </main>
    );
}
