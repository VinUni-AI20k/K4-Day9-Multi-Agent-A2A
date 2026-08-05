# Member Role Report — Seat M3: Evidence II (Số học)

## 1. Thông tin cá nhân

| Thông tin       | Nội dung |
| --------------- | ------------ |
| Họ và tên       | Seat M3 - Member |
| MSSV            | K4-M3 |
| Khóa/Lớp        | K4 |
| Vai trò chính   | Evidence II (Payment & Delivery Agents) |
| Ngày hoàn thành | 2026-08-05 |

---

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Payment Agent | `src/agents/payment.py` | `OrderBundle` (payments, items) | `PaymentReconciliation`, `Handoff` | Hoàn thành |
| Delivery Agent | `src/agents/delivery.py` | `OrderBundle` (order, items) | `DeliveryAnalysis`, `Handoff` | Hoàn thành |
| Prompts M3 | `prompts/payment.md`, `prompts/delivery.md` | Hướng dẫn agent | System Prompts | Hoàn thành |
| Unit Tests M3 | `tests/test_payment.py`, `tests/test_delivery.py` | 12 Fixtures + Null Matrix 8 tổ hợp | 21 Test Cases Pass 100% | Hoàn thành |
| Architecture Doc | `architecture.md` | System Design §2, §5 | Sơ đồ Mermaid, Data Matrix | Hoàn thành |

---

## 3. Kết quả theo vai trò

- **`src/agents/payment.py`**: Tính toán `payment_total_brl`, `expected_total_brl`, `difference_brl`, kiểm tra `reconciled` với ngưỡng 0.10 BRL. Xử lý null matrix khi đơn hàng không có item row.
- **`src/agents/delivery.py`**: Tính `delivery_variance_hours`, cờ `is_late_delivery` (> 0.0), phân tích từng seller qua `seller_handoff_analysis` và phân định trách nhiệm seller vs carrier.
- **`tests/test_payment.py` & `tests/test_delivery.py`**: Phủ đủ 21 test case bao gồm 8 tổ hợp null matrix, split payment, rounding contract và array limits.

---

## 4. Giải thích phần kỹ thuật đã thực hiện

### Quy tắc làm tròn (Rounding Contract)
- Cộng ở `float` gốc trước, gọi `round(x, 2)` **1 lần duy nhất ở bước cuối**.

### Ma trận Null Handling (8 tổ hợp)
- Xử lý mốc thời gian thiếu/null và trường hợp đơn hàng không có dòng sản phẩm (`items = []`) sao cho các trường tổng tiền/chênh lệch được gán `None` đúng quy định mà không làm vỡ pipeline.

### Xác minh qua pytest
```bash
python3 -m pytest tests/test_payment.py tests/test_delivery.py -v
```
**Kết quả:** 21/21 test cases passed.
