# Mẫu báo cáo công khai

Tải ngày 2026-12-11 để khảo sát; các file ở `data/raw/` được giữ cục bộ và không commit. Nguồn bên thứ ba được ghi rõ bên dưới. Đây là tài liệu công khai, không mặc nhiên có nghĩa là được phép tái phân phối hoặc sử dụng thương mại; kiểm tra điều khoản nguồn cho mục đích sử dụng cụ thể.

| File | Nguồn và loại tài liệu | SHA-256 | Khảo sát lớp text |
| --- | --- | --- | --- |
| `HPG-2024-annual.pdf` | [Hòa Phát, báo cáo thường niên 2024](https://file.hoaphat.com.vn/hoaphat-com-vn/2025/04/bao-cao-thuong-nien-hpg-2024.pdf), có BCTC hợp nhất | `4f203765a2c39a14aa8c78838d3b21db5b03f663b2c4490b801d17427830446d` | 155/156 trang có ít nhất 40 ký tự text |
| `VNM-2024-annual.pdf` | [Vinamilk, báo cáo thường niên 2024](https://cmsv5.fiingroup.vn/medialib/FG/2025/2025-03/2025-03-21/20250321_20250320-VNM-Bao-cao-thuong-nien-2024.pdf), bản FiinGroup lưu, có BCTC hợp nhất | `4c756bba77e39d192515f377caafa4f7105234b2c943eb164d0a0987ecedfc55` | 95/95 trang có ít nhất 40 ký tự text |
| `FPT-2024-annual.pdf` | [FPT, báo cáo thường niên 2024](https://cafef1.mediacdn.vn/Images/Uploaded/DuLieuDownload/BCTC/FPT_24CN_BCTN.pdf), bản CafeF lưu, có BCTC hợp nhất | `fc9f2c52317e6690ac723266d7d892328cf2c362b3f23e7f88c4fca403c94b52` | 213/215 trang có ít nhất 40 ký tự text |
| `PNJ-2024-audited.pdf` | [PNJ, BCTC hợp nhất 2024 đã kiểm toán](https://cdn.pnj.io/images/quan-he-co-dong/2024/16b-20250328-PNJ-BCTC-nam-2024-da-duoc-kiem-toan-boi-PwC-Hop-nhat_Signed.pdf), từ trang doanh nghiệp | `eab2ae223d1679fc54d6f5b5d05e50f4ebb2e6ece8a18806c3dd0dd33571a437` | 0/49 trang có ít nhất 40 ký tự text; cần OCR |
| `VHC-2024-audited.pdf` | [Vĩnh Hoàn, BCTC hợp nhất 2024 đã kiểm toán](https://www.vinhhoan.com/wp-content/uploads/2025/04/VN_Consolidated-FS-2024_audited.pdf), từ trang doanh nghiệp | `6d9de34f6e8c8438cfbbeef50e68e5a1b48566b8d8b7a6600f5d86a22100b5d0` | 1/57 trang có ít nhất 40 ký tự text; cần OCR |
| `REE-2024-audited.pdf` | [REE, BCTC hợp nhất 2024](https://www.reecorp.com/wp-content/uploads/2025/03/20250311-ree-bctc-hop-nhat-nam-2024-2.pdf), từ trang doanh nghiệp | `cb390ca3020463661fe79fd653e7c5ba5d270221b1eeaed08c6978fc35993627` | 70/70 trang có text nhưng tiếng Việt bị lỗi mã hóa; cần kiểm tra hoặc OCR |

Số trang là trang PDF vật lý, có thể khác số trang in. Một trang có lớp text vẫn có thể chứa bảng dưới dạng ảnh; số ký tự không đảm bảo trích xuất được dữ liệu. Báo cáo FPT và Hòa Phát có parser riêng cho 10 giá trị 2023–2024 mỗi file; các báo cáo còn lại chưa được pipeline nạp. Chưa có bộ gán nhãn độc lập.

## CSV tham khảo từ bên thứ ba

[Góc Nghiên Cứu: dữ liệu BCTC thí điểm](https://gocnghiencuu.com/du-lieu/doanh-nghiep-niem-yet/) cho biết dữ liệu trích từ BCTC hợp nhất đã kiểm toán, kèm link tài liệu và số trang. Tác giả lưu ý đây không phải nguồn chính thức và cần đối chiếu BCTC gốc. File đã tải:

- `doanh-nghiep-niem-yet-bctc-dang-dai.csv`: 277 dòng giá trị, SHA-256 `3abc5992eae1819dbf65754261e0495555900d90d43e1ae2ec292a78209ed421`.
- `doanh-nghiep-niem-yet-bang-nam.csv`: 22 dòng công ty–năm, SHA-256 `3a75afacbe91085564346a79aebac03030f4e10e0c662a5e80471e9c3f8751ea`.

Schema CSV này khác mẫu nạp hiện tại; không nạp trực tiếp, không tự coi là golden set. Cần kiểm tra quyền sử dụng, đối chiếu từng giá trị với file gốc và đánh giá tính độc lập trước khi dùng làm đáp án.
