# Kiến trúc hệ thống multi-agent xử lý khiếu nại Olist

## 1. Mục tiêu

Hệ thống điều tra 50 case Olist theo `EC_POLICY_V2`. CSV local là nguồn sự thật
duy nhất. Kết quả phải deterministic, có evidence kiểm chứng được và bị chặn bởi
Verifier trước khi ghi ra `output/`.

## 2. Sơ đồ agent và handoff

```mermaid
flowchart TD
    A[Input Case] --> B[Coordinator Agent]
    B --> C[Customer Agent]
    B --> D[Order and Product Agent]
    B --> E[Payment Agent]
    B --> F[Delivery Agent]
    C --> G[Policy Agent]
    D --> G
    E --> G
    F --> G
    G --> H[Output Builder]
    H --> I[Verifier Agent]
    I -->|Passed| J[Output JSON]
    I -->|Failed| K[Trace Error and Stop]
    B -. one record per case .-> T[trace.jsonl]
```

## 3. Vai trò, contract và quyền dữ liệu

| Thành phần | Input | Output | Quyền đọc |
| --- | --- | --- | --- |
| Coordinator | `InputCase` | Fact bundle, final output | Input và message có cấu trúc |
| Customer Agent | Order ID, history scope | Identity, related orders, repeat flag | Orders, customers |
| Order & Product Agent | Order ID, product scope | Items, sellers, products, categories, flags | Orders, items, products, sellers |
| Payment Agent | Order ID, item rows | Totals, difference, reconciliation, split flag | Items, payments |
| Delivery Agent | Order và item rows | Delivery/handoff variance | Orders, items |
| Policy Agent | Bốn domain result | Issue, cause, party, refund, actions | Không đọc CSV |
| Output Builder | Facts và policy decision | `FinalOutput` Pydantic | Không đọc CSV |
| Verifier | Final output và source context | Passed hoặc exception | Output và repository read-only |

Các contract nằm trong `src/schemas.py`. Pydantic cấm field lạ, NaN/Infinity,
kiểm type, timestamp, confidence, currency và giới hạn array.

## 4. Luồng policy

`src/policies/ec_policy_v2.py` áp dụng primary issue theo thứ tự: canceled paid,
unavailable paid, late seller, late logistics, valid split payment, unsupported
late claim. Secondary issue và action được thêm đúng thứ tự nghiệp vụ. Mọi refund
dương đều có `verify_refund_completion`. Policy không match sẽ raise lỗi, không
tạo taxonomy mới.

## 5. Verifier hard gate

Verifier parse lại `FinalOutput`, tự tính lại context, totals, variance, primary,
secondary, root cause, responsible party, evidence, refund và action từ CSV. Nếu
bất kỳ giá trị nào sai, case không được ghi và runner trả exit code khác 0. Evidence
chỉ có order/item/payment thật, seller chịu trách nhiệm và policy tương ứng.

## 6. Null handling và stable ordering

Order không có item dùng `null` cho expected total, difference và reconciled; các
mảng item/seller/product/category/handoff rỗng. Timestamp thiếu được giữ `null`.
Repository parse timestamp bằng cùng helper ISO của Verifier nhưng vẫn giữ nguyên
chuỗi timestamp CSV khi xuất. Items giữ source order; payments sort tăng dần theo
`payment_sequential`; distinct arrays giữ lần xuất hiện đầu tiên.

## 7. Trace và observability

`src/tracing.py` ghi đúng một JSONL record cho mỗi case. Mỗi record chứa order,
policy version và sáu step: customer, order/product, payment, delivery, policy,
verifier. `--all` ghi đè trace cũ; batch thành công có đúng 50 dòng. Trace không
chứa secret.

## 8. Local model policy

Core flow dùng Qwen3-8B (`qwen3:8b`, 8B) qua Ollama localhost chỉ để tạo diễn giải
sau verification. `src/local_model.py` chặn endpoint không phải localhost và model
lớn hơn 10B, có timeout và circuit breaker; lỗi model không làm pipeline fail.
Không có cloud endpoint hay API key. Phép join, tiền, thời gian, policy, evidence
và verification luôn do Python deterministic thực hiện để tránh hallucination và
bảo đảm output tái lập.

## 9. Lệnh vận hành

```bash
python scripts/check_data.py
python -m src.runner --case EC_001
python -m src.runner --all --zip output.zip
python -m src.runner --validate-only
python -m pytest -v
```

Artifact hoàn chỉnh: 50 JSON trong `output/`, 50 dòng trong `trace.jsonl`,
`metadata.json`, và ZIP chứa đúng `output/EC_001.json` đến
`output/EC_050.json`.
