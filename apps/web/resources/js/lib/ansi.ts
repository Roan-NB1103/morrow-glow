// Colour sequences (SGR: ESC [ params m) in log text, turned into styled
// segments. The Control Plane has already removed every other control
// sequence; anything this parser does not know is dropped, never shown.

export interface Segment {
    text: string;
    className: string;
}

// Foreground colours chosen for the dark log panel (contrast ≥ 4.5:1 on --mg-console).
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

// The SGR parameters this parser knows (ECMA-48 section 8.3.117; the bright
// colours 90-97 and the extended colours are the common xterm additions).
const CODE = {
    reset: 0,
    bold: 1,
    dim: 2,
    italic: 3,
    underline: 4,
    normalIntensity: 22,
    notItalic: 23,
    notUnderlined: 24,
    foreground: 30, // to 37, in the order of FG
    extendedForeground: 38,
    defaultForeground: 39,
    extendedBackground: 48,
    brightForeground: 90, // to 97, in the order of BRIGHT
} as const;
// Arguments of 38 and 48: `5;n` (a 256-colour index) or `2;r;g;b` (true colour).
const INDEXED = { mode: 5, args: 2 } as const;
const TRUE_COLOUR = { mode: 2, args: 4 } as const;

function apply(style: Style, params: number[]): Style {
    let s = { ...style };
    for (let i = 0; i < params.length; i++) {
        const p = params[i];
        const fg = p - CODE.foreground;
        const bright = p - CODE.brightForeground;
        if (p === CODE.reset) s = { ...PLAIN };
        else if (p === CODE.bold) s.bold = true;
        else if (p === CODE.dim) s.dim = true;
        else if (p === CODE.italic) s.italic = true;
        else if (p === CODE.underline) s.underline = true;
        else if (p === CODE.normalIntensity) s = { ...s, bold: false, dim: false };
        else if (p === CODE.notItalic) s.italic = false;
        else if (p === CODE.notUnderlined) s.underline = false;
        else if (fg >= 0 && fg < FG.length) s.fg = FG[fg];
        else if (bright >= 0 && bright < BRIGHT.length) s.fg = BRIGHT[bright];
        else if (p === CODE.defaultForeground) s.fg = null;
        else if (p === CODE.extendedForeground || p === CODE.extendedBackground) {
            // Only a foreground index into the 16 basic colours is shown; the
            // rest is skipped, with its arguments.
            const mode = params[i + 1];
            const n = params[i + 2];
            if (
                p === CODE.extendedForeground &&
                mode === INDEXED.mode &&
                n !== undefined &&
                n < FG.length + BRIGHT.length
            ) {
                s.fg = n < FG.length ? FG[n] : BRIGHT[n - FG.length];
            }
            i += mode === INDEXED.mode ? INDEXED.args : mode === TRUE_COLOUR.mode ? TRUE_COLOUR.args : 1;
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
