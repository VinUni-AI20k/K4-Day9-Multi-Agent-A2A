# Kiến trúc hệ thống giải quyết tranh chấp thương mại điện tử

## Luồng xử lý

```mermaid
flowchart TD
    I[input/EC_XXX.json] --> D[DataStore: OrderBundle]
    D --> C[Coordinator Agent]
    C --> CU[Customer Agent]
    C --> OP[Order/Product Agent]
    C --> PA[Payment Agent]
    C --> DE[Delivery Agent]
    CU -->|Handoff| P[Policy Agent]
    OP -->|Handoff| P
    PA -->|Handoff| P
    DE -->|Handoff| P
    P -->|PolicyDecision + Handoff| V[Verifier G1-G9]
    V -->|PASS| O[output/EC_XXX.json]
    V -->|FAIL, tối đa 2 vòng| R[Repair]
    R --> V
```

Coordinator fan-out bốn domain agent bằng `ThreadPoolExecutor`. Mỗi worker chỉ đọc `OrderBundle`, trả model contract và một handoff có evidence phù hợp domain. Policy áp dụng rule deterministic trước; Qwen chỉ viết rationale hoặc báo mâu thuẫn. Verifier tính lại các quan hệ quan trọng từ bundle trước khi output được ghi.

## Vai trò

| Agent | Trách nhiệm |
| --- | --- |
| Coordinator | Nhận case, giao bốn nhiệm vụ, gom handoff |
| Customer | Customer unique ID, lịch sử order và repeat customer |
| Order/Product | Item, seller, product, category và count thật |
| Payment | Tổng item/freight/payment, difference và reconciled |
| Delivery | Delivery variance và handoff variance theo seller |
| Policy | Primary/secondary issue, cause, party, refund và action |
| Verifier | Schema, enum, limit, evidence, rounding, null và cross-field |

## Quyền truy cập dữ liệu

| Agent | Dữ liệu trực tiếp |
| --- | --- |
| Coordinator | `case_id`, `claimed_order_id`, `OrderBundle` |
| Customer | Order/customer history trong bundle |
| Order/Product | Order items và product categories trong bundle |
| Payment | Items và payments trong bundle |
| Delivery | Order timestamps và item shipping limits trong bundle |
| Policy | Chỉ facts/handoffs, không đọc CSV |
| Verifier | Final output và bundle để re-lookup evidence |

## Tính deterministic và LLM

Toàn bộ số tiền, timestamp variance, count, policy cascade và validation do Python xử lý. Model `Qwen/Qwen2.5-7B-Instruct` được gọi tùy chọn qua Hugging Face để tạo rationale và phát hiện conflict. Lỗi provider chỉ được ghi trace, không làm thay đổi confidence hay quyết định rule-based.
