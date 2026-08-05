# WORK ASSIGNMENT — 4 thành viên

> Tài liệu kỹ thuật đầy đủ: **`SYSTEM_DESIGN.md`**. File này là bảng phân công bấm theo được.
> Mỗi người **chỉ cần đọc mục của mình** + §0 + §6.

| Seat | Tên | Vai trò | Branch |
|---|---|---|---|
| **M1** | `__________` | Platform & Runtime | `m1-platform` |
| **M2** | `__________` | Evidence I + Verifier | `m2-evidence-verify` |
| **M3** | `__________` | Evidence II (số học) | `m3-math` |
| **M4** | `__________` | Policy Engine | `m4-policy` |

---

## §0. LUẬT CHUNG — đọc trước, áp dụng cả 4 người

1. **Chỉ ghi vào file của mình.** Danh sách file ở đầu mục mỗi người. Đụng file người khác = mở issue, không tự sửa.
2. **`src/contracts.py` freeze lúc T+30.** Sau đó muốn sửa phải có 3/4 approve trên PR + báo group chat.
3. **Không `import` code của seat khác.** Ngoại lệ duy nhất: `contracts.py` và `agents/base.py`.
4. **LLM không được sản xuất con số.** Mọi số tiền/giờ/count do code Python tính. LLM chỉ viết `rationale` và cờ mâu thuẫn.
5. **Không sửa tay JSON output.** Sai thì sửa nguyên nhân trong code rồi chạy lại case đó.
6. **Không commit `.env`.** `.gitignore` phải có từ commit đầu tiên.
7. **Commit nhỏ, push thường xuyên.** Mỗi deliverable xong là push, không giữ 3 tiếng rồi merge một cục.

### Phase 0 — 30 phút đầu, cả 4 ngồi chung (KHÔNG ai code riêng)

| Việc | Người chủ trì | Kết quả |
|---|---|---|
| Đọc `SYSTEM_DESIGN.md` §4 (contract) và §6 (policy) | Cả 4 | Hiểu chung |
| Gõ + freeze `src/contracts.py` | **M1** gõ, cả 4 review | Merge vào `main` |
| Chốt 10 câu ambiguity (`SYSTEM_DESIGN.md` §12) | Cả 4 | **M4** ghi vào `policy/EC_POLICY_V2.md` |
| Chọn 12 case mẫu làm fixture | Cả 4 chọn, **M1** sinh | `tests/fixtures/bundles/*.json` |
| Chốt tên model + số param | Cả 4 | Ghi vào `src/config.py` (⚠️ xem R1 §7) |
| Tạo 4 branch từ `main` | **M1** | 4 branch có skeleton rỗng |

**Sau phút 30, 4 người tách hẳn. Không ai chờ ai.**

---

## 🅜1 — PLATFORM & RUNTIME

> Ghế "chủ nhà": sở hữu toàn bộ đường vào (CSV) và đường ra (JSON, trace, zip).

### File sở hữu (chỉ M1 được ghi)

```
src/contracts.py        ← gõ ở Phase 0 rồi FREEZE
src/config.py
src/datastore.py
src/llm.py
src/trace.py
src/agents/base.py
src/graph.py
src/main.py
prompts/coordinator.md
tools/make_fixtures.py
tools/package.py
tests/fixtures/bundles/
tests/test_datastore.py
logging/metadata.json
requirements.txt · .env.example · .gitignore
individual_M1.md
```

### Nhiệm vụ

| # | Deadline | Việc | Chi tiết bắt buộc |
|---|---|---|---|
| **A1** | T+30 | `contracts.py` | Copy nguyên §4 của `SYSTEM_DESIGN.md`. Sau đó không sửa. |
| **A2** | T+30 | 12 fixture bundle | `make_fixtures.py` đọc CSV thật → xuất 12 JSON. Phủ đủ 12 kịch bản ở §9.0. **Đây là thứ M2/M3 cần để bắt đầu — ưu tiên số 1.** |
| **A3** | T+70 | `datastore.get_bundle(order_id)` | Load 9 CSV **1 lần**, build index `dict`. ❌ Cấm `df[df.col==x]` trong vòng lặp. Index cần: `order_id→OrderRow`, `order_id→items[]`, `order_id→payments[]`, `customer_id→customer_unique_id`, `customer_unique_id→order_ids[]`, `product_id→category`. |
| **A4** | T+70 | Chuẩn hoá null + timestamp | `NaN`→`None`. Timestamp **giữ nguyên chuỗi CSV**, không parse rồi format lại. `product_category_name_translation.csv` đọc bằng `encoding="utf-8-sig"` (có BOM). |
| **A5** | T+110 | `llm.py` | Client OpenAI-compatible. `temperature=0`, `seed=42`, JSON mode, retry 3 + backoff, trả kèm `latency_ms`/`tokens_in`/`tokens_out`. |
| **A6** | T+110 | `trace.py` | `TraceWriter(run_id)` mở file mode `"w"` (**không append**). `.emit(event, **kw)` phải **thread-safe** — 4 agent chạy song song sẽ ghi đồng thời. Dùng `threading.Lock`. |
| **A7** | T+110 | `agents/base.py` | `BaseAgent.run(state) -> (payload, Handoff)`. Tự emit `agent_start`/`agent_end`/`handoff`. Parse JSON LLM có fallback khi hỏng. Timeout. |
| **A8** | T+150 | `graph.py` LangGraph | Node: `load → fan-out 4 agent SONG SONG → join → policy → verify → (repair?) → write`. Conditional edge cho repair, `max repair_round = 2`. Xử lý `bundle.found == False` → route thẳng tới verify với empty skeleton. |
| **A9** | T+150 | Coordinator + `main.py` | Coordinator: 1 LLM call sinh 4 câu `question`. CLI: `--case EC_001`, `--all`, `--resume`, `--workers N`. |
| **A10** | T+150 | Stub agent | Trong lúc chờ M2/M3/M4: stub trả fixture cứng ⇒ chạy e2e được từ phút 110. |
| **A11** | T+225 | `package.py` + `metadata.json` | Zip **chỉ** `output/`, whitelist regex `^EC_0\d{2}\.json$`, assert đếm == 50, loại `.gitkeep`/`.DS_Store`/`__MACOSX`. `metadata.json` theo mẫu §8.2. |

### Bàn giao cho ai

- `tests/fixtures/bundles/` → **M2, M3** (ưu tiên gấp, xong trước phút 30)
- `contracts.py` → cả 3 người còn lại
- `datastore.OrderBundle` → runtime của M2/M3
- `base.BaseAgent` → M2/M3/M4 kế thừa
- `trace.TraceWriter` → tất cả

### Done khi

```bash
pytest tests/test_datastore.py -v          # 12/12 pass
python -m src.main --case EC_001           # chạy e2e với stub, sinh output + trace
```

---

## 🅜2 — EVIDENCE I + VERIFIER

> Ghế "người gác cổng": viết 2 agent nhẹ nhất, đổi lại gánh toàn bộ Verifier.
> **Cố ý không cho M2 viết policy** — người kiểm phải khác người quyết định.

### File sở hữu (chỉ M2 được ghi)

```
src/agents/customer.py
src/agents/order_product.py
src/agents/verifier.py
prompts/customer.md · prompts/order_product.md · prompts/verifier.md
tools/validate_output.py
tests/fixtures/golden/
tests/test_customer.py · tests/test_order.py · tests/test_verifier.py · tests/test_e2e.py
individual_M2.md
```

### Nhiệm vụ

| # | Deadline | Việc | Chi tiết bắt buộc |
|---|---|---|---|
| **B1** | T+70 | `CustomerAgent` | `bundle → CustomerContext`. Dùng **`customer_unique_id`**, ❌ không dùng `customer_id`. `related_order_ids` sort `order_purchase_timestamp` ASC, cắt 5, **đã loại order hiện tại**. Tôn trọng `investigation_scope.include_customer_history`. |
| **B2** | T+70 | 🚨 Bẫy chết người | Order lịch sử **chỉ** ở `customer_context.related_order_ids`. ❌ Không vào `affected_entities.order_ids`. ❌ Không tạo evidence `order:<sibling_id>`. |
| **B3** | T+110 | `OrderProductAgent` | `bundle → OrderFacts`. Unique **giữ thứ tự xuất hiện** → dùng `dict.fromkeys()`, ❌ cấm `set()`. Cắt: item≤5, seller≤3, product≤5, category≤5. |
| **B4** | T+110 | ⚠️ `*_count` là SỐ THẬT | `item_count`/`seller_count`/`category_count` tính **trước khi cắt**. Dùng `len(list_đã_cắt)` sẽ sai với order >5 item và M4 sẽ ra sai secondary issue. |
| **B5** | T+110 | Category mapping | Theo quyết định Q1 (§12). Viết hàm **1 chỗ** để đổi PT↔EN chỉ sửa 1 dòng. Category `None`/rỗng → **bỏ khỏi list**, không đưa `null` vào array. |
| **B6** | T+150 | Verifier G1–G5 | G1 schema · G2 enum (dùng Phụ lục B của `SYSTEM_DESIGN.md`) · G3 array limit · G4 **evidence re-lookup ngược vào CSV** · G5 evidence regex. |
| **B7** | T+150 | Verifier G6–G9 | G6 rounding `round(x,2)==x` · G7 null consistency (§6.7) · G8 cross-field (`action_required ⟺ refund>0`, refund khớp bảng, không có order lịch sử trong affected) · G9 ordering (secondary, actions, `rank==i+1`, timestamp regex). |
| **B8** | T+150 | Mã lỗi có cấu trúc | Trả `list[str]` dạng `G3_ARRAY_LIMIT_ITEM`, `G7_NULL_MISMATCH_RECONCILED`… để repair loop biết sửa gì và §6 biết giao cho ai. |
| **B9** | T+150 | `validate_output.py` | Validator **độc lập**, ❌ không `import src.agents`. Chạy trên `output/`, in bảng 50 dòng PASS/FAIL + mã lỗi. Đây là "second opinion". |
| **B10** | T+200 | `test_e2e.py` + golden | 3 case golden output kỳ vọng, so sánh field-by-field. |

### Bàn giao cho ai

- `CustomerContext`, `OrderFacts` → **M4** (Policy)
- `verifier.py` → **M1** (cắm vào graph)
- `validate_output.py` → cả nhóm dùng ở phút 170–200

### Done khi

```bash
pytest tests/test_customer.py tests/test_order.py tests/test_verifier.py -v
python tools/validate_output.py output/    # in bảng, không crash
```

---

## 🅜3 — EVIDENCE II (SỐ HỌC)

> Ghế "kế toán": sở hữu **toàn bộ** con số của hệ thống. Một chủ sở hữu duy nhất cho quy ước rounding và parse timestamp ⇒ không có chuyện 2 người round khác nhau.
> Đây là track dễ mất điểm nhất — 30% trọng số (delivery 15% + payment 15%).

### File sở hữu (chỉ M3 được ghi)

```
src/agents/payment.py
src/agents/delivery.py
prompts/payment.md · prompts/delivery.md
tests/test_payment.py · tests/test_delivery.py
architecture.md
individual_M3.md
```

### Nhiệm vụ

| # | Deadline | Việc | Chi tiết bắt buộc |
|---|---|---|---|
| **C1** | T+70 | `PaymentAgent` | `payment_total = round(sum(payment_value), 2)` · `item_total`/`freight_total`/`expected_total`/`difference`/`reconciled` = **`None` nếu không có item row** · `reconciled = abs(diff) <= 0.10`. |
| **C2** | T+70 | ⚠️ Rounding contract | Cộng ở `float` gốc → `round(x, 2)` **một lần duy nhất ở bước cuối**. ❌ Cấm round từng phần tử rồi cộng — sai số tích luỹ sẽ phá ngưỡng 0.10 BRL. |
| **C3** | T+70 | `payment_types` | Unique **giữ thứ tự `payment_sequential` ASC**. Giữ nguyên chuỗi kể cả `"not_defined"` (có 3 row thật). `payment_row_count` = số thật. |
| **C4** | T+110 | `DeliveryAgent` | `delivery_variance_hours = round((delivered_customer − estimated).total_seconds()/3600, 2)`, `None` nếu 1 trong 2 null. `is_late_delivery = variance > 0` (**strict**, đúng 0 giờ ⇒ KHÔNG trễ — Q4). |
| **C5** | T+110 | ⚠️ Parse timestamp | `datetime.strptime(s, "%Y-%m-%d %H:%M:%S")`. ❌ Cấm `pd.to_datetime` (tự đoán format). ❌ Không đổi timezone. |
| **C6** | T+110 | Per-seller handoff | Với mỗi seller: `limit = min(shipping_limit_date của seller đó)`; `handoff_variance = round((carrier_handoff − limit)/3600, 2)`; `late = variance > 0` (strict). Thứ tự seller = thứ tự xuất hiện trong `items`. |
| **C7** | T+110 | ⚠️ Không cắt mảng phân tích | `seller_handoff_analysis` và `late_handoff_seller_ids` giữ **toàn bộ** seller (không cắt ≤3). Chỉ `affected_entities.seller_ids` mới bị giới hạn 3 — đó là việc của M2. |
| **C8** | T+150 | **Null matrix 8 tổ hợp** | Bảng: (delivered null?) × (estimated null?) × (carrier null?) × (có item?) → giá trị kỳ vọng từng field. Viết thành test. **Đây là nơi mất điểm nhiều nhất — 2,965 order thiếu delivered_date, 1,783 thiếu carrier_date, 775 không có item.** |
| **C9** | T+150 | 2 prompt | LLM giải thích variance + phân định seller vs carrier. LLM ❌ không sinh số. |
| **C10** | T+225 | `architecture.md` | Trích §2 (sơ đồ + data access matrix) và §5 (đặc tả agent) của `SYSTEM_DESIGN.md`, thêm sơ đồ Mermaid + luồng handoff. Đây là deliverable **bắt buộc** của đề bài. |

### Bàn giao cho ai

- `PaymentReconciliation`, `DeliveryAnalysis` → **M4** (Policy). M4 phụ thuộc `is_late_delivery` và `late_handoff_seller_ids` để chọn bậc 3 vs bậc 4.

### Done khi

```bash
pytest tests/test_payment.py tests/test_delivery.py -v   # 12 bundle + 8 tổ hợp null
```
Đối chiếu số của ≥3 case bằng tay (Excel hoặc notebook pandas) trước khi báo xong.

---

## 🅜4 — POLICY ENGINE

> Ghế "toà án": quyết định 40% điểm (issue 15% + root cause/evidence 15% + financial/action 10%).
> **Độc lập tuyệt đối** — `rules.py` là hàm thuần, không CSV, không LLM, không I/O. Code + test xong 100% trước khi ai load được dữ liệu.

### File sở hữu (chỉ M4 được ghi)

```
src/policy/rules.py
src/policy/EC_POLICY_V2.md
src/agents/policy.py
prompts/policy.md
tests/fixtures/facts/
tests/test_policy.py
individual_M4.md
```

### Nhiệm vụ

| # | Deadline | Việc | Chi tiết bắt buộc |
|---|---|---|---|
| **D1** | T+30 | Ambiguity log | Ghi 10 quyết định §12 vào `EC_POLICY_V2.md`. Cả nhóm chốt, M4 là người viết. |
| **D2** | T+70 | `rules.decide()` bậc 1–6 | Copy nguyên cascade §6.1. **Thứ tự ưu tiên là bắt buộc, dừng ở match đầu tiên.** ❌ 0 LLM, 0 I/O, 0 CSV. |
| **D3** | T+110 | Secondary issues | Thứ tự **cố định** §6.3: `multi_item_order` → `multi_seller_order` → `split_payment` → `repeat_customer` → `multiple_categories`. ❌ Không sort lại, không dedupe, không đảo. Dùng `*_count` (số thật), ❌ không dùng `len(list_đã_cắt)`. |
| **D4** | T+110 | Resolution actions | Thứ tự cố định §6.4, cắt ≤5. ⚠️ **Không thêm `verify_payment_allocation` khi `primary == "valid_split_payment"`** — README nói rõ. |
| **D5** | T+110 | Evidence builder | §6.6. `order:` + `item:` (≤5) + `payment:` (≤5) + `seller:` **chỉ seller chịu trách nhiệm** + `policy:<CAUSE>`. Dedupe giữ thứ tự, cắt 20. ❌ Không có `customer:`/`product:`/`tracking:`. |
| **D6** | T+150 | Confidence deterministic | Công thức §6.5. ❌ Không để LLM tự chấm số. |
| **D7** | T+150 | **20 fact fixture tự bịa** | Không cần CSV. Phủ đủ 6 primary × các tổ hợp secondary + case không item + case order không tồn tại. **Đây là bộ test mạnh nhất của cả dự án.** |
| **D8** | T+150 | `PolicyAgent` wrapper | Gọi `rules.decide()` → gửi LLM fact + quyết định → LLM viết `rationale`, báo mâu thuẫn. **LLM ❌ không được đổi `primary_issue`/`refund`/`actions`.** Nếu LLM báo mâu thuẫn: ghi vào `missing_or_conflicting`, hạ confidence 0.10, **giữ nguyên quyết định**. |
| **D9** | T+200 | Triage phút 170–200 | Đọc output `validate_output.py`, phân loại lỗi theo bảng §6 dưới đây, báo đúng người. M4 là người hiểu policy nhất nên làm điều phối lỗi. |

### Bàn giao cho ai

- `PolicyDecision` → **M2** (Verifier kiểm) và **M1** (graph ghi ra JSON)

### Done khi

```bash
pytest tests/test_policy.py -v      # 20/20 fixture pass, assert từng field
```

---

## §6. Bảng triage lỗi — mã lỗi nào của ai

Dùng ở phút 170–200. `validate_output.py` in mã lỗi, tra bảng này để biết ai sửa. **Không ai được sửa file của người khác.**

| Mã lỗi | Ý nghĩa | Chủ sở hữu |
|---|---|---|
| `G1_SCHEMA_*` | Thiếu/thừa key, parse fail | **M1** (graph ghi file) |
| `G2_ENUM_*` | Giá trị enum sai | **M4** (policy sinh giá trị) |
| `G3_ARRAY_LIMIT_ITEM/SELLER/PRODUCT/CATEGORY` | Vượt giới hạn array | **M2** (order_product cắt) |
| `G3_ARRAY_LIMIT_PAYMENT` | Vượt 5 payment | **M3** (payment cắt) |
| `G3_ARRAY_LIMIT_RELATED` | Vượt 5 related order | **M2** (customer cắt) |
| `G3_ARRAY_LIMIT_EVIDENCE/ACTION/CAUSE/PARTY` | Vượt giới hạn | **M4** |
| `G4_EVIDENCE_NOT_FOUND` | ID không có trong CSV | **M4** (builder) → nếu builder đúng thì **M1** (datastore) |
| `G5_EVIDENCE_FORMAT` | Sai regex | **M4** |
| `G6_ROUNDING_*` | >2 chữ số thập phân | **M3** |
| `G7_NULL_MISMATCH_*` | Null handling sai khi no-item | **M3** (payment/delivery) + **M2** (arrays) |
| `G8_STATUS_REFUND_MISMATCH` | `action_required` ≠ `refund>0` | **M4** |
| `G8_REFUND_VALUE` | Số refund sai bảng | **M4** (chọn) → **M3** (tính tổng) |
| `G8_HISTORY_IN_AFFECTED` | Order lịch sử lọt vào affected | **M2** 🚨 |
| `G8_CONFIDENCE_RANGE` | Ngoài [0,1] | **M4** |
| `G9_ORDER_SECONDARY/ACTION` | Sai thứ tự | **M4** |
| `G9_TIMESTAMP_FORMAT` | Sai định dạng timestamp | **M3** (parse) → **M1** (datastore giữ chuỗi gốc) |
| `G9_RANK_SEQUENCE` | `rank` không phải 1,2,3 | **M4** |

---

## §7. Ba việc phải xử lý NGAY trong Phase 0

| # | Vấn đề | Ai | Hành động |
|---|---|---|---|
| **R1** | 🔴 **GPT-4o mini không công bố parameter size** → không chứng minh được ≤10B → **hard gate = 0 điểm** | Cả 4 | Chọn model công bố rõ: `Qwen2.5-7B-Instruct` (7.6B) · `Llama-3.1-8B-Instruct` (8.03B) · `Ministral-8B` (8B) · `Gemma-2-9B-it` (9.24B). Ghi số param chính xác vào `config.py` + `metadata.json`. Nếu vẫn muốn 4o-mini: **hỏi BTC bằng văn bản, lưu câu trả lời**. |
| **R2** | 🟡 10 câu ambiguity §12 chưa chốt | Cả 4, **M4** ghi | Duyệt bảng §12 `SYSTEM_DESIGN.md`, chốt từng câu (đã có mặc định đề xuất), ghi vào `EC_POLICY_V2.md`. |
| **R3** | 🟡 `input/` còn trống — BTC công bố ở Checkpoint 1 | **M1** | Parser dùng `.get()` an toàn theo đường dẫn `case_id` + `customer_request.claimed_order_id`, ❌ không unpack cứng. Phòng khi format khác README. |

---

## §8. Hai gate cứng của cả nhóm

| Phút | Gate | Điều kiện qua | Nếu không qua |
|---|---|---|---|
| **T+30** | Contract freeze | `contracts.py` đã merge vào `main` + 12 fixture bundle có sẵn | **Không ai được tách ra code.** Ở lại sửa cho xong. |
| **T+170** | Case mẫu | **1 case** đi trọn Coordinator → 4 agent → Policy → Verifier → PASS 9 gate | ⛔ **Không được chạy batch 50.** Chạy batch với logic sai chỉ tạo ra 50 file sai. |

---

## §9. Checklist nộp bài (phút 225–240, M1 chủ trì)

```
[ ] output/ có ĐÚNG 50 file: EC_001.json … EC_050.json
[ ] python tools/validate_output.py output/   → 50/50 PASS toàn bộ 9 gate
[ ] logging/trace.jsonl ≥ 400 dòng, 1 run_id duy nhất, KHÔNG phải file append cũ
[ ] logging/metadata.json đủ: cohort K4 · policy EC_POLICY_V2 · model name · parameter_size_b · framework · runtime
[ ] architecture.md có sơ đồ + vai trò + quyền truy cập + luồng handoff       (M3)
[ ] 4 file individual_*.md điền đầy đủ, KHÔNG copy nhau
[ ] Tên model khai báo TRONG src/config.py (không chỉ trong .env)
[ ] git ls-files | grep -i env    → không có .env
[ ] Toàn bộ source đã push lên repo nhóm, GIỮ NGUYÊN tên repo
[ ] ZIP chỉ chứa output/ — không src/, .env, __pycache__, .venv, .DS_Store
```
