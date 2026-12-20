import { MUTED } from "./status";

export default function StatusText({ map, value }) {
    const [label, color] = map[value] || [value, MUTED];

    return (
        <span className="text-sm whitespace-nowrap" style={{ color }}>
            {label}
        </span>
    );
}
