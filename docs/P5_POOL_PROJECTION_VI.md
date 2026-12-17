# Dự phóng thu tiền của nhóm tài sản USD

Trong trang ABS, chọn Dự phóng. Khi chưa nạp báo cáo lịch sử, màn hình
hiển thị thẳng công cụ. Dữ liệu của các kỳ đã công bố không được tự động
đưa vào dự phóng. Thử [mẫu một khoản](data/p5-pool-example.json) hoặc
chạy từ thư mục gốc sau khi cài gói.

```powershell
Get-Content -Raw docs/data/p5-pool-example.json | python -m credit_atlas.collateral_projection
```

## Quy ước

- Dùng mã duy nhất trong từng giao dịch. Ngày chốt và tất cả ngày đến hạn
  đều là cuối tháng. Mỗi kỳ là một tháng. Lịch gốc đủ để trả hết dư nợ đầu
  kỳ, kể cả khoản trả một lần khi đáo hạn. Mỗi khoản có 1–360 kỳ.
- Nhập số nguyên cent và điểm cơ bản. Kiểu fixed yêu cầu lãi suất không đổi.
  Kiểu declared_resets yêu cầu nhập trước lãi suất của từng kỳ. Không tự tính
  lãi suất tham chiếu. Lãi suất tháng bằng lãi suất danh nghĩa năm chia 12.
- Tính vỡ nợ từ dư nợ đầu tháng. Chỉ phần còn hoạt động phát sinh lãi
  và trả gốc theo tỷ lệ gốc đến hạn trên số dư hợp đồng còn lại. Tính trả
  trước trên số dư sau hai bước trên. Từng khoản làm tròn tới cent gần nhất,
  nửa cent làm tròn lên. Tỷ lệ vỡ nợ và trả trước là tỷ lệ tháng có điều kiện.
- Chia nợ vỡ thành phần mất và phần thu hồi. Thu hồi sau 0–120 tháng,
  kể cả sau ngày đáo hạn. Phí dịch vụ tính trên số dư đầu tháng theo tỷ lệ
  năm chia 12. Tiền thu được trả phí cũ và mới trước khi tính tiền khả dụng.
  Báo riêng phần phí chưa thu hết vào cuối thời gian mô phỏng.
- Kiểm tra hàng tháng và toàn kỳ. Dư nợ đầu cộng tiền lãi phải bằng tổng
  tổn thất, phí đã trả và tiền khả dụng. Bảng chi tiết sau đáo hạn chỉ ghi
  tháng có thu hồi, bảng tổng hợp giữ đủ các tháng xen giữa.

## Kiểm tra mẫu

Tháng đầu vỡ nợ 100 USD trên 1.000 USD. Phần còn lại trả 450 USD gốc,
90 USD trả trước và 9 USD lãi. Trừ 1 USD phí còn 548 USD. Tháng hai còn
326,88 USD khả dụng. Hai tháng tiếp theo thu hồi 40 và 14,40 USD. Tổng
bốn kỳ là 929,28 USD. Tổn thất là 81,60 USD.

Tệp xuất có mã SHA-256 của JSON đã chuẩn hóa. Giữ riêng đầu vào để tái
lập kết quả. Giao diện giới hạn 64 KiB cho mỗi yêu cầu và chặn số tiền
quá lớn để hiển thị chính xác. Dòng lệnh xử lý tới 1.000 khoản. Mẫu chưa
được hiệu chỉnh trên hồ sơ hợp đồng. Chưa xét nợ quá hạn quay về trạng thái
tốt, sửa đổi khoản vay hoặc thay đổi chính sách thu phí. Không tự chuyển
tiền dự phóng sang bảng phân bổ dòng tiền đã công bố.

## Kiểm tra hồi cứu WOART 2025-A

Chạy từ thư mục gốc trên bản lưu riêng của 20 hồ sơ ABS-EE đã kiểm tra.

```powershell
python -m scripts.backtest_woart_collections data/private/structured/woart-absee-history-948a4d8e4f18
```

Dùng ngày nộp trong biên nhận làm mốc quan sát. Chỉ dùng hồ sơ nộp trước
ngày đầu tháng dự báo. Ví dụ, tại ngày 1/1/2026 có dữ liệu đến tháng 11/2025.
Báo cáo tháng 12 được nộp ngày 29/1/2026. Thiếu một trong tám kỳ liên tiếp
cần dùng hoặc thiếu số liệu đầu vào thì dừng.

Với từng dòng tiền gốc hoặc lãi, lấy tổng thực thu của sáu tháng gần nhất
đã nộp chia cho tổng số dư cuối kỳ tương ứng lùi hai tháng. Nhân tỷ lệ đó
với số dư cuối kỳ mới nhất đã nộp. Làm tròn tới cent, trường hợp đúng nửa
cent làm tròn về số chẵn. Mốc so sánh là số thu của kỳ mới nhất đã nộp.
WAPE bằng tổng trị tuyệt đối sai số chia tổng trị tuyệt đối số thu thực tế.
Mẫu số bằng 0 thì để trống.

| Tháng 1–8/2026 | WAPE theo số dư | WAPE theo kỳ gần nhất |
|---|---:|---:|
| Gốc | 6,05% | 6,30% |
| Lãi | 2,58% | 8,46% |

Đã kiểm tra 880.773 dòng. Tiền gốc cộng lãi và khoản khác khớp tổng tiền
trả trên từng dòng. Dự báo gốc thấp hơn thực tế ở cả tám kỳ. Chuỗi này đã
được quan sát trong các nghiên cứu trước. Đây là mốc đối chiếu hồi cứu
cho thực thu gộp của một giao dịch. Chưa hiệu chỉnh hành vi trả trước, vỡ nợ,
thu hồi hay xác nhận lịch hợp đồng cho mô hình từng khoản. Không dùng kết quả
làm dòng tiền phân bổ cho từng lớp trái phiếu. Giữ tệp kết quả ở phạm vi riêng.
