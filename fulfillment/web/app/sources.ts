export const datasetNames = {
  HR01: "Hồ sơ nhân viên",
  HR02: "Chấm công",
  HR03: "Bảng lương",
  HR04: "Chính sách nhân sự",
  AC01: "Hóa đơn",
  AC02: "Thanh toán",
  AC03: "Chi phí hoạt động",
  AC04: "Công nợ",
  FI01: "Ngân sách phòng ban",
  FI02: "Ngân sách kho",
  FI03: "Tổng hợp tài chính",
  FI04: "Chính sách tài chính",
  OP01: "Đơn hàng",
  OP02: "Tồn kho",
  OP03: "Năng suất",
  OP04: "Quy trình kho",
};

export function formatTime(value: string) {
  return new Date(value).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
}

export type Source = {
  document_id: string;
  dataset_type: keyof typeof datasetNames;
  data_from: string;
  data_to: string;
  uploaded_at: string;
  published_at: string;
};
