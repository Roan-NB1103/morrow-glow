import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

export default function ControlPlaneError({ error }: { error: string }) {
    return (
        <Card role="alert" className="ring-destructive/40">
            <CardHeader>
                <CardTitle>Control Plane unavailable</CardTitle>
                <CardDescription>{error}</CardDescription>
            </CardHeader>
        </Card>
    );
}
