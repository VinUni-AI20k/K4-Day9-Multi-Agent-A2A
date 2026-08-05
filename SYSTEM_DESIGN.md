# SYSTEM DESIGN — K4 Day 9: Multi-Agent E-commerce Dispute Resolution

> **Cohort:** K4 · **Repo:** `K4-3HQN-Multi-Agent-A2A` · **Policy:** `EC_POLICY_V2`
> **Stack:** Python 3.11 + LangGraph + LLM ≤10B (hybrid: code tính toán, LLM reasoning)
> **Nhóm:** 4 thành viên · 4 seat song song, **không seat nào block seat nào**

---

## MỤC LỤC

1. [Nguyên tắc thiết kế](#1-nguyên-tắc-thiết-kế)
2. [Kiến trúc tổng thể](#2-kiến-trúc-tổng-thể)
3. [Cấu trúc repo & quyền sở hữu file](#3-cấu-trúc-repo--quyền-sở-hữu-file)
4. [Contract layer — trái tim của việc làm song song](#4-contract-layer--trái-tim-của-việc-làm-song-song)
5. [Đặc tả từng agent](#5-đặc-tả-từng-agent)
6. [Policy engine EC_POLICY_V2](#6-policy-engine-ec_policy_v2)
7. [Verifier & hard gates](#7-verifier--hard-gates)
8. [Trace & metadata](#8-trace--metadata)
9. [Phân chia công việc 4 thành viên](#9-phân-chia-công-việc-4-thành-viên)
10. [Timeline 240 phút](#10-timeline-240-phút)
11. [Edge case đã xác minh trên dữ liệu thật](#11-edge-case-đã-xác-minh-trên-dữ-liệu-thật)
12. [Câu hỏi mở cần chốt với BTC](#12-câu-hỏi-mở-cần-chốt-với-btc)
13. [Rủi ro & phương án dự phòng](#13-rủi-ro--phương-án-dự-phòng)

---

## 1. Nguyên tắc thiết kế

| # | Nguyên tắc | Hệ quả kỹ thuật |
|---|---|---|
| P1 | **Contract-first** | `contracts.py` được freeze ở phút thứ 30. Sau đó không ai sửa nó một mình. Mọi seat code ngược lại contract, không code ngược lại code của người khác. |
| P2 | **Fixture-driven** | Mỗi seat test bằng file JSON fixture tự sinh, **không cần chờ code của seat khác chạy được**. Đây là lý do 4 người làm được song song. |
| P3 | **Hybrid determinism** | Mọi con số (tiền, giờ, count) do **code Python** tính. LLM chỉ làm reasoning/diễn giải/quyết định phân loại. LLM **không bao giờ** được phép tự tính toán số học ra output. |
| P4 | **Grounding tuyệt đối** | Không có evidence ID dựng được từ CSV ⇒ không được kết luận. Thà ghi `null` còn hơn bịa fact. |
| P5 | **Sửa nguyên nhân, không sửa tay** | Case sai ⇒ sửa agent/prompt/rule rồi chạy lại case đó. Cấm sửa JSON output bằng tay. |
| P6 | **Disjoint file ownership** | Không có 2 người cùng ghi vào 1 file. Merge conflict = 0. |

---

## 2. Kiến trúc tổng thể

### 2.1 Sơ đồ luồng

```
                          input/EC_XXX.json
                                  │
                                  ▼
                    ┌─────────────────────────┐
                    │   COORDINATOR AGENT     │  ← đọc claimed_order_id
                    │   (LangGraph entry)     │    tạo Ticket, phát Handoff
                    └────────────┬────────────┘
                                 │
                     ┌───────────┴───────────┐
                     │   DATASTORE (pure)    │  ← join 9 CSV, trả OrderBundle
                     │   không LLM, cached   │    (deterministic, 1 lần/case)
                     └───────────┬───────────┘
                                 │  OrderBundle
        ┌────────────┬───────────┼───────────┬────────────┐
        │            │           │           │            │
        ▼            ▼           ▼           ▼            │
  ┌──────────┐ ┌──────────┐ ┌─────────┐ ┌──────────┐     │  4 agent chạy
  │ CUSTOMER │ │  ORDER   │ │ PAYMENT │ │ DELIVERY │     │  SONG SONG
  │  AGENT   │ │ &PRODUCT │ │  AGENT  │ │  AGENT   │     │  (fan-out)
  └────┬─────┘ └────┬─────┘ └────┬────┘ └────┬─────┘     │
       │            │            │           │            │
       │ Customer   │ OrderFacts │ Payment   │ Delivery   │
       │ Context    │            │ Recon     │ Analysis   │
       └────────────┴──────┬─────┴───────────┘            │
                           │  4× Handoff envelope         │
                           ▼                              │
                  ┌─────────────────┐                     │
                  │  POLICY AGENT   │  ← EC_POLICY_V2     │
                  │  (rule engine   │    quyết định:      │
                  │   + LLM giải    │    issue, party,    │
                  │   thích)        │    refund, action   │
                  └────────┬────────┘                     │
                           │  PolicyDecision              │
                           ▼                              │
                  ┌─────────────────┐                     │
                  │ VERIFIER AGENT  │  ← schema, limit,   │
                  │                 │    evidence tồn tại │
                  │  pass? ──no──►  │    null, rounding   │
                  │    │            │                     │
                  │    │  ◄─ repair loop (max 2 vòng) ────┘
                  │   yes           │
                  └────────┬────────┘
                           ▼
                  output/EC_XXX.json  +  logging/trace.jsonl
```

### 2.2 Ma trận quyền truy cập dữ liệu (data access matrix)

Nguyên tắc **least privilege**: mỗi agent chỉ thấy phần bundle nó cần. Ngăn agent "đoán mò" từ dữ liệu ngoài phạm vi.

| Agent | orders | customers | order_items | payments | products | sellers | category_translation | reviews |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| Coordinator | R (chỉ tồn tại/không) | – | – | – | – | – | – | – |
| Customer | R (order_id, customer_id) | **R** | – | – | – | – | – | – |
| Order & Product | **R** | – | **R** | – | **R** | R | **R** | – |
| Payment | R (status) | – | R (price, freight) | **R** | – | – | – | – |
| Delivery | **R** | – | R (shipping_limit, seller_id) | – | – | R | – | – |
| Policy | ❌ không truy cập CSV — chỉ nhận Handoff | | | | | | | |
| Verifier | R (chỉ để check evidence ID tồn tại) | R | R | R | R | R | – | – |

> `reviews` **không** được dùng: policy V2 không tham chiếu review score, đưa vào chỉ tạo nhiễu cho LLM.
> `geolocation` **không** được dùng: 60MB, không có rule nào cần.

### 2.3 Vì sao kiến trúc này chạy song song được

Ba tầng tách biệt hoàn toàn:

```
Tầng 1: DATA        (M1)       →  OrderBundle          [pure, không LLM]
Tầng 2: DOMAIN      (M2, M3)   →  4 block sự kiện      [code tính + LLM diễn giải]
Tầng 3: DECISION    (M4)       →  PolicyDecision       [pure rule + LLM giải thích]
Tầng 4: CONTROL     (M1, M2)   →  graph + verify + IO  [orchestration]
```

M4 (Policy) là **hàm thuần** nhận 4 dataclass ⇒ test 100% bằng fixture bịa, không cần CSV, không cần agent nào chạy.
M1 (Orchestration) build graph với **stub agent** trả fixture ⇒ không cần M2/M3/M4 xong.
M2/M3 nhận `OrderBundle` từ **fixture bundle** ⇒ không cần `datastore.py` chạy được.

---

## 3. Cấu trúc repo & quyền sở hữu file

```
K4-3HQN-Multi-Agent-A2A/
│
├── data/                                   # 9 CSV Olist (read-only, đã có)
├── input/                                  # 50 EC_XXX.json (BTC công bố CP1)
├── output/                                 # 50 JSON nộp bài
├── logging/
│   ├── trace.jsonl                         # ghi mới mỗi lần chạy (không append)
│   └── metadata.json
│
├── src/
│   ├── contracts.py          🔒 CHUNG      # FREEZE ở T+30. Sửa = cả nhóm duyệt
│   ├── config.py             🅜1
│   ├── datastore.py          🅜1
│   ├── llm.py                🅜1
│   ├── trace.py              🅜1
│   │
│   ├── agents/
│   │   ├── base.py           🅜1   # BaseAgent, retry, JSON-mode parse
│   │   ├── customer.py       🅜2
│   │   ├── order_product.py  🅜2
│   │   ├── payment.py        🅜3
│   │   ├── delivery.py       🅜3
│   │   ├── policy.py         🅜4
│   │   └── verifier.py       🅜2
│   │
│   ├── policy/
│   │   ├── rules.py          🅜4   # decision table thuần Python
│   │   └── EC_POLICY_V2.md   🅜4   # policy text đưa vào prompt LLM
│   │
│   ├── graph.py              🅜1     # LangGraph StateGraph
│   └── main.py               🅜1     # CLI: --case / --all / --resume
│
├── prompts/
│   ├── customer.md           🅜2    order_product.md  🅜2
│   ├── payment.md            🅜3    delivery.md       🅜3
│   └── policy.md             🅜4    verifier.md       🅜2
│
├── tests/
│   ├── fixtures/
│   │   ├── bundles/          🅜1   # 12 OrderBundle mẫu (JSON)
│   │   ├── facts/            🅜4   # 20 bộ 4-block bịa cho policy
│   │   └── golden/           🅜2   # output kỳ vọng
│   ├── test_datastore.py     🅜1    test_customer.py 🅜2  test_order.py    🅜2
│   ├── test_payment.py       🅜3    test_delivery.py 🅜3  test_policy.py   🅜4
│   └── test_verifier.py      🅜2    test_e2e.py      🅜2
│
├── tools/
│   ├── make_fixtures.py      🅜1   # sinh fixture từ CSV thật
│   ├── validate_output.py    🅜2   # validator 50 JSON độc lập
│   └── package.py            🅜1   # zip output/
│
├── architecture.md           🅜3   # trích từ §2 + §5 file này
├── SYSTEM_DESIGN.md          📄 (file này)
├── individual_*.md           👤 mỗi người 1 file riêng
├── requirements.txt          🅜1
├── .env.example              🅜1
└── .gitignore                🅜1
```

**Quy tắc git:** mỗi người một branch `m1-platform` · `m2-evidence-verify` · `m3-math` · `m4-policy`, merge vào `main` bằng PR. Vì file disjoint nên PR gần như không bao giờ conflict.

---

## 4. Contract layer — trái tim của việc làm song song

File `src/contracts.py`. **Đây là file duy nhất cả 4 người cùng đọc.** Chốt xong ở T+30 thì đóng băng.

### 4.1 Dữ liệu thô — OrderBundle (M1 sản xuất)

```python
from pydantic import BaseModel
from typing import Optional

class ItemRow(BaseModel):
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_date: str          # "YYYY-MM-DD HH:MM:SS"
    price: float
    freight_value: float

class PaymentRow(BaseModel):
    order_id: str
    payment_sequential: int
    payment_type: str
    payment_installments: int
    payment_value: float

class OrderRow(BaseModel):
    order_id: str
    customer_id: str
    order_status: str
    order_purchase_timestamp: Optional[str]
    order_approved_at: Optional[str]
    order_delivered_carrier_date: Optional[str]
    order_delivered_customer_date: Optional[str]
    order_estimated_delivery_date: Optional[str]

class OrderBundle(BaseModel):
    """Toàn bộ dữ liệu 1 case, đã join sẵn. KHÔNG có logic nghiệp vụ."""
    order_id: str
    found: bool                          # order_id có trong CSV không
    order: Optional[OrderRow]
    customer_id: Optional[str]
    customer_unique_id: Optional[str]
    items: list[ItemRow]                 # sort theo order_item_id ASC
    payments: list[PaymentRow]           # sort theo payment_sequential ASC
    product_categories: dict[str, Optional[str]]   # product_id -> category_name
    sibling_order_ids: list[str]         # order khác của cùng customer_unique_id,
                                         # ĐÃ LOẠI order_id hiện tại,
                                         # sort theo order_purchase_timestamp ASC
```

### 4.2 Đầu ra của 4 domain agent

```python
class CustomerContext(BaseModel):
    customer_unique_id: Optional[str]
    related_order_ids: list[str]              # ≤5
    is_repeat_customer: bool

class OrderFacts(BaseModel):
    order_status: Optional[str]
    item_ids: list[str]                       # "<order_id>:<order_item_id>", ≤5
    seller_ids: list[str]                     # unique, giữ thứ tự xuất hiện, ≤3
    product_ids: list[str]                    # unique, giữ thứ tự, ≤5
    category_names: list[str]                 # unique, giữ thứ tự, ≤5
    item_count: int                           # SỐ THẬT (trước khi cắt ≤5)
    seller_count: int                         # SỐ THẬT
    category_count: int                       # SỐ THẬT
    item_total_brl: Optional[float]           # None nếu không có item row
    freight_total_brl: Optional[float]

class SellerHandoff(BaseModel):
    seller_id: str
    shipping_limit_at: Optional[str]
    handoff_variance_hours: Optional[float]
    late_handoff: bool

class DeliveryAnalysis(BaseModel):
    delivered_at: Optional[str]
    estimated_delivery_at: Optional[str]
    carrier_handoff_at: Optional[str]
    delivery_variance_hours: Optional[float]
    seller_handoff_analysis: list[SellerHandoff]
    late_handoff_seller_ids: list[str]
    is_late_delivery: bool                    # cờ cho Policy

class PaymentReconciliation(BaseModel):
    currency: str = "BRL"
    item_total_brl: Optional[float]
    freight_total_brl: Optional[float]
    expected_total_brl: Optional[float]
    payment_total_brl: float
    difference_brl: Optional[float]
    reconciled: Optional[bool]
    payment_types: list[str]                  # unique, giữ thứ tự xuất hiện
    payment_ids: list[str]                    # "<order_id>:<seq>", ≤5
    payment_row_count: int                    # SỐ THẬT
```

> ⚠️ **`*_count` là số THẬT, không phải `len(list)`** — vì list đã bị cắt xuống ≤5/≤3.
> Policy Agent xét secondary issue dựa trên `*_count`, nếu dùng `len()` sẽ sai với order >5 item.

### 4.3 Handoff envelope (bắt buộc theo yêu cầu lab)

```python
class Handoff(BaseModel):
    ticket_id: str                       # = case_id
    from_agent: str
    to_agent: str
    question: str                        # câu hỏi agent này được giao
    facts: dict                          # payload = 1 trong 4 contract §4.2
    evidence_ids: list[str]              # ID nguồn agent này chứng minh được
    missing_or_conflicting: list[str]    # fact thiếu/mâu thuẫn
    next_suggestion: str                 # gợi ý cho agent nhận
```

Ví dụ thật:

```json
{
  "ticket_id": "EC_007",
  "from_agent": "delivery_agent",
  "to_agent": "policy_agent",
  "question": "Đơn có giao trễ không, và seller nào bàn giao muộn?",
  "facts": {
    "delivery_variance_hours": 87.39,
    "is_late_delivery": true,
    "late_handoff_seller_ids": ["4a3ca9315b744ce9f8e9374361493884"]
  },
  "evidence_ids": ["order:e481f...", "seller:4a3ca..."],
  "missing_or_conflicting": [],
  "next_suggestion": "Áp late_delivery_seller; refund = tổng freight; thêm review_seller_handoff"
}
```

### 4.4 Quyết định của Policy Agent

```python
class RankedCause(BaseModel):
    cause_code: str
    rank: int

class ResponsibleParty(BaseModel):
    party_type: str      # platform | seller | logistics_provider
    party_id: str

class PolicyDecision(BaseModel):
    primary_issue: str
    secondary_issues: list[str]
    case_status: str                 # action_required | no_action
    confidence: float                # [0,1]
    ranked_causes: list[RankedCause]         # ≤3
    responsible_parties: list[ResponsibleParty]  # ≤3
    recommended_refund_brl: float
    resolution_actions: list[str]            # ≤5
    rationale: str                           # LLM viết, KHÔNG vào output JSON
```

### 4.5 State của LangGraph

```python
class CaseState(TypedDict):
    case_id: str
    input_payload: dict
    bundle: OrderBundle
    customer: CustomerContext
    order_facts: OrderFacts
    payment: PaymentReconciliation
    delivery: DeliveryAnalysis
    decision: PolicyDecision
    handoffs: list[Handoff]
    verifier_errors: list[str]
    repair_round: int
    final_output: dict
```

---

## 5. Đặc tả từng agent

### 5.1 Coordinator Agent — `graph.py` (M1)

| | |
|---|---|
| **Input** | `input/EC_XXX.json` |
| **Việc** | Parse `claimed_order_id` → gọi `datastore.get_bundle()` → fan-out 4 domain agent song song → gom Handoff → gọi Policy → gọi Verifier → ghi file |
| **Output** | `output/EC_XXX.json` |
| **LLM?** | Có (1 call nhẹ): đọc `customer_request.message` + `investigation_scope`, sinh 4 câu `question` cho 4 handoff. Không được ảnh hưởng số liệu. |
| **Fail path** | `bundle.found == False` → route thẳng tới Verifier với output "empty skeleton" (mọi array rỗng, mọi số `null`) |

### 5.2 Customer Agent — `agents/customer.py` (M2)

```
Input : bundle.customer_id, bundle.customer_unique_id, bundle.sibling_order_ids
Việc  : 1. customer_unique_id ← từ customers.csv (KHÔNG dùng customer_id)
        2. related_order_ids ← sibling_order_ids[:5]  (đã loại order hiện tại)
        3. is_repeat_customer ← len(sibling_order_ids) >= 1
LLM   : xác nhận scope.include_customer_history; nếu false vẫn trả
        customer_unique_id nhưng related_order_ids = []
Output: CustomerContext
Evidence: (không sinh evidence ID — order lịch sử KHÔNG được vào evidence)
```

> 🚨 **Bẫy chết người:** order lịch sử **chỉ** nằm ở `customer_context.related_order_ids`.
> Tuyệt đối **không** đưa vào `affected_entities.order_ids` và **không** tạo `order:<sibling_id>` evidence.

### 5.3 Order & Product Agent — `agents/order_product.py` (M2)

```
Input : bundle.order, bundle.items, bundle.product_categories
Việc  : item_ids       = [f"{oid}:{it.order_item_id}" for it in items][:5]
        seller_ids     = unique(it.seller_id, giữ thứ tự)[:3]
        product_ids    = unique(it.product_id, giữ thứ tự)[:5]
        category_names = unique(map product→category, bỏ None, giữ thứ tự)[:5]
        item_total_brl    = round(sum(price), 2)      | None nếu items == []
        freight_total_brl = round(sum(freight), 2)    | None nếu items == []
        item_count/seller_count/category_count = SỐ THẬT
LLM   : diễn giải bối cảnh sản phẩm; xác nhận scope.include_product_context
Output: OrderFacts
Evidence: order:<oid> + item:<oid>:<n> cho mọi item (≤5)
```

### 5.4 Payment Agent — `agents/payment.py` (M3)

```
Input : bundle.payments, bundle.items
Việc  : payment_total_brl  = round(sum(payment_value), 2)
        item_total_brl     = round(sum(price), 2)    | None nếu no item
        freight_total_brl  = round(sum(freight), 2)  | None nếu no item
        expected_total_brl = round(item+freight, 2)  | None nếu no item
        difference_brl     = round(payment_total - expected_total, 2) | None
        reconciled         = abs(difference_brl) <= 0.10             | None
        payment_types      = unique(payment_type, giữ thứ tự seq ASC)
        payment_ids        = [f"{oid}:{p.payment_sequential}"][:5]
        payment_row_count  = len(payments)   ← SỐ THẬT
LLM   : giải thích split payment cho phần rationale
Output: PaymentReconciliation
Evidence: payment:<oid>:<seq> cho mọi payment (≤5)
```

**Rounding contract (bắt buộc thống nhất):** cộng ở `float` gốc → `round(x, 2)` **một lần duy nhất ở bước cuối**. Không round từng phần tử rồi mới cộng — sai lệch tích lũy sẽ phá ngưỡng 0.10 BRL.

### 5.5 Delivery Agent — `agents/delivery.py` (M3)

```
Input : bundle.order, bundle.items
Việc  :
  delivered_at          = order_delivered_customer_date
  estimated_delivery_at = order_estimated_delivery_date
  carrier_handoff_at    = order_delivered_carrier_date

  delivery_variance_hours =
      round((delivered_at - estimated_delivery_at).total_seconds()/3600, 2)
      → None nếu một trong hai null

  is_late_delivery = (delivery_variance_hours is not None
                      and delivery_variance_hours > 0)

  # Per-seller: dùng shipping_limit_date SỚM NHẤT của từng seller
  for sid in unique_sellers_in_order_appearance:
      limit = min(it.shipping_limit_date for it in items if it.seller_id == sid)
      hv    = round((carrier_handoff_at - limit).total_seconds()/3600, 2)
              → None nếu carrier_handoff_at null
      late  = (hv is not None and hv > 0)
      seller_handoff_analysis.append(SellerHandoff(sid, limit, hv, late))

  late_handoff_seller_ids = [s.seller_id for s in analysis if s.late_handoff]

  # KHÔNG có item row → seller_handoff_analysis = [], late_handoff_seller_ids = []
LLM   : xác nhận phân định trách nhiệm seller vs carrier
Output: DeliveryAnalysis
Evidence: seller:<sid> cho các seller trễ
```

> 📌 `seller_handoff_analysis` giữ **toàn bộ** seller của order (không cắt ≤3), vì đây là mảng phân tích chứ không phải `affected_entities`. `late_handoff_seller_ids` cũng vậy — chỉ `affected_entities.seller_ids` mới bị giới hạn 3.

### 5.6 Policy Agent — `agents/policy.py` + `policy/rules.py` (M4)

Kiến trúc 2 lớp:

```
rules.py  : decide(order_facts, payment, delivery, customer) -> PolicyDecision
            ↑ HÀM THUẦN, deterministic, 0 LLM, unit-test 100%

policy.py : gọi rules.decide() → lấy kết quả
            → gửi LLM: "đây là fact, đây là quyết định của rule engine,
               hãy (a) viết rationale, (b) chấm confidence,
               (c) báo nếu thấy mâu thuẫn"
            → LLM KHÔNG được đổi primary_issue/refund/actions
            → nếu LLM báo mâu thuẫn: ghi vào missing_or_conflicting,
               hạ confidence, KHÔNG đổi quyết định
```

Chi tiết rule ở §6.

### 5.7 Verifier Agent — `agents/verifier.py` (M2)

Chi tiết ở §7.

---

## 6. Policy engine EC_POLICY_V2

### 6.1 Primary issue — decision cascade (thứ tự ưu tiên, dừng ở match đầu tiên)

```python
def decide_primary(o: OrderFacts, p: PaymentReconciliation, d: DeliveryAnalysis):

    # ── Bậc 1 ────────────────────────────────────────────────────────
    if o.order_status == "canceled" and p.payment_total_brl > 0:
        return ("canceled_order_paid",
                "ORDER_CANCELED_AFTER_PAYMENT",
                [("platform", "OLIST_PLATFORM")],
                p.payment_total_brl,
                "issue_full_refund")

    # ── Bậc 2 ────────────────────────────────────────────────────────
    if o.order_status == "unavailable" and p.payment_total_brl > 0:
        return ("unavailable_order_paid",
                "ORDER_UNAVAILABLE_AFTER_PAYMENT",
                [("platform", "OLIST_PLATFORM")],
                p.payment_total_brl,
                "issue_full_refund")

    # ── Bậc 3 ────────────────────────────────────────────────────────
    if d.is_late_delivery and d.late_handoff_seller_ids:
        return ("late_delivery_seller",
                "SELLER_HANDOFF_AFTER_LIMIT",
                [("seller", sid) for sid in d.late_handoff_seller_ids],
                o.freight_total_brl or 0.0,
                "refund_freight")

    # ── Bậc 4 ────────────────────────────────────────────────────────
    if d.is_late_delivery and not d.late_handoff_seller_ids:
        return ("late_delivery_logistics",
                "CARRIER_DELIVERED_AFTER_ESTIMATE",
                [("logistics_provider", "LOGISTICS_PROVIDER")],
                o.freight_total_brl or 0.0,
                "refund_freight")

    # ── Bậc 5 ────────────────────────────────────────────────────────
    if p.payment_row_count >= 2 and p.reconciled is True:
        return ("valid_split_payment",
                "MULTIPLE_PAYMENTS_RECONCILED",
                [], 0.0,
                "explain_valid_split_payment")

    # ── Bậc 6 (fallback) ─────────────────────────────────────────────
    return ("unsupported_late_claim",
            "DELIVERY_WITHIN_ESTIMATE",
            [], 0.0,
            "reject_late_refund")
```

### 6.2 Bảng tra cứu

| Bậc | primary_issue | Điều kiện | party_type / party_id | Refund | Action chính | Root cause |
|:-:|---|---|---|---|---|---|
| 1 | `canceled_order_paid` | status=canceled ∧ Σpay>0 | `platform` / `OLIST_PLATFORM` | Σ payment | `issue_full_refund` | `ORDER_CANCELED_AFTER_PAYMENT` |
| 2 | `unavailable_order_paid` | status=unavailable ∧ Σpay>0 | `platform` / `OLIST_PLATFORM` | Σ payment | `issue_full_refund` | `ORDER_UNAVAILABLE_AFTER_PAYMENT` |
| 3 | `late_delivery_seller` | trễ ∧ ∃ seller handoff muộn | `seller` / mỗi seller vi phạm | Σ freight | `refund_freight` | `SELLER_HANDOFF_AFTER_LIMIT` |
| 4 | `late_delivery_logistics` | trễ ∧ ∄ seller muộn | `logistics_provider` / `LOGISTICS_PROVIDER` | Σ freight | `refund_freight` | `CARRIER_DELIVERED_AFTER_ESTIMATE` |
| 5 | `valid_split_payment` | ≥2 payment ∧ reconciled | – | 0 | `explain_valid_split_payment` | `MULTIPLE_PAYMENTS_RECONCILED` |
| 6 | `unsupported_late_claim` | không trễ ∧ khớp | – | 0 | `reject_late_refund` | `DELIVERY_WITHIN_ESTIMATE` |

### 6.3 Secondary issues — thứ tự CỐ ĐỊNH

```python
secondary = []
if o.item_count      >= 2: secondary.append("multi_item_order")
if o.seller_count    >= 2: secondary.append("multi_seller_order")
if p.payment_row_count >= 2: secondary.append("split_payment")
if c.is_repeat_customer:   secondary.append("repeat_customer")
if o.category_count  >= 2: secondary.append("multiple_categories")
```

Không sort lại, không dedupe, không đảo thứ tự.

### 6.4 Resolution actions — thứ tự CỐ ĐỊNH, cắt ≤5

```python
actions = [main_action]                      # từ §6.1

if primary == "late_delivery_seller":
    actions.append("review_seller_handoff")
elif primary == "late_delivery_logistics":
    actions.append("review_carrier_delay")

if recommended_refund_brl > 0:
    actions.append("verify_refund_completion")

if "multi_seller_order" in secondary:
    actions.append("coordinate_multi_seller_case")

if "split_payment" in secondary and primary != "valid_split_payment":
    actions.append("verify_payment_allocation")   # ← điều kiện loại trừ trong README

actions = actions[:5]
```

### 6.5 case_status & confidence

```python
case_status = "action_required" if recommended_refund_brl > 0 else "no_action"
```

**Confidence — công thức deterministic (không để LLM tự chấm số):**

```python
confidence = 1.00
if not bundle.found:                          confidence  = 0.10
if o.item_count == 0:                         confidence -= 0.15
if d.delivery_variance_hours is None
   and primary.startswith("late_"):           confidence -= 0.20
if p.reconciled is False:                     confidence -= 0.10
if d.carrier_handoff_at is None
   and primary == "late_delivery_seller":     confidence -= 0.15
if abs(d.delivery_variance_hours or 99) < 1:  confidence -= 0.05   # sát ngưỡng
if llm_flagged_conflict:                      confidence -= 0.10
confidence = round(max(0.05, min(1.0, confidence)), 2)
```

### 6.6 Evidence ID — quy tắc dựng

```python
evidence = []
evidence.append(f"order:{order_id}")                          # luôn có (nếu found)
evidence += [f"item:{order_id}:{it.order_item_id}" for it in items[:5]]
evidence += [f"payment:{order_id}:{p.payment_sequential}" for p in payments[:5]]
evidence += [f"seller:{sid}" for sid in responsible_seller_ids]   # CHỈ seller chịu trách nhiệm
evidence.append(f"policy:{root_cause_code}")
evidence = dedupe_keep_order(evidence)[:20]
```

Format hợp lệ **duy nhất**:

| Loại | Format | Ví dụ |
|---|---|---|
| Order | `order:<order_id>` | `order:e481f51cbdc54678b7cc49136f2d6af7` |
| Item | `item:<order_id>:<order_item_id>` | `item:e481f...:1` |
| Payment | `payment:<order_id>:<payment_sequential>` | `payment:e481f...:1` |
| Seller | `seller:<seller_id>` | `seller:3442f8959a84dea7ee197c632cb2df15` |
| Policy | `policy:<ROOT_CAUSE_CODE>` | `policy:SELLER_HANDOFF_AFTER_LIMIT` |

> ❌ Không có `customer:`, `product:`, `tracking:`, `refund:`. Sai format = false positive = mất điểm.
> ❌ Không tạo evidence cho seller **không** chịu trách nhiệm.

### 6.7 Null handling khi order không có item row (775 order thực tế)

| Field | Giá trị |
|---|---|
| `payment_reconciliation.item_total_brl` | `null` |
| `payment_reconciliation.freight_total_brl` | `null` |
| `payment_reconciliation.expected_total_brl` | `null` |
| `payment_reconciliation.difference_brl` | `null` |
| `payment_reconciliation.reconciled` | `null` |
| `payment_reconciliation.payment_total_brl` | vẫn tính bình thường |
| `affected_entities.item_ids` | `[]` |
| `affected_entities.seller_ids` | `[]` |
| `product_context.product_ids` | `[]` |
| `product_context.category_names` | `[]` |
| `delivery_analysis.seller_handoff_analysis` | `[]` |
| `delivery_analysis.late_handoff_seller_ids` | `[]` |
| `financial_resolution.recommended_refund_brl` | `0.0` nếu rule cần freight (freight = null) |

---

## 7. Verifier & hard gates

Verifier chạy **9 gate**. Gate fail → trả lỗi về Coordinator → repair loop (tối đa 2 vòng) → vẫn fail thì ghi output an toàn (empty skeleton) + log ERROR.

| # | Gate | Kiểm tra |
|---|---|---|
| G1 | **Schema** | Pydantic parse đúng 10 block; không thừa/thiếu key; `case_id` khớp tên file |
| G2 | **Enum** | `primary_issue` ∈ 6 giá trị · `secondary_issues` ⊆ 5 giá trị · `case_status` ∈ 2 · `cause_code` ∈ 6 · `party_type` ∈ 3 · `action` ∈ 9 |
| G3 | **Array limit** | order≤5, item≤5, seller≤3, payment≤5, related≤5, product≤5, category≤5, cause≤3, party≤3, evidence≤20, action≤5 |
| G4 | **Evidence tồn tại** | Mọi evidence ID **re-lookup ngược vào CSV**. `item:X:3` phải thật sự có row `(X, 3)` trong order_items. |
| G5 | **Evidence format** | Regex khớp 1 trong 5 pattern §6.6 |
| G6 | **Rounding** | Mọi float có ≤2 chữ số thập phân (`round(x,2) == x`) |
| G7 | **Null consistency** | items rỗng ⇒ 5 field ở §6.7 phải là `null`; ngược lại không được `null` |
| G8 | **Cross-field** | `case_status == "action_required"` ⟺ `refund > 0` · `refund` khớp bảng §6.2 · order lịch sử **không** xuất hiện trong `affected_entities.order_ids` · `confidence ∈ [0,1]` |
| G9 | **Ordering** | `secondary_issues` đúng thứ tự §6.3 · `actions` đúng thứ tự §6.4 · `ranked_causes[i].rank == i+1` · timestamp đúng regex `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$` hoặc `null` |

Verifier là **hybrid**: G1–G9 do code kiểm; LLM chỉ được hỏi 1 câu cuối — *"quyết định này có mâu thuẫn với evidence không?"* — và **không** có quyền sửa số.

`tools/validate_output.py` chạy lại toàn bộ G1–G9 trên 50 file như một **second opinion độc lập**, không import code agent.

---

## 8. Trace & metadata

### 8.1 `logging/trace.jsonl` — 1 dòng = 1 sự kiện, **ghi mới mỗi run** (mode `w`)

```json
{"ts":"2026-08-05T13:42:10.221Z","run_id":"run_20260805_134210","case_id":"EC_001","seq":3,"event":"handoff","from_agent":"delivery_agent","to_agent":"policy_agent","question":"Đơn có giao trễ không?","facts":{"delivery_variance_hours":87.39,"is_late_delivery":true},"evidence_ids":["order:e481f...","seller:4a3ca..."],"missing_or_conflicting":[],"next_suggestion":"Áp late_delivery_seller","latency_ms":842,"model":"...","tokens_in":1204,"tokens_out":186}
```

`event` ∈ `case_start` · `datastore_load` · `agent_start` · `agent_end` · `handoff` · `policy_decision` · `verify_pass` · `verify_fail` · `repair` · `case_end` · `error`

Tối thiểu **50 × 8 = 400 dòng**. Nếu ít hơn ⇒ dấu hiệu agent không thực sự handoff.

### 8.2 `logging/metadata.json`

```json
{
  "cohort": "K4",
  "starter_repo": "K4-3HQN-Multi-Agent-A2A",
  "policy_version": "EC_POLICY_V2",
  "framework": "langgraph",
  "framework_version": "0.2.x",
  "runtime": {"language": "python", "version": "3.11", "os": "..."},
  "models": [
    {
      "role": "all_agents",
      "model_name": "<TÊN MODEL CHÍNH XÁC>",
      "parameter_size_b": 7.6,
      "provider": "...",
      "temperature": 0.0,
      "max_tokens": 1024,
      "seed": 42
    }
  ],
  "agents": ["coordinator","customer","order_product","payment","delivery","policy","verifier"],
  "run": {"run_id":"...","started_at":"...","finished_at":"...",
          "cases_total":50,"cases_passed":50,"repair_rounds":0}
}
```

---

## 9. Phân chia công việc 4 thành viên

> 📄 Bản chi tiết từng người (checklist bấm theo được) nằm ở **`WORK_ASSIGNMENT.md`**.
> Mục này chỉ nêu nguyên tắc chia và ma trận kiểm chứng tính song song.

### 9.0 Phase 0 — 30 phút đầu, CẢ NHÓM CÙNG NGỒI (bắt buộc)

Đây là **30 phút duy nhất** cần đồng bộ. Sau đó 4 người tách hẳn.

| Việc | Ai làm | Kết quả |
|---|---|---|
| Đọc README + file này | Cả 4 | Hiểu chung |
| Chốt & freeze `src/contracts.py` | Cả 4 review, **M1 gõ** | `contracts.py` merge vào `main` |
| Chốt 12 fixture bundle mẫu | Cả 4 chọn case, **M1 sinh** | `tests/fixtures/bundles/*.json` |
| Tạo 4 branch + skeleton rỗng | M1 | `m1-platform` … `m4-policy` |
| Chốt bảng ambiguity (§12) | Cả 4 | Ghi vào `policy/EC_POLICY_V2.md` |

12 fixture bundle bắt buộc phủ: ① delivered đúng hạn ② delivered trễ do seller ③ delivered trễ do carrier ④ canceled có payment ⑤ unavailable có payment ⑥ split payment khớp ⑦ split payment lệch >0.10 ⑧ **không có item row** ⑨ multi-seller ⑩ repeat customer ⑪ >5 item (test cắt array) ⑫ order_id không tồn tại.

---

### 9.1 Bốn seat

| Seat | Tên vai | Trọng tâm | Ước lượng |
|---|---|---|---:|
| **M1** | Platform & Runtime | Dữ liệu, hạ tầng LLM/trace, LangGraph, đóng gói | ~150 phút |
| **M2** | Evidence I + Verifier | Customer/Order/Product Agent + Verifier 9 gate | ~135 phút |
| **M3** | Evidence II (số học) | Payment + Delivery Agent + architecture.md | ~130 phút |
| **M4** | Policy Engine | `rules.py`, Policy Agent, ambiguity log, triage | ~130 phút |

**Nguyên tắc đặt seat:**

- **M4 viết policy, M2 viết verifier** → người kiểm không phải người quyết định. Giữ được tính "independent check" mà lab yêu cầu.
- **M3 giữ toàn bộ số học** (tiền + giờ) → một chủ sở hữu duy nhất cho quy ước rounding và parse timestamp, tránh hai người round khác nhau.
- **M1 giữ toàn bộ I/O** (CSV vào, JSON + trace ra) → một chủ sở hữu duy nhất cho định dạng dữ liệu.
- **M2 giữ 2 agent nhẹ nhất** để bù cho gánh nặng Verifier.

---

### 9.2 Ma trận sở hữu file — xác nhận không ai đụng ai

| File / thư mục | M1 | M2 | M3 | M4 |
|---|:-:|:-:|:-:|:-:|
| `src/contracts.py` | 🔒 **freeze T+30** — sửa phải có 3/4 approve | | | |
| `src/config.py`, `datastore.py`, `llm.py`, `trace.py`, `agents/base.py` | ✍️ | 👁 | 👁 | 👁 |
| `src/graph.py`, `src/main.py` | ✍️ | 👁 | 👁 | 👁 |
| `src/agents/customer.py`, `agents/order_product.py` | 👁 | ✍️ | | |
| `src/agents/verifier.py`, `tools/validate_output.py` | 👁 | ✍️ | | |
| `src/agents/payment.py`, `agents/delivery.py` | 👁 | | ✍️ | |
| `src/agents/policy.py`, `src/policy/rules.py`, `src/policy/EC_POLICY_V2.md` | 👁 | 👁 | | ✍️ |
| `prompts/` | ✍️ coordinator | ✍️ customer, order_product, verifier | ✍️ payment, delivery | ✍️ policy |
| `tests/fixtures/bundles/` | ✍️ | 👁 | 👁 | 👁 |
| `tests/fixtures/facts/` | | 👁 | | ✍️ |
| `tests/fixtures/golden/` | | ✍️ | | |
| `tests/test_datastore.py` | ✍️ | | | |
| `tests/test_customer.py`, `test_order.py`, `test_verifier.py`, `test_e2e.py` | | ✍️ | | |
| `tests/test_payment.py`, `test_delivery.py` | | | ✍️ | |
| `tests/test_policy.py` | | | | ✍️ |
| `tools/make_fixtures.py`, `tools/package.py` | ✍️ | | | |
| `architecture.md` | 👁 | | ✍️ | |
| `logging/metadata.json` | ✍️ | | | |
| `individual_*.md` | ✍️ file mình | ✍️ file mình | ✍️ file mình | ✍️ file mình |

✍️ = quyền ghi · 👁 = chỉ đọc/import
**Không ô nào có 2 dấu ✍️.** Merge conflict về lý thuyết = 0.

---

### 9.3 Ma trận phụ thuộc — chứng minh không ai phải chờ ai

| Cần → | M1 | M2 | M3 | M4 |
|---|:-:|:-:|:-:|:-:|
| **M1 cần** | – | ✗ | ✗ | ✗ |
| **M2 cần** | chỉ `contracts.py` + fixture (có ở T+30) | – | ✗ | ✗ |
| **M3 cần** | chỉ `contracts.py` + fixture (có ở T+30) | ✗ | – | ✗ |
| **M4 cần** | chỉ `contracts.py` | ✗ | ✗ | – |

- **M4 độc lập tuyệt đối** — `rules.py` là hàm thuần nhận 4 dataclass, không đọc CSV, không gọi LLM. Có thể code + test xong 100% trước khi ai load được dữ liệu.
- **M2/M3 chỉ cần fixture bundle**, không cần `datastore.py` chạy được.
- **M1 dùng stub agent** (trả fixture cứng) để chạy graph end-to-end từ phút 70, không chờ M2/M3/M4.

Điểm đồng bộ duy nhất: **T+30** (freeze contract) và **T+150** (integration).

---

### 9.4 Definition of Done cho mỗi seat

Một seat xong khi đủ **6 điều**:

1. `pytest tests/<test của mình>.py` pass 100%.
2. Không `import` file của seat khác (ngoại lệ duy nhất: `contracts.py` và `agents/base.py`).
3. Output validate được bằng model Pydantic trong `contracts.py`.
4. Có ≥1 dòng trace emit đúng schema §8.1.
5. Đã push branch + mở PR vào `main`.
6. `individual_*.md` của mình đã viết xong phần 2–6.

---

## 10. Timeline 240 phút

| Thời gian | Phase | M1 · Platform | M2 · Evidence I + Verifier | M3 · Evidence II | M4 · Policy |
|---|---|---|---|---|---|
| **0–30** | 🔴 **Đồng bộ** | Freeze `contracts.py` · sinh 12 fixture · tạo 4 branch · chốt ambiguity §12 | | | |
| **30–70** | 🟢 Song song #1 | `datastore.py` + index | `CustomerAgent` | `PaymentAgent` | `rules.decide()` bậc 1–6 |
| **70–110** | 🟢 Song song #2 | `llm.py` + `trace.py` + `base.py` | `OrderProductAgent` | `DeliveryAgent` + per-seller handoff | secondary + actions + evidence builder |
| **110–150** | 🟢 Song song #3 | `graph.py` + `main.py` + stub agent chạy e2e | Verifier G1–G9 + `validate_output.py` | null matrix 8 tổ hợp + test pass | 20 fact fixture + confidence + `PolicyAgent` |
| **150–170** | 🟡 **Integration** | Merge 4 branch → cắm agent thật thay stub → chạy **1 case mẫu** end-to-end | | | |
| **170–200** | 🟢 Batch | Chạy 50 case · đọc `validate_output.py` · **ai sở hữu agent lỗi thì người đó sửa nguyên nhân** | | | |
| **200–225** | 🟢 Song song #4 | `metadata.json` + `package.py` | `individual_M2.md` + golden fixture | `architecture.md` + `individual_M3.md` | ambiguity log + `individual_M4.md` |
| **225–240** | 🔴 **Chốt** | Validate lần cuối 50 JSON · trace ≥400 dòng · `git ls-files \| grep env` · zip · nộp | | | |

> ⛔ **Gate cứng ở phút 170:** nếu 1 case mẫu chưa qua Verifier, **không được chạy batch 50**. Chạy batch với logic sai chỉ tạo ra 50 file sai.

> 📌 **Quy tắc triage phút 170–200:** `validate_output.py` in mã lỗi có tiền tố gate (`G3_ARRAY_LIMIT_ITEM`, `G7_NULL_MISMATCH`…). Bảng ánh xạ mã lỗi → chủ sở hữu nằm ở `WORK_ASSIGNMENT.md` §6, để không ai phải hỏi "lỗi này của ai".

## 11. Edge case đã xác minh trên dữ liệu thật

Số liệu dưới đây **đã chạy thật** trên `data/` của repo:

| Hiện tượng | Số lượng | Tác động |
|---|---:|---|
| Tổng order | 99,442 | |
| `order_status = delivered` | 96,478 | luồng chính |
| `order_status = shipped` | 1,107 | ⚠️ **chưa giao** → `delivery_variance = null` → rơi bậc 6 |
| `order_status = canceled` | 625 | bậc 1 |
| `order_status = unavailable` | 609 | bậc 2 |
| `invoiced / processing / created / approved` | 622 | ⚠️ chưa giao → rơi bậc 6 |
| **Order không có item row** | **775** | 🔥 toàn bộ null matrix §6.7 |
| Order không có payment row | 1 | `payment_total = 0`, `payment_types = []` |
| `order_delivered_customer_date` null | 2,965 | `delivery_variance = null` |
| `order_delivered_carrier_date` null | 1,783 | `handoff_variance = null` cho mọi seller |
| `order_approved_at` null | 160 | không dùng, bỏ qua |
| **`delivered` nhưng thiếu delivered_customer_date** | **8** | 🔥 bất nhất dữ liệu — không được suy diễn ngày giao |
| `canceled` có payment > 0 | 622 | trong 625 canceled → 3 case refund = 0 |
| `unavailable` có payment > 0 | 609 | 100% |
| `payment_type = not_defined` | 3 row | giữ nguyên chuỗi `"not_defined"` |

**Bẫy CSV:** `product_category_name_translation.csv` có **BOM (`﻿`)** ở đầu → đọc bằng `encoding="utf-8-sig"`, nếu không tên cột đầu sẽ là `﻿product_category_name`. Các CSV còn lại quoting không đồng nhất (cột có/không dấu ngoặc kép) — pandas xử lý được, `csv` module thuần cũng OK.

---

## 12. Câu hỏi mở cần chốt với BTC

Chốt ở phút 0–30. Nếu BTC không trả lời, dùng **mặc định** dưới đây và ghi vào `policy/EC_POLICY_V2.md`.

| # | Câu hỏi | Mặc định đề xuất | Lý do |
|---|---|---|---|
| **Q1** | `category_names` dùng tiếng Bồ Đào Nha (`products.csv`) hay tiếng Anh (bảng translation)? | **Bồ Đào Nha (giá trị gốc)** | README ghi `<category_name>` trùng tên cột `product_category_name`; bảng translation không được nhắc trong phần join key. Viết hàm 1 chỗ để switch nhanh. |
| **Q2** | `late_delivery_seller` refund "tổng freight" = freight cả order hay chỉ của seller vi phạm? | **Freight cả order** | README ghi "Tổng freight", không phân biệt. Cũng nhất quán với bậc 4. |
| **Q3** | Order **chưa giao** (`shipped`/`processing`/`invoiced`) và payment khớp → primary nào? | **`unsupported_late_claim`** | Là fallback cuối; "giao không muộn hơn estimated" đúng theo nghĩa chưa phát sinh trễ đo được. |
| **Q4** | `delivery_variance_hours` khi giao **đúng ngay** estimated (variance = 0) → có tính trễ? | **Không** (`> 0` mới trễ) | "Giao sau estimated date" ⇒ strict greater. |
| **Q5** | `handoff_variance_hours` = 0 → `late_handoff`? | **Không** (`> 0` mới muộn) | Nhất quán với Q4. |
| **Q6** | `verify_refund_completion` áp khi nào? | **Khi `refund > 0`** | Suy luận hợp lý nhất; README chỉ cho thứ tự, không cho điều kiện. |
| **Q7** | `coordinate_multi_seller_case` áp khi nào? | **Khi có `multi_seller_order`** | Tương tự Q6. |
| **Q8** | `payment_types` có dedupe không? | **Có, giữ thứ tự `payment_sequential` ASC** | Ví dụ README `["credit_card","voucher"]` là unique. |
| **Q9** | Order không tồn tại trong CSV → output gì? | **Empty skeleton**, `confidence = 0.1`, `case_status = no_action`, `evidence_ids = []` | P4 — không bịa. |
| **Q10** | `related_order_ids` sort theo gì? | **`order_purchase_timestamp` ASC** | "thứ tự ổn định theo dữ liệu nguồn". |

---

## 13. Rủi ro & phương án dự phòng

| # | Rủi ro | Xác suất | Tác động | Xử lý |
|---|---|:-:|:-:|---|
| **R1** | ⚠️ **GPT-4o mini không công bố parameter size** — không chứng minh được ≤10B | Cao | 🔥 Hard gate → 0 điểm | Dùng model **công bố rõ ≤10B**: `Qwen2.5-7B-Instruct` (7.6B), `Llama-3.1-8B-Instruct` (8.03B), `Ministral-8B` (8B), `Gemma-2-9B-it` (9.24B). Ghi số param chính xác vào `metadata.json`. Nếu vẫn muốn 4o-mini, **hỏi BTC bằng văn bản** và lưu câu trả lời. |
| **R2** | Sửa `contracts.py` sau T+30 | Trung bình | Vỡ song song | Chỉ sửa bằng PR có 3/4 approve; thông báo group chat; version bump comment ở đầu file. |
| **R3** | LLM trả JSON hỏng | Cao | Case fail | `temperature=0`, JSON mode, retry 3 lần, fallback về kết quả rule engine thuần (LLM chỉ làm rationale nên bỏ được). |
| **R4** | LLM tự tính sai số học | Cao | Sai điểm | **Kiến trúc đã chặn**: LLM không bao giờ sản xuất số. Verifier G6/G8 chặn lần hai. |
| **R5** | Race condition khi ghi `trace.jsonl` (4 agent song song) | Trung bình | Trace hỏng | `threading.Lock` trong `TraceWriter`, hoặc queue + 1 writer thread. |
| **R6** | Rate limit provider khi chạy 50 case × 7 agent = 350 call | Trung bình | Chậm/lỗi | `--workers 3`, exponential backoff, `--resume` để chạy tiếp. |
| **R7** | Zip chứa file lạ (`.DS_Store`, `.gitkeep`) | Trung bình | Trừ điểm | `package.py` whitelist đúng regex `EC_0\d{2}\.json`, assert đếm == 50. |
| **R8** | Commit `.env` | Thấp | 🔥 Trừ nặng | `.gitignore` có `.env` từ commit đầu; chạy `git log -p \| grep -i "api_key"` trước khi nộp. |
| **R9** | Integration ở phút 150 phát hiện contract lệch | Trung bình | Mất 30 phút | Mỗi seat chạy `pydantic.validate` trên output của mình từ phút 70, không đợi tới 150. |
| **R10** | Input BTC công bố khác format README | Thấp | Phải sửa parser | Parser đọc `case_id` + `customer_request.claimed_order_id` theo đường dẫn, có `.get()` an toàn, không unpack cứng. |

---

## Phụ lục A — Checklist trước khi nộp

```
[ ] output/ có ĐÚNG 50 file: EC_001.json … EC_050.json
[ ] Mọi file json.load() được, không lỗi encoding
[ ] validate_output.py: 50/50 PASS trên cả 9 gate
[ ] Mọi evidence ID re-lookup được vào CSV
[ ] Không order lịch sử nào trong affected_entities.order_ids
[ ] Mọi float đúng 2 chữ số thập phân
[ ] Order không item → 5 field null đúng §6.7
[ ] logging/trace.jsonl ≥ 400 dòng, run_id duy nhất, không phải file append cũ
[ ] logging/metadata.json đủ cohort/policy/model/param_size/framework/runtime
[ ] architecture.md có sơ đồ + vai trò + quyền truy cập + luồng handoff
[ ] 4 file individual_*.md đã điền đầy đủ, không copy nhau
[ ] Tên model khai báo TRONG SOURCE CODE (config.py) + metadata.json
[ ] .env KHÔNG có trong git (git ls-files | grep env)
[ ] Toàn bộ source đã push lên repo nhóm, giữ nguyên tên repo
[ ] ZIP chỉ chứa output/ — không src/, không .env, không __pycache__, không .venv
```

## Phụ lục B — Giá trị enum hợp lệ (copy vào verifier)

```python
PRIMARY_ISSUES = {"canceled_order_paid","unavailable_order_paid","late_delivery_seller",
                  "late_delivery_logistics","valid_split_payment","unsupported_late_claim"}

SECONDARY_ISSUES = ["multi_item_order","multi_seller_order","split_payment",
                    "repeat_customer","multiple_categories"]      # list = có thứ tự

CASE_STATUS = {"action_required","no_action"}

ROOT_CAUSES = {"SELLER_HANDOFF_AFTER_LIMIT","CARRIER_DELIVERED_AFTER_ESTIMATE",
               "ORDER_CANCELED_AFTER_PAYMENT","ORDER_UNAVAILABLE_AFTER_PAYMENT",
               "MULTIPLE_PAYMENTS_RECONCILED","DELIVERY_WITHIN_ESTIMATE"}

PARTY_TYPES = {"platform","seller","logistics_provider"}

ACTIONS = {"issue_full_refund","refund_freight","explain_valid_split_payment",
           "reject_late_refund","review_seller_handoff","review_carrier_delay",
           "verify_refund_completion","coordinate_multi_seller_case",
           "verify_payment_allocation"}

LIMITS = {"order_ids":5,"item_ids":5,"seller_ids":3,"payment_ids":5,
          "related_order_ids":5,"product_ids":5,"category_names":5,
          "ranked_causes":3,"responsible_parties":3,"evidence_ids":20,
          "resolution_actions":5}
```
