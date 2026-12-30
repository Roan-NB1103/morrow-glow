import { PostgreSQL, sql } from '@codemirror/lang-sql';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { EditorState, Prec, type Range, StateEffect, StateField } from '@codemirror/state';
import { Decoration, type DecorationSet, EditorView, keymap, tooltips } from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { basicSetup } from 'codemirror';
import { type Ref, useEffect, useImperativeHandle, useRef } from 'react';

import { complete } from '@/lib/completion';
import { READS_BRONZE, type Table, type Warning } from '@/lib/editor';
import { namesBronze, placeOf, standsAlone } from '@/lib/sqlText';

export interface SqlEditorHandle {
    /** Selects a line and moves the cursor there. */
    goTo: (line: number) => void;
    /** Writes a name at the cursor, apart from the words beside it, and goes on typing after it. */
    insert: (name: string) => void;
    /**
     * Marks the places that the warnings about `sent` are about, and forgets
     * earlier marks. Returns the ids that have a place: a name is marked only
     * where the text up to it is still the one that was sent.
     */
    mark: (sent: string, warnings: (Warning & { id: number })[]) => number[];
    /**
     * Writes another text at marked places, as one step to undo. A caution
     * about a Bronze table stays when only its schema was written before it.
     */
    replace: (texts: Map<number, string>) => void;
    /** Moves the cursor to a marked place. */
    goToMark: (id: number) => void;
    focus: () => void;
    /** The element that takes the text. */
    element: () => HTMLElement | null;
}

// Colours come from the page's theme (app.css), so light and dark need no second editor theme.
const theme = EditorView.theme({
    '&': { backgroundColor: 'transparent', color: 'var(--foreground)' },
    '&.cm-focused': { outline: 'none' },
    '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.6' },
    '.cm-content': { caretColor: 'var(--foreground)', padding: '0.75rem 0' },
    '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--foreground)' },
    '.cm-gutters': { backgroundColor: 'transparent', color: 'var(--muted-foreground)', border: 'none' },
    '.cm-activeLine, .cm-activeLineGutter': {
        backgroundColor: 'color-mix(in oklch, var(--foreground) 4%, transparent)',
    },
    '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground': {
        backgroundColor: 'color-mix(in oklch, var(--series-1) 25%, transparent)',
    },
    '.cm-line.cm-problem': { backgroundColor: 'color-mix(in oklch, var(--destructive) 14%, transparent)' },
    '.cm-hint': {
        textDecoration: 'underline wavy var(--warning)',
        textDecorationSkipInk: 'none',
        textUnderlineOffset: '0.25em',
        backgroundColor: 'color-mix(in oklch, var(--warning) 14%, transparent)',
        borderRadius: '2px',
    },
    '.cm-panels, .cm-tooltip': {
        backgroundColor: 'var(--popover)',
        color: 'var(--popover-foreground)',
        borderColor: 'var(--border)',
    },
    '.cm-tooltip-autocomplete ul li[aria-selected]': {
        backgroundColor: 'var(--accent)',
        color: 'var(--accent-foreground)',
    },
    '&.cm-focused .cm-matchingBracket': {
        backgroundColor: 'color-mix(in oklch, var(--foreground) 14%, transparent)',
    },
});
const colours = HighlightStyle.define([
    { tag: [tags.keyword, tags.operatorKeyword], color: 'var(--code-keyword)' },
    { tag: [tags.string, tags.special(tags.string)], color: 'var(--code-string)' },
    { tag: [tags.number, tags.bool, tags.null], color: 'var(--code-number)' },
    { tag: tags.comment, color: 'var(--muted-foreground)' },
    { tag: [tags.typeName, tags.standard(tags.name)], color: 'var(--code-type)' },
]);

// Closes the list of completions and drops those still on their way, as any
// cursor move does, whichever source they come from.
const closeCompletions = (view: EditorView) => view.dispatch({ selection: view.state.selection });

const markProblem = StateEffect.define<number | null>();
const problem = StateField.define<DecorationSet>({
    create: () => Decoration.none,
    update(value, transaction) {
        for (const effect of transaction.effects) {
            if (!effect.is(markProblem)) continue;
            const { doc } = transaction.state;
            if (effect.value === null || effect.value > doc.lines) return Decoration.none;
            return Decoration.set([Decoration.line({ class: 'cm-problem' }).range(doc.line(effect.value).from)]);
        }
        return transaction.docChanged ? Decoration.none : value;
    },
    provide: (field) => EditorView.decorations.from(field),
});

type Marked = Pick<Warning, 'code' | 'name' | 'message'> & { id: number };
const hintMark = (mark: Marked) =>
    Decoration.mark({ class: 'cm-hint', attributes: { title: mark.message }, name: mark.name, mark });
const setHints = StateEffect.define<DecorationSet>();
const keepHints = StateEffect.define<Range<Decoration>[]>();
// The marked names. One goes when its text changes or a schema is written before it.
const hints = StateField.define<DecorationSet>({
    create: () => Decoration.none,
    update(value, transaction) {
        for (const effect of transaction.effects) if (effect.is(setHints)) return effect.value;
        if (!transaction.docChanged || value.size === 0) return value;
        const doc = transaction.newDoc;
        return value.map(transaction.changes).update({
            add: transaction.effects.flatMap((effect) => (effect.is(keepHints) ? effect.value : [])),
            sort: true,
            filter: (from, to, { spec }) =>
                doc.sliceString(from, to) === spec.name &&
                standsAlone(doc.sliceString(from - 1, from), doc.sliceString(to, to + 1)),
        });
    },
    provide: (field) => EditorView.decorations.from(field),
});
interface Place {
    from: number;
    to: number;
    mark: Marked;
}
function hinted(state: EditorState): Map<number, Place> {
    const found = new Map<number, Place>();
    state.field(hints).between(0, state.doc.length, (from, to, { spec }) => {
        found.set(spec.mark.id, { from, to, mark: spec.mark });
    });
    return found;
}

// A SQL editor (CodeMirror 6). `documentId` names the text being edited: a new
// one starts from `initial` with an empty undo history.
export default function SqlEditor({
    documentId,
    initial,
    tables,
    problemLine,
    onChange,
    onHints,
    onRun,
    ref,
}: {
    documentId: number;
    initial: string;
    /** The declared tables, offered while typing. */
    tables: Table[];
    problemLine: number | null;
    onChange: (text: string) => void;
    /** The ids that are still marked, after some of them went. */
    onHints: (ids: number[]) => void;
    onRun: () => void;
    ref?: Ref<SqlEditorHandle>;
}) {
    const host = useRef<HTMLDivElement>(null);
    const view = useRef<EditorView | null>(null);
    const latest = useRef({ onChange, onHints, onRun, tables });
    latest.current = { onChange, onHints, onRun, tables };

    useEffect(() => {
        const state = EditorState.create({
            doc: initial,
            // At the end: a table chosen before the first click is written there, not before the text.
            selection: { anchor: initial.length },
            extensions: [
                // Before basicSetup, whose keymap also binds Mod-Enter.
                Prec.highest(
                    keymap.of([
                        {
                            key: 'Mod-Enter',
                            run: (at) => {
                                closeCompletions(at);
                                latest.current.onRun();
                                return true;
                            },
                        },
                    ]),
                ),
                basicSetup,
                sql({ dialect: PostgreSQL }),
                PostgreSQL.language.data.of({
                    autocomplete: (context: Parameters<typeof complete>[0]) => complete(context, latest.current.tables),
                }),
                // CodeMirror closes only a list that is open when the focus leaves. One that is still
                // on its way (it comes a moment after the typing) would open over a dialog.
                EditorView.domEventHandlers({
                    // Later: the focus can leave while the view is updating, when it takes no change.
                    blur: (_, at) => void setTimeout(() => closeCompletions(at)),
                }),
                syntaxHighlighting(colours),
                theme,
                problem,
                hints,
                // Over the page, not cut off at the editor's edge.
                tooltips({ parent: document.body }),
                EditorView.lineWrapping,
                EditorView.contentAttributes.of({ 'aria-label': 'SQL' }),
                EditorView.updateListener.of((update) => {
                    if (update.docChanged) latest.current.onChange(update.state.doc.toString());
                    if (update.startState.field(hints) !== update.state.field(hints)) {
                        latest.current.onHints([...hinted(update.state).keys()]);
                    }
                }),
            ],
        });
        view.current = new EditorView({ state, parent: host.current as HTMLDivElement });
        return () => view.current?.destroy();
    }, [documentId]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        view.current?.dispatch({ effects: markProblem.of(problemLine) });
    }, [problemLine, documentId]);

    useImperativeHandle(ref, () => ({
        goTo(number) {
            const editor = view.current;
            if (editor === null || number > editor.state.doc.lines) return;
            const line = editor.state.doc.line(number);
            editor.dispatch({ selection: { anchor: line.from, head: line.to }, scrollIntoView: true });
            editor.focus();
        },
        insert(name) {
            const editor = view.current;
            if (editor === null) return;
            const { from, to } = editor.state.selection.main;
            const { doc } = editor.state;
            const before = /[\p{L}\p{N}_$",]/u.test(doc.sliceString(from - 1, from)) ? ' ' : '';
            const after = /^[\p{L}\p{N}_$"]/u.test(doc.sliceString(to, to + 1)) ? ' ' : '';
            const insert = before + name + after;
            editor.dispatch({
                changes: { from, to, insert },
                selection: { anchor: from + insert.length },
                scrollIntoView: true,
                userEvent: 'input.complete',
            });
            editor.focus();
        },
        mark(sent, warnings) {
            const editor = view.current;
            if (editor === null) return [];
            const text = editor.state.doc.toString();
            const ranges = warnings.flatMap(({ id, code, name, message, ...at }) => {
                const place = placeOf(sent, { ...at, name });
                if (place === null || text.slice(0, place.to) !== sent.slice(0, place.to)) return [];
                const { from, to } = place;
                if (!standsAlone(text.slice(from - 1, from), text.slice(to, to + 1))) return [];
                return hintMark({ id, code, name, message }).range(from, to);
            });
            editor.dispatch({ effects: setHints.of(Decoration.set(ranges, true)) });
            return [...hinted(editor.state).keys()];
        },
        replace(texts) {
            const editor = view.current;
            if (editor === null) return;
            const marked = [...hinted(editor.state)];
            const written = marked.flatMap(([id, place]) => {
                const insert = texts.get(id);
                return insert === undefined ? [] : { from: place.from, to: place.to, insert };
            });
            const changes = editor.state.changes(written);
            const kept = marked.flatMap(([id, { from, mark }]) => {
                const insert = written.find((w) => w.from === from)?.insert;
                if (texts.has(id) || mark.code !== READS_BRONZE || insert === undefined || !namesBronze(insert))
                    return [];
                const start = changes.mapPos(from, -1); // before the text written there
                return hintMark({ ...mark, name: insert }).range(start, start + insert.length);
            });
            editor.dispatch({ changes, effects: keepHints.of(kept), userEvent: 'input.complete' });
        },
        goToMark(id) {
            const editor = view.current;
            const place = editor === null ? undefined : hinted(editor.state).get(id);
            if (editor === null || place === undefined) return;
            editor.dispatch({ selection: { anchor: place.from, head: place.to }, scrollIntoView: true });
            editor.focus();
        },
        focus: () => view.current?.focus(),
        element: () => view.current?.contentDOM ?? null,
    }));

    // 16 px on phones: iOS zooms into a smaller text field.
    return (
        <div
            ref={host}
            className="text-base md:text-[13px] [&_.cm-editor]:max-h-[50vh] [&_.cm-editor]:min-h-52 [&_.cm-scroller]:overflow-auto"
        />
    );
}
