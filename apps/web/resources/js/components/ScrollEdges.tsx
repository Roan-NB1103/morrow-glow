import { type ReactNode, useEffect, useRef } from 'react';

// Content that can be wider than its place and then scrolls sideways. The side
// with more to see fades out, because many systems show no scroll bar.
export default function ScrollEdges({ children }: { children: ReactNode }) {
    const box = useRef<HTMLDivElement>(null);
    const content = useRef<HTMLDivElement>(null);
    useEffect(() => {
        const at = box.current;
        if (at === null || content.current === null) return;
        const mark = () => {
            const left = Math.abs(at.scrollLeft);
            // 1 px: a zoomed page scrolls by fractions of a pixel.
            at.toggleAttribute('data-more-before', left > 1);
            at.toggleAttribute('data-more-after', left + at.clientWidth < at.scrollWidth - 1);
        };
        const observer = new ResizeObserver(mark); // it also calls once at the start
        observer.observe(at);
        observer.observe(content.current);
        at.addEventListener('scroll', mark, { passive: true });
        return () => {
            observer.disconnect();
            at.removeEventListener('scroll', mark);
        };
    }, []);
    return (
        <div ref={box} className="scroll-edges overflow-x-auto">
            <div ref={content} className="w-max min-w-full">
                {children}
            </div>
        </div>
    );
}
