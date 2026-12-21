import { useRef, useState } from "react";
import { Mail, Lock, Eye, EyeOff, GitFork, LoaderCircle, AlertCircle } from "lucide-react";
import { BrandPanel, Field, EMAIL_RE, FOCUS } from "./Login.jsx";
import {useNavigate} from "react-router-dom"

/**
 * onSignUp({ email, password }) -> Promise; throw on failure.
 * loginHref: your existing login route.
 */
export default function SignupPage({ onSignUp, onGithub, loginHref }) {
    const [form, setForm] = useState({ email: "", password: "", confirm: "" });
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [loading, setLoading] = useState(false);
    const submitting = useRef(false); // blocks double submits before re-render
    const navigate = useNavigate();
    const update = (e) => {
        const { name, value } = e.target;
        setForm((f) => ({ ...f, [name]: value }));
        setErrors((er) => ({ ...er, [name]: undefined, ...(name === "password" && { confirm: undefined }) }));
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
            next.password = "Create a password.";
        } else if (form.password.length < 8) {
            next.password = "Use at least 8 characters.";
        }

        // Validate confirm password
        if (!form.confirm) {
            next.confirm = "Confirm your password.";
        } else if (form.confirm !== form.password) {
            next.confirm = "Passwords do not match.";
        }

        setErrors(next);
        setMessage("");

        const firstInvalid = ["email", "password", "confirm"].find(
            (key) => next[key]
        );

        if (firstInvalid) {
            document.getElementById(firstInvalid)?.focus();
            return;
        }

        submitting.current = true;
        setLoading(true);

        try {
            const response = await fetch(
                "http://localhost:8000/api/auth/signup",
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
                    data.detail || "Sign-up failed. Please try again."
                );
            }

            setErrors({});
            setMessage("Account created successfully!");

            // Signup automatically logs the user in.
            // Redirect to your application after successful signup.
            navigate("/login")

        } catch (err) {
            setMessage(
                err?.message || "Sign-up failed. Check your details and try again."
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

                <section aria-labelledby="signup-title" className="mx-auto w-full max-w-md rounded-2xl border border-[#2A2A2A] bg-[#1A1A1A] p-6 shadow-2xl shadow-black/60 sm:p-8">
                    <h2 id="signup-title" className="text-2xl font-semibold">Create Account</h2>
                    <p className="mt-1 text-[#A1A1AA]">Sign up to get started with HandOver.</p>

                    <form onSubmit={handleSubmit} noValidate className="mt-7 space-y-5">
                        <Field id="email" label="Email Address" icon={Mail} type="email" autoComplete="email"
                            placeholder="Enter your email address" value={form.email} onChange={update} error={errors.email} />

                        <Field id="password" label="Password" icon={Lock} type={showPassword ? "text" : "password"}
                            autoComplete="new-password" placeholder="At least 8 characters"
                            value={form.password} onChange={update} error={errors.password}>
                            <button type="button" onClick={() => setShowPassword((s) => !s)}
                                aria-label={showPassword ? "Hide passwords" : "Show passwords"}
                                className={`absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-[#A1A1AA] hover:text-white ${FOCUS}`}>
                                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                            </button>
                        </Field>

                        <Field id="confirm" label="Confirm Password" icon={Lock} type={showPassword ? "text" : "password"}
                            autoComplete="new-password" placeholder="Re-enter your password"
                            value={form.confirm} onChange={update} error={errors.confirm} />

                        {message && (
                            <p role="alert" className="flex gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
                                <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
                                {message}
                            </p>
                        )}

                        <button type="submit" disabled={loading} aria-busy={loading}
                            className={`flex w-full items-center justify-center gap-2 rounded-lg bg-[#FF7A1A] py-3 font-semibold text-[#0B0B0B] transition hover:bg-[#FF9A45] hover:shadow-lg hover:shadow-[#FF7A1A]/25 disabled:cursor-not-allowed disabled:opacity-60 ${FOCUS}`}>
                            {loading && <LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin" />}
                            {loading ? "Creating account…" : "Sign Up"}
                        </button>
                    </form>

                    <div className="my-6 flex items-center gap-3 text-xs text-[#A1A1AA]">
                        <span className="h-px flex-1 bg-[#2A2A2A]" />OR<span className="h-px flex-1 bg-[#2A2A2A]" />
                    </div>

                    <button type="button" disabled={loading}
                        onClick={() => (onGithub ? onGithub() : setMessage("GitHub sign-up isn’t connected yet."))}
                        className={`flex w-full items-center justify-center gap-2 rounded-lg border border-[#2A2A2A] py-3 font-medium transition hover:border-[#FF7A1A]/60 hover:bg-[#141414] disabled:opacity-60 ${FOCUS}`}>
                        <GitFork aria-hidden="true" className="h-5 w-5" />
                        Continue with GitHub
                    </button>

                    <p className="mt-6 text-center text-sm text-[#A1A1AA]">
                        Already have an account? {navLink(loginHref, "Sign in", "font-medium")}
                    </p>
                </section>
            </main>


        </div>
    );
}