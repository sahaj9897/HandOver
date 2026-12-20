import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { LINE, MUTED, PANEL } from "./status";

// Turns a unified diff into lines with their old and new line numbers.
function parse(diff) {
    const lines = [];
    let before = 0;
    let after = 0;
    let inside = false;

    for (const text of diff.replace(/\n$/, "").split("\n")) {
        const hunk = text.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)/);

        if (hunk) {
            inside = true;
            before = Number(hunk[1]);
            after = Number(hunk[2]);
            lines.push({ kind: "hunk", text: hunk[3].trim() || "..." });
        } else if (!inside || text.startsWith("\\")) {
            continue;
        } else if (text.startsWith("+")) {
            lines.push({ kind: "added", after: after++, text: text.slice(1) });
        } else if (text.startsWith("-")) {
            lines.push({ kind: "removed", before: before++, text: text.slice(1) });
        } else {
            lines.push({
                kind: "same",
                before: before++,
                after: after++,
                text: text.slice(1),
            });
        }
    }

    return lines;
}

const BACKGROUND = {
    added: "rgba(74,222,128,0.12)",
    removed: "rgba(248,113,113,0.13)",
    hunk: "#1C1C21",
};

const SIGN = { added: "+", removed: "-", same: " ", hunk: "" };

export default function DiffView({ change }) {
    const size = change.additions + change.deletions;
    const [open, setOpen] = useState(size <= 400);
    const lines = open ? parse(change.diff) : [];

    return (
        <div
            className="border rounded-lg overflow-hidden"
            style={{ borderColor: LINE, background: PANEL }}
        >
            <button
                onClick={() => setOpen(!open)}
                aria-expanded={open}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-left"
            >
                {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                <span className="font-mono break-all flex-1">{change.path}</span>
                {change.status !== "modified" && (
                    <span style={{ color: MUTED }}>{change.status}</span>
                )}
                <span className="text-green-400">+{change.additions}</span>
                <span className="text-red-400">-{change.deletions}</span>
            </button>

            {open && (
                <div
                    className="overflow-x-auto border-t"
                    style={{ borderColor: LINE }}
                    tabIndex={0}
                    role="region"
                    aria-label={`Changes in ${change.path}`}
                >
                    {lines.length === 0 ? (
                        <p className="px-3 py-2 text-sm" style={{ color: MUTED }}>
                            {change.diff.startsWith("Binary")
                                ? "This is a binary file, so there is no text to show."
                                : "The file has no text changes."}
                        </p>
                    ) : (
                        <table className="w-full font-mono text-xs border-collapse">
                            <tbody>
                                {lines.map((line, index) => (
                                    <tr
                                        key={index}
                                        style={{ background: BACKGROUND[line.kind] }}
                                    >
                                        {[line.before, line.after].map((n, i) => (
                                            <td
                                                key={i}
                                                className="w-10 px-2 text-right select-none align-top"
                                                style={{ color: MUTED }}
                                            >
                                                {n}
                                            </td>
                                        ))}
                                        <td
                                            className="pr-3 py-px whitespace-pre"
                                            style={
                                                line.kind === "hunk"
                                                    ? { color: MUTED }
                                                    : undefined
                                            }
                                        >
                                            <span className="inline-block w-4 select-none">
                                                {SIGN[line.kind]}
                                            </span>
                                            {line.text.replace(/\r$/, "")}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    )}
                </div>
            )}
        </div>
    );
}
