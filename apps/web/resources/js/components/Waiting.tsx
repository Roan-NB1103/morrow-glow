import { useEffect, useState } from 'react';

const SECOND_MS = 1000;
/** Most queries answer sooner; a person who waits longer asks whether it still works. */
const QUIET_SECONDS = 4;

/** What the wait is for. The longest times are the Control Plane's limits. */
const REASONS = {
    query: 'A query can take up to 40 seconds when another request comes first.',
    check: 'The query runs once before it is saved. It can take up to 40 seconds when another request comes first.',
    save: 'A save checks the query and loads the pipeline again. It can take up to two minutes.',
    delete: 'The pipeline is loaded again. It can take up to two minutes.',
    draft: 'All values of the table are looked at. It can take up to 40 seconds when another request comes first.',
    pipeline: 'It can take up to 50 seconds when another request comes first.',
    start: 'The orchestrator has not answered yet.',
};

// Says after a few seconds that a request is still being worked on. Mount it
// while the request runs.
export default function Waiting({ reason }: { reason: keyof typeof REASONS }) {
    const [seconds, setSeconds] = useState(0);
    useEffect(() => {
        const since = Date.now();
        const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - since) / SECOND_MS)), SECOND_MS);
        return () => window.clearInterval(timer);
    }, []);
    const long = seconds >= QUIET_SECONDS;
    // The region is there from the start and its text changes once, so a screen reader says it once.
    return (
        <p role="status" className={long ? 'text-xs text-muted-foreground' : 'sr-only'}>
            {long && (
                <>
                    Still working
                    <span aria-hidden className="tabular-nums">
                        {' '}
                        ({seconds} s)
                    </span>
                    . {REASONS[reason]}
                </>
            )}
        </p>
    );
}
