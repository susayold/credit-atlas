# P5.07 – Định giá trái phiếu giữa hai kỳ trả lãi

Chạy từ thư mục gốc sau khi cài gói. Dùng dữ liệu giả định bằng USD.

    echo '{"face_usd":100,"coupon_percent":6,"yield_percent":6,"frequency":2,"trade":"2024-05-29","settlement":"2024-05-31","maturity":"2025-02-28","discount_factors":{"2024-08-31":0.99,"2025-02-28":0.96}}' | python -m credit_atlas.dated_bond

Ngày thanh toán nằm chính giữa hai kỳ. Lãi tích lũy bằng 1,50 USD trên 100 USD mệnh giá. Hai khoản tiền nhận là 3 và 103 USD. Giá gồm lãi theo đường cong bằng 101,85 USD và giá sạch bằng 100,35 USD. Giá theo lợi suất phẳng được tính riêng để đối chiếu. DV01 dùng chênh lệch trung tâm khi lợi suất thay đổi một điểm cơ bản.

Lịch đều theo ngày đáo hạn, giữ quy ước cuối tháng, không điều chỉnh ngày nghỉ. Chỉ nhận dòng tiền sau ngày thanh toán. Tỷ lệ lãi tích lũy dùng ngày thực tế trong kỳ. Có thể bỏ toàn bộ đường cong. Khi cung cấp phải có hệ số chiết khấu từ ngày thanh toán đến từng ngày trả tiền. Không nội suy kỳ thiếu.

Chưa hỗ trợ kỳ đầu hoặc cuối bất thường, quyền mua lại, ngày giao dịch không hưởng lãi, hay báo giá thị trường đã xác minh. Phần này bổ sung công cụ dòng lệnh. Giao diện định giá định kỳ vẫn giả định ngày thanh toán trùng ngày coupon.
