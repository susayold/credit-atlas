# P5.10 · Điều tra ngoại lệ theo kỳ và deal

Trong **ABS Waterfall → Mở hàng đợi điều tra ABS**, chọn deal, loại ngoại lệ
và khoảng tháng báo cáo. Cũng có thể mở
`/?view=abs&workspace_tab=surveillance` từ máy chạy CreditAtlas. Tác vụ chỉ
dùng aggregate công khai và không cần bản snapshot World Omni riêng tư.
Tải JSON ở ngay dưới kết quả để giữ đúng bộ lọc, ngày báo cáo và ngày filing,
số tiền gốc, hai accession, link EDGAR và hash của ledger. File Excel cũ vẫn
là workbook đầy đủ 103 kỳ, không đại diện cho bộ lọc đang xem.

- Mẫu số là số kỳ **thực sự có phép đối chiếu tương ứng**. Ví dụ, trên 103 kỳ
  của ba deal, chỉ 23 kỳ Nissan có đối chiếu literal DPD; một kỳ (tháng 6/2025)
  có ngoại lệ. 80 kỳ Toyota không có phép đối chiếu này trong ledger, không
  phải 80 kỳ đã vượt kiểm tra.
- Chọn Nissan 2024-B, charge-off amount, tháng 7/2025 để thấy cả số gốc
  ABS-EE 655.185,56 USD và certificate −59.000,49 USD trong JSON, dù recovery
  của cùng kỳ khớp. Dấu số liệu và hai nguồn được giữ riêng. Đây là
  chênh lệch báo cáo, không suy ra nguyên nhân hoặc tổn thất.
- Mở lại URL đã lọc để tái tạo kết quả. Kỳ không nằm trong ledger, kỳ không có
  phép đối chiếu, và kỳ đã đối chiếu nhưng không có ngoại lệ được ghi riêng.
  Số dư chênh lệch recovery không được cộng qua các hợp đồng.

Đây là một phần của **P5.10**, dựa trên
[release 103 kỳ đã kiểm tra](ABS_STRUCTURED_SURVEILLANCE_FINDING_VI.md)
(tối đa đến tháng 8/2026 tùy deal). Không xác minh filing mới, amendments,
nguyên nhân, phân công xử lý hoặc đóng finding. Không thêm dữ liệu khoản vay,
không thay ledger/hash nguồn, và không thay số yêu cầu đã nghiệm thu.
