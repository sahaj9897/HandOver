import { useEffect, useState } from "react";
import { getTasks } from "../services/api";
import { isActive, LINE, MUTED, PANEL, TASK_STATUS } from "../components/status";
import StatusText from "../components/StatusText";

export default function TaskList({ onOpen }) {
    const [tasks, setTasks] = useState(null);
    const [error, setError] = useState("");

    useEffect(() => {
        let timer;
        let stopped = false;

        async function load() {
            let again = 5000;

            try {
                const list = await getTasks();
                if (stopped) return;
                setTasks(list.sort((a, b) => b.id - a.id));
                setError("");
                if (!list.some((task) => isActive(task.status))) again = 15000;
            } catch (err) {
                if (!stopped) setError(err.message);
            }

            if (!stopped) timer = setTimeout(load, again);
        }

        load();

        return () => {
            stopped = true;
            clearTimeout(timer);
        };
    }, []);

    return (
        <div className="max-w-5xl mx-auto p-5 md:p-8">
            <h1 className="text-2xl font-semibold tracking-tight mb-5">Tasks</h1>

            {error && (
                <p role="alert" className="text-sm text-red-400 mb-3">
                    Could not load tasks: {error}
                </p>
            )}

            {!tasks && !error && (
                <p className="text-sm" style={{ color: MUTED }}>
                    Loading tasks...
                </p>
            )}

            {tasks?.length === 0 && (
                <p className="text-sm" style={{ color: MUTED }}>
                    No tasks yet. Start one from New task.
                </p>
            )}

            {tasks?.length > 0 && (
                <ul
                    className="border rounded-xl overflow-hidden"
                    style={{ borderColor: LINE, background: PANEL }}
                >
                    {tasks.map((task) => (
                        <li
                            key={task.id}
                            className="border-b last:border-b-0"
                            style={{ borderColor: LINE }}
                        >
                            <button
                                onClick={() => onOpen(task.id)}
                                className="w-full text-left px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-4 hover:bg-white/5"
                            >
                                <span className="sm:flex-1 max-w-full min-w-0 truncate text-sm">
                                    {task.title}
                                </span>
                                <StatusText map={TASK_STATUS} value={task.status} />
                            </button>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
