import { type ReactNode, useState } from 'react';

import Modal from '@/components/Modal';
import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';

// Asks before something that a person saved is deleted, and says what stays.
export default function ConfirmDelete({
    title,
    children,
    remove,
    onDone,
    onClose,
}: {
    title: string;
    children: ReactNode;
    remove: () => Promise<unknown>;
    onDone: () => void;
    onClose: () => void;
}) {
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const submit = async () => {
        setBusy(true);
        setProblem(null);
        try {
            await remove();
            onDone();
        } catch (e) {
            setProblem(e instanceof Error ? e.message : String(e));
            setBusy(false);
        }
    };
    return (
        <Modal open title={title} description={children} onClose={() => !busy && onClose()}>
            {problem !== null && (
                <p role="alert" className="break-words text-destructive">
                    Not deleted: {problem}
                </p>
            )}
            {busy && <Waiting reason="pipeline" />}
            <div className="flex justify-end gap-2">
                <Button variant="outline" size="lg" disabled={busy} onClick={onClose}>
                    Cancel
                </Button>
                <Button variant="destructive" size="lg" disabled={busy} onClick={() => void submit()}>
                    {busy ? 'Deleting…' : 'Delete'}
                </Button>
            </div>
        </Modal>
    );
}
