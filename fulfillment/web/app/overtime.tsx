"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";

import { type Source, datasetNames, formatTime } from "./sources";

type Choices = Record<keyof typeof datasetNames, Source[]>;

type Report = {
  source_details: Source[];
  result_id: string;
  period: string;
  rows: { employee_id: string; full_name: string; overtime_hours: number }[];
};

export function Overtime({ onPreview }: { onPreview: (source: Source) => void }) {
  const [choices, setChoices] = useState<Choices | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`/api/v1${path}`, {
        method: "POST",
        headers: { "X-Agentic-Request": "1", "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await response.json();
      if (!response.ok) {
        if (data.choices) setChoices(data.choices);
        if (data.detail === "not_found") {
          setReport(null);
          setChoices(null);
        }
        const messages: Record<string, string> = {
          ambiguous_source: "Hãy chọn nguồn cho kỳ này rồi bấm Xem báo cáo.",
          insufficient_data: "Chưa đủ hồ sơ hoặc chấm công cho kho và tháng đã chọn.",
          not_found: "Kết quả hoặc nguồn dữ liệu đã mất hiệu lực.",
        };
        setError(messages[data.detail] ?? "Thao tác chưa thành công.");
        return null;
      }
      return data;
    } catch {
      setError("Không kết nối được với hệ thống.");
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function calculate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setReport(null);
    setReport(
      await submit("/reports/overtime", {
        employee_source: form.get("HR01") || undefined,
        attendance_source: form.get("HR02") || undefined,
        period: form.get("period"),
        warehouse_id: form.get("warehouse_id"),
        min_hours: form.get("min_hours"),
      }),
    );
  }

  async function download(format: "xlsx" | "csv") {
    const exported = await submit("/exports", { result_id: report?.result_id, format });
    if (exported) {
      window.location.assign(`/api/v1/exports/${exported.export_id}/download`);
    }
  }

  return (
    <section className="rounded-xl border border-border bg-white p-5">
      <h2 className="mb-4 text-lg font-semibold">Báo cáo tăng ca</h2>
      <form
        onSubmit={calculate}
        onChange={() => {
          setReport(null);
          setError("");
        }}
      >
        <fieldset disabled={busy} className="grid items-end gap-3 sm:grid-cols-4">
          <label className="grid gap-1 text-sm">
            Kỳ nghiệp vụ
            <input type="month" name="period" onChange={() => setChoices(null)} required />
          </label>
          <label className="grid gap-1 text-sm">
            Mã kho
            <input name="warehouse_id" defaultValue="HN" maxLength={32} required />
          </label>
          <label className="grid gap-1 text-sm">
            Số giờ tăng ca lớn hơn
            <input
              type="number"
              name="min_hours"
              min="0"
              max="999999.99"
              step="0.01"
              defaultValue="30"
              required
            />
          </label>
          <Button disabled={busy} type="submit">
            Xem báo cáo
          </Button>
          {choices &&
            (["HR01", "HR02"] as const).map((kind) => (
              <label key={kind} className="grid min-w-0 gap-1 text-sm sm:col-span-4">
                Nguồn {datasetNames[kind].toLowerCase()}
                <select
                  name={kind}
                  required
                  defaultValue={choices[kind].length === 1 ? choices[kind][0].document_id : ""}
                >
                  <option value="" disabled>
                    Chọn tài liệu
                  </option>
                  {choices[kind].map((source) => (
                    <option key={source.document_id} value={source.document_id}>
                      {source.document_id.slice(0, 8)} · {source.data_from} đến {source.data_to} · Tải lên{" "}
                      {formatTime(source.uploaded_at)}
                    </option>
                  ))}
                </select>
              </label>
            ))}
        </fieldset>
      </form>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {report && (
        <div className="mt-4 overflow-x-auto">
          <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
            <span>Nguồn kỳ {report.period}</span>
            {report.source_details.map((source) => (
              <button
                key={source.document_id}
                type="button"
                className="cursor-pointer font-medium text-primary underline underline-offset-4"
                onClick={() => onPreview(source)}
              >
                {datasetNames[source.dataset_type]} · {source.document_id.slice(0, 8)}
              </button>
            ))}
          </div>
          {report.rows.length ? (
            <table className="w-full text-left text-sm">
              <thead className="bg-muted">
                <tr>
                  <th className="p-2">Mã nhân viên</th>
                  <th className="p-2">Họ tên</th>
                  <th className="p-2">Giờ tăng ca</th>
                </tr>
              </thead>
              <tbody>
                {report.rows.map((row) => (
                  <tr key={row.employee_id} className="border-b border-border">
                    <td className="p-2">{row.employee_id}</td>
                    <td className="p-2">{row.full_name}</td>
                    <td className="p-2">{row.overtime_hours.toLocaleString("vi-VN")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="text-sm">Không có nhân viên phù hợp trong kỳ {report.period}.</p>
          )}
          <div className="mt-3 flex gap-2">
            <Button variant="outline" disabled={busy} onClick={() => download("xlsx")}>
              Tải Excel
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => download("csv")}>
              Tải CSV
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
