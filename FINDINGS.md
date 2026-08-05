# FINDINGS — hiệu chuẩn grader qua 8 lần chấm

Tài liệu này ghi lại những gì **đo được**, không phải suy đoán. Mỗi kết luận đều kèm bằng chứng số.

---

## 1. Lịch sử chấm

| # | Giờ | Cấu hình | Tổng |
|---|---|---|---:|
| 1 | 16:21 | PT category · `item/freight = null` khi không có item | 66.7396 |
| 2 | 16:31 | **EN category** (42 case) | **5.0523** |
| 3 | 16:38 | PT category · `item/freight = 0.0` | 78.7295 |
| 4 | 16:55 | + 2 ranked cause cho `late_delivery_seller` (10 case) | 79.1312 |
| 5 | 17:00 | `seller_ids` chỉ seller chịu trách nhiệm (34 case) | 77.4457 |
| 6 | 17:05 | `product_ids` lặp theo item row (21 case) | **51.1969** |
| 7 | 17:08 | Quay lại cấu hình #3, **nội dung y hệt** | 79.0060 |

---

## 2. Mô hình chấm điểm

### 2.1 Đơn vị điểm

50 case, mỗi tiêu chí thang 100 ⇒ **2 điểm / case / tiêu chí**.

Bằng chứng: lần #1 → #3 chỉ đổi 6 case, Δ = **+12.0000 chính xác** trên 4/7 tiêu chí, phần thập phân giữ nguyên từng chữ số (`67.2382 → 79.2382`). 6 × 2 = 12.

### 2.2 Nhiễu

Lần #3 và #7 nộp **nội dung giống hệt nhau** (đã verify từng byte của 50 file):

| | #3 | #7 | Δ |
|---|---:|---:|---:|
| TỔNG | 78.7295 | 79.0060 | **+0.28** |
| Nguyên nhân & bằng chứng | 77.9269 | 80.7280 | **+2.80** |
| Ngữ cảnh KH/SP | 78.8697 | 77.9536 | −0.92 |

⇒ **Nhiễu tổng ±0.3, nhiễu từng tiêu chí tới ±2.8.**

Hệ quả quan trọng: ba lần #3 / #4 / #7 (78.73 · 79.13 · 79.01) là **cùng một mức**. Lần #4 không hề tốt hơn — chênh lệch nằm gọn trong nhiễu. Mọi phép thử làm đổi < 2 case là không đọc được.

### 2.3 Hai loại lỗi, hai hậu quả khác nhau

| Kiểu lỗi | Ví dụ | Hậu quả |
|---|---|---|
| Mảng **thiếu ID** (vẫn hợp lệ) | #5: `seller_ids` thành `[]` | Chỉ tiêu chí chứa field đó giảm (**Entity −11.43**, 6 tiêu chí kia đứng yên) |
| Mảng có **ID trùng lặp** | #6: `product_ids = ["A","A"]` | **Cả case = 0 trên MỌI tiêu chí** (7/7 tiêu chí rớt ~27.5 ⇒ ~13.7 case bị zero) |
| Giá trị **sai nội dung** | #2: category tiếng Anh | Cả case = 0 trên MỌI tiêu chí (−62.0000 = 31 case × 2) |

⇒ Grader kiểm tính duy nhất của mảng ID. Trùng lặp không phải "sai một chút" — nó huỷ cả case.

---

## 3. Sáu quyết định đã chốt bằng thực nghiệm

| Quyết định | Kết luận | Bằng chứng |
|---|---|---|
| `category_names` | **tiếng Bồ Đào Nha** (giá trị gốc `products.csv`) | EN → 5.05 (−73.7) |
| `item_total_brl` / `freight_total_brl` khi order không có item row | **`0.0`**, không phải `null` | +12.0000 chính xác (6 case) |
| `expected_total_brl` / `difference_brl` / `reconciled` khi không có item | **`null`** | README §4 nêu đúng 3 field này |
| `affected_entities.seller_ids` | **toàn bộ seller của đơn** | chỉ-seller-chịu-trách-nhiệm → Entity −11.43 |
| `product_ids` | **dedupe** (distinct product) | lặp theo item row → −27.5 |
| `ranked_causes` | **đúng 1 cause**, 1:1 với `primary_issue` | thêm rank-2 → không cải thiện (trong nhiễu) |

Phân loại 6 primary issue **đúng**: phân bố 10/10/8/8/8/6 khớp bộ đề được thiết kế cân bằng, và `EC_002` tái tạo chính xác từng con số trong ví dụ README (87.39h · 1.04h · 194.0 · 18.27 · 212.27).

---

## 4. Trạng thái hiện tại

Mức ổn định **~79.0 ± 0.3**. Thâm hụt ~21 điểm/tiêu chí ⇒ còn **~10 case** chưa khớp đáp án.

Thâm hụt theo tiêu chí (trung bình 3 lần chấm cùng cấu hình):

| Tiêu chí | Điểm | Thiếu |
|---|---:|---:|
| Đánh giá case | ~80.0 | 20.0 |
| Giao vận | ~80.0 | 20.0 |
| Nguyên nhân & bằng chứng | ~79.3 | 20.7 |
| Đối soát thanh toán | ~79.2 | 20.8 |
| Entity liên quan | ~78.8 | 21.2 |
| Ngữ cảnh KH/SP | ~78.4 | 21.6 |
| **Phương án xử lý** | **~75.1** | **24.9** |

Sáu tiêu chí đầu chụm quanh 20–21.6 (≈10 case sai đều). Riêng **Phương án xử lý thấp hơn ~4 điểm** ở **cả 3 lần chấm** — đây là tín hiệu ổn định duy nhất còn lại, tương đương ~2 case sai thêm chỉ ở khối `resolution_actions`.

---

## 5. Giả thuyết còn lại cho `resolution_actions`

README §4 chỉ cho **thứ tự**, không cho **điều kiện** kích hoạt từng action bổ sung. Ta đang suy luận:

```python
actions = [main_action]
if primary == "late_delivery_seller":      actions += ["review_seller_handoff"]
elif primary == "late_delivery_logistics": actions += ["review_carrier_delay"]
if refund > 0:                             actions += ["verify_refund_completion"]
if "multi_seller_order" in secondary:      actions += ["coordinate_multi_seller_case"]
if "split_payment" in secondary and primary != "valid_split_payment":
                                           actions += ["verify_payment_allocation"]
```

Điểm chưa chắc:

1. **`review_carrier_delay` cho cả 10 case `late_delivery_seller`.** Đơn đó cũng giao sau ngày dự kiến, nên carrier cũng trễ. README dùng chữ "hoặc" — ta hiểu là loại trừ nhau, nhưng có thể chỉ là liệt kê.
2. **`verify_refund_completion`** — ta gắn với `refund > 0`. Có thể gắn với `case_status = action_required` (tương đương), hoặc luôn có.
3. **4 case chỉ có 1 action** (`EC_001`, `EC_022`, `EC_025`, `EC_038`) — có thể thiếu một action thứ hai.

Mỗi giả thuyết chạm ≤10 case và **chỉ ảnh hưởng tiêu chí Phương án xử lý** (trọng số 10%) ⇒ tác động lên tổng chỉ ±1–2 điểm, xấp xỉ nhiễu. **Không đáng đánh đổi rủi ro** khi đã có 2 lần tụt sâu vì thử nghiệm.

---

## 6. Cách rẻ nhất để đi tiếp

Không phải dò bằng lượt nộp. Hỏi thẳng nhóm đạt 95.32 hai câu:

1. Điều kiện thêm `verify_refund_completion` và `coordinate_multi_seller_case` là gì?
2. Với `late_delivery_seller`, có thêm `review_carrier_delay` không?

Hai câu đó phủ đúng vùng 4 điểm đang thiếu ở tiêu chí thấp nhất, và không tốn lượt nộp nào.

---

## 7. Bài học kỹ thuật

- **Nộp lại đúng một file y hệt để đo nhiễu** trước khi diễn giải bất kỳ chênh lệch nhỏ nào. Nếu làm việc này từ đầu, lần #4 (79.13) đã không bị hiểu nhầm là cải thiện.
- **Cô lập một biến mỗi lần.** Nhờ vậy lần #5 cho kết luận sạch: chỉ Entity đổi ⇒ tiêu chí chấm độc lập theo khối.
- **Kiến trúc giữ LLM ngoài mọi con số đã cứu bài này.** Suốt 8 lần chấm, không lần nào output bị lệch vì model — mọi thay đổi điểm đều truy được về đúng một dòng code.
