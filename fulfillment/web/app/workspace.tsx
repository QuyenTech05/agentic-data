"use client";
import { useState, useEffect, useRef, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { datasetNames, type Source } from "./sources";

type ChatSource = Omit<Source, "uploaded_at">;
type PreviewProps = { onPreview: (source: ChatSource) => void; previewBusy: boolean };
type Result = {
  choices?: string[];
  answer: string;
  status: string;
  data: Record<string, unknown>;
  sources: ChatSource[];
  citations?: string[];
  download_url?: string;
  chart?: { series: Record<string, number>; counts?: Record<string, [number, number]> };
  result_id?: string;
};
type Turn = { question: string; result: Result };
type ResultMode = "result" | "data" | "sources";
const headers = { "X-Agentic-Request": "1", "Content-Type": "application/json" };

class ChatError extends Error {
  constructor(readonly status: number, readonly retryAfter = 0) { super(); }
}

async function readChatStream(
  response: Response, onProgress: () => void, onToken: (delta: string) => void,
): Promise<Result> {
  if (!response.ok) throw new ChatError(response.status);
  if (!response.body || !response.headers.get("Content-Type")?.startsWith("text/event-stream")) {
    throw new Error("Missing chat stream");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) throw new Error("Chat stream ended before a result");
      buffer += value;
      let end: number;
      while ((end = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        const [event, data] = frame.split("\n");
        if (!data?.startsWith("data: ")) continue;
        if (event === "event: progress") onProgress();
        if (event === "event: token") onToken(JSON.parse(data.slice(6)).delta);
        if (event === "event: result") return JSON.parse(data.slice(6));
        if (event === "event: error") {
          const error = JSON.parse(data.slice(6));
          throw new ChatError(error.status, error.retry_after);
        }
      }
    }
  } finally {
    // A complete terminal event ends the turn even if the transport stays open.
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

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
  transactions: "Giao dịch duy nhất",
  matched: "Hóa đơn khớp",
  invoiced_vnd: "Tổng hóa đơn (VND)",
  paid_vnd: "Tổng đã trả (VND)",
  difference_vnd: "Chênh lệch (VND)",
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
function Output({ result, mode, onPreview, previewBusy }: { result: Result; mode: ResultMode } & PreviewProps) {
  const counts = result.chart?.counts;
  function chartLabel(key: string, value: number) {
    const pair = counts?.[key];
    if (!pair) return display(value);
    const percent = value.toLocaleString("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return `${percent}% (${pair[0]}/${pair[1]})`;
  }
  const rows: Record<string, unknown>[] | undefined = mode === "data" && result.chart
    ? Object.entries(result.chart.series).map(([warehouse_id, value]) => ({ warehouse_id, value: chartLabel(warehouse_id, value) }))
    : result.data.rows as Record<string, unknown>[] | undefined;
  const series = mode === "result" ? result.chart?.series : undefined;
  const maxValue = Math.max(1, ...Object.values(series ?? {}).map(Math.abs));
  const columns = Object.keys(rows?.[0] ?? {});
  if (mode === "sources") return (
    <ul className="grid gap-2 text-sm">
      {!result.sources.length && <li className="text-foreground/70">Phản hồi này không có nguồn hiển thị.</li>}
      {result.sources.map((source) => (
        <li className="rounded-lg border border-border bg-white p-3" key={source.document_id}>
          <p className="font-semibold">{source.dataset_type} · {datasetNames[source.dataset_type]}</p>
          <p className="mt-1 text-foreground/75">{source.data_from} – {source.data_to} · {source.document_id.slice(0, 8)}</p>
          {result.citations?.includes(source.document_id) && <p className="mt-1 text-xs text-primary">Được trích dẫn trong phản hồi</p>}
          <Button className="mt-2" variant="outline" disabled={previewBusy || !source.published_at}
            onClick={() => onPreview(source)}>
            Xem trước {source.dataset_type}
          </Button>
        </li>
      ))}
    </ul>
  );
  return (
    <div className="grid min-w-0 gap-3 text-sm">
      <p className="font-semibold">{result.answer}</p>
      {series ? (
        <figure aria-label="Biểu đồ cột" className="flex h-56 items-end gap-4 overflow-x-auto rounded-xl border border-border bg-white px-4 pb-3 pt-4">
          {Object.entries(series).map(([label, n]) => (
            <div key={label} className="flex h-full min-w-20 flex-1 flex-col justify-end text-center">
              <b>{chartLabel(label, n)}</b>
              <div
                className="mx-auto w-2/3 rounded-t bg-primary"
                style={{
                  height: (70 * Math.abs(n)) / maxValue + "%",
                }}
              />
              <span>{label}</span>
            </div>
          ))}
        </figure>
      ) : rows ? (
        rows.length ? (
          <div className="max-h-96 overflow-auto rounded-xl border border-border bg-white">
            <table className="w-full text-left">
              <thead className="sticky top-0 bg-muted">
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
    </div>
  );
}
export function Workspace({ role, ...preview }: { role: string } & PreviewProps) {
  const [selected, setSelected] = useState<number | null>(null);
  const [mode, setMode] = useState<ResultMode>("result");
  const conversationLog = useRef<HTMLDivElement>(null);
  const resultPane = useRef<HTMLDivElement>(null);
  const [question, setQuestion] = useState("");
  const [conversation, setConversation] = useState(() => crypto.randomUUID());
  const [turns, setTurns] = useState<Turn[]>([]);
  const turn = selected === null ? turns.at(-1) : turns[selected];
  const resultModes: [ResultMode, string][] = [
    ["result", turn?.result.chart ? "Biểu đồ" : "Kết quả"],
  ];
  if (turn?.result.chart) resultModes.push(["data", "Dữ liệu"]);
  if (turn) resultModes.push(["sources", `Nguồn (${turn.result.sources.length})`]);
  const [busy, setBusy] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [draftAnswer, setDraftAnswer] = useState("");
  const pendingChat = useRef<AbortController | null>(null);
  const [error, setError] = useState("");
  const [format, setFormat] = useState("xlsx");
  useEffect(() => {
    fetch("/api/v1/chat/preferences")
      .then((r) => r.json())
      .then((d) => setFormat(d.file_format ?? "xlsx"))
      .catch(() => setError("Chưa tải được tùy chọn."));
  }, []);
  useEffect(() => () => pendingChat.current?.abort(), []);
  useEffect(() => {
    const log = conversationLog.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [turns.length, busy, draftAnswer]);

  function showResult(index: number) {
    setSelected(index);
    setMode("result");
    if (!window.matchMedia("(min-width: 1280px)").matches) {
      resultPane.current?.focus({ preventScroll: true });
      resultPane.current?.scrollIntoView({ block: "start" });
    }
  }

  async function ask(question: string, source_id?: string) {
    if (!question.trim() || pendingChat.current) return;
    const controller = new AbortController();
    pendingChat.current = controller;
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/v1/chat/stream", {
        method: "POST",
        headers,
        signal: controller.signal,
        body: JSON.stringify({ conversation_id: conversation, message: question, source_id }),
      });
      const result = await readChatStream(res, () => setProcessing(true), (delta) => {
        setDraftAnswer((text) => text + delta);
      });
      setTurns((old) => [...old, { question, result }]);
      setSelected(null);
      setMode("result");
      setQuestion("");
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ChatError && error.status === 503) {
        setError("Dịch vụ phân tích chưa xử lý được yêu cầu. Hãy gửi lại câu hỏi sau ít phút.");
        return;
      }
      if (error instanceof ChatError && error.status === 429) {
        const wait = error.retryAfter;
        setError(Number.isSafeInteger(wait) && wait > 0
          ? `Bạn đã vượt giới hạn tạm thời. Hãy thử lại sau ${wait} giây.`
          : "Bạn đã vượt giới hạn xử lý cho yêu cầu này. Hãy thử lại với câu hỏi ngắn hơn.");
        return;
      }
      setError("Không thể xử lý câu hỏi. Kiểm tra phiên và cấu hình Agent.");
    } finally {
      pendingChat.current = null;
      setDraftAnswer("");
      setProcessing(false);
      setBusy(false);
    }
  }
  return (
    <section aria-labelledby="workspace-heading" className="grid min-w-0 gap-4 xl:grid-cols-[minmax(18rem,0.85fr)_minmax(0,1.15fr)]">
      <div className="flex h-[min(46rem,72dvh)] min-h-[28rem] min-w-0 flex-col overflow-hidden rounded-2xl border border-border bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <h2 id="workspace-heading" className="text-base font-semibold">AI Agent Workspace</h2>
          <Button
            disabled={busy}
            variant="outline"
            onClick={() => {
              setTurns([]);
              setSelected(null);
              setMode("result");
              setQuestion("");
              setError("");
              setConversation(crypto.randomUUID());
            }}
          >
            Hội thoại mới
          </Button>
        </div>
        <div ref={conversationLog} aria-live="polite" className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          {!turns.length && (
            <div className="space-y-2">
              <p className="text-sm font-medium">Câu hỏi gợi ý</p>
              <button
                className="w-full rounded-xl bg-muted p-3 text-left text-sm hover:underline"
                onClick={() => setQuestion(examples[role])}
              >
                {examples[role]}
              </button>
            </div>
          )}
          {turns.map(({ question, result }, i) => (
            <article key={i} className="grid min-w-0 gap-2 text-sm">
              <p className="max-w-full justify-self-end break-words rounded-xl bg-muted px-3 py-2">{question}</p>
              <p>{result.answer}</p>
              {(result.status === "ok" || Object.keys(result.data).length > 0) && (
                <button type="button" aria-pressed={turn === turns[i]} onClick={() => showResult(i)}
                  className="justify-self-start rounded-lg border border-border px-3 py-1.5 font-medium text-primary aria-pressed:bg-muted">
                  Xem kết quả
                </button>
              )}
              {i === turns.length - 1 && result.choices?.map((id) => {
                const source = result.sources.find((item) => item.document_id === id);
                return (
                  <Button variant="outline" disabled={busy} key={id} onClick={() => ask(question, id)}>
                    {source ? `${datasetNames[source.dataset_type]} · ${source.data_from} · ${id.slice(0, 8)}` : `Dùng nguồn ${id.slice(0, 8)}`}
                  </Button>
                );
              })}
            </article>
          ))}
          {busy && <p role="status" className="text-sm text-foreground/70">
            {processing ? "Đang xử lý câu hỏi…" : "Đang gửi câu hỏi…"}
          </p>}
          {busy && draftAnswer && <p className="text-sm">{draftAnswer}</p>}
        </div>
      <form
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void ask(question);
        }}
        className="grid gap-2 border-t border-border bg-white p-3"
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
          {busy && <Button type="button" variant="outline" onClick={() => pendingChat.current?.abort()}>
            Dừng
          </Button>}
        </div>
      </form>
        {error && <p role="alert" className="px-3 pb-3 text-sm text-red-800">{error}</p>}
      </div>
      <div ref={resultPane} tabIndex={-1} role="region" aria-label="Kết quả phân tích"
        className="min-w-0 rounded-2xl border border-border bg-background xl:sticky xl:top-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <h2 className="text-base font-semibold">Kết quả phân tích</h2>
          {turn && (
            <div aria-label="Chế độ xem kết quả" role="group" className="flex gap-1">
              {resultModes.map(([id, label]) => (
                <button key={id} type="button" aria-pressed={mode === id}
                  className="rounded-md px-2.5 py-1.5 text-sm hover:bg-white aria-pressed:bg-primary aria-pressed:text-primary-foreground"
                  onClick={() => setMode(id)}>{label}</button>
              ))}
            </div>
          )}
        </div>
        <div className="space-y-4 p-4">
          {turn?.result.download_url && (
            <Button asChild>
              <a href={turn.result.download_url}>Tải {turn.result.data.format === "csv" ? "CSV" : "Excel"}</a>
            </Button>
          )}
          {turn ? (
            <>
              <p className="break-words text-sm text-foreground/75">{turn.question}</p>
              <Output result={turn.result} mode={mode} {...preview} />
            </>
          ) : (
            <p className="rounded-xl border border-dashed border-border bg-white p-6 text-sm text-foreground/75">
              Gửi câu hỏi để xem bảng, biểu đồ và nguồn dữ liệu tại đây.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
