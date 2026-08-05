# AUDIT & OPTIMIZATION REVIEW

> Rà soát code đã merge (`a0414e2`) đối chiếu README + rubric chấm điểm.
> Mốc tham chiếu: nhóm đã submit đạt **95.3170**, dải 94.92–95.95 trên cả 7 tiêu chí.
> Ngày rà: 2026-08-05 · Input 50 case **đã công bố**.

---

## MỤC LỤC

1. [Kết luận nhanh](#1-kết-luận-nhanh)
2. [Trạng thái repo — cái gì thiếu](#2-trạng-thái-repo--cái-gì-thiếu)
3. [Phân tích 50 case input thật](#3-phân-tích-50-case-input-thật)
4. [Bug list theo mức độ](#4-bug-list-theo-mức-độ)
5. [Rubric gap — 4.7% còn thiếu nằm ở đâu](#5-rubric-gap--47-còn-thiếu-nằm-ở-đâu)
6. [Chiến thuật multi-agent cho bài if/else](#6-chiến-thuật-multi-agent-cho-bài-ifelse)
7. [Tối ưu từng agent con](#7-tối-ưu-từng-agent-con)
8. [Tối ưu agent tổng (Coordinator + Verifier)](#8-tối-ưu-agent-tổng-coordinator--verifier)
9. [Differential testing — cách đóng nốt vài %](#9-differential-testing--cách-đóng-nốt-vài-)
10. [Kế hoạch hành động theo thứ tự ưu tiên](#10-kế-hoạch-hành-động-theo-thứ-tự-ưu-tiên)

---

## 1. Kết luận nhanh

| Hạng mục | Trạng thái |
|---|---|
| **Chạy được end-to-end?** | ❌ **Không.** Thiếu hoàn toàn M1 (datastore/llm/trace/graph/main/config) và M2 (customer/order_product/verifier). Chưa sinh được 1 file output nào. |
| **Test** | ❌ **22/46 FAIL** — contract drift, test dựng `OrderBundle` thiếu 6 field bắt buộc |
| **Chất lượng logic đã có** | ✅ **Tốt.** `rules.py`, `payment.py`, `delivery.py` bám đúng spec, null handling đúng, rounding đúng, strict `> 0` đúng |
| **Deliverable bắt buộc** | ❌ `trace.jsonl` 0 dòng · `metadata.json` rỗng · `output/` rỗng · 3/4 báo cáo cá nhân thiếu · `.DS_Store` đã commit |
| **Rủi ro lớn nhất** | 🔴 Không phải logic — mà là **50% khối lượng code chưa tồn tại** |

**Điểm đáng khen:** phần đã làm chất lượng cao. `rules.py` là hàm thuần thật, không I/O, không LLM. `payment.py` round đúng một lần cuối. `delivery.py` dùng `strptime` chặt thay vì `pd.to_datetime`. Null matrix cho order không item đã đúng. Đây là nền tốt.

**Vấn đề:** không ai làm M1/M2, nên toàn bộ phần đúng đó chưa chạy được.

---

## 2. Trạng thái repo — cái gì thiếu

| Seat | File | Trạng thái |
|---|---|---|
| M1 | `config.py` · `datastore.py` · `llm.py` · `trace.py` · `graph.py` · `main.py` · `tools/make_fixtures.py` · `tools/package.py` | ❌ **Không tồn tại** |
| M1 | `contracts.py` | ✅ Có, chất lượng cao (505 dòng, Pydantic v2, Literal enum, Annotated constraint) |
| M1 | `agents/base.py` | ⚠️ Chỉ 20 dòng — thiếu retry, JSON parse, trace emit, timeout |
| M2 | `customer.py` · `order_product.py` · `verifier.py` · `tools/validate_output.py` | ❌ **Không tồn tại** |
| M3 | `payment.py` · `delivery.py` · `architecture.md` | ✅ Có |
| M4 | `rules.py` · `policy.py` · `EC_POLICY_V2.md` | ✅ Có |
| — | `logging/trace.jsonl` · `logging/metadata.json` · `output/` | ❌ Rỗng |
| — | `individual_M1/M2/M4.md` | ❌ Thiếu (chỉ có `individual_M3.md`) |
| — | `.DS_Store` | 🔴 **Đã commit vào git** |

**Ước lượng khối lượng còn lại:** ~600–700 dòng code (M1 ≈ 400, M2 ≈ 250). Đây là đường tới hạn, không phải việc tinh chỉnh policy.

---

## 3. Phân tích 50 case input thật

Đã chạy toàn bộ 50 `claimed_order_id` đối chiếu CSV. **Bộ test được thiết kế thủ công, cân bằng — không phải lấy ngẫu nhiên.**

### 3.1 Phân bố primary issue (theo cascade EC_POLICY_V2)

| Primary issue | Số case |
|---|---:|
| `late_delivery_seller` | 10 |
| `late_delivery_logistics` | 10 |
| `unsupported_late_claim` | 8 |
| `canceled_order_paid` | 8 |
| `valid_split_payment` | 8 |
| `unavailable_order_paid` | 6 |

Phủ đều cả 6 nhánh ⇒ **không nhánh nào được phép sai**. Sai 1 nhánh = mất 12–20% tổng điểm.

### 3.2 Phân bố secondary issue

| Secondary | Số case |
|---|---:|
| `multi_item_order` | 40 |
| `repeat_customer` | 26 |
| `multi_seller_order` | 14 |
| `split_payment` | 13 |
| `multiple_categories` | 6 |

### 3.3 Tin tốt — các edge case đã lo đều KHÔNG xuất hiện

| Edge case đã phòng | Thực tế trong 50 case |
|---|---|
| Order không tồn tại trong CSV | **0** |
| Order không có payment row | **0** |
| `reconciled = False` (lệch >0.10 BRL) | **0** — tất cả `difference_brl = 0.00` |
| Mảng vượt giới hạn (>5 item / >3 seller / >5 payment / >5 related) | **0** |
| `product_category_name` null | **0** |
| `delivery_variance_hours` đúng bằng 0 | **0** |

⇒ Q4/Q5 (strict `>0`), Q9 (order không tồn tại), G3 (array limit) **không bị bite trên bộ này**. Đừng tốn thời gian tối ưu chúng.

### 3.4 Edge case CÓ thật — chỉ 1 loại

**6 case `unavailable` không có item row:** `EC_012, EC_031, EC_033, EC_034, EC_035, EC_043`

Cả 6 phải có:
```json
"item_total_brl": null, "freight_total_brl": null, "expected_total_brl": null,
"difference_brl": null, "reconciled": null,
"item_ids": [], "seller_ids": [], "product_ids": [], "category_names": [],
"seller_handoff_analysis": [], "late_handoff_seller_ids": []
```
và `secondary_issues: ["repeat_customer"]` (cả 6 đều có đúng 1 sibling order).

**6/50 = 12% tổng điểm nằm ở đúng 1 quy tắc null.** `payment.py` đã làm đúng. `delivery.py` đã làm đúng. Cần M2 làm đúng nốt phần array rỗng.

### 3.5 Quan sát quan trọng làm giảm rủi ro

- **Cả 10 case `late_delivery_seller` đều chỉ có 1 seller** ⇒ tranh cãi Q2 ("tổng freight cả order hay chỉ seller vi phạm") **vô hiệu** trên bộ này. Không cần lo.
- **14 case `dv = null`** = đúng 8 canceled + 6 unavailable. Mọi order `delivered` đều có đủ mốc thời gian.
- **Không có case canceled/unavailable nào có `late_handoff_seller_ids` khác rỗng** ⇒ không có xung đột "delivery nói seller trễ nhưng primary là canceled".
- **`EC_019` là case duy nhất có 2 related order** — mọi case `repeat_customer` khác chỉ có 1. Thứ tự sort `related_order_ids` gần như không ảnh hưởng.

---

## 4. Bug list theo mức độ

### 🔴 P0 — chặn chạy, phải sửa trước

#### P0-1 · 22/46 test FAIL do contract drift
`tests/test_payment.py`, `tests/test_delivery.py`, `tests/test_policy.py` dựng `OrderBundle(...)` thiếu 6 field bắt buộc (`found`, `order`, `customer_id`, `customer_unique_id`, `product_categories`, `sibling_order_ids`).

Đây chính là rủi ro **R9 (contract lệch lúc integration)** đã cảnh báo, đã xảy ra thật.

**Sửa:** thêm `tests/factory.py` (M1 sở hữu, dùng chung):
```python
def make_bundle(**kw):
    base = dict(order_id="o1", found=True, order=None, customer_id=None,
                customer_unique_id=None, items=[], payments=[],
                product_categories={}, sibling_order_ids=[])
    return OrderBundle(**{**base, **kw})
```
Mọi test đổi sang `make_bundle(...)`. Sau này contract thêm field chỉ sửa 1 chỗ.

#### P0-2 · `ticket_id` sai trong Handoff
`payment.py:84` và `delivery.py:136` đều dùng `ticket_id=bundle.order_id`.

Theo contract §4.3, `ticket_id` phải là **`case_id`** (`EC_007`), không phải `order_id` (`cf788ee4...`). Hậu quả: `trace.jsonl` không nhóm được theo case ⇒ tiêu chí **Handoff** khi chấm trace bị đánh trượt, dù output JSON vẫn đúng.

**Sửa:** `run(self, bundle, case_id, question="")` và truyền `case_id` xuống. Verifier thêm gate kiểm `ticket_id` khớp regex `^EC_\d{3}$`.

#### P0-3 · Thiếu 10 file của M1 và M2
Không có datastore ⇒ không có `OrderBundle` ⇒ không agent nào chạy được trên dữ liệu thật. **Đây là đường tới hạn duy nhất.**

---

### 🟠 P1 — ảnh hưởng điểm

#### P1-1 · `category_names`: tiếng Bồ hay tiếng Anh — CHƯA CHỐT
Ảnh hưởng **44/50 case**, trọng số **15%** ("Ngữ cảnh khách hàng/sản phẩm"). Chọn sai ⇒ mất tới ~7.5% tổng điểm. **Đây là quyết định đắt nhất còn treo.**

**Khuyến nghị: dùng nguyên giá trị tiếng Bồ trong `products.csv`.** Lý do:

1. Tên field output là `category_names`, ánh xạ trực tiếp cột `product_category_name`.
2. README §2 liệt kê **6 khóa join**, không khóa nào dính `product_category_name_translation.csv`.
3. README §5 nói evidence "chỉ được dựng trực tiếp từ dữ liệu" — tinh thần chung là không biến đổi giá trị nguồn.
4. Mọi timestamp đều được yêu cầu "giữ nguyên định dạng trong CSV" — cùng triết lý.

**Bắt buộc:** viết thành **1 hàm duy nhất** `resolve_category(product_id) -> str | None` với cờ `USE_ENGLISH_CATEGORY = False` trong `config.py`, để đổi cả 50 output chỉ bằng 1 dòng.

#### P1-2 · `affected_entities.seller_ids` chưa có ai định nghĩa phạm vi
14 case multi-seller. Câu hỏi: liệt kê **mọi** seller của order, hay chỉ seller **chịu trách nhiệm**?

**Khuyến nghị: mọi seller của order (≤3, giữ thứ tự xuất hiện).** Lý do: README tách bạch rõ hai khái niệm — `affected_entities` (thực thể liên quan) vs `root_cause_analysis.responsible_parties` (bên chịu trách nhiệm). Nếu hai cái giống nhau thì không cần 2 block. Riêng **`evidence_ids` thì chỉ lấy seller chịu trách nhiệm** — README §5 nói rõ "seller chịu trách nhiệm nếu có". Code hiện tại đã đúng chỗ này ✅.

#### P1-3 · `ranked_causes` luôn chỉ 1 phần tử — **giữ nguyên, đừng đổi**
Giới hạn là 3 nên dễ nghĩ "thêm cause rank 2 để tăng recall". **Không nên.**

README §4 liệt kê 6 root-cause code ngay dưới bảng 6 primary issue — đây là ánh xạ **1:1**. Nếu grader dùng F1/Jaccard trên tập cause: ground truth 1 cause mà ta nộp 2 ⇒ F1 tụt từ 1.0 xuống 0.67. Rủi ro đối xứng, không có lợi thế kỳ vọng. **Giữ đúng 1 cause.**

#### P1-4 · `_confidence` dùng `or 99` che mất trường hợp `dv = 0.0`
`rules.py:96`: `abs(delivery.delivery_variance_hours or 99) < 1` — khi `dv = 0.0` thì `0.0 or 99` → `99`, bỏ qua nhánh sát ngưỡng.

Trên bộ 50 case **không có dv = 0** nên vô hại, nhưng là bug logic thật.
**Sửa:** `dv = delivery.delivery_variance_hours; if dv is not None and abs(dv) < 1:`

#### P1-5 · `PolicyAgent` gọi `decide()` hai lần
`policy.py:40` và `policy.py:57`. Kết quả lần 1 bị vứt, chỉ dùng để đưa vào prompt LLM. Tốn 2× thời gian, và nếu sau này `decide()` có side effect sẽ sai âm thầm.
**Sửa:** giữ kết quả lần 1, chỉ tạo bản mới bằng `dataclasses.replace(d, rationale=..., confidence=...)`.

#### P1-6 · `delivery.py` reformat `shipping_limit_at` bằng `strftime`
Dòng 73 parse rồi format lại. Hiện tại round-trip đúng vì format trùng, nhưng vi phạm nguyên tắc "giữ nguyên chuỗi CSV".
**Sửa:** giữ chuỗi gốc của item có `shipping_limit_date` sớm nhất, `strptime` chỉ dùng để so sánh.

#### P1-7 · `payment_types` phụ thuộc thứ tự `bundle.payments`
`payment.py:27` dùng `dict.fromkeys(...)` — đúng **chỉ khi** datastore đã sort theo `payment_sequential` ASC. Chưa có datastore nên chưa kiểm chứng được.
**Sửa:** M1 phải sort trong datastore **và** `payment.py` tự phòng vệ: `sorted(payments, key=lambda p: p.payment_sequential)`.

---

### 🟡 P2 — deliverable bắt buộc, không sửa là bị trừ

| # | Vấn đề | Sửa |
|---|---|---|
| P2-1 | `.DS_Store` đã commit | `git rm --cached .DS_Store` + thêm vào `.gitignore` |
| P2-2 | `logging/trace.jsonl` 0 dòng | Đề bài yêu cầu trace chạy thật của 50 case |
| P2-3 | `logging/metadata.json` rỗng | Bắt buộc: cohort, policy version, model name, **parameter size**, framework, runtime |
| P2-4 | `individual_5SoCuoiMHV_HoVaTen.md` vẫn là template | 4 người mỗi người 1 file, không copy nhau |
| P2-5 | `architecture.md` thiên về M3 | Phải cover cả 7 agent + quyền truy cập + luồng handoff |
| P2-6 | Chưa chốt model ≤10B | Xem §10 — đây là **hard gate**, sai là 0 điểm |
| P2-7 | `M4_POLICY_ENGINE_GUIDE.md` ở root | Gộp vào `src/policy/EC_POLICY_V2.md` hoặc `docs/` cho gọn |

---

## 5. Rubric gap — 4.7% còn thiếu nằm ở đâu

Điểm nhóm tham chiếu, sắp xếp tăng dần:

| Tiêu chí | Trọng số | Điểm | Δ so với 100 |
|---|---:|---:|---:|
| Nguyên nhân & bằng chứng | 15% | 94.92 | −5.08 |
| Đánh giá case | 15% | 95.04 | −4.96 |
| Đối soát thanh toán | 15% | 95.06 | −4.94 |
| Ngữ cảnh KH/SP | 15% | 95.34 | −4.66 |
| Phương án xử lý | 10% | 95.34 | −4.66 |
| Entity liên quan | 15% | 95.57 | −4.43 |
| Giao vận | 15% | 95.95 | −4.05 |

**Đọc số này thế nào:** dải cực hẹp (94.9–96.0), lệch chuẩn ~0.36. Nếu họ sai *một loại logic* (ví dụ nhầm nhánh policy), một tiêu chí sẽ tụt hẳn xuống 70–80 chứ không nằm sát nhau thế này.

Mẫu hình "mọi tiêu chí đều mất ~5%" khớp với **~2–3 case bị sai gần như toàn bộ**, chứ không phải một lỗi hệ thống. 2.5/50 = 5.0%. Trùng khớp.

> ⚠️ **Cảnh báo trung thực:** không thể suy ngược chính xác 2–3 case đó từ **một** điểm dữ liệu. Mọi phân tích sâu hơn chỉ là suy đoán. Cách xử lý đúng không phải đoán, mà là **differential testing** (§9) — dựng 2 bản cài đặt độc lập, diff 50 output, và soi tay mọi chỗ lệch.

**Ba chỗ đáng đặt cược nhất (theo thứ tự kỳ vọng giá trị):**

| Hạng | Quyết định | Case ảnh hưởng | Rủi ro nếu sai |
|---|---|---:|---|
| 1 | `category_names` PT vs EN (P1-1) | 44 | ~7.5% |
| 2 | `affected_entities.seller_ids` phạm vi (P1-2) | 14 | ~2% |
| 3 | Null/mảng rỗng cho 6 case `unavailable` (§3.4) | 6 | ~12% nếu làm sai hẳn |

Hạng 3 rủi ro cao nhất nhưng code hiện tại đã đúng — **giữ nguyên, viết test khoá lại**.

---

## 6. Chiến thuật multi-agent cho bài if/else

### 6.1 Mâu thuẫn cần giải

Đề bài có hai yêu cầu kéo ngược nhau:

- **Rubric 100%** chấm trên độ chính xác 50 file JSON ⇒ code deterministic (if/else) thắng tuyệt đối. LLM chen vào chỉ làm giảm điểm.
- **README §7** nói rõ: *"không có điểm cho việc chỉ đặt tên nhiều agent nhưng toàn bộ xử lý nằm trong một prompt duy nhất"*, và `architecture.md` + `trace.jsonl` là deliverable riêng, chấm riêng.

Nói cách khác: **độ chính xác chấm trên output, tính multi-agent chấm trên trace và kiến trúc.** Chiến thuật đúng là tối ưu hai thứ đó **riêng biệt** — không hy sinh cái này cho cái kia.

### 6.2 Chiến thuật đề xuất: LLM là **phản biện viên**, không phải máy tính

```
┌─ TẦNG 1: TÍNH TOÁN (code thuần) ────────────────────────────┐
│  Sở hữu 100% con số đi vào output JSON.                     │
│  Deterministic, testable, không LLM.       → giữ 95%+ điểm  │
└──────────────────────┬──────────────────────────────────────┘
                       │ facts
┌──────────────────────▼──────────────────────────────────────┐
│ ─ TẦNG 2: PHẢN BIỆN (LLM, mỗi agent 1 call) ─────────────── │
│  LLM đọc ĐỘC LẬP lát dữ liệu thô + facts đã tính, trả lời:  │
│    { "agree": bool, "conflicts": [...], "cited_ids": [...] } │
│  → ghi vào Handoff.missing_or_conflicting + trace           │
│  → ảnh hưởng confidence                                      │
│  → ❌ TUYỆT ĐỐI không sửa được con số                        │
└──────────────────────┬──────────────────────────────────────┘
                       │ handoff
┌──────────────────────▼──────────────────────────────────────┐
│ ─ TẦNG 3: ĐÀM PHÁN A2A (vòng 2, có điều kiện) ───────────── │
│  Policy phát hiện mâu thuẫn liên domain →                    │
│  gửi clarification_request NGƯỢC về agent domain →           │
│  agent trả lời → Policy quyết định lần cuối                  │
│  → tạo lưu lượng A2A THẬT trong trace                        │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│ ─ TẦNG 4: VERIFIER ĐỐI KHÁNG ────────────────────────────── │
│  Do M2 viết (KHÁC người viết policy là M4).                 │
│  Tự truy CSV tính lại số then chốt thay vì tin agent.       │
│  9 gate + repair loop.                                       │
└─────────────────────────────────────────────────────────────┘
```

Ba tính chất quan trọng:

1. **Rủi ro điểm bằng 0** — LLM không chạm vào một con số nào đi ra output.
2. **Handoff là thật** — `missing_or_conflicting` được LLM sinh ra từ dữ liệu, không phải chuỗi cứng.
3. **Đàm phán là thật** — vòng 2 chỉ kích hoạt khi có mâu thuẫn thật, và trên bộ 50 case này **có ~35 case kích hoạt** (§6.3).

### 6.3 Bốn trigger đàm phán CÓ THẬT trong bộ 50 case

Đây là điểm mấu chốt — trace sẽ có A2A thật chứ không phải diễn:

| Trigger | Policy hỏi ngược ai | Câu hỏi | Số case |
|---|---|---|---:|
| `is_late_delivery=true` **và** `late_handoff_seller_ids=[]` | `delivery_agent` | "Xác nhận **mọi** seller đều bàn giao đúng hạn trước khi quy trách nhiệm cho carrier?" | **10** |
| `payment_row_count ≥ 2` **và** đơn giao trễ | `payment_agent` | "Xác nhận split payment đã khớp, để hạ `split_payment` xuống secondary?" | **5** |
| `item_count = 0` **nhưng** `payment_total > 0` | `order_product_agent` | "Xác nhận order thật sự không có item row, không phải lỗi join?" | **6** |
| `order_status ∈ {canceled, unavailable}` **nhưng** delivery block có mốc thời gian | `delivery_agent` | "Xác nhận không có lần giao hàng nào xảy ra?" | **14** |

**≈ 35/50 case có vòng handoff thứ hai.** Trace sẽ tự nhiên đạt 500–600 dòng, và mỗi dòng chứng minh được vì sao nó tồn tại.

### 6.4 Vì sao KHÔNG chọn các hướng khác

| Hướng | Vì sao loại |
|---|---|
| Để LLM tự quyết `primary_issue` | Cascade 6 bậc có thứ tự ưu tiên chặt. LLM sai 1 bậc = mất 15–20%. Không đáng đánh đổi. |
| Để LLM tính số tiền/số giờ | Model ≤10B tính số học thiếu tin cậy. Rubric chấm chính xác tới 2 chữ số. |
| Bỏ hẳn LLM, code thuần | Vi phạm trực tiếp README §7. `architecture.md` và `trace.jsonl` sẽ trống rỗng. |
| Ensemble/self-consistency vote nhiều lần | Vô nghĩa khi quyết định đã deterministic — chỉ tốn token, không đổi kết quả. |

---

## 7. Tối ưu từng agent con

### 7.1 `DataStore` (M1 — chưa có) 🔴

| # | Việc | Chi tiết |
|---|---|---|
| DS-1 | Index thay vì filter | `dict` lookup. 50 case × 6 tra cứu × 100k dòng nếu dùng `df[df.col==x]` sẽ chậm gấp ~1000 lần |
| DS-2 | Sort ổn định | `items` theo `order_item_id` ASC · `payments` theo `payment_sequential` ASC · `sibling_order_ids` theo `order_purchase_timestamp` ASC. **P1-7 phụ thuộc điều này** |
| DS-3 | BOM | `product_category_name_translation.csv` đọc bằng `encoding="utf-8-sig"` |
| DS-4 | Giữ nguyên chuỗi timestamp | Không `pd.to_datetime` rồi format lại |
| DS-5 | `NaN → None` | Pandas trả `nan` cho ô trống; Pydantic `str \| None` sẽ nổ |
| DS-6 | Chỉ nạp 6 CSV | Bỏ `geolocation` (60MB) và `reviews` — không rule nào dùng, giảm thời gian nạp ~70% |
| DS-7 | Cache theo `order_id` | Bundle bất biến, `functools.lru_cache` |

### 7.2 `CustomerAgent` (M2 — chưa có) 🔴

| # | Việc |
|---|---|
| CU-1 | Dùng `customer_unique_id`, ❌ không dùng `customer_id` |
| CU-2 | `related_order_ids` đã loại order hiện tại, sort `order_purchase_timestamp` ASC, cắt 5 |
| CU-3 | 🚨 Order lịch sử **tuyệt đối không** vào `affected_entities.order_ids`, **không** tạo evidence `order:<sibling>` |
| CU-4 | Tôn trọng `include_customer_history` — nhưng cả 50 case đều `true`, không cần lo |
| CU-5 | 26/50 case có `repeat_customer`; `EC_019` là case duy nhất có 2 sibling |

### 7.3 `OrderProductAgent` (M2 — chưa có) 🔴

| # | Việc |
|---|---|
| OP-1 | `dict.fromkeys()` giữ thứ tự, ❌ cấm `set()` |
| OP-2 | `*_count` là **số thật**, tính trước khi cắt mảng |
| OP-3 | `resolve_category()` một chỗ duy nhất + cờ `USE_ENGLISH_CATEGORY` (P1-1) |
| OP-4 | 6 case không item → **mọi** mảng phải là `[]`, không phải `null` |
| OP-5 | Sinh evidence `order:<oid>` và `item:<oid>:<n>` |

### 7.4 `PaymentAgent` (M3 — ✅ đã có, cần vá 3 chỗ)

| # | Vấn đề | Sửa |
|---|---|---|
| PA-1 | `ticket_id=bundle.order_id` (P0-2) | Truyền `case_id` |
| PA-2 | Phụ thuộc thứ tự sort ngoài (P1-7) | `sorted(payments, key=lambda p: p.payment_sequential)` tự phòng vệ |
| PA-3 | `missing_or_conflicting` là chuỗi cứng | Cho LLM sinh (tầng 2, §6.2) |
| PA-4 | ✅ Rounding, null matrix, `payment_row_count` — **đúng, giữ nguyên** | |

### 7.5 `DeliveryAgent` (M3 — ✅ đã có, cần vá 3 chỗ)

| # | Vấn đề | Sửa |
|---|---|---|
| DE-1 | `ticket_id=bundle.order_id` (P0-2) | Truyền `case_id` |
| DE-2 | `strftime` reformat `shipping_limit_at` (P1-6) | Giữ chuỗi gốc |
| DE-3 | `missing_or_conflicting` là chuỗi cứng | Cho LLM sinh |
| DE-4 | ✅ `strptime` chặt, strict `>0`, `min()` per-seller, không cắt mảng phân tích — **đúng, giữ nguyên** | |
| DE-5 | Thêm: khi `is_late_delivery=true` và `late_handoff_seller_ids=[]` → phát trigger đàm phán (§6.3), 10 case | |

### 7.6 `PolicyAgent` + `rules.py` (M4 — ✅ đã có, cần vá 3 chỗ)

| # | Vấn đề | Sửa |
|---|---|---|
| PO-1 | `decide()` gọi 2 lần (P1-5) | `dataclasses.replace()` |
| PO-2 | `or 99` che `dv=0.0` (P1-4) | Kiểm `is None` tường minh |
| PO-3 | Chưa có tầng đàm phán | Thêm `clarification_request` (§6.3) |
| PO-4 | `freight = float(order.freight_total_brl or 0.0)` | `or 0.0` cũng nuốt `0.0` hợp lệ; dùng `if ... is None else` cho rõ ý |
| PO-5 | ✅ Cascade 6 bậc, thứ tự secondary, loại trừ `verify_payment_allocation`, evidence builder — **đúng, giữ nguyên** | |
| PO-6 | ❌ **Đừng** thêm cause rank 2 (P1-3) | |

---

## 8. Tối ưu agent tổng (Coordinator + Verifier)

### 8.1 `CoordinatorAgent` (M1 — chưa có)

| # | Việc |
|---|---|
| CO-1 | 1 LLM call sinh 4 câu `question` từ `customer_request.message` + `investigation_scope`. **Cả 50 case có message giống hệt nhau** ⇒ cache kết quả, đừng gọi 50 lần |
| CO-2 | Fan-out 4 agent song song (`asyncio` hoặc `ThreadPoolExecutor`) |
| CO-3 | Điều phối vòng đàm phán 2: gom trigger, gửi `clarification_request`, gom trả lời |
| CO-4 | Xử lý `bundle.found == False` → empty skeleton (0 case trên bộ này, nhưng vẫn phải có) |
| CO-5 | `--resume` để chạy lại 1 case mà không đụng 49 case còn lại |

### 8.2 `VerifierAgent` (M2 — chưa có) 🔴 **quan trọng nhất**

Verifier là chỗ duy nhất bắt được lỗi trước khi nộp. Nguyên tắc: **tự tính lại, đừng tin agent.**

| Gate | Kiểm | Ghi chú riêng cho bộ 50 case này |
|---|---|---|
| G1 | Schema Pydantic `CaseOutput` | |
| G2 | Enum | Contract đã dùng `Literal` nên Pydantic tự bắt ✅ |
| G3 | Array limit | Không case nào vượt, nhưng vẫn phải có gate |
| G4 | **Evidence re-lookup ngược vào CSV** | Gate giá trị nhất — bắt mọi ID bịa |
| G5 | Evidence regex 5 pattern | |
| G6 | `round(x,2) == x` | |
| G7 | **Null consistency** | 🎯 Khoá chặt 6 case `unavailable` |
| G8 | Cross-field: `action_required ⟺ refund>0`; refund khớp bảng; không có sibling trong `affected_entities` | |
| G9 | Thứ tự secondary/actions; `rank==i+1`; timestamp regex | |
| **G10** | 🆕 **Tính lại độc lập** — Verifier tự truy CSV tính `payment_total`, `freight_total`, `delivery_variance` rồi so với output. Lệch = FAIL | Bắt được lỗi mà 9 gate kia bỏ sót |
| **G11** | 🆕 `ticket_id` mọi handoff khớp `^EC_\d{3}$` | Chặn P0-2 tái diễn |

### 8.3 `tools/validate_output.py` — validator độc lập

Chạy sau khi sinh xong, **không import `src/agents`**. In bảng 50 dòng + phân bố primary issue để đối chiếu nhanh với §3.1:

```
EC_001  PASS  unsupported_late_claim   refund=0.00
EC_002  PASS  late_delivery_seller     refund=18.27
...
--- PHÂN BỐ ---   kỳ vọng: 10/10/8/8/8/6
late_delivery_seller      10  ✓
late_delivery_logistics   10  ✓
...
```

Nếu phân bố lệch khỏi 10/10/8/8/8/6 ⇒ có case bị phân loại sai. **Đây là kiểm tra rẻ nhất và mạnh nhất — làm trước tiên.**

---

## 9. Differential testing — cách đóng nốt vài %

Không thể đoán 2–3 case sai từ một điểm số. Nhưng có thể **tự tìm ra chúng**:

1. **Bản cài đặt bóng.** Một người (không phải M4) viết lại `rules_shadow.py` **chỉ đọc README**, không đọc `rules.py`. ~60 dòng, ~30 phút.
2. **Diff 50 output.** Chạy cả hai, so từng field.
3. **Mọi chỗ lệch = một case cần xử tay.** Hai người đọc README độc lập mà ra kết quả khác nhau ⇒ đúng chỗ đề bài mơ hồ ⇒ đúng chỗ dễ mất điểm.
4. **Đối chiếu phân bố** với §3.1 (10/10/8/8/8/6). Lệch = sai chắc chắn.
5. **Soi tay 6 case `unavailable`** và 6 case `multiple_categories` — hai nhóm rủi ro cao nhất còn lại.

Kỹ thuật này vừa đóng gap chính xác, vừa **chính là "kiểm chứng giữa các agent"** mà README §7 yêu cầu ⇒ ăn điểm cả hai phía.

---

## 10. Kế hoạch hành động theo thứ tự ưu tiên

### 🔴 Bước 0 — chốt ngay, chưa cần code (15 phút, cả nhóm)

| # | Quyết định | Khuyến nghị |
|---|---|---|
| 1 | **Model ≤10B** | ⚠️ **Hard gate — sai là 0 điểm.** GPT-4o mini không công bố parameter size ⇒ không chứng minh được. Dùng `Qwen2.5-7B-Instruct` (7.6B) / `Llama-3.1-8B-Instruct` (8.03B) / `Ministral-8B` / `Gemma-2-9B-it` (9.24B). Ghi số param chính xác vào `config.py` **và** `metadata.json`. |
| 2 | `category_names` PT hay EN (P1-1) | **PT (giá trị gốc)** + cờ đổi 1 dòng |
| 3 | `affected_entities.seller_ids` (P1-2) | **Mọi seller của order**, ≤3 |
| 4 | `ranked_causes` (P1-3) | **Giữ 1 cause** |

### 🔴 Bước 1 — mở đường (ưu tiên tuyệt đối)

| # | Việc | Ai | Vì sao trước |
|---|---|---|---|
| 1 | `tests/factory.py` + sửa 22 test FAIL | M1 | Không có test xanh thì không biết gì đang đúng |
| 2 | `datastore.py` + `config.py` | M1 | Chặn toàn bộ pipeline |
| 3 | `customer.py` + `order_product.py` | M2 | Thiếu 2/4 block output |
| 4 | Vá `ticket_id` (P0-2) | M3 | 2 dòng, sửa ngay |

### 🟠 Bước 2 — chạy được end-to-end

| # | Việc | Ai |
|---|---|---|
| 5 | `trace.py` (thread-safe) + `llm.py` + `base.py` đầy đủ | M1 |
| 6 | `graph.py` + `main.py` | M1 |
| 7 | `verifier.py` G1–G11 | M2 |
| 8 | `validate_output.py` + kiểm phân bố 10/10/8/8/8/6 | M2 |

> ⛔ **Gate cứng:** 1 case mẫu phải qua đủ Verifier trước khi chạy batch 50.

### 🟡 Bước 3 — nâng chất lượng multi-agent

| # | Việc | Ai |
|---|---|---|
| 9 | Tầng 2 — LLM phản biện cho 4 domain agent | M2 + M3 |
| 10 | Tầng 3 — đàm phán A2A vòng 2 (4 trigger, §6.3) | M4 + M1 |
| 11 | G10 tính lại độc lập trong Verifier | M2 |
| 12 | `rules_shadow.py` + differential diff (§9) | M2 hoặc M3 |

### 🟢 Bước 4 — deliverable

| # | Việc | Ai |
|---|---|---|
| 13 | `metadata.json` (cohort/policy/model/**param size**/framework/runtime) | M1 |
| 14 | `architecture.md` viết lại cho cả 7 agent | M3 |
| 15 | 4 file `individual_*.md` | Mỗi người |
| 16 | `git rm --cached .DS_Store` + `.gitignore` | M1 |
| 17 | `package.py` → zip chỉ 50 JSON | M1 |

---

## Phụ lục — 6 case `unavailable` cần soi tay trước khi nộp

`EC_012` · `EC_031` · `EC_033` · `EC_034` · `EC_035` · `EC_043`

Cả 6 phải giống hệt khuôn dưới (chỉ khác `order_id`, `payment_total_brl`, `customer_unique_id`, `related_order_ids`):

```json
{
  "case_assessment": {
    "primary_issue": "unavailable_order_paid",
    "secondary_issues": ["repeat_customer"],
    "case_status": "action_required"
  },
  "affected_entities": {
    "order_ids": ["<oid>"], "item_ids": [], "seller_ids": [],
    "payment_ids": ["<oid>:1"]
  },
  "product_context": { "product_ids": [], "category_names": [] },
  "delivery_analysis": {
    "delivered_at": null,
    "delivery_variance_hours": null,
    "seller_handoff_analysis": [],
    "late_handoff_seller_ids": []
  },
  "payment_reconciliation": {
    "item_total_brl": null, "freight_total_brl": null,
    "expected_total_brl": null, "difference_brl": null, "reconciled": null
  },
  "root_cause_analysis": {
    "ranked_causes": [{"cause_code": "ORDER_UNAVAILABLE_AFTER_PAYMENT", "rank": 1}],
    "responsible_parties": [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
  },
  "evidence_ids": ["order:<oid>", "payment:<oid>:1", "policy:ORDER_UNAVAILABLE_AFTER_PAYMENT"],
  "resolution_actions": ["issue_full_refund", "verify_refund_completion"]
}
```

**12% tổng điểm nằm ở đúng 6 file này. Kiểm tay từng file trước khi zip.**
