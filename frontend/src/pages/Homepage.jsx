import { useState, useRef } from "react";
import {
    Workflow, Plus, ListTodo, FolderGit2, Settings, Search, GitBranch,
    Lock, Globe, Check, ArrowRight, Loader2, X,
} from "lucide-react";

/* ---------- GitHub data ---------- */
async function gh(path, token) {
    const res = await fetch(`https://api.github.com${path}`, {
        headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json" },
    });
    if (!res.ok) throw new Error(res.status === 401 ? "That token was rejected. Check it and try again." : `GitHub returned ${res.status}.`);
    return res.json();
}



const repo = (owner, name, description, language, isPrivate, branches) => ({
    id: `${owner}/${name}`, owner: { login: owner }, name, description, language,
    private: isPrivate, default_branch: branches[0], branches,
});

const DEMO = [
    repo("acme", "web-dashboard", "Customer analytics dashboard", "TypeScript", true, ["main", "develop", "feat/billing"]),
    repo("acme", "payments-api", "Payment processing and webhooks service", "Go", true, ["main", "staging"]),
    repo("acme", "ml-pipeline", "Nightly training and evaluation jobs", "Python", true, ["main", "experiment/v2"]),
    repo("acme", "design-system", "Shared React components and tokens", "JavaScript", false, ["main", "next"]),
];

const NAV = [[Plus, "New task"], [ListTodo, "Tasks"], [FolderGit2, "Repositories"], [Settings, "Settings"]];

export default function HandOver({ onStartTask }) {
    const [repos, setRepos] = useState(null); // null = not connected
    const [token, setToken] = useState("");
    const [modal, setModal] = useState(false);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [query, setQuery] = useState("");
    const [selected, setSelected] = useState(null);
    const [branches, setBranches] = useState([]);
    const [branch, setBranch] = useState("");
    const [task, setTask] = useState("");
    const [started, setStarted] = useState(false);
    const latest = useRef(null); // ignores stale branch responses

    const reset = (list) => {
        latest.current = null;
        setRepos(list); setSelected(null); setBranches([]); setBranch("");
        setQuery(""); setError(""); setStarted(false); setModal(false);
    };

    const connectGitHubOAuth = () => {
        window.location.href = "http://localhost:8000/api/github/connect";
    };

    const connect = async () => {
        if (!token.trim()) return;
        setLoading(true); setError("");
        try {
            reset(await gh("/user/repos?per_page=100&sort=updated", token.trim()));
        } catch (e) {
            setError(e instanceof TypeError ? "Couldn’t reach GitHub from here. Run the app locally, or use demo data." : e.message);
        } finally {
            setLoading(false);
        }
    };

    const selectRepo = async (r) => {
        latest.current = r.id;
        setSelected(r); setStarted(false); setError("");
        if (r.branches) { setBranches(r.branches); setBranch(r.default_branch); return; }
        setBranches([]); setBranch("");
        try {
            const data = await gh(`/repos/${r.owner.login}/${r.name}/branches?per_page=100`, token.trim());
            if (latest.current !== r.id) return;
            const names = data.map((b) => b.name);
            setBranches(names);
            setBranch(names.includes(r.default_branch) ? r.default_branch : names[0] || "");
        } catch {
            if (latest.current === r.id) setError("Couldn’t load branches. Select the repository again.");
        }
    };

    const filtered = (repos || []).filter((r) =>
        `${r.owner.login}/${r.name} ${r.description || ""}`.toLowerCase().includes(query.toLowerCase())
    );
    const ready = selected && branch && task.trim();
    const steps = [["Connect GitHub", repos], ["Select repository", selected], ["Select branch", branch], ["Describe task", task.trim()], ["Start task", started]];

    const start = () => {
        if (!ready) return;
        onStartTask?.({ repository: `${selected.owner.login}/${selected.name}`, branch, task: task.trim() });
        setStarted(true);
    };

    return (
        <div className="flex items-stretch min-h-screen" style={{ background: "#0B0B0D", color: "#fff", fontFamily: "Geist, Inter, system-ui, sans-serif" }}>

            <aside className="w-44 flex-none whitespace-nowrap flex flex-col gap-1 py-3 px-2 border-r" style={{ borderColor: "#26262B" }}>
                <div className="flex items-center gap-2 px-2 py-1 mb-4">
                    <span className="hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed rounded-md p-1" style={{ background: "#FF791A", color: "#140A02" }}><Workflow size={16} /></span>
                    <span className="font-semibold tracking-tight">HandOver</span>
                </div>
                {NAV.map(([Icon, label], i) => (
                    <button key={label} disabled={i > 0} title={i > 0 ? `${label} (coming soon)` : label}
                        className={`flex items-center gap-2.5 px-2.5 py-2 rounded-md text-sm`} style={i === 0 ? { background: "rgba(255,121,26,0.1)", boxShadow: "inset 2px 0 #FF791A" } : { color: "#8B8B93" }}>
                        <Icon size={16} color={i === 0 ? "#FF791A" : "currentColor"} />
                        <span>{label}</span>
                    </button>
                ))}
            </aside>

            <main className="flex-1 min-w-0">
                <header className="border-b px-5 py-3 flex flex-wrap items-center justify-between gap-3" style={{ borderColor: "#26262B" }}>
                    <div className="flex items-center gap-2 text-sm" style={{ color: "#8B8B93" }}>
                        <span className={`w-2 h-2 rounded-full ${repos ? "bg-green-500" : "bg-gray-600"}`} />
                        {repos ? (token ? "GitHub connected" : "Demo data") : "GitHub not connected"}
                    </div>
                    <button onClick={() => {
                        if (repos) {
                            setToken("");
                            reset(null);
                        } else {
                            connectGitHubOAuth();
                        }
                    }}
                        className="border hover:opacity-90 flex items-center gap-2 rounded-md px-3 py-1.5 text-sm" style={{ background: "#151518", borderColor: "#26262B" }}>
                        "Connect"
                    </button>
                </header>

                <div className="max-w-5xl mx-auto p-5 md:p-8">
                    <h1 className="text-2xl font-semibold tracking-tight">What should HandOver work on?</h1>
                    <ol className="flex flex-wrap gap-x-5 gap-y-2 mt-3 mb-6 text-xs">
                        {steps.map(([label, done], i) => (
                            <li key={label} className={`flex items-center gap-1.5`} style={{ color: done ? "#fff" : "#8B8B93" }}>
                                {done ? <Check size={13} className="" style={{ color: "#FF791A" }} /> : <span>{i + 1}.</span>} {label}
                            </li>
                        ))}
                    </ol>

                    <div className="flex flex-wrap items-start gap-4">
                        <section className="border rounded-xl overflow-hidden min-w-0" style={{ background: "#151518", borderColor: "#26262B", flex: "1 1 260px" }}>
                            <div className="p-3 border-b" style={{ borderColor: "#26262B" }}>
                                <label className="border focus:ring-1 focus:ring-orange-500 flex items-center gap-2 rounded-md px-2.5" style={{ background: "#0F0F11", borderColor: "#26262B", color: "#fff" }}>
                                    <Search size={14} className="" style={{ color: "#8B8B93" }} />
                                    <input value={query} onChange={(e) => setQuery(e.target.value)} disabled={!repos}
                                        placeholder="Search repositories" aria-label="Search repositories"
                                        className="bg-transparent outline-none py-2 text-sm w-full" />
                                </label>
                            </div>
                            <div className="overflow-y-auto max-h-96">
                                {!repos ? (
                                    <div className="p-8 text-center">
                                        "Github"
                                        <p className="text-sm my-3" style={{ color: "#8B8B93" }}>Connect GitHub to see your repositories.</p>
                                        <button onClick={connectGitHubOAuth} className="hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed rounded-md px-3 py-1.5 text-sm font-medium" style={{ background: "#FF791A", color: "#140A02" }}>Connect GitHub</button>
                                    </div>
                                ) : filtered.length === 0 ? (
                                    <p className="p-6 text-sm text-center" style={{ color: "#8B8B93" }}>No repositories match your search.</p>
                                ) : filtered.map((r) => (
                                    <button key={r.id} onClick={() => selectRepo(r)} aria-pressed={selected?.id === r.id}
                                        className="border-b w-full text-left px-4 py-3 hover:bg-white hover:bg-opacity-5" style={{ borderColor: "#26262B", ...(selected?.id === r.id && { background: "rgba(255,121,26,0.1)", boxShadow: "inset 2px 0 #FF791A" }) }}>
                                        <div className="flex items-center gap-2 text-sm">
                                            {r.private ? <Lock size={13} className="" style={{ color: "#8B8B93" }} /> : <Globe size={13} className="" style={{ color: "#8B8B93" }} />}
                                            <span className="truncate"><span className="" style={{ color: "#8B8B93" }}>{r.owner.login}/</span>{r.name}</span>
                                        </div>
                                        <p className="text-xs truncate mt-1" style={{ color: "#8B8B93" }}>{r.description || "No description"}</p>
                                    </button>
                                ))}
                            </div>
                        </section>

                        <section className="border rounded-xl p-5 min-w-0 space-y-5" style={{ background: "#151518", borderColor: "#26262B", flex: "2 1 340px" }}>
                            {selected ? (
                                <div className="border-b pb-4" style={{ borderColor: "#26262B" }}>
                                    <dl className="grid grid-cols-2 gap-3 text-sm">
                                        {[["Owner", selected.owner.login], ["Name", selected.name], ["Language", selected.language || "Not detected"], ["Visibility", selected.private ? "Private" : "Public"]].map(([k, v]) => (
                                            <div key={k} className="min-w-0"><dt className="text-xs" style={{ color: "#8B8B93" }}>{k}</dt><dd className="truncate">{v}</dd></div>
                                        ))}
                                    </dl>
                                    <p className="text-sm mt-3" style={{ color: "#8B8B93" }}>{selected.description || "No description"}</p>
                                </div>
                            ) : (
                                <p className="text-sm" style={{ color: "#8B8B93" }}>Select a repository to see its details.</p>
                            )}

                            <label className="block text-sm">
                                <span className="flex items-center gap-1.5 mb-1.5"><GitBranch size={14} className="" style={{ color: "#FF791A" }} /> Branch</span>
                                <select value={branch} disabled={!branches.length}
                                    onChange={(e) => { setBranch(e.target.value); setStarted(false); }}
                                    className="border focus:ring-1 focus:ring-orange-500 w-full rounded-md px-2.5 py-2" style={{ background: "#0F0F11", borderColor: "#26262B", color: "#fff" }}>
                                    {!branches.length && <option value="">{selected && !error ? "Loading branches…" : "Select a repository first"}</option>}
                                    {branches.map((b) => <option key={b}>{b}</option>)}
                                </select>
                            </label>

                            <label className="block text-sm">
                                <span className="block mb-1.5">Task description</span>
                                <textarea value={task} rows={8} disabled={!branch}
                                    onChange={(e) => { setTask(e.target.value); setStarted(false); }}
                                    onKeyDown={(e) => (e.metaKey || e.ctrlKey) && e.key === "Enter" && start()}
                                    placeholder={branch ? "Fix the flaky checkout test, find the root cause, and add a regression test." : "Choose a repository and branch first."}
                                    className="border focus:ring-1 focus:ring-orange-500 w-full rounded-md p-3 leading-relaxed resize-y" style={{ background: "#0F0F11", borderColor: "#26262B", color: "#fff" }} />
                            </label>

                            {error && !modal && <p role="alert" className="text-sm text-red-400">{error}</p>}

                            <div className="flex items-center justify-between gap-3">
                                <span className="text-xs" style={{ color: "#8B8B93" }} role="status">
                                    {started ? `Task submitted on ${branch}.` : "⌘/Ctrl + Enter to start"}
                                </span>
                                <button onClick={start} disabled={!ready || started} className="hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-2 rounded-md px-4 py-2 text-sm font-semibold" style={{ background: "#FF791A", color: "#140A02" }}>
                                    {started ? <>Task started <Check size={15} /></> : <>Start Task <ArrowRight size={15} /></>}
                                </button>
                            </div>
                        </section>
                    </div>
                </div>
            </main>

            {modal && (
                <div className="fixed inset-0 z-10 flex items-center justify-center p-4 bg-black bg-opacity-70">
                    <div role="dialog" aria-modal="true" aria-label="Connect GitHub" className="border hover:opacity-90 rounded-xl p-5 w-full max-w-sm" style={{ background: "#151518", borderColor: "#26262B" }}>
                        <div className="flex items-center justify-between">
                            <h2 className="font-semibold">Connect GitHub</h2>
                            <button onClick={() => { setModal(false); setError(""); }} aria-label="Close" className="" style={{ color: "#8B8B93" }}><X size={16} /></button>
                        </div>
                        <p className="text-sm my-3" style={{ color: "#8B8B93" }}>Paste a fine-grained personal access token with read access to your repositories. It stays in memory only.</p>
                        <input type="password" autoFocus value={token} onChange={(e) => setToken(e.target.value)}
                            onKeyDown={(e) => e.key === "Enter" && connect()} placeholder="github_pat_…" aria-label="GitHub token"
                            className="border focus:ring-1 focus:ring-orange-500 w-full rounded-md px-3 py-2 text-sm" style={{ background: "#0F0F11", borderColor: "#26262B", color: "#fff" }} />
                        {error && <p role="alert" className="text-sm text-red-400 mt-2">{error}</p>}
                        <button onClick={connect} disabled={loading || !token.trim()} className="hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed w-full flex justify-center items-center gap-2 rounded-md py-2 mt-3 text-sm font-semibold" style={{ background: "#FF791A", color: "#140A02" }}>
                            {loading && <Loader2 size={15} className="animate-spin" />} Connect
                        </button>
                        <button onClick={() => { setToken(""); reset(DEMO); }} className="w-full text-sm mt-3" style={{ color: "#8B8B93" }}>Use demo data instead</button>
                    </div>
                </div>
            )}
        </div>
    );
}