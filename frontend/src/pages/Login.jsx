import { useRef, useState } from "react";
import {
    Bot, Box, GitPullRequest, Mail, Lock, Eye, EyeOff,
    GitFork, LoaderCircle, AlertCircle,
} from "lucide-react";
import { useNavigate } from "react-router-dom"

const FEATURES = [
    { icon: Bot, text: "AI-powered development agents" },
    { icon: Box, text: "Isolated Docker sandbox execution" },
    { icon: GitPullRequest, text: "Automated testing and GitHub integration" },
];

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const FOCUS =
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF9A45] focus-visible:ring-offset-2 focus-visible:ring-offset-[#1A1A1A]";

function Brand() {
    // Placeholder mark: swap in your existing HandOver logo component.
    return (
        <div className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-lg bg-[#FF7A1A] font-bold text-[#0B0B0B]">
                H
            </span>
            <span className="text-xl font-semibold tracking-tight">HandOver</span>
        </div>
    );
}

export function Field({ id, label, icon: Icon, error, children, ...props }) {
    return (
        <div>
            <label htmlFor={id} className="mb-2 block text-sm font-medium">{label}</label>
            <div className="relative">
                <Icon aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#A1A1AA]" />
                <input
                    id={id}
                    name={id}
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? `${id}-error` : undefined}
                    className={`w-full rounded-lg border bg-[#141414] py-3 pl-10 pr-11 text-base text-white placeholder:text-[#A1A1AA]/60 transition focus:outline-none focus:ring-2 ${error
                            ? "border-red-500 focus:ring-red-500/30"
                            : "border-[#2A2A2A] focus:border-[#FF7A1A] focus:ring-[#FF7A1A]/30"
                        }`}
                    {...props}
                />
                {children}
            </div>
            {error && (
                <p id={`${id}-error`} className="mt-1.5 text-sm text-red-400">{error}</p>
            )}
        </div>
    );
}

export function BrandPanel() {
    return (
        <section className="relative">
            <div aria-hidden="true" className="pointer-events-none absolute -left-24 -top-24 h-80 w-80 rounded-full bg-[#FF7A1A]/10 blur-3xl" />
            <div className="relative flex flex-col items-center text-center lg:items-start lg:text-left">
                <Brand />
                <h1 className="mt-6 max-w-lg text-2xl font-semibold leading-tight tracking-tight sm:text-3xl lg:mt-12 lg:text-5xl">
                    Your AI Engineering Team Starts Here.
                </h1>
                <p className="mt-4 hidden max-w-md leading-relaxed text-[#A1A1AA] sm:block">
                    Connect your repositories, delegate engineering tasks, and let intelligent agents build, test, and deliver software.
                </p>
                <ul className="mt-10 hidden space-y-4 lg:block">
                    {FEATURES.map(({ icon: Icon, text }) => (
                        <li key={text} className="flex items-center gap-3">
                            <span className="grid h-10 w-10 place-items-center rounded-lg border border-[#2A2A2A] bg-[#141414]">
                                <Icon aria-hidden="true" className="h-5 w-5 text-[#FF7A1A]" />
                            </span>
                            {text}
                        </li>
                    ))}
                </ul>
            </div>
        </section>
    );
}

/**
 * onSignIn({ email, password, remember }) -> Promise; throw on failure.
 * onGithub() starts your OAuth flow.
 * signupHref / forgotHref: your existing routes.
 * Anything not passed is reported as not connected. Success is never faked.
 */
export default function LoginPage({ onSignIn, onGithub, signupHref, forgotHref }) {
    const [form, setForm] = useState({ email: "", password: "", remember: false });
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [loading, setLoading] = useState(false);
    const submitting = useRef(false); // blocks double submits before re-render
    const navigate = useNavigate();
    const update = (e) => {
        const { name, value, type, checked } = e.target;
        setForm((f) => ({ ...f, [name]: type === "checkbox" ? checked : value }));
        setErrors((er) => ({ ...er, [name]: undefined }));
        setMessage("");
    };

    const handleSubmit = async (e) => {
        e.preventDefault();

        if (submitting.current) return;

        const email = form.email.trim().toLowerCase();
        const next = {};

        // Validate email
        if (!email) {
            next.email = "Enter your email address.";
        } else if (!EMAIL_RE.test(email)) {
            next.email = "Enter a valid email, like name@example.com.";
        }

        // Validate password
        if (!form.password) {
            next.password = "Enter your password.";
        }

        setErrors(next);
        setMessage("");

        if (next.email || next.password) {
            document
                .getElementById(next.email ? "email" : "password")
                ?.focus();
            return;
        }

        submitting.current = true;
        setLoading(true);

        try {
            const response = await fetch(
                "http://localhost:8000/api/auth/login",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    credentials: "include",
                    body: JSON.stringify({
                        email,
                        password: form.password,
                    }),
                }
            );

            const data = await response.json().catch(() => ({}));

            if (!response.ok) {
                throw new Error(
                    data.detail || "Sign-in failed. Check your email and password."
                );
            }

            setErrors({});
            setMessage("Login successful!");

            // Backend sets the authentication cookie.
            // Redirect after successful login.
            navigate("/home")

        } catch (err) {
            setMessage(
                err?.message || "Sign-in failed. Check your details and try again."
            );
        } finally {
            submitting.current = false;
            setLoading(false);
        }
    };

    // Without a route, explain instead of linking somewhere invented.
    const navLink = (href, label, extra = "") => {
        const cls = `rounded text-[#FF7A1A] hover:text-[#FF9A45] hover:underline ${FOCUS} ${extra}`;
        return href ? (
            <a href={href} className={cls}>{label}</a>
        ) : (
            <button type="button" className={cls} onClick={() => setMessage(`The “${label}” page isn’t available yet.`)}>
                {label}
            </button>
        );
    };

    return (
        <div className="flex min-h-screen flex-col overflow-x-hidden bg-[#0B0B0B] text-white">
            <main className="mx-auto grid w-full max-w-6xl flex-1 content-center items-center gap-8 px-5 py-10 lg:grid-cols-2 lg:gap-20">
                <BrandPanel />

                <section aria-labelledby="login-title" className="mx-auto w-full max-w-md rounded-2xl border border-[#2A2A2A] bg-[#1A1A1A] p-6 shadow-2xl shadow-black/60 sm:p-8">
                    <h2 id="login-title" className="text-2xl font-semibold">Welcome Back</h2>
                    <p className="mt-1 text-[#A1A1AA]">Sign in to continue to HandOver.</p>

                    <form onSubmit={handleSubmit} noValidate className="mt-7 space-y-5">
                        <Field id="email" label="Email Address" icon={Mail} type="email" autoComplete="email"
                            placeholder="Enter your email address" value={form.email} onChange={update} error={errors.email} />

                        <Field id="password" label="Password" icon={Lock} type={showPassword ? "text" : "password"}
                            autoComplete="current-password" placeholder="Enter your password"
                            value={form.password} onChange={update} error={errors.password}>
                            <button type="button" onClick={() => setShowPassword((s) => !s)}
                                aria-label={showPassword ? "Hide password" : "Show password"}
                                className={`absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-[#A1A1AA] hover:text-white ${FOCUS}`}>
                                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                            </button>
                        </Field>

                        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                            <label className="flex cursor-pointer items-center gap-2 text-[#A1A1AA]">
                                <input type="checkbox" name="remember" checked={form.remember} onChange={update}
                                    className={`h-4 w-4 accent-[#FF7A1A] ${FOCUS}`} />
                                Remember me
                            </label>
                            {navLink(forgotHref, "Forgot password?")}
                        </div>

                        {message && (
                            <p role="alert" className="flex gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
                                <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
                                {message}
                            </p>
                        )}

                        <button type="submit" disabled={loading} aria-busy={loading}
                            className={`flex w-full items-center justify-center gap-2 rounded-lg bg-[#FF7A1A] py-3 font-semibold text-[#0B0B0B] transition hover:bg-[#FF9A45] hover:shadow-lg hover:shadow-[#FF7A1A]/25 disabled:cursor-not-allowed disabled:opacity-60 ${FOCUS}`}>
                            {loading && <LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin" />}
                            {loading ? "Signing in…" : "Sign In"}
                        </button>
                    </form>

                    <div className="my-6 flex items-center gap-3 text-xs text-[#A1A1AA]">
                        <span className="h-px flex-1 bg-[#2A2A2A]" />OR<span className="h-px flex-1 bg-[#2A2A2A]" />
                    </div>

                    <button type="button" disabled={loading}
                        onClick={() => (onGithub ? onGithub() : setMessage("GitHub sign-in isn’t connected yet."))}
                        className={`flex w-full items-center justify-center gap-2 rounded-lg border border-[#2A2A2A] py-3 font-medium transition hover:border-[#FF7A1A]/60 hover:bg-[#141414] disabled:opacity-60 ${FOCUS}`}>
                        <GitFork aria-hidden="true" className="h-5 w-5" />
                        Continue with GitHub
                    </button>

                    <p className="mt-6 text-center text-sm text-[#A1A1AA]">
                        Don’t have an account? {navLink(signupHref, "Sign up", "font-medium")}
                    </p>
                </section>
            </main>


        </div>
    );
}