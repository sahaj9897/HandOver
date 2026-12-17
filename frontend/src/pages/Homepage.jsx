
import { useState, useRef, useEffect } from "react";
import {
    Workflow,
    Plus,
    ListTodo,
    FolderGit2,
    Settings,
    Search,
    GitBranch,
    Lock,
    Globe,
    Check,
    ArrowRight,
    Loader2,
} from "lucide-react";

/* ---------- HandOver backend API ---------- */

const API_BASE = "http://localhost:8000/api/github";

async function gh(path, options = {}) {
    const res = await fetch(`${API_BASE}${path}`, {
        ...options,
        credentials: "include",
        headers: {
            Accept: "application/json",
            ...options.headers,
        },
    });

    const data = await res.json();

    if (!res.ok) {
        throw new Error(
            data.detail || `Backend returned ${res.status}.`
        );
    }

    return data;
}

const NAV = [
    [Plus, "New task"],
    [ListTodo, "Tasks"],
    [FolderGit2, "Repositories"],
    [Settings, "Settings"],
];

export default function HandOver({ onStartTask }) {
    const [repos, setRepos] = useState(null);
    const [connected, setConnected] = useState(false);

    const [loading, setLoading] = useState(true);
    const [branchesLoading, setBranchesLoading] = useState(false);
    const [disconnecting, setDisconnecting] = useState(false);

    const [error, setError] = useState("");
    const [query, setQuery] = useState("");

    const [selected, setSelected] = useState(null);
    const [branches, setBranches] = useState([]);
    const [branch, setBranch] = useState("");

    const [task, setTask] = useState("");
    const [started, setStarted] = useState(false);

    const latest = useRef(null);

    /* ---------- Reset selection ---------- */

    const reset = (list) => {
        latest.current = null;

        setRepos(list);
        setSelected(null);
        setBranches([]);
        setBranch("");
        setQuery("");
        setError("");
        setStarted(false);
        setBranchesLoading(false);
    };

    /* ---------- GitHub OAuth ---------- */

    const connectGitHubOAuth = () => {
        window.location.href =
            "http://localhost:8000/api/github/connect";
    };

    /* ---------- Load connected GitHub repositories ---------- */

    useEffect(() => {
        let cancelled = false;

        async function loadGitHubRepositories() {
            setLoading(true);
            setError("");

            try {
                const status = await gh("/status");

                if (cancelled) return;

                if (!status.connected) {
                    setConnected(false);
                    setRepos(null);
                    return;
                }

                setConnected(true);

                const data = await gh("/repositories");

                if (cancelled) return;

                const formattedRepos = data.repositories.map((r) => ({
                    ...r,
                    id: String(r.id),
                    owner: {
                        login: r.owner,
                    },
                    language: null,
                }));

                setRepos(formattedRepos);
            } catch (err) {
                if (!cancelled) {
                    setError(err.message);
                }
            } finally {
                if (!cancelled) {
                    setLoading(false);
                }
            }
        }

        loadGitHubRepositories();

        return () => {
            cancelled = true;
        };
    }, []);

    /* ---------- Disconnect GitHub ---------- */

    const disconnectGitHub = async () => {
        setDisconnecting(true);
        setError("");

        try {
            await gh("/disconnect", {
                method: "DELETE",
            });

            setConnected(false);
            reset(null);
            setTask("");
        } catch (err) {
            setError(err.message);
        } finally {
            setDisconnecting(false);
        }
    };

    /* ---------- Select repository and load branches ---------- */

    const selectRepo = async (r) => {
        latest.current = r.id;

        setSelected(r);
        setStarted(false);
        setError("");
        setBranches([]);
        setBranch("");
        setBranchesLoading(true);

        try {
            const data = await gh(
                `/repositories/${encodeURIComponent(r.owner.login)}/${encodeURIComponent(r.name)}/branches`
            );

            if (latest.current !== r.id) return;

            const names = data.branches.map((b) => b.name);

            setBranches(names);

            setBranch(
                names.includes(r.default_branch)
                    ? r.default_branch
                    : names[0] || ""
            );
        } catch (err) {
            if (latest.current === r.id) {
                setError(err.message);
            }
        } finally {
            if (latest.current === r.id) {
                setBranchesLoading(false);
            }
        }
    };

    /* ---------- Repository search ---------- */

    const filtered = (repos || []).filter((r) =>
        `${r.owner.login}/${r.name} ${r.description || ""}`
            .toLowerCase()
            .includes(query.toLowerCase())
    );

    /* ---------- Task readiness ---------- */

    const ready = Boolean(
        selected && branch && task.trim()
    );

    const steps = [
        ["Connect GitHub", connected],
        ["Select repository", selected],
        ["Select branch", branch],
        ["Describe task", task.trim()],
        ["Start task", started],
    ];

    /* ---------- Start task ---------- */

    const start = () => {
        if (!ready || started) return;

        onStartTask?.({
            repository: `${selected.owner.login}/${selected.name}`,
            branch,
            task: task.trim(),
        });

        setStarted(true);
    };

    /* ---------- UI ---------- */

    return (
        <div
            className="flex items-stretch min-h-screen"
            style={{
                background: "#0B0B0D",
                color: "#fff",
                fontFamily: "Geist, Inter, system-ui, sans-serif",
            }}
        >
            {/* Sidebar */}

            <aside
                className="w-44 flex-none whitespace-nowrap flex flex-col gap-1 py-3 px-2 border-r"
                style={{ borderColor: "#26262B" }}
            >
                <div className="flex items-center gap-2 px-2 py-1 mb-4">
                    <span
                        className="rounded-md p-1"
                        style={{
                            background: "#FF791A",
                            color: "#140A02",
                        }}
                    >
                        <Workflow size={16} />
                    </span>

                    <span className="font-semibold tracking-tight">
                        HandOver
                    </span>
                </div>

                {NAV.map(([Icon, label], i) => (
                    <button
                        key={label}
                        disabled={i > 0}
                        title={
                            i > 0
                                ? `${label} (coming soon)`
                                : label
                        }
                        className="flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm"
                        style={
                            i === 0
                                ? {
                                      background:
                                          "rgba(255,121,26,0.1)",
                                      boxShadow:
                                          "inset 2px 0 #FF791A",
                                  }
                                : { color: "#8B8B93" }
                        }
                    >
                        <Icon
                            size={16}
                            color={
                                i === 0
                                    ? "#FF791A"
                                    : "currentColor"
                            }
                        />
                        <span>{label}</span>
                    </button>
                ))}
            </aside>

            {/* Main content */}

            <main className="flex-1 min-w-0">
                {/* Header */}

                <header
                    className="border-b px-5 py-3 flex flex-wrap items-center justify-between gap-3"
                    style={{ borderColor: "#26262B" }}
                >
                    <div
                        className="flex items-center gap-2 text-sm"
                        style={{ color: "#8B8B93" }}
                    >
                        <span
                            className={`w-2 h-2 rounded-full ${
                                connected
                                    ? "bg-green-500"
                                    : "bg-gray-600"
                            }`}
                        />

                        {loading
                            ? "Checking GitHub connection..."
                            : connected
                              ? "GitHub connected"
                              : "GitHub not connected"}
                    </div>

                    <button
                        onClick={
                            connected
                                ? disconnectGitHub
                                : connectGitHubOAuth
                        }
                        disabled={loading || disconnecting}
                        className="border hover:opacity-90 disabled:opacity-40 flex items-center gap-2 rounded-md px-3 py-1.5 text-sm"
                        style={{
                            background: "#151518",
                            borderColor: "#26262B",
                        }}
                    >
                        {disconnecting && (
                            <Loader2
                                size={14}
                                className="animate-spin"
                            />
                        )}

                        {connected
                            ? disconnecting
                                ? "Disconnecting..."
                                : "Disconnect GitHub"
                            : "Connect GitHub"}
                    </button>
                </header>

                <div className="max-w-5xl mx-auto p-5 md:p-8">
                    <h1 className="text-2xl font-semibold tracking-tight">
                        What should HandOver work on?
                    </h1>

                    {/* Progress steps */}

                    <ol className="flex flex-wrap gap-x-5 gap-y-2 mt-3 mb-6 text-xs">
                        {steps.map(([label, done], i) => (
                            <li
                                key={label}
                                className="flex items-center gap-1.5"
                                style={{
                                    color: done ? "#fff" : "#8B8B93",
                                }}
                            >
                                {done ? (
                                    <Check
                                        size={13}
                                        style={{ color: "#FF791A" }}
                                    />
                                ) : (
                                    <span>{i + 1}.</span>
                                )}

                                {label}
                            </li>
                        ))}
                    </ol>

                    <div className="flex flex-wrap items-start gap-4">
                        {/* Repository list */}

                        <section
                            className="border rounded-xl overflow-hidden min-w-0"
                            style={{
                                background: "#151518",
                                borderColor: "#26262B",
                                flex: "1 1 260px",
                            }}
                        >
                            <div
                                className="p-3 border-b"
                                style={{ borderColor: "#26262B" }}
                            >
                                <label
                                    className="border focus-within:ring-1 focus-within:ring-orange-500 flex items-center gap-2 rounded-md px-2.5"
                                    style={{
                                        background: "#0F0F11",
                                        borderColor: "#26262B",
                                        color: "#fff",
                                    }}
                                >
                                    <Search
                                        size={14}
                                        style={{ color: "#8B8B93" }}
                                    />

                                    <input
                                        value={query}
                                        onChange={(e) =>
                                            setQuery(e.target.value)
                                        }
                                        disabled={!connected}
                                        placeholder="Search repositories"
                                        aria-label="Search repositories"
                                        className="bg-transparent outline-none py-2 text-sm w-full"
                                    />
                                </label>
                            </div>

                            <div className="overflow-y-auto max-h-96">
                                {!connected ? (
                                    <div className="p-8 text-center">
                                        <p className="text-sm my-3" style={{ color: "#8B8B93" }}>
                                            Connect GitHub to see your repositories.
                                        </p>

                                        <button
                                            onClick={connectGitHubOAuth}
                                            className="hover:opacity-90 rounded-md px-3 py-1.5 text-sm font-medium"
                                            style={{
                                                background: "#FF791A",
                                                color: "#140A02",
                                            }}
                                        >
                                            Connect GitHub
                                        </button>
                                    </div>
                                ) : loading ? (
                                    <div
                                        className="p-8 flex items-center justify-center gap-2 text-sm"
                                        style={{ color: "#8B8B93" }}
                                    >
                                        <Loader2
                                            size={16}
                                            className="animate-spin"
                                        />
                                        Loading repositories...
                                    </div>
                                ) : filtered.length === 0 ? (
                                    <p
                                        className="p-6 text-sm text-center"
                                        style={{ color: "#8B8B93" }}
                                    >
                                        {repos?.length
                                            ? "No repositories match your search."
                                            : "No repositories found in your GitHub account."}
                                    </p>
                                ) : (
                                    filtered.map((r) => (
                                        <button
                                            key={r.id}
                                            onClick={() => selectRepo(r)}
                                            aria-pressed={
                                                selected?.id === r.id
                                            }
                                            className="border-b w-full text-left px-4 py-3 hover:bg-white hover:bg-opacity-5"
                                            style={{
                                                borderColor: "#26262B",
                                                ...(selected?.id === r.id && {
                                                    background:
                                                        "rgba(255,121,26,0.1)",
                                                    boxShadow:
                                                        "inset 2px 0 #FF791A",
                                                }),
                                            }}
                                        >
                                            <div className="flex items-center gap-2 text-sm">
                                                {r.private ? (
                                                    <Lock
                                                        size={13}
                                                        style={{
                                                            color: "#8B8B93",
                                                        }}
                                                    />
                                                ) : (
                                                    <Globe
                                                        size={13}
                                                        style={{
                                                            color: "#8B8B93",
                                                        }}
                                                    />
                                                )}

                                                <span className="truncate">
                                                    <span
                                                        style={{
                                                            color: "#8B8B93",
                                                        }}
                                                    >
                                                        {r.owner.login}/
                                                    </span>
                                                    {r.name}
                                                </span>
                                            </div>

                                            <p
                                                className="text-xs truncate mt-1"
                                                style={{
                                                    color: "#8B8B93",
                                                }}
                                            >
                                                {r.description ||
                                                    "No description"}
                                            </p>
                                        </button>
                                    ))
                                )}
                            </div>
                        </section>

                        {/* Repository details and task */}

                        <section
                            className="border rounded-xl p-5 min-w-0 space-y-5"
                            style={{
                                background: "#151518",
                                borderColor: "#26262B",
                                flex: "2 1 340px",
                            }}
                        >
                            {selected ? (
                                <div
                                    className="border-b pb-4"
                                    style={{ borderColor: "#26262B" }}
                                >
                                    <dl className="grid grid-cols-2 gap-3 text-sm">
                                        {[
                                            [
                                                "Owner",
                                                selected.owner.login,
                                            ],
                                            ["Name", selected.name],
                                            [
                                                "Language",
                                                selected.language ||
                                                    "Not detected",
                                            ],
                                            [
                                                "Visibility",
                                                selected.private
                                                    ? "Private"
                                                    : "Public",
                                            ],
                                        ].map(([k, v]) => (
                                            <div
                                                key={k}
                                                className="min-w-0"
                                            >
                                                <dt
                                                    className="text-xs"
                                                    style={{
                                                        color: "#8B8B93",
                                                    }}
                                                >
                                                    {k}
                                                </dt>

                                                <dd className="truncate">
                                                    {v}
                                                </dd>
                                            </div>
                                        ))}
                                    </dl>

                                    <p
                                        className="text-sm mt-3"
                                        style={{ color: "#8B8B93" }}
                                    >
                                        {selected.description ||
                                            "No description"}
                                    </p>
                                </div>
                            ) : (
                                <p
                                    className="text-sm"
                                    style={{ color: "#8B8B93" }}
                                >
                                    Select a repository to see its details.
                                </p>
                            )}

                            {/* Branch selector */}

                            <label className="block text-sm">
                                <span className="flex items-center gap-1.5 mb-1.5">
                                    <GitBranch
                                        size={14}
                                        style={{ color: "#FF791A" }}
                                    />
                                    Branch
                                </span>

                                <select
                                    value={branch}
                                    disabled={
                                        !selected ||
                                        branchesLoading ||
                                        !branches.length
                                    }
                                    onChange={(e) => {
                                        setBranch(e.target.value);
                                        setStarted(false);
                                    }}
                                    className="border focus:ring-1 focus:ring-orange-500 w-full rounded-md px-2.5 py-2"
                                    style={{
                                        background: "#0F0F11",
                                        borderColor: "#26262B",
                                        color: "#fff",
                                    }}
                                >
                                    {!branches.length && (
                                        <option value="">
                                            {branchesLoading
                                                ? "Loading branches..."
                                                : selected
                                                  ? "No branches found"
                                                  : "Select a repository first"}
                                        </option>
                                    )}

                                    {branches.map((b) => (
                                        <option key={b} value={b}>
                                            {b}
                                        </option>
                                    ))}
                                </select>
                            </label>

                            {/* Task description */}

                            <label className="block text-sm">
                                <span className="block mb-1.5">
                                    Task description
                                </span>

                                <textarea
                                    value={task}
                                    rows={8}
                                    disabled={!branch}
                                    onChange={(e) => {
                                        setTask(e.target.value);
                                        setStarted(false);
                                    }}
                                    onKeyDown={(e) =>
                                        (e.metaKey || e.ctrlKey) &&
                                        e.key === "Enter" &&
                                        start()
                                    }
                                    placeholder={
                                        branch
                                            ? "Fix the flaky checkout test, find the root cause, and add a regression test."
                                            : "Choose a repository and branch first."
                                    }
                                    className="border focus:ring-1 focus:ring-orange-500 w-full rounded-md p-3 leading-relaxed resize-y"
                                    style={{
                                        background: "#0F0F11",
                                        borderColor: "#26262B",
                                        color: "#fff",
                                    }}
                                />
                            </label>

                            {/* Error message */}

                            {error && (
                                <p
                                    role="alert"
                                    className="text-sm text-red-400"
                                >
                                    {error}
                                </p>
                            )}

                            {/* Start task */}

                            <div className="flex items-center justify-between gap-3">
                                <span
                                    className="text-xs"
                                    style={{ color: "#8B8B93" }}
                                    role="status"
                                >
                                    {started
                                        ? `Task submitted on ${branch}.`
                                        : "⌘/Ctrl + Enter to start"}
                                </span>

                                <button
                                    onClick={start}
                                    disabled={!ready || started}
                                    className="hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-2 rounded-md px-4 py-2 text-sm font-semibold"
                                    style={{
                                        background: "#FF791A",
                                        color: "#140A02",
                                    }}
                                >
                                    {started ? (
                                        <>
                                            Task started{" "}
                                            <Check size={15} />
                                        </>
                                    ) : (
                                        <>
                                            Start Task{" "}
                                            <ArrowRight size={15} />
                                        </>
                                    )}
                                </button>
                            </div>
                        </section>
                    </div>
                </div>
            </main>
        </div>
    );
}
