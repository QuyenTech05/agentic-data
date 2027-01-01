"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Documents } from "./documents";

const headers = { "X-Agentic-Request": "1", "Content-Type": "application/json" };
const departments = {
  HR: "Nhân sự",
  ACCOUNTING: "Kế toán",
  FINANCE: "Tài chính",
  OPERATIONS: "Vận hành",
};
const demoPassword = process.env.NEXT_PUBLIC_DEMO_LOGIN_PASSWORD;
const demoAccounts = [
  ["Nhân sự 1", "hr-a@example.test"],
  ["Nhân sự 2", "hr-b@example.test"],
  [departments.ACCOUNTING, "accounting@example.test"],
  [departments.FINANCE, "finance@example.test"],
  [departments.OPERATIONS, "operations@example.test"],
];
type Identity = { user_id: string; role: keyof typeof departments };

export default function Home() {
  const [actor, setActor] = useState<Identity | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/v1/me")
      .then(async (response) => {
        if (response.ok) setActor(await response.json());
        else if (response.status !== 401) setError("Không kết nối được với hệ thống.");
      })
      .catch(() => setError("Không kết nối được với hệ thống."))
      .finally(() => setLoading(false));
  }, []);

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void signIn(String(form.get("email")).trim(), String(form.get("password")));
  }

  async function signIn(email: string, password: string) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/v1/login", {
        method: "POST",
        headers,
        body: JSON.stringify({ email, password }),
      });
      if (response.ok) setActor(await response.json());
      else if (response.status === 401) setError("Email hoặc mật khẩu chưa đúng.");
      else if (response.status === 403) setError("Trang này không được phép đăng nhập. Hãy mở đường dẫn chính của ứng dụng (403).");
      else if (response.status === 429) setError("Có quá nhiều lượt đăng nhập. Vui lòng đợi một phút rồi thử lại (429).");
      else setError(`Đăng nhập chưa thành công (HTTP ${response.status}). Vui lòng thử lại.`);
    } catch {
      setError("Không kết nối được với hệ thống.");
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/v1/logout", { method: "POST", headers });
      if (response.ok || response.status === 401) setActor(null);
      else setError("Đăng xuất chưa thành công. Vui lòng thử lại.");
    } catch {
      setError("Không kết nối được với hệ thống.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="border-b border-border bg-white">
        <div className="mx-auto flex max-w-[100rem] items-center justify-between px-6 py-4">
          <span className="text-lg font-semibold tracking-tight">Agentic Data</span>
          {actor && <Button variant="outline" onClick={logout} disabled={busy}>Đăng xuất</Button>}
        </div>
      </header>
      <main className={actor ? "mx-auto max-w-[100rem] px-4 py-5 sm:px-6" : "mx-auto max-w-5xl px-6 py-10"}>
        {loading ? <p role="status">Đang kiểm tra phiên đăng nhập…</p> :
          actor ? (
            <section>
              <h1 className="mb-4 text-xl font-semibold tracking-tight">{departments[actor.role]}</h1>
              <Documents role={actor.role} canReport={actor.role === "HR" || actor.role === "OPERATIONS"} />
              {error && <p role="alert" className="mt-4 text-sm text-red-800">{error}</p>}
            </section>
          ) : (
            <section className="mx-auto max-w-sm rounded-2xl border border-border bg-white p-7 shadow-sm">
              <h1 className="mb-6 text-2xl font-semibold tracking-tight">Đăng nhập nội bộ</h1>
              <form className="grid gap-4" onSubmit={login}>
                <label className="grid gap-1.5 text-sm font-medium">
                  Email
                  <input name="email" type="email" autoComplete="username" required maxLength={254} />
                </label>
                <label className="grid gap-1.5 text-sm font-medium">
                  Mật khẩu
                  <input name="password" type="password" autoComplete="current-password" required maxLength={256} />
                </label>
                {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
                <Button type="submit" disabled={busy}>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</Button>
              </form>
              {demoPassword && (
                <div className="mt-6 grid gap-3 border-t border-border pt-5 text-sm">
                  <h2 className="font-semibold">Chọn tài khoản demo để đăng nhập</h2>
                  <div className="grid gap-2">
                    {demoAccounts.map(([label, email]) => (
                      <button
                        key={email}
                        type="button"
                        disabled={busy}
                        onClick={() => void signIn(email, demoPassword)}
                        className="flex min-h-11 flex-wrap items-center justify-between gap-x-2 rounded-lg border border-border px-3 py-2 text-left hover:bg-muted disabled:opacity-60"
                      >
                        <span className="font-medium">{label}</span>
                        <span className="font-mono text-xs break-all">{email}</span>
                      </button>
                    ))}
                  </div>
                  <p className="rounded-lg bg-muted px-3 py-2">
                    Mật khẩu dùng chung
                    <code className="mt-1 block text-xs break-all">{demoPassword}</code>
                  </p>
                </div>
              )}
            </section>
          )}
      </main>
    </>
  );
}
