import { Dialog } from '@base-ui/react/dialog';
import type { ReactNode } from 'react';

// A dialog over the page: focus stays inside it, Escape and the backdrop close it.
export default function Modal({
    open,
    title,
    description,
    onClose,
    children,
}: {
    open: boolean;
    title: string;
    description: ReactNode;
    onClose: () => void;
    children: ReactNode;
}) {
    return (
        <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
            <Dialog.Portal>
                <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40" />
                <Dialog.Popup className="fixed top-1/2 left-1/2 z-50 grid grid-cols-1 max-h-[calc(100dvh-2rem)] w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 gap-4 overflow-y-auto rounded-xl border bg-popover p-5 text-sm text-popover-foreground shadow-lg outline-none">
                    <div className="grid gap-1.5">
                        <Dialog.Title className="text-base font-semibold">{title}</Dialog.Title>
                        <Dialog.Description render={<div />} className="text-muted-foreground">
                            {description}
                        </Dialog.Description>
                    </div>
                    {children}
                </Dialog.Popup>
            </Dialog.Portal>
        </Dialog.Root>
    );
}
