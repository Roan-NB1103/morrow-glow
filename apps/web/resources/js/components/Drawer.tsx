import { Dialog } from '@base-ui/react/dialog';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';

// A panel from the left over the page, for lists that have no room beside the
// text on a narrow screen. Escape, the backdrop and its button close it; its
// contents keep their state while it is closed.
export default function Drawer({
    open,
    title,
    onClose,
    finalFocus,
    children,
}: {
    open: boolean;
    title: string;
    onClose: () => void;
    /** Where the focus goes afterwards; `true` is back to where it was. */
    finalFocus: () => HTMLElement | true;
    children: ReactNode;
}) {
    return (
        <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
            <Dialog.Portal keepMounted>
                <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40" />
                <Dialog.Popup
                    finalFocus={finalFocus}
                    className="fixed inset-y-0 left-0 z-50 flex w-[min(22rem,calc(100vw-3rem))] flex-col gap-3 border-r bg-popover p-4 text-sm text-popover-foreground shadow-lg outline-none"
                >
                    <div className="flex items-center justify-between">
                        <Dialog.Title className="text-base font-semibold">{title}</Dialog.Title>
                        <Dialog.Close render={<Button variant="ghost" size="lg" />}>Close</Dialog.Close>
                    </div>
                    {children}
                </Dialog.Popup>
            </Dialog.Portal>
        </Dialog.Root>
    );
}
