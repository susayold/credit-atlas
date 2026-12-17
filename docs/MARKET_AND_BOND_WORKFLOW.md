# P5 — Market Context & Bond Scenario Lab

## Trạng thái hiện tại — cập nhật 18/10/2026

P5 đã chuyển Treasury Daily Par Yield Curve sang nguồn Treasury trực tiếp từ
1990-01-02; FRED DGS2/DGS10/DGS30 chỉ còn làm historical extension trước mốc
đó và comparator. Case hiện tại là
`market-case-85942aa82d1a` → view `market-view-8af362feebc9`, được lưu private
và khóa bằng source receipt/hash. Có **45.517 native facts**, **16.555 ngày
aligned**, Treasury mới nhất đến 2026-10-16; 2Y/10Y/30Y là 4,74/5,09/5,43%,
với same-date slopes 35bp và 34bp. OAS vẫn qua FRED đến 2026-10-07 và PMMS
đến 2026-10-08; không giả định các series cùng ngày cập nhật.

| Series | Native rows | Usable | Missing | Quarantined | Ngày cuối usable |
|---|---:|---:|---:|---:|---|
| DGS2 / Treasury 2Y | 12.750 | 12.591 | 159 | 0 | 2026-10-16 |
| DGS10 / Treasury 10Y | 16.510 | 16.183 | 327 | 0 | 2026-10-16 |
| DGS30 / Treasury 30Y | 12.565 | 11.419 | 1.146 | 0 | 2026-10-16 |
| BAMLC0A0CM / ICE OAS | 794 | 785 | 9 | 0 | 2026-10-07 |
| MORTGAGE30US / PMMS | 2.898 | 2.898 | 0 | 0 | 2026-10-08 |

Treasury archive 1990–2023 cùng yearly CSV 2024–2026 có tổng **9.205 ngày
native**. Treasury/FRED common-known parity: 2Y **9.197/9.197**, 10Y
**9.197/9.197**, 30Y **8.203/8.203**. Treasury 30Y giữ **994 ngày** missing
trong giai đoạn publisher discontinuation; thêm ngày 2010-10-11 cả ba tenor
cùng thiếu. 994 giá trị của FRED comparator trong discontinuation window
không được đưa vào P5, không thay bằng 20Y, không nội suy.

Trong P5 market report, mỗi observation giữ `source_id` và `source_sha256`;
UI hiện source leg và mốc source switch, export JSON khớp report API. Các
receipt nguyên thủy, normalized source data và output vẫn ở private D:.
Treasury describes these as indicative-bid-derived constant-maturity par
yields, not executable security quotes or a zero curve; methodology changed
on 2021-12-06. [Treasury source/method review](TREASURY_DIRECT_PAR_YIELD_SOURCE_REVIEW_VI.md),
[official archives](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives),
[daily rates](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=2026&type=daily_treasury_yield_curve),
[yield-curve methodology](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/treasury-yield-curve-methodology).

Focused tests **38/38 PASS**, project-register API/runtime **13 checks PASS**,
and current full P5 Edge acceptance **13 checks PASS**; the direct Treasury
browser/export smoke adds 5 checks. The current full browser receipt is
`market-browser-qa-fa1573a93a95`; the direct-source receipt is
`treasury-browser-qa-38a5e574809a` (both stored in the private workspace).
Recurring refresh acceptance, distribution rights and model qualification
remain open. The project ledger stays **26/50 (52%)**.

The dated case, profiles and FRED DGS30 conflict investigation below are
historical baseline evidence from 09/10/2026, not the current Treasury-primary
case. The old FRED conflict remains contained to the comparator; current P5
uses Treasury's documented discontinuation window as true missingness.

Historical baseline 09/10/2026. Case `market-case-1f4a60893d6c`, snapshot
`market-view-171f41206767`; source batch `suite-619b1ee9aa8c`.
Đây là market-context/assumed-bond slice, chưa là actual ABS/deal/CDS system.

## Dữ liệu thật và units

**46.675 source-native observations**, **2.684 monthly summary rows**,
**16.908 aligned native dates**. Các series giữ riêng native frequency:

| Series | Native rows | Source known | Source missing | Quarantined | Usable |
|---|---:|---:|---:|---:|---:|
| DGS2 | 13.136 | 12.584 | 552 | 0 | 12.584 |
| DGS10 | 16.896 | 16.176 | 720 | 0 | 16.176 |
| DGS30 | 12.951 | 12.406 | 545 | 994 | 11.412 |
| BAMLC0A0CM | 794 | 785 | 9 | 0 | 785 |
| MORTGAGE30US | 2.898 | 2.898 | 0 | 0 | 2.898 |

Tất cả source values có unit percent. Percent ↔ basis points: nhân 100;
percent ↔ annual decimal: chia 100. Monetary bond face/price là USD riêng,
không đồng nhất với units của market observations.

Daily alignment ghép **đúng cùng native date** DGS2/DGS10/DGS30/OAS, không
forward-fill/interpolate. Weekly mortgage data giữ nguyên các ngày nguồn,
không resample thành daily. Sau quarantine có **11.412 ngày usable đủ ba kỳ
hạn**, **747 ngày đủ ba kỳ hạn + OAS**. Month summaries dùng available native
observations, không assert complete calendar months/historical publication.

Current frozen raw: Treasury tới 2026-10-06, OAS tới 2026-10-07, mortgage tới
2026-10-08. Không thay ngày của từng source thành cùng một ngày cập nhật.
Latest common Treasury: 2026-10-06, 2Y/10Y/30Y = 4,79/5,27/5,64 (%),
10Y−2Y = 48bp, 30Y−10Y = 37bp. Đây là constant-maturity par-yield context,
chưa bootstrapped zero/discount curve hoặc actual security quotes.

Nguồn chính thức: [DGS2](https://fred.stlouisfed.org/series/DGS2),
[DGS10](https://fred.stlouisfed.org/series/DGS10),
[DGS30](https://fred.stlouisfed.org/series/DGS30),
[Treasury methodology](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/treasury-yield-curve-methodology),
[H.15 current release](https://www.federalreserve.gov/releases/h15/default.htm).
OAS là [investment-grade corporate index spread](https://fred.stlouisfed.org/series/BAMLC0A0CM),
không issuer/bond/CDS/deal quote; FRED notes giới hạn lịch sử ba năm từ tháng
4/2026 và có thể có month-end weekend observations. ICE data/derivatives chỉ
internal use, không external redistribution/publication approval.
[Mortgage source](https://fred.stlouisfed.org/series/MORTGAGE30US) có PMMS
methodology change ngày 2022-11-17; historical native dates giữ nguyên.

## Phát hiện source/documentation conflict

FRED DGS30 notes ghi discontinued 2002-02-18, reintroduced 2006-02-09. Nhưng
downloaded CSV có **994 nonmissing values trong interval đó**. Fresh HTTP query
`DGS30&cosd=2002-01-01&coed=2006-03-01` cũng trả lại 994 values. Notes page
download bằng HTTP vẫn chứa cùng discontinuation definition. Không kết luận
CSV là corrected historical series, không tự giải thích unknown provenance.

Evidence lưu ở `artifacts/private/market-source-audit-6f228267b689/`:
filtered CSV, downloaded notes HTML và hai immutable URL/time/bytes/SHA receipts.
Đây là **high-severity historical semantic risk**; cause chưa xác định.

Quarantine policy rõ ràng:

- Raw files giữ nguyên; canonical `source_value` và `source_value_percent` giữ
  original quotes, kể cả 994 disputed values.
- `documented_discontinuation_conflict=true` cho nonmissing DGS30 trong interval.
- `value_percent` usable = NULL cho flagged values; nguồn thiếu và quarantine
  có flags/counts riêng. Không biến conflict thành zero hoặc tự điền từ tenor khác.
- Aligned context giữ native-present/raw-value/quarantine flags; derived slopes
  và three-tenor coverage chỉ dùng usable values.
- Month summaries có source-missing/quarantine/known counts; unusable rates
  không vào min/max/mean/last usable values.
- Snapshot `historical_treasury_semantics_qualified=false`. UI có amber badge,
  source coverage columns, selected-range quarantine counts và per-row quality.
- Chart dùng calendar positions và usable values; không nối qua quarantined
  interval. Đây là **reviewed exclusion gap**, không claim original CSV tự thiếu.

Native CSV→Parquet independent SQL projection đối chiếu cả raw values và
reviewed exclusion policy: **0 differing rows cho cả năm series**; typed
roundtrip cũng 0. Điều này chứng minh faithful storage/policy, không chứng minh
entire source lịch sử đúng. Cần secondary primary-source historical release hoặc
upstream clarification trước khi qualified full historical 30Y semantics.

Historical cases/views trước quarantine giữ audit và hiện unavailable theo
current method digests. Browser failure khi đòi raw gap là bằng chứng phát hiện
conflict, không được xóa hoặc đổi thành PASS.

## Canonical outputs và API

Trong `artifacts/private/market-case-1f4a60893d6c/`:

- `native-observations.parquet`: series/date/raw-decimal/usable-decimal/raw-string/quality flag.
- `aligned-daily-context.parquet`: exact-date outer join, source presence/value,
  quarantine flags, usable rates/slopes/OAS bp và three-tenor support.
- `monthly-context.parquet`: counts, source missing/quarantine và usable summaries.
- `contract.json`, `run-start.json`, `market-complete.json`: meaning, rights,
  selected-source lineage, independent checks và method/output hashes.

Market-view builder lưu private snapshot, case-receipt hash, snapshot hash và
method hashes. Serving rechecks selected sources/canonical outputs/current
methods, không dùng stale fallback khi evidence thay đổi. Không phải hash lại
SBA/UCI ~1GB để đọc một market series; full batch đã verify khi intake, sau đó
case pin selected sources cùng acquisition receipt. Source paths không trong UI.

| Route | Contract |
|---|---|
| `/api/market-views` | Verified/unavailable catalog, không filters |
| `/api/market-view?view_id=…` | Whole-source profiles/coverage/contract |
| `/api/market-report?view_id=…&series=…&from=…&to=…` | One native series, ordered date range ≤3.666 days; private attachment |
| `/api/market-daily?view_id=…&from=…&to=…` | Same-date aligned context, bounded range, no fill |
| `/api/bond-scenario?view_id=…&face_usd=…&coupon_percent=…&yield_percent=…&years=…&frequency=…` | Exactly five supported assumed terms |
| `/api/bond-report?…` | Same scenario as private attachment |

Unknown/duplicate params, unsupported series/terms, malformed/reversed/excessive
ranges bị từ chối. Outside-source dates trả empty observations, không zero.
Loopback origin/Host/CSP/no-store guards áp dụng. All exports private.

## Bond conventions và numerical proof

Only regular fixed coupons, coupon-date settlement, zero accrued interest,
bullet principal, USD face; nominal annual flat assumed yield compounded at
frequency 1/2/4. Maturity phải whole coupon periods, 0,25–60 năm; face $0,01–
$1e12; coupon 0–100%, yield −20–100%. Unsupported stubs/calls/floating/default/
recovery/day-count settlement không silently approximate.

PV = sum discounted coupons + bullet. Modified duration/convexity dùng
analytical first/second derivatives; Macaulay duration và DV01 ghi units rõ.
Reprice shocks −100/−50/−1/0/+1/+50/+100bp và duration/convexity approximation
giữ riêng. ±1bp central differences kiểm tra sensitivities.

`bond-numerics-0fb948a7d272`: **180 assumed instruments PASS**, combinations
freq1/2/4 × maturity1/5/10/30 × coupon0/3/5 × yield−1/0/2/5/8.
Independent closed-form annuity+bullet reference; worst relative price error
**1,44e−14**, duration bump error **1,69e−6**, convexity bump error **8,98e−7**.
Coupon/principal cash sums và shock-price monotonicity pass. Đây là mathematical
acceptance, không security-market calibration.

Actual browser example: $100 face, coupon5%, yield7%, 10 years, semiannual:
price **85,787597**, modified duration **7,533961**, convexity **69,943607**,
DV01 **$0,064632**. Export có full assumed terms/conventions/schedule/shocks,
`market_calibrated=false`, `source_market_series_used_for_pricing=false`.

## App, commands và phần còn thiếu

http://127.0.0.1:8770/?view=market&market_view_id=market-view-8af362feebc9

Series/date explorer, native-date chart, source quality, last60-row preview,
full selected-series export, bond workbench và separate scenario export.
URL giữ market snapshot/date/series và bond terms. Không phụ thuộc mortgage
case/retail freeze; P2 controls/findings bị isolated. Chọn series không tự thay
date range đã chọn; range và last usable source dates hiển thị rõ.

Full software suite: **602 tests PASS** (375 engine + 227 application),
65,56 giây. Final browser `market-browser-qa-d459f030ced9`: **13 checks PASS**,
gồm computed SVG fill/stroke và calendar gap sau chart-style refinement. Kiểm tra
source counts/same-date Treasury, OAS Sunday2026-05-31, raw CSV/export parity,
assumed-bond independent price, quarantine/raw retention/calendar gap,
URL/mobile/no mortgage dependency/navigation và browser errors. Screenshots
đã xem gồm desktop/mobile, native context, bond và reviewed DGS30 gap.

```powershell
$workspace = 'D:\path\to\private-credit-atlas-workspace'
.\.venv\Scripts\python.exe scripts/prepare_market.py --workspace $workspace --suite suite-619b1ee9aa8c --treasury-run treasury-par-yield-20261017T213708Z-ac15a82d
.\.venv\Scripts\python.exe scripts/build_market_view.py --workspace $workspace --case market-case-85942aa82d1a
.\.venv\Scripts\python.exe scripts/audit_bond_numerics.py
.\.venv\Scripts\python.exe -X utf8 scripts/browser_market_qa.py --workspace $workspace
.\.venv\Scripts\python.exe -X utf8 scripts/browser_treasury_direct_qa.py --workspace $workspace
.\scripts\test.ps1
```

Full P5 còn actual ABS-EE/Ginnie data/terms adapters, collateral schedules,
cash/loss projection, fee/interest/principal waterfall, triggers/tranche loss,
verified custody positions, deal surveillance/findings và CDS quotes/reference-pricer
calibration. Không thay các phần này bằng Treasury/OAS context hoặc assumed bond.

## P5.09 · Danh mục trái phiếu USD

Trong Market context, chọn Bond scenarios, kéo tới Danh mục trái phiếu USD.
Mẫu gồm một vị thế mua trả lãi đều và một vị thế bán không trả lãi định kỳ.
Thay dữ liệu trong ô JSON rồi chọn So sánh danh mục. Xuất JSON riêng tư chứa
dòng tiền, giá sạch, giá gồm lãi, DV01 và thay đổi giá trị khi dịch chuyển
lợi suất. Sửa một trong hai ô sẽ xóa kết quả cũ. Giao diện chỉ gửi đầu vào
trong nội dung POST tới máy chủ cục bộ.

Mỗi mã chứng khoán xác định một bộ điều khoản. Mỗi mã khoản nắm giữ của
sổ nguồn chỉ xuất hiện một lần dù có nhiều cách biểu diễn khoản đó. Dùng
mệnh giá dương đến hai chữ số thập phân và chiều long hoặc short. Tổng gộp
cộng giá trị tuyệt đối. Tổng ròng trừ vị thế bán. Không cộng bảng tổ chức
vào bảng danh mục. Chỉ nhận khoản trực tiếp. Không nhập vị thế tổng hợp,
tài sản cơ sở của cùng một cấu trúc hay chỉ số vào danh sách chứng khoán.

Có thể dán sổ nguồn CSV riêng để đối chiếu toàn bộ khóa, ngày, tiền tệ,
mã chứng khoán và mệnh giá có dấu. Ví dụ khớp với mẫu giao diện.

```csv
as_of,settlement,currency,holding_id,security_id,signed_face_usd
2026-01-04,2026-01-05,USD,LOT-1,A1,10000
2026-01-04,2026-01-05,USD,LOT-2,B1,-2000
```

Lệnh tương đương khi lưu hai ô vào tệp riêng trong thư mục dữ liệu nội bộ.

```powershell
Get-Content -Raw book.json | python -m credit_atlas.position_book --statement lots.csv
```

Dòng lệnh chỉ tính kịch bản. Giao diện gắn thêm quan sát đúng ngày as_of
của snapshot đã kiểm tra, giữ trống dữ liệu vắng mặt. OAS và Treasury chỉ
dùng để tham khảo. Lợi suất nhập theo % năm. Mỗi cú sốc song song theo
điểm cơ bản tính lại toàn bộ giá trị tại ngày settlement theo
[quy ước định giá](P5_DATED_BOND_VI.md). Hạn mức 100 mã, 100 khoản, 15
cú sốc và 64 KiB cho yêu cầu giao diện. Mã băm sổ nguồn dùng nội dung UTF-8
nhận được, bao gồm ký tự xuống dòng.

Với mẫu, giá trị ròng bằng 10000 − 2000 / 1,04, xấp xỉ 8076,92 USD.
Các kiểm thử dùng dữ liệu giả lập. Chưa xác thực nguồn lưu ký, giá giao dịch
hoặc phát hiện bí danh do người nhập gán cho cùng một tài sản ở cả hai sổ.
Chưa hỗ trợ ABS, CDS, lãi suất thả nổi, quyền chọn hoặc nhiều loại tiền.
