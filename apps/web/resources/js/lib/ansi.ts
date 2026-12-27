// Colour sequences (SGR: ESC [ params m) in log text, turned into styled
// segments. The Control Plane has already removed every other control
// sequence; anything this parser does not know is dropped, never shown.

export interface Segment {
    text: string;
    className: string;
}

// Foreground colours chosen for the dark log panel (contrast ≥ 4.5:1 on neutral-950).
const FG = [
    'text-neutral-400', // black: lifted so that it stays readable
    'text-red-400',
    'text-green-400',
    'text-yellow-300',
    'text-sky-400',
    'text-fuchsia-400',
    'text-cyan-300',
    'text-neutral-200',
];
const BRIGHT = [
    'text-neutral-300',
    'text-red-300',
    'text-green-300',
    'text-yellow-200',
    'text-sky-300',
    'text-fuchsia-300',
    'text-cyan-200',
    'text-white',
];

interface Style {
    fg: string | null;
    bold: boolean;
    dim: boolean;
    italic: boolean;
    underline: boolean;
}

const PLAIN: Style = { fg: null, bold: false, dim: false, italic: false, underline: false };

function classes(s: Style): string {
    return [s.fg, s.bold && 'font-bold', s.dim && 'opacity-70', s.italic && 'italic', s.underline && 'underline']
        .filter(Boolean)
        .join(' ');
}

function apply(style: Style, params: number[]): Style {
    let s = { ...style };
    for (let i = 0; i < params.length; i++) {
        const p = params[i];
        if (p === 0) s = { ...PLAIN };
        else if (p === 1) s.bold = true;
        else if (p === 2) s.dim = true;
        else if (p === 3) s.italic = true;
        else if (p === 4) s.underline = true;
        else if (p === 22) s = { ...s, bold: false, dim: false };
        else if (p === 23) s.italic = false;
        else if (p === 24) s.underline = false;
        else if (p >= 30 && p <= 37) s.fg = FG[p - 30];
        else if (p >= 90 && p <= 97) s.fg = BRIGHT[p - 90];
        else if (p === 39) s.fg = null;
        else if (p === 38 || p === 48) {
            // 256-colour (5;n) or true colour (2;r;g;b): skipped, with their arguments.
            const mode = params[i + 1];
            if (p === 38 && mode === 5 && params[i + 2] !== undefined && params[i + 2] < 16) {
                const n = params[i + 2];
                s.fg = n < 8 ? FG[n] : BRIGHT[n - 8];
            }
            i += mode === 5 ? 2 : mode === 2 ? 4 : 1;
        }
    }
    return s;
}

const SGR = /\x1b\[([0-9;]*)m/g; // eslint-disable-line no-control-regex

/** One line's segments; `style` carries over from the line before. */
export function parseLine(line: string, style: Style = PLAIN): { segments: Segment[]; style: Style } {
    const segments: Segment[] = [];
    let last = 0;
    let current = style;
    for (const match of line.matchAll(SGR)) {
        if (match.index > last) segments.push({ text: line.slice(last, match.index), className: classes(current) });
        const params = match[1] === '' ? [0] : match[1].split(';').map((n) => Number(n) || 0);
        current = apply(current, params);
        last = match.index + match[0].length;
    }
    if (last < line.length) segments.push({ text: line.slice(last), className: classes(current) });
    // eslint-disable-next-line no-control-regex
    return { segments: segments.map((s) => ({ ...s, text: s.text.replace(/\x1b/g, '') })), style: current };
}

/** Text without colour sequences: for search and downloads. */
export function plain(text: string): string {
    return text.replace(SGR, '');
}

export { PLAIN };
export type { Style };
