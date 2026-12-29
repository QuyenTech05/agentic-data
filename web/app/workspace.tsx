"use client";
import { useState, useEffect, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { datasetNames, type Source } from "./sources";

type Result = {
  choices?: string[];
  answer: string;
  status: string;
  data: Record<string, unknown>;
  sources: Source[];
  download_url?: string;
  chart?: { series: Record<string, number> };
  result_id?: string;
};
type Turn = { question: string; result: Result };
const headers = { "X-Agentic-Request": "1", "Content-Type": "application/json" };
const examples: Record<string, string> = {
  HR: "Quy định đổi ca tháng 11/2026 yêu cầu báo trước mấy giờ?",
  OPERATIONS: "Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ? Xếp giảm dần và xuất Excel.",
  ACCOUNTING: "Tổng tiền thanh toán tháng 11/2026 là bao nhiêu?",
  FINANCE: "Vẽ biểu đồ cột ngân sách tháng 11/2026 theo kho, tính bằng VND.",
};
const labels: Record<string, string> = {
  employee_id: "Mã nhân viên",
  full_name: "Họ tên",
  overtime_hours: "Giờ tăng ca",
  hours: "Giờ công",
  invoice_id: "Hóa đơn",
  amount: "Số tiền",
  hours_notice: "Số giờ báo trước",
  vnd: "VND",
  section: "Điều khoản",
  warehouse_id: "Kho",
  fields: "Cột",
  period: "Kỳ",
  unit: "Đơn vị",
  value: "Giá trị",
  datasets: "Loại tài liệu",
  documents: "Nguồn",
  net_vnd: "Thực nhận (VND)",
  variance_vnd: "Chênh lệch (VND)",
};
function display(value: unknown): string {
  if (Array.isArray(value)) return value.map(display).join(", ") || "Không có";
  if (typeof value === "number") return value.toLocaleString("vi-VN");
  if (value && typeof value === "object")
    return Object.entries(value)
      .map(([k, v]) => k + " · " + display(v))
      .join(", ");
  return String(value ?? "");
}
function Output({ result }: { result: Result }) {
  const rows = result.data.rows as Record<string, unknown>[] | undefined;
  const series = result.chart?.series;
  const columns = Object.keys(rows?.[0] ?? {});
  return (
    <div className="grid min-w-0 gap-3 text-sm">
      <p className="font-semibold">{result.answer}</p>
      {series ? (
        <figure aria-label="Biểu đồ cột" className="flex h-44 items-end gap-6 border-b border-border">
          {Object.entries(series).map(([label, n]) => (
            <div key={label} className="flex h-full flex-1 flex-col justify-end text-center">
              <b>{display(n)}</b>
              <div
                className="mx-auto w-2/3 rounded-t bg-primary"
                style={{
                  height: (70 * Math.abs(n)) / Math.max(1, ...Object.values(series).map(Math.abs)) + "%",
                }}
              />
              <span>{label}</span>
            </div>
          ))}
        </figure>
      ) : rows ? (
        rows.length ? (
          <div className="overflow-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  {columns.map((c) => (
                    <th key={c} className="p-2">
                      {labels[c] ?? c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr className="border-t border-border" key={i}>
                    {columns.map((c) => (
                      <td className="p-2" key={c}>
                        {display(row[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p>Không có dòng phù hợp.</p>
        )
      ) : (
        <dl>
          {Object.entries(result.data).map(([k, v]) => (
            <div className="flex flex-wrap justify-between gap-3 border-b border-border py-2" key={k}>
              <dt>{labels[k] ?? k}</dt>
              <dd className="break-all font-medium">{display(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      {result.sources.map((s) => (
        <span className="text-xs text-foreground/75" key={s.document_id}>
          {datasetNames[s.dataset_type]} · {s.document_id.slice(0, 8)} · {s.data_from} – {s.data_to}
        </span>
      ))}
      {result.download_url && (
        <Button asChild className="justify-self-start">
          <a href={result.download_url}>Tải {result.data.format === "csv" ? "CSV" : "Excel"}</a>
        </Button>
      )}
    </div>
  );
}
export function Workspace({ role }: { role: string }) {
  const [question, setQuestion] = useState("");
  const [conversation, setConversation] = useState(() => crypto.randomUUID());
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [format, setFormat] = useState("xlsx");
  useEffect(() => {
    fetch("/api/v1/chat/preferences")
      .then((r) => r.json())
      .then((d) => setFormat(d.file_format ?? "xlsx"))
      .catch(() => setError("Chưa tải được tùy chọn."));
  }, []);
  async function ask(question: string, source_id?: string) {
    if (!question.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/v1/chat", {
        method: "POST",
        headers,
        body: JSON.stringify({ conversation_id: conversation, message: question, source_id }),
      });
      if (!res.ok) throw new Error();
      const result = await res.json();
      setTurns((old) => [...old, { question, result }]);
      setQuestion("");
    } catch {
      setError("Không thể xử lý câu hỏi. Kiểm tra phiên và cấu hình Agent.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="mt-6 grid grid-cols-1 gap-4 rounded-xl border border-border bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">AI Agent Workspace</h2>
        <Button
          disabled={busy}
          variant="outline"
          onClick={() => {
            setTurns([]);
            setQuestion("");
            setError("");
            setConversation(crypto.randomUUID());
          }}
        >
          Hội thoại mới
        </Button>
      </div>
      {!turns.length && (
        <button
          className="rounded-lg bg-muted p-3 text-left text-sm hover:underline"
          onClick={() => setQuestion(examples[role])}
        >
          {examples[role]}
        </button>
      )}
      <div aria-live="polite" className="grid grid-cols-1 gap-4">
        {turns.map(({ question, result }, i) => (
          <article key={i} className="grid grid-cols-1 gap-3">
            <p className="justify-self-end rounded-xl bg-muted px-4 py-3 break-words">{question}</p>
            <Output result={result} />
            {i === turns.length - 1 &&
              result.choices?.map((id) => (
                <Button variant="outline" disabled={busy} key={id} onClick={() => ask(question, id)}>
                  Dùng nguồn {id.slice(0, 8)}
                </Button>
              ))}
          </article>
        ))}
      </div>
      <form
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void ask(question);
        }}
        className="grid gap-3"
      >
        <input
          name="message"
          aria-label="Câu hỏi"
          placeholder="Hỏi về dữ liệu, chính sách hoặc báo cáo…"
          maxLength={1500}
          disabled={busy}
          required
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 whitespace-nowrap text-sm">
            Định dạng mặc định
            <select
              value={format}
              onChange={async (e) => {
                const value = e.target.value;
                try {
                  const res = await fetch("/api/v1/chat/preferences", {
                    method: "PUT",
                    headers,
                    body: JSON.stringify({ file_format: value }),
                  });
                  if (!res.ok) throw new Error();
                  setFormat(value);
                } catch {
                  setError("Chưa lưu được tùy chọn.");
                }
              }}
            >
              <option value="xlsx">Excel</option>
              <option value="csv">CSV</option>
            </select>
          </label>
          <Button disabled={busy || !question.trim()}>{busy ? "Đang xử lý…" : "Gửi câu hỏi"}</Button>
        </div>
      </form>
      {error && (
        <p role="alert" className="text-red-800">
          {error}
        </p>
      )}
    </section>
  );
}
