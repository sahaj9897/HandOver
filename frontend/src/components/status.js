export const MUTED = "#9A9AA3";
export const LINE = "#26262B";
export const PANEL = "#151518";

const GREEN = "#4ADE80";
const RED = "#F87171";
const AMBER = "#FBBF24";
const ORANGE = "#FF791A";

// [label, color]
export const TASK_STATUS = {
    pending: ["Waiting to start", MUTED],
    running: ["Working", ORANGE],
    awaiting_approval: ["Needs your review", AMBER],
    publishing: ["Publishing", ORANGE],
    published: ["Pull request created", GREEN],
    completed: ["Testing finished", GREEN],
    changes_requested: ["Changes requested", MUTED],
    rejected: ["Rejected", MUTED],
    stopped: ["Stopped", MUTED],
    failed: ["Failed", RED],
};

export const VERDICT = {
    verified: ["Verified", GREEN],
    failed: ["Checks failed", RED],
    incomplete: ["Not fully verified", AMBER],
};

export const CHECK_STATUS = {
    passed: ["Passed", GREEN],
    failed: ["Failed", RED],
    preexisting: ["Failed before too", AMBER],
    incomplete: ["Not decided", AMBER],
    skipped: ["Nothing to run", MUTED],
};

export const isActive = (status) =>
    ["pending", "running", "publishing"].includes(status);
