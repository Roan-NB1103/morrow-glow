import { Head, useForm } from '@inertiajs/react';
import { type FormEvent } from 'react';

import Brand from '@/components/Brand';
import { Button } from '@/components/ui/button';

interface Props {
    // Why the server has no token to check against (never the token itself).
    problem: string | null;
}

// Local mode sign-in (ADR-0011): the install's access token, entered once,
// becomes an HttpOnly session cookie; the token is not kept in the browser.
export default function SignIn({ problem }: Props) {
    const form = useForm({ token: '' });

    const submit = (event: FormEvent) => {
        event.preventDefault();
        form.post('/sign-in', { onFinish: () => form.reset('token') });
    };

    return (
        <main className="horizon flex min-h-screen items-center justify-center bg-sidebar p-4 text-foreground">
            <Head title="Sign in" />
            <div className="w-full max-w-sm space-y-6 rounded-lg border bg-card p-6 shadow-sm">
                <div className="space-y-1">
                    <Brand className="mb-5 text-lg" />
                    <h1 className="text-xl font-semibold">Sign in</h1>
                    <p className="text-sm text-muted-foreground">
                        Enter the access token, which{' '}
                        <code className="rounded bg-muted px-1 text-xs">morrow-glow token</code> prints.
                    </p>
                </div>
                {problem && (
                    <p
                        role="alert"
                        className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
                    >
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
                            className="w-full rounded-md border border-input px-3 py-2 font-mono text-sm focus:outline-2 focus:outline-ring aria-invalid:border-destructive"
                        />
                        {form.errors.token && (
                            <p id="token-error" className="text-sm text-destructive">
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
