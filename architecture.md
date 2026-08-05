# Multi-Agent Architecture — E-commerce Dispute Resolution

## 1. System Overview

Hệ thống xử lý khiếu nại thương mại điện tử Olist sử dụng mô hình **Tool-Augmented Multi-Agent System (MAS)** với 6 agent chuyên biệt. Mỗi agent có vai trò rõ ràng, phạm vi dữ liệu được phân quyền (bounded context) và tuân thủ chặt chẽ quy trình handoff.

```mermaid
flowchart TD
    subgraph Input ["Input Layer"]
        IN["Input Case: EC_xxx.json"]
    end

    subgraph Data ["Data Layer (Olist CSVs)"]
        CSV[("9 Olist CSV Datasets")]
    end

    subgraph Core ["Orchestration & Data Extraction"]
        COORD["CoordinatorAgent<br/>(Dispatcher / Pipeline Manager)"]
        DL["DataLoader<br/>(Deterministic CSV Query Engine)"]
    end

    subgraph Specialists ["Specialist Agents (Analysis)"]
        CUST["CustomerAgent<br/>(LLM: Risk & Identity)"]
        ORD["OrderProductAgent<br/>(LLM: Order & Seller Audit)"]
        PAY["PaymentAgent<br/>(LLM: Financial Reconciliation)"]
        DEL["DeliveryAgent<br/>(LLM: Logistics Timeline Audit)"]
    end

    subgraph Decision ["Adjudication & Verification"]
        POL["PolicyAgent<br/>(LLM: EC_POLICY_V2 Decision Engine)"]
        VER["VerifierAgent<br/>(Python: Schema, Caps & Evidence QA)"]
    end

    subgraph Output ["Output Layer"]
        OUT["Validated Output: output/EC_xxx.json"]
        ZIP["Submission Zip: output.zip"]
        TRACE["Trace Log: logging/trace.jsonl"]
    end

    IN --> COORD
    CSV --> DL
    DL --> COORD
    COORD --> CUST
    COORD --> ORD
    COORD --> PAY
    COORD --> DEL
    CUST --> POL
    ORD --> POL
    PAY --> POL
    DEL --> POL
    POL --> VER
    VER --> OUT
    VER --> ZIP
    VER --> TRACE
```

---

## 2. Roles & Handoff Pipeline

| Agent | Vai trò (Role) | Dữ liệu truy cập | Handoff Artifact |
|---|---|---|---|
| **Coordinator Agent** | Trưởng ca trực | Input JSON, tất cả 9 CSV | Initial Case Payload |
| **Customer Agent** | Chuyên viên Quan hệ KH | `customers.csv`, `orders.csv` | `customer_report` |
| **Order Audit Agent** | Kiểm toán viên Đơn hàng | `order_items.csv`, `products.csv`, `sellers.csv` | `order_report` |
| **Billing Agent** | Kiểm toán viên Tài chính | `order_payments.csv`, Python `calculator.py` | `billing_report` |
| **Logistics Agent** | Điều tra viên Vận chuyển | Timestamps từ `orders.csv`, `order_items.csv` | `logistics_report` |
| **Policy Adjudicator** | Trưởng bộ phận Khiếu nại | Báo cáo từ 4 agent chuyên gia | `policy_decision` |
| **Verifier Agent** | Controller Kiểm soát Chất lượng | `policy_decision`, JSON Schema rules | Final Validated JSON |

---

## 3. Data Integrity & Safety Principles

1. **Python Determinism**: Phép tính số học (số giờ lệch, tổng tiền, đối soát) được thực hiện 100% bằng Python (`core/calculator.py`). LLM không tự tính toán số liệu.
2. **Strict Evidence Extraction**: Evidence IDs được tạo trực tiếp từ mã đơn, mã item, mã payment và seller trong CSV (`core/policy_engine.py`). Không sinh evidence ảo.
3. **Pydantic/Schema Enforcement**: Verifier Agent đảm bảo giới hạn mảng (Array caps: order_ids≤5, item_ids≤5, seller_ids≤3, payment_ids≤5...) và ép đúng kiểu dữ liệu trước khi lưu file.
