# Member Role Report — Day 9: Multi Agent A2A

> Báo cáo cá nhân — Phạm Văn Vinh — Role C: Policy + Schema Builder + Verifier

## 1. Thông tin cá nhân

| Thông tin       | Nội dung              |
| --------------- | --------------------- |
| Họ và tên       | Phạm Văn Vinh         |
| MSSV            | 2A202601988           |
| Khóa/Lớp       | K4                    |
| Vai trò chính   | C — Policy + Schema Builder + Verifier |
| Ngày hoàn thành | 2026-08-05            |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| ------------------ | ------------------ | -------------- | --------------- | ---------- |
| Policy Engine | `src/policy/engine.py` — `apply_policy_v2()` | `OrderRow`, `list[ItemRow]`, `list[PaymentRow]`, `DeliveryResult`, `PaymentResult`, `CustomerResult`, `OrderProductResult` | `PolicyResult` (primary/secondary issues, refund, actions, evidence) | Hoàn thành |
| Schema Builder | `src/schema/builder.py` — `build_output()` | `CaseInput`, `order_id`, domain results, `PolicyResult`, raw payments | `CaseOutput` (JSON cuối cùng theo README schema) | Hoàn thành |
| Output Verifier | `src/schema/verifier.py` — `verify_output()` | `CaseOutput` | `list[str]` errors — rỗng = pass hard gate | Hoàn thành |
| Policy Agent wrapper | `src/agents/policy_agent.py` — `run_policy_agent()` | Domain results + `TraceLogger` | `PolicyResult` + trace entry | Hoàn thành |
| Verifier Agent wrapper | `src/agents/verifier_agent.py` — `run_verifier_agent()` | `CaseOutput` + `TraceLogger` | `list[str]` errors + trace entry | Hoàn thành |
| Test Policy EC_004 | `tests/test_policy_ec004.py` | Mock data fixtures | 4 test cases kiểm tra policy, builder, verifier | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --------- | ----------------------------- | ------- |
| Review contract `types.py` | Cả nhóm | Đảm bảo `PolicyResult`, `CaseOutput` khớp giữa engine → builder → verifier |
| Debug integration EC_004 | Person D (coordinator) | Xác nhận pipeline chạy pass qua verifier không lỗi |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --------------------- | --------------------------- | ----------------- | ------------- |
| Implement policy engine với 6 primary issues theo thứ tự ưu tiên | `src/policy/engine.py` — `apply_policy_v2()` | Trả đúng primary, secondary, refund, actions, evidence cho mọi case | `pytest tests/test_policy_ec004.py -q` |
| Implement schema builder ghép CaseOutput | `src/schema/builder.py` — `build_output()` | JSON output đúng schema README, cap array theo `MAX_*` | `test_ec004_builder_output_passes_verifier` |
| Implement verifier kiểm tra schema, limits, format | `src/schema/verifier.py` — `verify_output()` | Bắt evidence sai format, key thiếu, giá trị ngoài enum | `test_verifier_rejects_bad_evidence_format` |
| Viết test policy cho EC_004 | `tests/test_policy_ec004.py` | 4 test pass (policy, builder+verifier, split_payment, bad evidence) | `pytest tests/test_policy_ec004.py -v` |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:

EC_004 → primary `canceled_order_paid`, refund = `payment_total_brl` (110.0 BRL trong test), resolution actions = `["issue_full_refund", "verify_refund_completion"]`. Output JSON pass verifier với 0 errors. Evidence IDs đúng format: `order:<id>`, `item:<id>:<seq>`, `payment:<id>:<seq>`, `policy:ORDER_CANCELED_AFTER_PAYMENT`.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Sau khi các domain agents (Customer, Order/Product, Delivery, Payment) trả về kết quả phân tích riêng lẻ, cần một module policy áp dụng `EC_POLICY_V2` để xác định primary/secondary issues, bên chịu trách nhiệm, mức hoàn tiền, danh sách actions và evidence IDs theo đúng thứ tự ưu tiên. Sau đó cần ghép tất cả kết quả thành JSON output đúng schema README và validate trước khi ghi file.

### Cách triển khai

**Policy Engine (`apply_policy_v2`):**
- Sử dụng chuỗi `if/elif` theo thứ tự ưu tiên giảm dần (canceled → unavailable → late_delivery_seller → late_delivery_logistics → valid_split_payment → unsupported_late_claim) — first match wins.
- Xác định `late_delivery` bằng cách kiểm tra `delivery_variance_hours > 0`, `has_late_handoff` bằng cách kiểm tra `late_handoff_seller_ids` từ DeliveryResult.
- Secondary issues được sinh theo `SECONDARY_ISSUE_ORDER` trong constants, duyệt tuần tự và append khi thỏa điều kiện (≥2 items, ≥2 sellers, ≥2 payments, repeat customer, ≥2 categories).
- Refund: canceled/unavailable → `payment_total_brl`; late_delivery_* → `freight_total_brl`; còn lại → 0.
- Resolution actions append theo thứ tự: main action → `review_seller_handoff` (nếu có late handoff) → `review_carrier_delay` (nếu logistics) → `verify_refund_completion` (nếu refund > 0) → `coordinate_multi_seller_case` (nếu multi seller) → `verify_payment_allocation` (nếu split payment VÀ primary ≠ valid_split_payment).
- Evidence IDs: `order:<id>` + `item:<id>:<seq>` cho mọi item + `payment:<id>:<seq>` cho mọi payment + `seller:<id>` cho seller chịu trách nhiệm + `policy:<root_cause>`. Cap tại `MAX_EVIDENCE_IDS=20`, đảm bảo policy evidence luôn có mặt.
- `confidence` dùng bảng lookup `PRIMARY_CONFIDENCE` cố định cho từng loại primary issue.

**Schema Builder (`build_output`):**
- Nhận tất cả domain results + policy results, ghép thành `CaseOutput` dict khớp README schema.
- Dùng `_cap()` để giới hạn mọi array theo `MAX_*` constants.
- `payment_ids` được tạo bằng `build_payment_id(order_id, sequential)` → format `<order_id>:<sequential>`.
- `related_order_ids` chỉ nằm trong `customer_context`, KHÔNG trong `affected_entities`.

**Output Verifier (`verify_output`):**
- Kiểm tra đủ top-level keys và nested keys theo bộ constants (`TOP_LEVEL_KEYS`, `CASE_ASSESSMENT_KEYS`, ...).
- Validate array limits, enum values (`PRIMARY_ISSUES`, `SECONDARY_ISSUE_ORDER`, `ALLOWED_ACTIONS`, `ALLOWED_PARTY_TYPES`).
- Validate evidence format bằng regex (`ORDER_EVIDENCE_RE`, `ITEM_EVIDENCE_RE`, `PAYMENT_EVIDENCE_RE`, `SELLER_EVIDENCE_RE`, `POLICY_EVIDENCE_RE`).
- Cross-check evidence với affected_entities: mọi order/item/payment/seller trong evidence phải tồn tại trong entities, và ngược lại.
- Kiểm tra secondary issues đúng thứ tự policy, không duplicate.
- Timestamp phải match format `YYYY-MM-DD HH:MM:SS` hoặc null.
- Số tiền phải round 2 decimal.

### Input, output và contract

| Thành phần              | Mô tả |
| ----------------------- | ----- |
| Input | `OrderRow`, `list[ItemRow]`, `list[PaymentRow]`, `DeliveryResult`, `PaymentResult`, `CustomerResult`, `OrderProductResult` — tất cả TypedDict từ `src/types.py` |
| Output | `PolicyResult` (engine) → `CaseOutput` (builder) → `list[str]` errors (verifier) |
| Module phụ thuộc | `src/constants.py` (policy constants, array limits), `src/types.py` (contracts), `src/domain/order_product.py` (`build_payment_id`) |
| Module sử dụng output | `src/agents/coordinator.py` gọi policy_agent → builder → verifier, sau đó ghi `output/EC_XXX.json` |
| Điều kiện lỗi cần xử lý | Order không có items (arrays rỗng, null cho expected/difference/reconciled); evidence vượt MAX_EVIDENCE_IDS (cap + giữ policy evidence); primary issue không khớp 6 loại (fallback `unsupported_late_claim`) |

### Cách xác minh

```bash
pytest tests/test_policy_ec004.py -v
```

- **Kết quả mong đợi:** 4 tests pass — policy EC_004 trả đúng primary/secondary/refund/evidence, builder output pass verifier, valid_split_payment không có `verify_payment_allocation`, verifier bắt evidence sai format.
- **Kết quả thực tế:** 4/4 passed.
- **Artifact/log:** `tests/test_policy_ec004.py`, `output/EC_004.json` (khi chạy pipeline)

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Khi order không khớp rõ ràng với 6 primary issues (ví dụ: payment không reconciled, không late delivery, không canceled/unavailable), cần quyết định fallback behavior.
- **Các phương án đã cân nhắc:**
  1. Raise exception / trả lỗi khi không match primary nào.
  2. Fallback sang `unsupported_late_claim` với refund = 0 (no_action).
- **Phương án đã chọn:** Fallback `unsupported_late_claim` — giữ output schema valid, refund = 0, case_status = `no_action`.
- **Lý do:** EC_POLICY_V2 không có explicit bucket cho unreconciled/non-delivery. Raise exception sẽ block cả pipeline cho 1 case. Fallback deterministic đảm bảo mọi 50 cases đều có JSON output, tránh 0 điểm do missing file. Trade-off: case edge có thể bị classify sai, nhưng schema vẫn valid và verifier pass.
- **Bằng chứng quyết định phù hợp:** Tất cả 50 cases chạy `--all` đều sinh JSON output, verifier pass không lỗi. Các case thực tế đều rơi vào 1 trong 6 primary issues nên fallback hiếm khi trigger.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** `evidence item not in affected entities: item:5d9c...ade8:1` — verifier báo evidence item không khớp affected_entities.
- **Lệnh hoặc bước tái hiện:** Chạy `pytest tests/test_policy_ec004.py` với bản engine ban đầu khi evidence dùng `item:<order_id>:<order_item_id>` nhưng `affected_entities.item_ids` dùng format khác.
- **Nguyên nhân gốc:** Policy engine tự build `item_id` từ raw items (`order_id:order_item_id`) trong khi builder lấy `item_ids` từ `order_product` result (đã build bằng `build_item_id`). Nếu hai bên dùng cùng format thì khớp, nhưng khi engine fallback sang raw items mà không dùng `build_item_id` thì format có thể lệch.
- **Cách xử lý:** Engine ưu tiên lấy `item_ids` từ `order_product` result (đã chuẩn format bởi Person A). Chỉ fallback build từ raw items khi `order_product.item_ids` rỗng, và dùng cùng format `{order_id}:{order_item_id}`.
- **Cách xác minh sau khi sửa:** `pytest tests/test_policy_ec004.py -v` → 4/4 passed, evidence cross-check verifier pass.
- **Điều học được:** Khi nhiều module cùng build composite ID (order_id:seq), phải dùng chung hàm helper (`build_item_id`, `build_payment_id`) hoặc ít nhất reuse kết quả đã build, tránh tự build lại với format khác.

## 7. Hiểu biết về luồng end-to-end

Giải thích ngắn gọn bằng lời của bạn:

1. Dữ liệu đi từ Crossref đến vector index như thế nào?
2. Evaluation set và ground-truth document IDs dùng để đo retrieval/answer quality ra sao?
3. Quality checks khác freshness monitoring ở điểm nào trong bài lab?
4. Vì sao phải dùng cùng test set cho baseline, corrupted và repaired?
5. Repair được xem là thành công dựa trên artifact và metric nào?

**Câu trả lời:**

1. Trong bài lab này, dữ liệu không đi từ Crossref mà từ **Olist Brazilian E-Commerce Dataset** (9 file CSV trong `data/`). `OlistRepository` (Person A) đọc CSV, build index theo `order_id`, `customer_id`, `product_id`. Coordinator nhận `claimed_order_id` từ input JSON, dispatch tới các domain agents. Mỗi agent nhận dữ liệu đã index qua repository (không đọc CSV trực tiếp), phân tích rồi trả kết quả dạng TypedDict. Không có vector index hay embedding — toàn bộ là lookup và join trên structured data.

2. Bài lab dùng 50 case input (`EC_001.json` → `EC_050.json`) làm evaluation set. Ground-truth là kết quả kỳ vọng từ dữ liệu CSV thực tế (không phải document IDs theo nghĩa retrieval). Mỗi case được chấm theo 7 thành phần có trọng số (primary/secondary issues 15%, entities 15%, customer/product context 15%, delivery 15%, payment 15%, root cause/evidence 15%, financial/actions 10%). Case bị hard gate (evidence sai format) nhận 0 điểm. Điểm cuối = trung bình 50 case.

3. Quality checks trong bài lab nằm ở **Verifier Agent** — kiểm tra schema keys, array limits, enum values, evidence format (regex), cross-reference evidence với affected_entities, timestamp format, round 2 decimal. Đây là validation tĩnh trên output. Freshness monitoring (kiểm tra dữ liệu có cập nhật không) không áp dụng trong bài này vì dataset Olist là snapshot cố định, không có real-time update.

4. Phải dùng cùng test set (cùng 50 case) cho baseline, corrupted và repaired để so sánh công bằng. Nếu dùng test set khác nhau, sự khác biệt điểm có thể do độ khó case thay đổi chứ không phải do quality thay đổi. Cùng test set đảm bảo metric improvement (hoặc degradation) phản ánh đúng tác động của corruption/repair, không bị confound bởi data distribution.

5. Repair được xem là thành công khi output JSON của 50 case pass verifier (0 hard gate errors) và điểm trung bình tăng so với bản corrupted. Artifact kiểm chứng: `output/EC_XXX.json` (50 file), `trace.jsonl` (trace chạy thật), verifier log (0 errors). Metric: trung bình có trọng số 7 thành phần × 50 case. Nếu điểm repair ≥ điểm baseline → pipeline hoạt động đúng.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Phạm Văn Vinh
**Ngày xác nhận:** 2026-08-05
