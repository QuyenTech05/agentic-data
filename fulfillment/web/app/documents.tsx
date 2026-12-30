"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Workspace } from "./workspace";
import { Overtime } from "./overtime";
import { type Source, formatTime, datasetNames } from "./sources";

type DocumentEntry = Source & {
  department: string;
  original_url: string | null;
  can_trash: boolean;
};

type Upload = Pick<DocumentEntry, "document_id" | "dataset_type"> & {
  data_from: string;
  data_to: string;
  status: string;
  file_hash: string;
  reason: string | null;
  pending_fields: string[];
  samples: Record<string, string[]>;
};

type TrashEntry = Pick<DocumentEntry, "document_id" | "dataset_type" | "data_from" | "data_to"> & {
  deleted_at: string;
  purge_at: string;
};

type Preview = { fields: string[]; rows: Record<string, string | null>[]; next_cursor: number | null };
type FilterOption = Pick<DocumentEntry, "department" | "dataset_type">;
const departmentNames: Record<string, string> = {
  HR: "Nhân sự",
  ACCOUNTING: "Kế toán",
  FINANCE: "Tài chính",
  OPERATIONS: "Vận hành",
};
const messages: Record<string, string> = {
  invalid_file_hash: "File đã thay đổi. Hãy tải lại để kiểm tra.",
  not_found: "Tài liệu đã thay đổi hoặc không còn khả dụng.",
  duplicate_document: "Một bản giống hệt đã được công bố cho kỳ này.",
  sensitive_data: "File có dữ liệu nhạy cảm ở vị trí cần kiểm tra lại.",
  invalid_format: "Định dạng file không hợp lệ.",
  invalid_schema: "Cấu trúc hoặc giá trị trong bảng không hợp lệ.",
  unsupported_workbook: "Chỉ hỗ trợ workbook một sheet hiển thị, không có công thức hay thành phần đính kèm.",
  forbidden: "Bạn không có quyền thực hiện thao tác này.",
  storage_unavailable: "Kho file đang gián đoạn. Hãy thử lại.",
  duplicate_row: "Bảng có khóa nghiệp vụ trùng.",
  invalid_period: "Dữ liệu nằm ngoài kỳ đã chọn.",
  field_rejected: "Cột mới đã bị từ chối. File chưa được công bố.",
};

async function api(path: string, init?: RequestInit) {
  const headers = new Headers(init?.headers);
  if (init?.method) headers.set("X-Agentic-Request", "1");
  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  const body = await response.json();
  if (!response.ok) throw new Error(messages[body.detail] ?? "Thao tác chưa thành công.");
  return body;
}

export function Documents({ role, canReport }: { role: string; canReport: boolean }) {
  const [view, setView] = useState("chat");
  const [options, setOptions] = useState<FilterOption[]>([]);
  const [query, setQuery] = useState("");
  const [revision, setRevision] = useState(0);
  const [documents, setDocuments] = useState<DocumentEntry[]>([]);
  const [trash, setTrash] = useState<TrashEntry[]>([]);
  const [pending, setPending] = useState<Upload[]>([]);
  const [upload, setUpload] = useState<Upload | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<{ document: Omit<Source, "uploaded_at">; data: Preview } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [previousUpload, setPreviousUpload] = useState<{ data: FormData; key: string } | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});

  const refresh = useCallback(
    async (filter = query) => {
      const [catalog, trashList, uploads] = await Promise.all([
        api(`/documents?${filter}`),
        api("/trash"),
        api("/uploads"),
      ]);
      setOptions(catalog.filters);
      setDocuments(catalog.items);
      setNextCursor(catalog.next_cursor);
      setTrash(trashList.items);
      setPending(uploads.items);
    },
    [query],
  );

  useEffect(() => {
    void run(() => refresh());
  }, [refresh]);

  function filterCatalog(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (value) params.set(key, String(value));
    });
    if ((params.get("data_from") ?? "") > (params.get("data_to") ?? "9999-12-31")) {
      setError("Ngày bắt đầu phải trước hoặc trùng ngày kết thúc.");
      return;
    }
    setDetail(null);
    if (query === params.toString()) void run(() => refresh());
    else setQuery(params.toString());
  }

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Thao tác chưa thành công.");
    } finally {
      setBusy(false);
    }
  }

  async function send(data: FormData, key: string) {
    setPreviousUpload({ data, key });
    await run(async () => {
      setUpload(await api("/uploads", { method: "POST", headers: { "Idempotency-Key": key }, body: data }));
      setChecked({});
      setPreviousUpload(null);
      await refresh();
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(new FormData(event.currentTarget), crypto.randomUUID());
  }

  function review(field: string, decision: "approve" | "reject") {
    if (!upload) return;
    void run(async () => {
      setUpload(
        await api(`/uploads/${upload.document_id}/reviews`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            field,
            decision,
            file_hash: upload.file_hash,
            acknowledged: !!checked[field],
          }),
        }),
      );
      await refresh();
    });
  }

  useEffect(() => {
    if (detail) dialog.current?.showModal();
  }, [detail]);

  function preview(document: Omit<Source, "uploaded_at">, cursor = 0) {
    void run(async () => {
      setDetail(null);
      const params = new URLSearchParams({ cursor: String(cursor), version: document.published_at });
      const data = await api(`/documents/${document.document_id}/preview?${params}`);
      setDetail({ document, data });
    });
  }

  const views = [
    ["chat", "Phân tích AI"],
    ["documents", "Tài liệu"],
    ["upload", "Tải tài liệu"],
    ...(canReport ? [["report", "Báo cáo tăng ca"]] : []),
    ["trash", "Thùng rác"],
  ];

  return (
    <div className="grid min-w-0 gap-4 lg:grid-cols-[11.5rem_minmax(0,1fr)] lg:items-start">
      <nav aria-label="Không gian làm việc" className="flex flex-wrap gap-1 rounded-2xl border border-border bg-white p-2 lg:sticky lg:top-4 lg:flex-col lg:p-3">
        {views.map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-current={view === id ? "page" : undefined}
            className={`rounded-lg px-3 py-2 text-left text-sm outline-offset-2 ${view === id ? "bg-primary font-semibold text-primary-foreground" : "hover:bg-muted"}`}
            onClick={() => setView(id)}
          >
            {label}
          </button>
        ))}
      </nav>
      <div className="min-w-0 space-y-4">
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
      <div hidden={view !== "chat"}>
        <Workspace key={`workspace-${revision}`} role={role} onPreview={preview} previewBusy={busy} />
      </div>
      <div hidden={view !== "upload"}>
      {role && (
        <section className="rounded-xl border border-border bg-white p-5">
          <h2 className="mb-4 text-lg font-semibold">Tải tài liệu</h2>
          <form onSubmit={submit} className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <label className="grid gap-1 text-sm">
              Loại dữ liệu
              <select name="dataset_type">
                {Object.entries(datasetNames)
                  .filter(([key]) => key.startsWith(role.slice(0, 2)))
                  .map(([key, name]) => (
                    <option key={key} value={key}>
                      {key} · {name}
                    </option>
                  ))}
              </select>
            </label>
            <label className="grid gap-1 text-sm">
              Từ ngày
              <input name="data_from" type="date" required />
            </label>
            <label className="grid gap-1 text-sm">
              Đến ngày
              <input name="data_to" type="date" required />
            </label>
            <label className="grid gap-1 text-sm">
              File
              <input name="file" type="file" accept=".csv,.xlsx,.docx" required />
            </label>
            <Button type="submit" disabled={busy}>
              Tải lên
            </Button>
          </form>
          {previousUpload && !busy && (
            <Button
              className="mt-3"
              variant="outline"
              onClick={() => send(previousUpload.data, previousUpload.key)}
            >
              Thử lại lần tải vừa rồi
            </Button>
          )}
          {upload?.status === "REJECTED" && (
            <p role="status" className="mt-4 text-sm text-red-800">
              {messages[upload.reason ?? ""] ?? "File bị từ chối."}
            </p>
          )}
          {upload?.status === "PUBLISHED" && (
            <p role="status" className="mt-4 text-sm">
              Đã công bố file.
            </p>
          )}
          {pending.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-2">
              {pending.map((item) => (
                <Button
                  key={item.document_id}
                  variant="outline"
                  disabled={busy}
                  onClick={() => {
                    setUpload(item);
                    setChecked({});
                  }}
                >
                  {datasetNames[item.dataset_type]} · {item.data_from} · {item.pending_fields.length} cột chờ
                  duyệt
                </Button>
              ))}
            </div>
          )}
          {upload?.status === "PENDING_REVIEW" && (
            <div className="mt-5 grid gap-3">
              <h3 className="font-semibold">Cột chờ xác nhận</h3>
              {upload.pending_fields.map((field) => (
                <div key={field} className="rounded-lg border border-border p-3">
                  <p className="font-mono text-sm">{field}</p>
                  <p className="mt-1 break-words text-sm">
                    Giá trị mẫu · {upload.samples[field]?.join(" · ") || "Trống"}
                  </p>
                  <label className="my-2 flex items-start gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={!!checked[field]}
                      onChange={(event) => setChecked({ ...checked, [field]: event.target.checked })}
                    />
                    Tôi chịu trách nhiệm về nội dung cột này và đồng ý chia sẻ với cả bốn phòng ban.
                  </label>
                  <div className="flex gap-2">
                    <Button disabled={busy || !checked[field]} onClick={() => review(field, "approve")}>
                      Duyệt cột
                    </Button>
                    <Button disabled={busy} variant="outline" onClick={() => review(field, "reject")}>
                      Từ chối
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
      </div>
      <div hidden={view !== "documents"} className="space-y-4">
      <section className="rounded-xl border border-border bg-white p-5">
        <h2 className="mb-3 text-lg font-semibold">Tài liệu</h2>
        <form
          onSubmit={filterCatalog}
          className="mb-4 grid items-end gap-3 rounded-lg bg-muted p-3 text-sm sm:grid-cols-2 lg:grid-cols-5"
        >
          <label className="grid gap-1">
            Phòng ban
            <select name="department">
              <option value="">Tất cả</option>
              {[...new Set(options.map((item) => item.department))].map((key) => (
                <option key={key} value={key}>
                  {departmentNames[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1">
            Loại tài liệu
            <select name="dataset_type">
              <option value="">Tất cả</option>
              {options.map((item) => (
                <option key={item.dataset_type} value={item.dataset_type}>
                  {datasetNames[item.dataset_type]}
                </option>
              ))}
            </select>
          </label>
          <label className="grid min-w-0 gap-1">
            Kỳ từ ngày
            <input name="data_from" type="date" />
          </label>
          <label className="grid min-w-0 gap-1">
            Kỳ đến ngày
            <input name="data_to" type="date" />
          </label>
          <div className="flex gap-2">
            <Button disabled={busy} type="submit">
              Lọc
            </Button>
            <Button
              disabled={busy}
              type="reset"
              variant="outline"
              onClick={() => {
                setDetail(null);
                setQuery("");
                setError("");
              }}
            >
              Đặt lại
            </Button>
          </div>
        </form>
        {documents.length === 0 && <p className="text-sm">Chưa có tài liệu trong phạm vi truy cập.</p>}
        {documents.map((document) => (
          <div
            key={document.document_id}
            className="flex flex-wrap items-center justify-between gap-3 border-b border-border py-3 last:border-0"
          >
            <div>
              <p className="font-medium">
                {datasetNames[document.dataset_type]} · {document.document_id.slice(0, 8)}
              </p>
              <p className="text-sm text-foreground/75">
                {departmentNames[document.department]} · Kỳ dữ liệu {document.data_from} đến{" "}
                {document.data_to}
              </p>
              <p className="text-sm text-foreground/75">Tải lên {formatTime(document.uploaded_at)}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={busy} onClick={() => preview(document)}>
                Xem dữ liệu
              </Button>
              {document.original_url && (
                <Button variant="outline" asChild>
                  <a href={document.original_url}>Tải file gốc</a>
                </Button>
              )}
              {document.can_trash && (
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api(`/documents/${document.document_id}`, { method: "DELETE" });
                      setRevision((value) => value + 1);
                      if (detail?.document.document_id === document.document_id) setDetail(null);
                      await refresh();
                    })
                  }
                >
                  Gỡ
                </Button>
              )}
            </div>
          </div>
        ))}
        {nextCursor && (
          <Button
            className="mt-3"
            variant="outline"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const params = new URLSearchParams(query);
                params.set("cursor", nextCursor);
                const page = await api(`/documents?${params}`);
                setDocuments([...documents, ...page.items]);
                setNextCursor(page.next_cursor);
              })
            }
          >
            Xem thêm
          </Button>
        )}
      </section>
      </div>
      {detail && (
        <dialog ref={dialog} aria-labelledby="preview-title" onClose={() => setDetail(null)}
          className="m-auto max-h-[85dvh] max-w-[94vw] overflow-auto rounded-xl border border-border bg-white p-5 text-foreground backdrop:bg-black/40">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 id="preview-title" className="text-lg font-semibold">
              {datasetNames[detail.document.dataset_type]} · {detail.document.document_id.slice(0, 8)}
            </h2>
            <Button variant="outline" onClick={() => dialog.current?.close()}>
              Đóng
            </Button>
          </div>
          <p className="mb-3 text-sm">{detail.document.data_from} – {detail.document.data_to}</p>
          <table className="w-full text-sm">
            <thead>
              <tr>
                {detail.data.fields.map((field) => (
                  <th key={field} className="bg-muted p-2 text-left">
                    {field}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {detail.data.rows.map((row, index) => (
                <tr key={index}>
                  {detail.data.fields.map((field) => (
                    <td key={field} className="border-b border-border p-2 whitespace-pre-wrap break-words">
                      {row[field] ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {detail.data.next_cursor !== null && (
            <Button
              className="mt-3"
              variant="outline"
              disabled={busy}
              onClick={() => preview(detail.document, detail.data.next_cursor ?? 0)}
            >
              Trang tiếp
            </Button>
          )}
        </dialog>
      )}
      <div hidden={view !== "trash"}>
        <section className="rounded-xl border border-border bg-white p-5">
          <h2 className="mb-3 text-lg font-semibold">Thùng rác</h2>
          {!trash.length && <p className="text-sm text-foreground/75">Thùng rác đang trống.</p>}
          {trash.map((document) => (
            <div
              key={document.document_id}
              className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-3 last:border-0"
            >
              <p className="text-sm">
                {datasetNames[document.dataset_type]} · {document.data_from} đến {document.data_to} · Gỡ{" "}
                {formatTime(document.deleted_at)} · Khôi phục trước {formatTime(document.purge_at)}
              </p>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api(`/trash/${document.document_id}/restore`, { method: "POST" });
                    await refresh();
                  })
                }
              >
                Khôi phục
              </Button>
            </div>
          ))}
        </section>
      </div>
      {canReport && (
        <div hidden={view !== "report"}>
          <Overtime key={revision} onPreview={preview} />
        </div>
      )}
      </div>
    </div>
  );
}
