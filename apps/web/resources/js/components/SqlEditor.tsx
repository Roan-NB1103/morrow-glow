import { PostgreSQL, sql } from '@codemirror/lang-sql';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { Compartment, EditorState, Prec, StateEffect, StateField } from '@codemirror/state';
import { Decoration, type DecorationSet, EditorView, keymap, tooltips } from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { basicSetup } from 'codemirror';
import { type Ref, useEffect, useImperativeHandle, useRef } from 'react';

export interface SqlEditorHandle {
    /** Selects a line and moves the cursor there. */
    goTo: (line: number) => void;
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

// A SQL editor (CodeMirror 6). `documentId` names the text being edited: a new
// one starts from `initial` with an empty undo history.
export default function SqlEditor({
    documentId,
    initial,
    tables,
    problemLine,
    onChange,
    onRun,
    ref,
}: {
    documentId: number;
    initial: string;
    /** Names of the Gold tables, offered while typing. */
    tables: string[];
    problemLine: number | null;
    onChange: (text: string) => void;
    onRun: () => void;
    ref?: Ref<SqlEditorHandle>;
}) {
    const host = useRef<HTMLDivElement>(null);
    const view = useRef<EditorView | null>(null);
    const language = useRef(new Compartment());
    const latest = useRef({ onChange, onRun });
    latest.current = { onChange, onRun };
    const names = tables.join(' ');

    const support = (list: string) =>
        sql({
            dialect: PostgreSQL,
            schema: { gold: Object.fromEntries(list.split(' ').map((name) => [name, []])), silver: [], bronze: [] },
        });

    useEffect(() => {
        const state = EditorState.create({
            doc: initial,
            extensions: [
                // Before basicSetup, whose keymap also binds Mod-Enter.
                Prec.highest(
                    keymap.of([
                        {
                            key: 'Mod-Enter',
                            run: (at) => {
                                // Closes an open list of completions, as any cursor move does.
                                at.dispatch({ selection: at.state.selection });
                                latest.current.onRun();
                                return true;
                            },
                        },
                    ]),
                ),
                basicSetup,
                language.current.of(support(names)),
                syntaxHighlighting(colours),
                theme,
                problem,
                // Over the page, not cut off at the editor's edge.
                tooltips({ parent: document.body }),
                EditorView.lineWrapping,
                EditorView.contentAttributes.of({ 'aria-label': 'SQL' }),
                EditorView.updateListener.of((update) => {
                    if (update.docChanged) latest.current.onChange(update.state.doc.toString());
                }),
            ],
        });
        view.current = new EditorView({ state, parent: host.current as HTMLDivElement });
        return () => view.current?.destroy();
    }, [documentId]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        view.current?.dispatch({ effects: language.current.reconfigure(support(names)) });
    }, [names]);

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
    }));

    // 16 px on phones: iOS zooms into a smaller text field.
    return (
        <div
            ref={host}
            className="text-base md:text-[13px] [&_.cm-editor]:max-h-[50vh] [&_.cm-editor]:min-h-52 [&_.cm-scroller]:overflow-auto"
        />
    );
}
