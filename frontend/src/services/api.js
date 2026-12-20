const API_URL = "http://localhost:8000";

async function apiRequest(path, options = {}) {
    const response = await fetch(`${API_URL}${path}`, {
        ...options,
        headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
            ...options.headers,
        },
        credentials: "include",
    });

    const text = await response.text();
    const data = text ? JSON.parse(text) : null;

    if (!response.ok) {
        // FastAPI sends a list for invalid input and text for other errors.
        const detail = Array.isArray(data?.detail)
            ? data.detail.map((item) => item.msg).join(". ")
            : data?.detail;

        throw new Error(
            detail || `Request failed with status ${response.status}`
        );
    }

    return data;
}

// Check backend health
export function checkBackend() {
    return apiRequest("/health");
}

// Project APIs
export function getProjects() {
    return apiRequest("/api/projects/");
}

export function createProject(project) {
    return apiRequest("/api/projects/", {
        method: "POST",
        body: JSON.stringify(project),
    });
}

// Task APIs
export function createTask(task) {
    return apiRequest("/api/tasks/", {
        method: "POST",
        body: JSON.stringify(task),
    });
}

export function getTasks() {
    return apiRequest("/api/tasks/");
}

export function getTask(taskId) {
    return apiRequest(`/api/tasks/${taskId}`);
}

// Review APIs
export function getTaskRuns(taskId) {
    return apiRequest(`/api/agent-runs/task/${taskId}`);
}

export function getRunEvents(runId) {
    return apiRequest(`/api/events/agent-run/${runId}`);
}

export function approveRun(runId, changesHash) {
    return apiRequest(`/api/agent-runs/${runId}/approve`, {
        method: "POST",
        body: JSON.stringify({ changes_hash: changesHash }),
    });
}

export function rejectRun(runId) {
    return apiRequest(`/api/agent-runs/${runId}/reject`, { method: "POST" });
}

export function requestChanges(runId, feedback) {
    return apiRequest(`/api/agent-runs/${runId}/request-changes`, {
        method: "POST",
        body: JSON.stringify({ feedback }),
    });
}

export function stopRun(runId) {
    return apiRequest(`/api/agent-runs/${runId}/stop`, { method: "POST" });
}
