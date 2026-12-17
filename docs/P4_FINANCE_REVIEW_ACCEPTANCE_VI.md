# P4.10 · Đối chiếu hồ sơ tài chính ngày 17/12/2026

Phạm vi nghiệm thu là lưu và xuất hồ sơ nghiên cứu. Không có phê duyệt của cá nhân, kế toán, vốn hay công bố dữ liệu. Các giả định tổn thất chỉ dùng để thử quy trình.

1. Kiểm tra mã băm nguồn riêng và hai bảng đầu vào của mẫu Freddie Mac. Dùng số dư tháng 3/2026, tái lập bốn kịch bản, ECL có trọng số và mô phỏng 4.096 lượt. Đối chiếu kết quả với các ví dụ trong tài liệu quy trình.
2. Lưu bản nháp, xác nhận giả định rồi lưu phiên bản 2 với người lập, lý do, hạn, tiền tệ và ba tham chiếu nghiên cứu. Đọc lại cả hai bản từ lịch sử. Bằng chứng còn hạn và khớp nguồn.
3. Mở trang Exposure, chọn hồ sơ, tải JSON và Excel. So sánh JSON với bản lưu và kiểm tra các ô theo bằng chứng. Bỏ chọn làm ẩn liên kết. Yêu cầu Excel cho phiên bản cũ trả HTTP 400.
4. Chạy audit_native_excel_cases.ps1 với thư mục thử riêng. Excel tính lại bản sao chỉ đọc, thử sửa ghi chú Review!B14 và lần lượt đổi ScenarioModel!B4 từ 1 tới 4. Kiểm tra 21 giá trị đã lưu, thông tin nguồn, trạng thái và kết quả mô hình ở mỗi lần. Cả 174 phép so sánh đạt. Mã băm bản sao và cơ sở dữ liệu không đổi, lịch sử vẫn có hai phiên bản.
5. Kiểm tra chữ ký tách rời theo [chính sách](FINANCE_REVIEW_SIGNATURES.md) bằng hai khóa thử độc lập. Dùng khóa người lập để ký thay người kiểm tra bị từ chối.

[Bản tổng hợp](data/p4-finance-qa-2026-12-17.json) chỉ chứa kết quả kiểm thử. Dữ liệu, hồ sơ, khóa và tệp Excel ở môi trường riêng. Sáu trang tính nghiệp vụ đi kèm một trang SourceScope ghi giới hạn nguồn.
