# P3.08 · Lịch dòng tiền danh nghĩa của đợt Apple phát hành 09/11/2026

[8-K tại SEC](https://www.sec.gov/Archives/edgar/data/320193/000114036126042798/ef20085077_8k.htm)
xác nhận Apple đã hoàn tất phát hành 7 series ngày 09/11/2026. Ngày 05/11
là ngày sự kiện sớm nhất của filing, không phải ngày hoàn tất. Số gốc gộp
7,5 tỷ USD gồm 6,25 tỷ fixed và 1,25 tỷ floating. Maturity và coupon/spread
lấy từ mục 1–7 của
[Officer’s Certificate, EX-4.1](https://www.sec.gov/Archives/edgar/data/320193/000114036126042798/ef20085077_ex4-1.htm).

Dùng CLI offline; không cần tải filing, không cần snapshot SEC riêng.
Sau khi cài project, chạy:

    python -m credit_atlas.apple_issue_2026 --as-of 2026-12-17 --through 2036-11-09
    python -m credit_atlas.apple_issue_2026 --as-of 2026-12-17 --through 2027-05-09 --series 2028-fixed

Nếu chạy từ source chưa cài project: dùng PYTHONPATH=src trên shell Unix,
hoặc đặt $env:PYTHONPATH = "src" trên PowerShell. Đầu ra là JSON, có thể lưu
bằng cách chuyển hướng stdout. Ngày cutoff cho chứng từ tính cả ngày filing
(độ phân giải theo ngày, không phải intraday); ngày coupon được giữ khi lớn
hơn as-of và không vượt through.

| Series | Gốc lúc phát hành, USD triệu | Lãi cố định (%/năm) hoặc spread | Ngày đáo hạn danh nghĩa |
|---|---:|---|---|
| 2028 floating | 500 | Compounded SOFR + 33 bp | 09/11/2028 |
| 2029 floating | 750 | Compounded SOFR + 45 bp | 09/11/2029 |
| 2028 fixed | 1.000 | 4,650% | 09/11/2028 |
| 2029 fixed | 1.000 | 4,750% | 09/11/2029 |
| 2031 fixed | 1.000 | 4,900% | 09/11/2031 |
| 2033 fixed | 1.250 | 5,100% | 09/11/2033 |
| 2036 fixed | 2.000 | 5,350% | 09/11/2036 |

Kịch bản giữ gốc lúc phát hành, không mua lại trước hạn, không default
hoặc phát hành bổ sung. Có 74 dòng lịch: 54 fixed và 20 floating. Fixed
dùng coupon nửa năm (180/360), tổng lãi danh nghĩa 1.996,75 triệu USD.
Lãi floating cần giá trị Compounded SOFR và ngày xác định hợp lệ, nên
giữ null ở cả dòng và tổng nếu cửa sổ có coupon floating. Lịch không
suy ra đã trả hay chưa trả. Mặc dù certificate nêu quy tắc thay ngày,
ngày thanh toán đã điều chỉnh vẫn null; ví dụ 09/05/2027 là Chủ nhật,
không dùng ngày đó làm ngày tiền thực đi. Với floating, quy tắc interim
modified following khác quy tắc following khi đáo hạn.

[Form 10-K FY2026, Note 10 Term Debt](https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm)
công bố riêng tại 26/09/2026: 78,678 tỷ USD gốc term debt, 78,114 tỷ USD
giá trị ghi sổ. Không cộng cơ học đợt tháng 11 vào số dư tháng 9 để gọi
là nợ hiện tại. Chưa có sổ dư nợ, lịch thanh toán hay dòng tiền để trả
nợ của toàn issuer. P3.08 vẫn một phần; không đổi 27/50.
