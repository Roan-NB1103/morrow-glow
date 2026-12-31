import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
    formatValue,
    type Grain,
    groupNames,
    pointName,
    pointsOf,
    type Result,
    type Series,
    type Unit,
} from '@/lib/metrics';

const NUMBER = 'text-right tabular-nums';
const SCROLL = 'max-h-[28rem] overflow-auto rounded-md border';

/** The values by time: of the whole, or of the drawn groups. */
export function TimeTable({
    result,
    grain,
    unit,
    label,
    series,
}: {
    result: Result;
    grain: Grain;
    unit: Unit;
    label: string;
    /** The drawn groups; empty for the whole. */
    series: Series[];
}) {
    const text = new Map(
        series.length === 0
            ? result.line.map((p) => [`${p.start} 0`, p.values[0]])
            : result.points.map((p) => [`${p.start} ${p.group}`, p.values[0]]),
    );
    const columns = series.length === 0 ? [label] : series.map((s) => s.name);
    return (
        <div className={SCROLL}>
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead className="capitalize">{grain}</TableHead>
                        {columns.map((name, i) => (
                            <TableHead key={i} className="text-right">
                                {name}
                            </TableHead>
                        ))}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {pointsOf(result, grain, false).map((p) => (
                        <TableRow key={p.start}>
                            <TableCell>
                                {pointName(p.start, grain)}
                                {!p.complete && <span className="text-muted-foreground"> (not complete)</span>}
                            </TableCell>
                            {columns.map((_, i) => (
                                <TableCell key={i} className={NUMBER}>
                                    {formatValue(text.get(`${p.start} ${i}`) ?? null, unit)}
                                </TableCell>
                            ))}
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}

/** The groups over the whole period, the largest first; `bars` draws them too. */
export function GroupTable({
    result,
    unit,
    label,
    dimension,
    bars,
}: {
    result: Result;
    unit: Unit;
    label: string;
    dimension: string;
    bars: boolean;
}) {
    const names = groupNames(result);
    const sizes = result.groups.map((g) => Math.max(0, Number(g.values[0] ?? 0)));
    const largest = Math.max(...sizes, 0);
    const PERCENT = 100;
    return (
        <div className={bars ? '' : SCROLL}>
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead className={`w-10 ${NUMBER}`}>#</TableHead>
                        <TableHead>{dimension}</TableHead>
                        {bars && <TableHead className="w-1/2" aria-hidden />}
                        <TableHead className="text-right">{label}</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {result.groups.map((group, i) => (
                        <TableRow key={group.keys[0] ?? 'none'}>
                            <TableCell className={`text-muted-foreground ${NUMBER}`}>{i + 1}</TableCell>
                            <TableCell className={group.keys[0] === null ? 'text-muted-foreground italic' : ''}>
                                {names[i]}
                            </TableCell>
                            {bars && (
                                <TableCell aria-hidden>
                                    <div
                                        className="h-4 rounded-r bg-(--series-1)"
                                        style={{ width: `${largest === 0 ? 0 : (sizes[i] / largest) * PERCENT}%` }}
                                    />
                                </TableCell>
                            )}
                            <TableCell className={NUMBER}>{formatValue(group.values[0], unit)}</TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}
