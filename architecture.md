# System Architecture — E-commerce Dispute Resolution Multi-Agent System

This document describes the high-level architecture, component responsibilities, data access rules, and contract specifications for the Multi-Agent E-commerce Dispute Resolution System, with emphasis on numerical and evidence agents (Seat M3: Payment & Delivery Agents).

---

## 1. High-Level Architecture & Execution Flow

The system processes dispute tickets concurrently using domain-specific agents coordinated by LangGraph, followed by a deterministic Policy Engine and a 9-gate Verifier with repair loops.

```mermaid
graph TD
    A[Input CSV / Case Ticket] --> B[Datastore Indexer]
    B --> C[Coordinator Agent / Fan-Out]
    
    subgraph Parallel Domain Agents
        C --> D1[Customer Agent - M2]
        C --> D2[Order & Product Agent - M2]
        C --> D3[Payment Agent - M3]
        C --> D4[Delivery Agent - M3]
    end

    D1 --> E[Handoff Envelopes]
    D2 --> E
    D3 --> E
    D4 --> E

    E --> F[Policy Engine - M4]
    F --> G[Verifier Gatekeeper - M2]
    
    G -->|Pass 9 Gates| H[Output JSON & Trace Logs]
    G -->|Fail - Repair Round < 2| F
```

---

## 2. Data Access Matrix

To maintain concurrency safety, dataset access is isolated per agent domain. No domain agent performs raw database queries or modifies shared data structures.

| Domain Agent | `orders` | `customers` | `order_items` | `order_payments` | `products` | `sellers` | `category_translation` | `reviews` |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **Customer Agent (M2)** | 👁 | 👁 | | | | | | |
| **Order & Product Agent (M2)** | 👁 | | 👁 | | 👁 | 👁 | 👁 | |
| **Payment Agent (M3)** | | | 👁 | 👁 | | | | |
| **Delivery Agent (M3)** | 👁 | | 👁 | | | | | |
| **Policy Engine (M4)** | | | | | | | | |
| **Verifier Agent (M2)** | 👁 | 👁 | 👁 | 👁 | 👁 | 👁 | 👁 | 👁 |

---

## 3. Domain Agent Specifications (Seat M3 Focus)

### 3.1 Payment Agent (`src/agents/payment.py`)
- **Primary Responsibility**: Perform numerical financial reconciliation between payment receipts and item + freight costs.
- **Inputs**: `bundle.payments` (PaymentRow list), `bundle.items` (ItemRow list).
- **Outputs**: `PaymentReconciliation` Pydantic model.
- **Contract Rules**:
  - `payment_total_brl = round(sum(payment_value), 2)` (Sum raw floats first, round once at the end).
  - `item_total_brl = round(sum(price), 2)` (`None` if no items).
  - `freight_total_brl = round(sum(freight_value), 2)` (`None` if no items).
  - `expected_total_brl = round(item_total_brl + freight_total_brl, 2)` (`None` if no items).
  - `difference_brl = round(payment_total_brl - expected_total_brl, 2)` (`None` if no items).
  - `reconciled = (abs(difference_brl) <= 0.10)` (`None` if no items).
  - `payment_types`: Unique list of payment types preserving `payment_sequential` ASC appearance order.
  - `payment_ids`: Truncated to max 5 items (`<order_id>:<seq>`).
  - `payment_row_count`: Real total count of payment rows before truncation.

### 3.2 Delivery Agent (`src/agents/delivery.py`)
- **Primary Responsibility**: Calculate delivery delay variance and attribute responsibility between logistics carrier and sellers.
- **Inputs**: `bundle.order` (OrderRow), `bundle.items` (ItemRow list).
- **Outputs**: `DeliveryAnalysis` Pydantic model.
- **Contract Rules**:
  - Timestamps parsed strictly with `datetime.strptime(s, "%Y-%m-%d %H:%M:%S")`.
  - `delivery_variance_hours = round((delivered_at - estimated_delivery_at).total_seconds() / 3600, 2)` (`None` if either date is missing).
  - `is_late_delivery = (delivery_variance_hours > 0)` (Strict inequality; `0.0` hours is NOT late).
  - **Per-Seller Handoff Analysis**:
    - For each seller in order of item appearance:
      - `shipping_limit_at = min(shipping_limit_date)` for items belonging to that seller.
      - `handoff_variance_hours = round((carrier_handoff_at - shipping_limit_at).total_seconds() / 3600, 2)`.
      - `late_handoff = (handoff_variance_hours > 0)`.
    - `seller_handoff_analysis` & `late_handoff_seller_ids` retain ALL sellers without truncation.

---

## 4. Handoff Envelope Protocol

Communication between parallel domain agents and downstream Policy Engine uses structured Handoff Envelopes.

```mermaid
sequenceDiagram
    autonumber
    participant Cord as Coordinator
    participant Ag as Domain Agent (Payment/Delivery)
    participant Pol as Policy Engine

    Cord->>Ag: Execute Domain Analysis (OrderBundle, Question)
    Ag->>Ag: Deterministic Calculation (Python Math & Timestamps)
    Ag->>Ag: LLM Rationale Synthesis (Optional)
    Ag-->>Pol: Emit Payload + Handoff Envelope
```

### Handoff Schema (`Handoff`)
- `ticket_id`: Order ID (`case_id`).
- `from_agent`: Sender agent identifier (e.g., `"payment_agent"`, `"delivery_agent"`).
- `to_agent`: `"policy_agent"`.
- `question`: Assigned investigation topic.
- `facts`: Agent output payload dict.
- `evidence_ids`: Evidence references (`payment:<oid>:<seq>`, `seller:<sid>`).
- `missing_or_conflicting`: Missing timestamps or reconciliation discrepancies.
- `next_suggestion`: Recommended action for Policy Engine.

---

## 5. Null Matrix Handling (8 Combinations)

The system handles orders with incomplete records (e.g. 775 orders with no item rows) deterministically:

| Delivered Date | Estimated Date | Carrier Date | Items Present | `item_total_brl` | `expected_total_brl` | `delivery_variance_hours` | `is_late_delivery` | `seller_handoff_analysis` |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Present | Present | Present | Yes | Calculated | Calculated | Calculated | `variance > 0` | Evaluated |
| Null | Present | Present | Yes | Calculated | Calculated | `None` | `False` | Evaluated |
| Present | Null | Present | Yes | Calculated | Calculated | `None` | `False` | Evaluated |
| Present | Present | Null | Yes | Calculated | Calculated | Calculated | `variance > 0` | `hv = None` |
| Null | Null | Null | Yes | Calculated | Calculated | `None` | `False` | `hv = None` |
| Present | Present | Present | No | `None` | `None` | Calculated | `variance > 0` | `[]` |
| Null | Present | Null | No | `None` | `None` | `None` | `False` | `[]` |
| Null | Null | Null | No | `None` | `None` | `None` | `False` | `[]` |
