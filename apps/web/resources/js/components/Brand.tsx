import { Head } from '@inertiajs/react';

import icon from '../../../../../brand/icon.svg';

// The sign and the name; the sign is also the browser tab's.
export default function Brand({ className = '' }: { className?: string }) {
    return (
        <p className={`flex items-center gap-2.5 font-(family-name:--mg-font-logo) font-semibold ${className}`}>
            <Head>
                <link head-key="icon" rel="icon" type="image/svg+xml" href={icon} />
            </Head>
            <img src={icon} alt="" className="size-7" />
            MorrowGlow
        </p>
    );
}
