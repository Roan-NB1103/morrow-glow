interface Props {
    error: {
        status: number;
        message: string;
    };
}

export default function Error({ error }: Props) {
    return (
        <>
            <div className="flex min-h-screen items-center justify-center bg-white px-6 text-neutral-900">
                <main className="flex items-center gap-4 text-neutral-500">
                    <span className="border-r border-neutral-900/10 pr-4 text-lg font-medium text-neutral-900">
                        {error.status}
                    </span>
                    <p className="text-sm">{error.message}</p>
                </main>
            </div>
        </>
    );
}
