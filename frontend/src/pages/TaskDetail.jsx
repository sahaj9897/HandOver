import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ExternalLink, Loader2 } from "lucide-react";
import {
    approveRun,
    getRunEvents,
    getTask,
    getTaskRuns,
    rejectRun,
    requestChanges,
    stopRun,
} from "../services/api";
import DiffView from "../components/DiffView";
import StatusText from "../components/StatusText";
import {
    CHECK_STATUS,
    isActive,
    LINE,
    MUTED,
    PANEL,
    TASK_STATUS,
    VERDICT,
} from "../components/status";

function Section({ title, children }) {
    return (
        <section className="mt-8">
            <h2 className="text-base font-semibold mb-3">{title}</h2>
            {children}
        </section>
    );
}

function Progress({ events, active }) {
    const steps = events.filter((event) => event.event_type !== "plan");
    const shown = active ? steps.slice(-12) : steps;

    return (
        <ol className="space-y-1.5 text-sm" aria-live="polite">
            {shown.map((event, index) => {
                const problem = event.event_type === "agent_problem";
                const main = event.event_type !== "agent_step" && !problem;
                const current = active && index === shown.length - 1;

                return (
                    <li
                        key={event.id}
                        className={`flex gap-2 break-words ${main ? "" : "pl-5 font-mono text-xs"}`}
                        style={{
                            color: problem ? "#FBBF24" : main ? "#fff" : MUTED,
                        }}
                    >
                        <span className="min-w-0">{event.description}</span>
                        {current && (
                            <Loader2
                                size={14}
                                className="animate-spin flex-none mt-1"
                                aria-hidden="true"
                            />
                        )}
                    </li>
                );
            })}
        </ol>
    );
}

function StopButton({ runId }) {
    const [state, setState] = useState("idle");
    const [error, setError] = useState("");

    async function stop() {
        setState("stopping");
        setError("");
        try {
            await stopRun(runId);
        } catch (err) {
            setState("idle");
            setError(err.message);
        }
    }

    return (
        <div className="mt-5">
            <button
                onClick={stop}
                disabled={state === "stopping"}
                className="border rounded-md px-4 py-2 text-sm disabled:opacity-40"
                style={{ borderColor: LINE }}
            >
                {state === "stopping"
                    ? "Stopping after this step..."
                    : "Stop task"}
            </button>
            {error && (
                <p role="alert" className="text-sm text-red-400 mt-2">
                    {error}
                </p>
            )}
        </div>
    );
}

function Checks({ checks }) {
    return (
        <ul
            className="border rounded-lg overflow-hidden"
            style={{ borderColor: LINE, background: PANEL }}
        >
            {checks.map((check) => (
                <li
                    key={check.name}
                    className="border-b last:border-b-0 px-3 py-2"
                    style={{ borderColor: LINE }}
                >
                    <div className="flex items-center gap-3 text-sm">
                        <span className="flex-1 min-w-0 break-words">
                            {check.name}
                        </span>
                        <StatusText map={CHECK_STATUS} value={check.status} />
                    </div>

                    {check.detail && check.status !== "passed" && (
                        <details open={check.status === "failed"}>
                            <summary
                                className="text-xs cursor-pointer mt-1"
                                style={{ color: MUTED }}
                            >
                                Details
                            </summary>
                            <pre
                                className="text-xs mt-1 whitespace-pre-wrap break-words max-h-60 overflow-y-auto"
                                style={{ color: MUTED }}
                            >
                                {check.detail}
                            </pre>
                        </details>
                    )}
                </li>
            ))}
        </ul>
    );
}

function Decision({ run, connected, onDone }) {
    const [mode, setMode] = useState(null);
    const [feedback, setFeedback] = useState("");
    const [busy, setBusy] = useState("");
    const [error, setError] = useState("");

    const output = run.output_data;
    const verified = output.verification_status === "verified";

    async function act(name, action) {
        setBusy(name);
        setError("");
        try {
            await action();
            setMode(null);
            await onDone();
        } catch (err) {
            setError(err.message);
        } finally {
            setBusy("");
        }
    }

    const secondary = "border rounded-md px-4 py-2 text-sm disabled:opacity-40";

    return (
        <div
            className="sticky bottom-0 mt-8 border-t py-4"
            style={{ background: "#0B0B0D", borderColor: LINE }}
        >
            {error && (
                <p role="alert" className="text-sm text-red-400 mb-3">
                    {error}
                </p>
            )}

            {mode === "changes" ? (
                <form
                    onSubmit={(event) => {
                        event.preventDefault();
                        act("changes", () =>
                            requestChanges(run.id, feedback.trim())
                        );
                    }}
                >
                    <label className="block text-sm">
                        <span className="block mb-1.5">
                            What should HandOver change?
                        </span>
                        <textarea
                            autoFocus
                            rows={3}
                            value={feedback}
                            onChange={(event) => setFeedback(event.target.value)}
                            className="border w-full rounded-md p-3"
                            style={{ background: "#0F0F11", borderColor: LINE }}
                        />
                    </label>
                    <div className="flex gap-2 mt-3">
                        <button
                            type="submit"
                            disabled={busy || feedback.trim().length < 3}
                            className="rounded-md px-4 py-2 text-sm font-semibold disabled:opacity-40"
                            style={{ background: "#FF791A", color: "#140A02" }}
                        >
                            {busy ? "Sending..." : "Send to HandOver"}
                        </button>
                        <button
                            type="button"
                            onClick={() => setMode(null)}
                            className={secondary}
                            style={{ borderColor: LINE }}
                        >
                            Cancel
                        </button>
                    </div>
                </form>
            ) : (
                <div className="flex flex-wrap items-center gap-2">
                    <button
                        onClick={() =>
                            act("approve", () =>
                                approveRun(run.id, output.changes_hash)
                            )
                        }
                        disabled={Boolean(busy) || !connected}
                        className="rounded-md px-4 py-2 text-sm font-semibold disabled:opacity-40"
                        style={{ background: "#FF791A", color: "#140A02" }}
                    >
                        {busy === "approve"
                            ? "Creating pull request..."
                            : verified
                              ? "Approve and create pull request"
                              : "Approve anyway and create pull request"}
                    </button>
                    <button
                        onClick={() => setMode("changes")}
                        disabled={Boolean(busy) || !connected}
                        className={secondary}
                        style={{ borderColor: LINE }}
                    >
                        Request changes
                    </button>
                    <button
                        onClick={() => {
                            if (window.confirm("Reject this change? Nothing will be published.")) {
                                act("reject", () => rejectRun(run.id));
                            }
                        }}
                        disabled={Boolean(busy) || !connected}
                        className={`${secondary} text-red-400`}
                        style={{ borderColor: LINE }}
                    >
                        {busy === "reject" ? "Rejecting..." : "Reject"}
                    </button>
                    <p className="text-xs w-full mt-1" style={{ color: MUTED }}>
                        {connected
                            ? `Approving pushes a new branch and opens a pull request into ${output.repository_branch}. It does not merge.`
                            : "Connect GitHub to approve, reject or request changes."}
                    </p>
                </div>
            )}
        </div>
    );
}

export default function TaskDetail({ taskId, connected, onBack }) {
    const [task, setTask] = useState(null);
    const [runs, setRuns] = useState([]);
    const [events, setEvents] = useState([]);
    const [error, setError] = useState("");
    const [loaded, setLoaded] = useState(false);

    const load = useCallback(async () => {
        const [taskData, runData] = await Promise.all([
            getTask(taskId),
            getTaskRuns(taskId),
        ]);
        const eventData = runData[0] ? await getRunEvents(runData[0].id) : [];

        setTask(taskData);
        setRuns(runData);
        setEvents(eventData);
        setLoaded(true);
        setError("");
        return runData[0]?.status;
    }, [taskId]);

    const run = runs[0];
    const active = !run || isActive(run.status);

    useEffect(() => {
        let timer;
        let stopped = false;

        async function poll() {
            let status = "running";
            try {
                status = await load();
            } catch (err) {
                if (!stopped) setError(err.message);
            }
            if (!stopped && isActive(status || "running")) {
                timer = setTimeout(poll, 2500);
            }
        }

        poll();

        return () => {
            stopped = true;
            clearTimeout(timer);
        };
        // "active" starts polling again after "Request changes".
    }, [load, active]);

    const output = run?.output_data || {};
    const changes = output.changes || [];
    const decision = output.decision;
    const plan = output.plan || events.find((e) => e.event_type === "plan")?.description;

    return (
        <div className="max-w-5xl mx-auto p-5 md:p-8">
            <button
                onClick={onBack}
                className="flex items-center gap-1.5 text-sm mb-4"
                style={{ color: MUTED }}
            >
                <ArrowLeft size={14} /> All tasks
            </button>

            {error && (
                <p role="alert" className="text-sm text-red-400 mb-3">
                    Could not load this task: {error}
                </p>
            )}

            {!loaded ? (
                !error && (
                    <p className="text-sm" style={{ color: MUTED }}>
                        Loading task...
                    </p>
                )
            ) : (
                <>
                    <h1 className="text-xl font-semibold tracking-tight break-words line-clamp-3">
                        {task.title}
                    </h1>
                    <div className="flex flex-wrap gap-x-5 gap-y-1 mt-2">
                        <StatusText map={TASK_STATUS} value={run?.status || "pending"} />
                        {output.verification_status && (
                            <StatusText map={VERDICT} value={output.verification_status} />
                        )}
                    </div>

                    {decision?.pull_request_url && (
                        <a
                            href={decision.pull_request_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 mt-4 text-sm underline"
                        >
                            Open pull request #{decision.pull_request_number}
                            <ExternalLink size={13} />
                        </a>
                    )}

                    {run?.input_data?.feedback && (
                        <p className="text-sm mt-4" style={{ color: MUTED }}>
                            You asked for: {run.input_data.feedback}
                        </p>
                    )}

                    {active ? (
                        <Section title="Progress">
                            <Progress events={events} active />
                            {run?.status === "running" && (
                                <StopButton key={run.id} runId={run.id} />
                            )}
                        </Section>
                    ) : (
                        <>
                            <p className="text-sm mt-4 whitespace-pre-line break-words">
                                {output.summary ||
                                    output.final_response ||
                                    "This task has no result to show."}
                            </p>
                            {output.verification_reason && (
                                <p className="text-sm mt-2" style={{ color: MUTED }}>
                                    {output.verification_reason}
                                </p>
                            )}
                        </>
                    )}

                    {output.review?.issues?.length > 0 &&
                        output.review.status !== "approved" && (
                            <Section title="Open objections from the reviewer">
                                <ul className="text-sm space-y-1.5 list-disc pl-5">
                                    {output.review.issues.map((issue, index) => (
                                        <li key={index}>
                                            <span className="font-mono">{issue.file}</span>:{" "}
                                            {issue.problem}
                                        </li>
                                    ))}
                                </ul>
                            </Section>
                        )}

                    {changes.length > 0 && (
                        <Section
                            title={`${changes.length} changed ${changes.length === 1 ? "file" : "files"}`}
                        >
                            <div className="space-y-3">
                                {changes.map((change) => (
                                    <DiffView key={change.path} change={change} />
                                ))}
                            </div>
                        </Section>
                    )}

                    {output.checks?.length > 0 && (
                        <Section title="Checks">
                            <Checks checks={output.checks} />
                        </Section>
                    )}

                    {(output.not_tested?.length > 0 || output.notes?.length > 0) && (
                        <Section title="Good to know">
                            <ul className="text-sm space-y-1.5 list-disc pl-5">
                                {output.not_tested?.map((text) => (
                                    <li key={text}>Not tested: {text}</li>
                                ))}
                                {output.notes?.map((text) => (
                                    <li key={text} className="break-words">{text}</li>
                                ))}
                            </ul>
                        </Section>
                    )}

                    {output.screenshot && (
                        <Section title="Screenshot from the sandbox">
                            <img
                                src={`data:image/png;base64,${output.screenshot}`}
                                alt="Home page of the running app"
                                className="border rounded-lg max-w-full"
                                style={{ borderColor: LINE }}
                            />
                        </Section>
                    )}

                    {plan && (
                        <Section title="Plan">
                            <p
                                className="text-sm whitespace-pre-line break-words"
                                style={{ color: MUTED }}
                            >
                                {plan}
                            </p>
                        </Section>
                    )}

                    {!active && events.length > 0 && (
                        <details className="mt-8">
                            <summary className="text-sm cursor-pointer" style={{ color: MUTED }}>
                                Show all {events.length} steps
                            </summary>
                            <div className="mt-3">
                                <Progress events={events} active={false} />
                            </div>
                        </details>
                    )}

                    {run?.status === "awaiting_approval" && (
                        <Decision
                            key={run.id}
                            run={run}
                            connected={connected}
                            onDone={load}
                        />
                    )}
                </>
            )}
        </div>
    );
}
