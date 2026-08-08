# TEAM_GUIDE — Hướng dẫn làm song song (4 người)

> **Đọc file này trước khi code.** Mọi thành viên tuân thủ contract trong `src/types.py`.
> Pipeline đã được scaffold sẵn — mỗi người chỉ implement phần được giao.

---

## 0. Setup chung (15 phút, cả nhóm)

```bash
cd K4-Day9-Multi-Agent-A2A
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy .env.example .env        # nếu dùng API
pytest tests/test_contracts.py -q
```

**Chạy từ root repo** (quan trọng):

```bash
python -m src.main --case EC_004
```

---

## 1. Cấu trúc thư mục

```text
src/
  types.py              ← CONTRACT CHUNG — PR vào đây nếu cần thêm field
  constants.py          ← policy constants — không duplicate
  data/
    repository.py         ← Person A
  domain/
    customer.py           ← Person A (đã implement)
    order_product.py      ← Person A
    delivery.py           ← Person B
    payment.py            ← Person B
  policy/
    engine.py             ← Person C
  schema/
    builder.py            ← Person C
    verifier.py           ← Person C
  agents/
    base.py               ← TraceLogger (dùng chung)
    customer_agent.py     ← Person A (đã implement)
    order_product_agent.py← Person A (đã implement)
    delivery_agent.py     ← Person B (đã implement wrapper)
    payment_agent.py      ← Person B (đã implement wrapper)
    policy_agent.py       ← Person C (đã implement wrapper)
    verifier_agent.py     ← Person C (đã implement wrapper)
    coordinator.py        ← Person D (đã wire skeleton)
  main.py                 ← Person D

tests/
  fixtures/ec_004.py      ← expected values cho integration test
  test_contracts.py

input/          ← 50 case input (đừng sửa)
output/         ← 50 case output (gitignore EC_*.json)
trace.jsonl     ← root repo (KHÔNG đặt trong logging/)
metadata.json   ← root repo
architecture.md
```

---

## 2. Quy tắc vàng (bắt buộc)

| # | Rule |
|---|------|
| 1 | **Chỉ Person A** đọc CSV qua `OlistRepository`. Người khác inject repo, không `open()` CSV. |
| 2 | Domain + policy = **pure functions** — không ghi file, không gọi LLM. |
| 3 | Thêm/sửa field → **PR `src/types.py` trước**, không tự chế dict riêng. |
| 4 | Timestamp giữ format CSV: `"YYYY-MM-DD HH:MM:SS"` hoặc `null`. |
| 5 | Tiền & giờ: `round(x, 2)`. |
| 6 | `related_order_ids` chỉ trong `customer_context`, **không** đưa vào `affected_entities`. |
| 7 | Mỗi người chỉ sửa file trong phạm vi role (xem bảng dưới). |
| 8 | `coordinator.py` + `main.py` → **chỉ Person D** (trừ khi họ nhờ). |
| 9 | Evidence ID sai format = **0 điểm case** (hard gate). |

---

## 3. Phân công & file ownership

| Role | Người | Implement | Không được sửa |
|------|-------|-----------|----------------|
| **A** | Data + Customer + Order/Product | `repository.py`, `order_product.py`, test repo | `delivery.py`, `payment.py`, `engine.py`, `coordinator.py` |
| **B** | Delivery + Payment | `delivery.py`, `payment.py`, test domain B | `repository.py`, `engine.py`, `builder.py` |
| **C** | Policy + Schema | `engine.py`, `builder.py`, `verifier.py`, test policy | `repository.py`, `coordinator.py` |
| **D** | Orchestration + Docs | `coordinator.py`, `main.py`, `architecture.md`, `metadata.json`, LLM wrapper (nếu có) | `engine.py`, domain modules |

---

## 4. Chi tiết theo role

### Person A — Data + Customer + Order/Product

**Mục tiêu:** `OlistRepository` hoạt động + `analyze_order_product` trả đúng entities.

#### File cần làm

1. **`src/data/repository.py`** — implement `OlistRepository.__init__` và tất cả methods.

```python
# Gợi ý index trong __init__:
self._orders: dict[str, OrderRow]
self._items: dict[str, list[ItemRow]]      # sorted by order_item_id
self._payments: dict[str, list[PaymentRow]] # sorted by payment_sequential
self._customers: dict[str, CustomerRow]
self._products: dict[str, ProductRow]
self._orders_by_customer_unique: dict[str, list[str]]  # sorted order_id
self._category_translation: dict[str, str]
```

2. **`src/domain/order_product.py`** — implement `analyze_order_product`.

**Quy ước ID:**

```text
item_id    = f"{order_id}:{order_item_id}"
payment_id = f"{order_id}:{payment_sequential}"   # dùng ở builder, không ở đây
```

**Quy ước sort:**

- `item_ids`: theo `order_item_id` tăng dần
- `seller_ids`: unique, thứ tự lần xuất hiện đầu trong items
- `product_ids`, `category_names`: theo thứ tự item
- Cap mảng theo `src/constants.py` (`MAX_ITEM_IDS`, ...)

#### Test riêng (tự viết)

```bash
python -c "from src.data.repository import OlistRepository; r=OlistRepository('data'); print(r.get_order('5d9c5817e278892b7498d90bfa28ade8')['order_status'])"
# Kỳ vọng: canceled
```

#### PR checklist A

- [ ] `get_items` / `get_payments` đã sort
- [ ] `get_related_order_ids` loại trừ claimed order, sort ổn định
- [ ] `get_category_name` fallback nếu không có translation
- [ ] Không đọc CSV ngoài `repository.py`

---

### Person B — Delivery + Payment

**Mục tiêu:** `analyze_delivery` + `reconcile_payment` đúng công thức README.

#### File cần làm

1. **`src/domain/delivery.py`**
2. **`src/domain/payment.py`**

Dùng helper có sẵn: `parse_timestamp`, `hours_between`.

**Công thức:**

```text
delivery_variance_hours = delivered_customer - estimated_delivery
handoff_variance_hours  = delivered_carrier - shipping_limit_date (mỗi seller)
late_handoff            = handoff_variance_hours > 0
late_delivery           = delivery_variance_hours > 0
```

**`seller_handoff_analysis`:** một entry per seller (từ items), giữ thứ tự ổn định.

**`late_handoff_seller_ids`:** seller có `late_handoff=True`.

**Payment:**

```text
reconciled = abs(difference_brl) <= 0.10
```

**Edge case — order không có item:**

| Field | Giá trị |
|-------|---------|
| `item_total_brl`, `freight_total_brl`, `expected_total_brl`, `difference_brl`, `reconciled` | `null` |
| `payment_total_brl` | vẫn tính từ payments |
| `seller_handoff_analysis`, `late_handoff_seller_ids` | `[]` |

#### Test riêng (mock, không cần repo)

```python
# tests/test_delivery_payment.py — Person B viết
from src.domain.delivery import analyze_delivery
from src.domain.payment import reconcile_payment
# dùng dict giả lập order/items/payments
```

#### PR checklist B

- [ ] Round 2 chữ số mọi giờ/tiền
- [ ] Timestamp output là string CSV hoặc null (không ISO khác format)
- [ ] `payment_types`: unique, thứ tự lần xuất hiện trong payments

---

### Person C — Policy + Builder + Verifier

**Mục tiêu:** `apply_policy_v2` + `build_output` + `verify_output` — output pass hard gate.

#### File cần làm

1. **`src/policy/engine.py`**
2. **`src/schema/builder.py`**
3. **`src/schema/verifier.py`**

**Primary issue — if/elif theo thứ tự** (xem `src/constants.py`):

```text
1. canceled + payment > 0        → canceled_order_paid
2. unavailable + payment > 0     → unavailable_order_paid
3. late_delivery + late_handoff    → late_delivery_seller
4. late_delivery + no late_handoff → late_delivery_logistics
5. >=2 payments + reconciled     → valid_split_payment
6. not late + reconciled         → unsupported_late_claim
```

**Secondary issues** — append theo `SECONDARY_ISSUE_ORDER` khi thỏa điều kiện.

**Refund:**

| Primary | Refund |
|---------|--------|
| canceled / unavailable | `payment_total_brl` |
| late_delivery_* | `freight_total_brl` |
| khác | `0` |

**`case_status`:** `action_required` nếu refund > 0, else `no_action`.

**`resolution_actions` — thứ tự:**

1. Main action (từ `PRIMARY_TO_MAIN_ACTION`)
2. `review_seller_handoff` nếu có late handoff
3. `review_carrier_delay` nếu primary = `late_delivery_logistics`
4. `verify_refund_completion` nếu cần hoàn tiền
5. `coordinate_multi_seller_case` nếu multi seller
6. `verify_payment_allocation` nếu split payment **VÀ** primary ≠ `valid_split_payment`

**Evidence IDs (bắt buộc):**

```text
order:<order_id>
item:<order_id>:<order_item_id>     # mọi item
payment:<order_id>:<payment_sequential>  # mọi payment
seller:<seller_id>                  # chỉ seller chịu trách nhiệm
policy:<root_cause_code>
```

**`responsible_parties`:**

| Primary | party |
|---------|-------|
| canceled / unavailable | `platform` / `OLIST_PLATFORM` |
| late_delivery_seller | `seller` / từng seller vi phạm |
| late_delivery_logistics | `logistics_provider` / `LOGISTICS_PROVIDER` |
| valid_split / unsupported | `[]` |

**`confidence`:** deterministic có thể set `1.0` hoặc heuristic; phải ∈ [0, 1].

#### Verifier phải check

- Đủ keys schema README
- Array limits (`MAX_*` trong constants)
- `primary_issue` ∈ PRIMARY_ISSUES
- Secondary đúng thứ tự subset của SECONDARY_ISSUE_ORDER
- Evidence regex + tồn tại (cần order_id/items từ builder context hoặc validate format only nếu chưa có repo trong verifier)
- `related_order_ids` không nằm trong `affected_entities.order_ids` ngoài claimed order

#### Test mục tiêu

```bash
pytest tests/test_policy_ec004.py -q   # Person C viết — dùng tests/fixtures/ec_004.py
```

#### PR checklist C

- [ ] EC_004 → primary `canceled_order_paid`, refund = payment total
- [ ] EC_008 → primary `valid_split_payment`, KHÔNG có `verify_payment_allocation`
- [ ] Verifier bắt được evidence sai format

---

### Person D — Coordinator + Integration + Docs

**Mục tiêu:** Pipeline chạy end-to-end, trace + metadata + architecture.

#### File cần làm

1. **`src/agents/coordinator.py`** — đã wire skeleton; thêm LLM wrapper nếu cần
2. **`src/main.py`** — batch 50 case, error handling
3. **`architecture.md`** — hoàn thiện sơ đồ
4. **`metadata.json`** — điền model thật
5. **`trace.jsonl`** — sinh khi chạy `--all`

**Trace format** (mỗi dòng 1 JSON):

```json
{"case_id":"EC_004","agent":"delivery","action":"analyze","input":{},"output":{},"ts":"2026-08-05T08:00:00+00:00"}
```

**Checkpoint ghép (sau ~2h):**

```bash
python -m src.main --case EC_004
# → output/EC_004.json + dòng trace
```

**Batch nộp bài:**

```bash
python -m src.main --all
# Zip chỉ folder output/
```

#### LLM (tùy chọn, ≤10B)

- Coordinator có thể gọi model cho routing/narrative
- **Không** để LLM tính số — domain/policy phải deterministic
- Model name ghi trong code + `metadata.json`

#### PR checklist D

- [ ] `--case` và `--all` chạy được
- [ ] `trace.jsonl` overwrite mỗi lần chạy batch (không append cũ)
- [ ] `architecture.md` khớp code thực tế

---

## 5. Git workflow

```text
main
 ├── feat/repository          (A) — merge sớm nhất có thể
 ├── feat/delivery-payment    (B) — song song, dùng mock repo
 ├── feat/policy-verifier     (C) — song song, dùng fixture
 └── feat/coordinator-trace   (D) — sau khi A có repo tối thiểu
```

**Conflict-prone files:** `types.py` (cả nhóm review), `coordinator.py` (D only).

**Commit message gợi ý:**

```text
feat(data): implement OlistRepository
feat(domain): delivery and payment analysis
feat(policy): EC_POLICY_V2 engine and verifier
feat(coordinator): wire pipeline and batch runner
```

---

## 6. Timeline đề xuất

| Thời gian | Cả nhóm |
|-----------|---------|
| T+0:00 | Đọc TEAM_GUIDE, clone, pytest contracts |
| T+0:00–2:00 | A/B/C/D code song song |
| T+2:00 | **Checkpoint:** `python -m src.main --case EC_004` pass |
| T+2:00–3:30 | Fix integration, test 6 loại primary (1 case mỗi loại) |
| T+3:30–4:00 | `--all`, zip output, điền metadata + architecture |

**6 case test đại diện:**

| Case | Primary issue |
|------|---------------|
| EC_004 | `canceled_order_paid` |
| EC_012 | `unavailable_order_paid` |
| EC_002 | `late_delivery_seller` |
| EC_003 | `late_delivery_logistics` |
| EC_008 | `valid_split_payment` |
| EC_001 | `unsupported_late_claim` |

---

## 7. Mock để không block nhau

Trước khi A xong repo, B/C test bằng dict giả:

```python
MOCK_ORDER = {
    "order_id": "5d9c5817e278892b7498d90bfa28ade8",
    "order_status": "canceled",
    "order_delivered_customer_date": "",
    "order_estimated_delivery_date": "",
    "order_delivered_carrier_date": "",
    "customer_id": "...",
}
```

C có thể viết `tests/test_policy_ec004.py` với expected từ `tests/fixtures/ec_004.py` ngay từ đầu.

---

## 8. Nộp bài

1. Commit toàn bộ source lên repo nhóm
2. Chạy `python -m src.main --all`
3. Zip **chỉ** `output/` (50 file `EC_001.json` … `EC_050.json`)
4. Mỗi người điền `individual_5SoCuoiMHV_HoVaTen.md`

---

## 9. Liên hệ khi bị block

| Blocker | Hỏi ai |
|---------|--------|
| Repository chưa xong | A ưu tiên merge trước |
| Cần thêm field trong output | PR `types.py`, ping cả nhóm |
| Verifier fail không rõ | C + D debug cùng |
| Integration lỗi | D lead, A/B/C join 15 phút |

**Standup nhanh mỗi 45 phút:** case nào pass, case nào fail, ai block.
