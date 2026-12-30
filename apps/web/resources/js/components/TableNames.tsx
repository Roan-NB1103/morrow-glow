// Full names of tables inside a sentence.
export default function TableNames({ names }: { names: string[] }) {
    return names.map((name, i) => (
        <span key={name}>
            {i > 0 && ', '}
            <span className="font-mono text-xs text-foreground">{name}</span>
        </span>
    ));
}
