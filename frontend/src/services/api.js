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
        throw new Error(
            data?.detail || `Request failed with status ${response.status}`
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