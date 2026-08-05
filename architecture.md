# Kiến trúc Multi-Agent — K4 Day 09

> Person D: hoàn thiện sơ đồ sau khi ghép pipeline. Giữ file này ở root repo.

## Tổng quan

```mermaid
flowchart TB
  IN[input/EC_XXX.json] --> COORD[Coordinator Agent]
  COORD --> CUST[Customer Agent]
  COORD --> ORD[Order & Product Agent]
  COORD --> PAY[Payment Agent]
  COORD --> DEL[Delivery Agent]
  CUST --> COORD
  ORD --> COORD
  PAY --> COORD
  DEL --> COORD
  COORD --> POL[Policy Agent]
  POL --> BUILD[Output Builder]
  BUILD --> VER[Verifier Agent]
  VER --> OUT[output/EC_XXX.json]
  COORD -.-> TRACE[trace.jsonl]
```

## Vai trò agent

| Agent | Owner | Đọc CSV? | Gọi LLM? | Output type |
|-------|-------|----------|----------|-------------|
| Coordinator | D | Không | Tùy chọn | điều phối |
| Customer | A | Qua repo | Không | `CustomerResult` |
| Order & Product | A | Qua repo | Không | `OrderProductResult` |
| Delivery | B | Không | Không | `DeliveryResult` |
| Payment | B | Không | Không | `PaymentResult` |
| Policy | C | Không | Không | `PolicyResult` |
| Verifier | C | Không | Không | `list[str]` errors |

## Luồng handoff

1. Coordinator đọc `CaseInput`, lấy `claimed_order_id`
2. Dispatch 4 domain agents (có thể song song)
3. Policy Agent nhận toàn bộ domain results
4. Builder ghép `CaseOutput`
5. Verifier validate → ghi file hoặc báo lỗi

## Quyền truy cập dữ liệu

- Chỉ `OlistRepository` (Person A) đọc `data/*.csv`
- Domain/policy: pure functions, không I/O
- Trace: `TraceLogger` ghi `trace.jsonl` ở root

## Model & runtime

Điền sau khi chọn stack — xem `metadata.json`.
