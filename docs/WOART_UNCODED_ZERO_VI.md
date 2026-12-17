# WOART 2025-A · Đối chiếu chênh lệch số tài khoản

Công cụ này kiểm tra riêng khả năng mã lý do xuất hiện muộn khi dư nợ
chuyển về 0. Chạy trên bản lưu nội bộ đã duyệt quyền truy cập. Đầu vào
thứ nhất là thư mục XML của 20 kỳ từ tháng 1/2025 đến tháng 8/2026.
Đầu vào thứ hai là bảng số liệu trích từ chứng thư của bên phát hành.

```powershell
python scripts/audit_woart_uncoded_zero.py data/private/structured/woart-absee-history-948a4d8e4f18 artifacts/private/abs-case-fcbaa9573ac3/reported_metrics.parquet
```

Chương trình kiểm tra SHA-256 của biên nhận, XML trước và sau giải nén và
bảng số liệu bên phát hành. Mỗi kỳ phải đủ năm chỉ tiêu đếm và khớp biến
động từ đầu đến cuối kỳ. Khóa ghép gồm loại tài sản và số tài sản, chỉ
sử dụng trong bộ nhớ. Một khoản xuất hiện ở nhiều kỳ có nhiều dòng.

## Ba phép đối chiếu

1. Đếm số dư cuối kỳ khác 0, gồm cả dư âm. Giữ nguyên chênh lệch gốc.
2. Thử cộng mọi khoản có dư đầu kỳ khác 0, dư cuối kỳ bằng 0 và thiếu mã
   lý do. Đếm riêng các kỳ đang khớp bị lệch vì giả định này.
3. Đối chiếu hồi cứu cùng khóa ở tháng kế tiếp. Chỉ thử cộng khoản vẫn
   có số dư 0 và có duy nhất mã 1 ở kỳ sau. Tách khóa mất, số dư trở lại,
   thiếu mã và các tổ hợp mã khác. Kỳ cuối có kết quả hồi cứu để trống.

Phép thứ ba được chọn sau khi xem ngoại lệ ban đầu, chưa được xác nhận
trên một giao dịch độc lập. Dữ liệu kỳ tiếp theo không sẵn có tại ngày
chốt. Không đưa kết quả này vào đặc trưng, nhãn tất toán hay báo cáo
tại ngày chốt. Không sửa dữ liệu gốc. Cần tài liệu về quy tắc đếm tài
khoản và thời điểm ghi nhận của bên quản lý khoản vay để kết luận nguyên
nhân. Chỉ lưu đầu ra tổng hợp trong vùng riêng tư.
