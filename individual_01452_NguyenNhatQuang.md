# Member Role Report — Day 9: Multi Agent A2A

> Mỗi thành viên trong nhóm tự hoàn thành mẫu này để báo cáo đúng vai trò, phần việc và mức hiểu của mình. Không sao chép nguyên báo cáo chung hoặc báo cáo của thành viên khác.

## 1. Thông tin cá nhân

| Thông tin       | Nội dung |
| --------------- | ------------ |
| Họ và tên       | Nguyễn Nhật Quang |
| MSSV            | 2A202601452 |
| Khóa/Lớp        | K4 |
| Vai trò chính   | Seat M3 — Evidence II (Số học & Phân tích Giao nhận/Thanh toán) |
| Ngày hoàn thành | 2026-08-05 |

---

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Payment Agent | `src/agents/payment.py` | `OrderBundle` (payments, items) | `PaymentReconciliation`, `Handoff` | Hoàn thành |
| Delivery Agent | `src/agents/delivery.py` | `OrderBundle` (order, items) | `DeliveryAnalysis`, `Handoff` | Hoàn thành |
| Prompts M3 | `prompts/payment.md`, `prompts/delivery.md` | Hướng dẫn agent | System Prompts | Hoàn thành |
| Unit Tests M3 | `tests/test_payment.py`, `tests/test_delivery.py` | 12 Fixtures + Null Matrix 8 tổ hợp | 25 Test Cases Pass 100% | Hoàn thành |
| Architecture Doc | `architecture.md` | System Design §2, §5 | Sơ đồ Mermaid, Data Access Matrix | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| ------------------------- | ----------------------------- | ----------------------- |
| Phân định cờ giao trễ & trách nhiệm | **M4 (Policy Engine)** | Cung cấp thông tin `is_late_delivery` và `late_handoff_seller_ids` chính xác để M4 chọn đúng Primary Issue (`late_delivery_seller` vs `late_delivery_logistics`). |
| Chuẩn hoá Handoff Envelope | **M1 (Platform)** & **M2 (Verifier)** | Đảm bảo `Handoff` của M3 tuân thủ đúng contract schema (`ticket_id` = `case_id`, `from_agent`, `to_agent`, `facts`, `evidence_ids`). |

---

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --------------------- | --------------------------- | ------------------------- | --------------- |
| Xây dựng Payment Agent | `src/agents/payment.py` | Module tính toán đối soát thanh toán, rounding contract, null contract | `python3 -m pytest tests/test_payment.py -v` |
| Xây dựng Delivery Agent | `src/agents/delivery.py` | Module tính độ lệch giao hàng, phân tích trễ theo từng seller | `python3 -m pytest tests/test_delivery.py -v` |
| Viết Prompt M3 | `prompts/payment.md`, `prompts/delivery.md` | System prompt quy định rõ LLM không tính số, chỉ viết rationale | Code review & Prompt inspection |
| Viết Unit Tests & Null Matrix | `tests/test_payment.py`, `tests/test_delivery.py` | 25 test cases phủ 100% các kịch bản cạnh (null dates, no items, split payments) | `python3 -m pytest tests/test_payment.py tests/test_delivery.py -v` |
| Soạn thảo Kiến trúc Hệ thống | `architecture.md` | Tài liệu kiến trúc chuẩn trích từ System Design, có sơ đồ Mermaid | File inspection |

### Output cụ thể
Đã hoàn thành 2 domain agent chuyên trách số học (`PaymentAgent` và `DeliveryAgent`), tạo 2 system prompt tương ứng, lập tài liệu `architecture.md` với sơ đồ luồng Mermaid và ma trận truy cập dữ liệu, đồng thời hoàn thành bộ 25 unit test cases pass 100%.

---

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết
Trong hệ thống xử lý tranh chấp thương mại điện tử, LLM tuyệt đối không được tự sản xuất hay tính toán các con số tài chính/thời gian để tránh ảo giác (hallucination). Vai trò Seat M3 gánh toàn bộ logic số học của hệ thống (chiếm 30% trọng số điểm — payment 15% + delivery 15%).

### Cách triển khai
1. **Rounding Contract**:
   Cộng các số tiền ở dạng `float` gốc trước, chỉ gọi `round(x, 2)` đúng **một lần duy nhất ở bước cuối cùng**. Không round từng dòng item/payment để tránh tích luỹ sai số phá vỡ ngưỡng 0.10 BRL.
2. **Defensive Sorting**:
   Thực hiện `sorted(bundle.payments, key=lambda row: row.payment_sequential)` phòng thủ để thứ tự đối soát `payment_types` và `payment_ids` luôn kiên định, không phụ thuộc thứ tự dòng do datastore trả về.
3. **Strict Timestamp Parsing & Variance**:
   Chuyển đổi timestamp dạng chuỗi chuẩn `%Y-%m-%d %H:%M:%S` bằng `datetime.strptime`. Tính toán độ lệch số giờ `delivery_variance_hours = round((delivered - estimated).total_seconds() / 3600.0, 2)`. Xét trễ nghiêm ngặt: `variance > 0` (đúng $0.0$ giờ không tính là trễ).
4. **Earliest Shipping Limit per Seller**:
   Với mỗi seller trong đơn hàng, tìm mốc `shipping_limit_date` sớm nhất của seller đó (`earliest_dt`), so sánh với `carrier_handoff_at`. Giữ nguyên chuỗi CSV gốc (`earliest_raw`) khi xuất báo cáo `shipping_limit_at`. Giữ nguyên mảng `seller_handoff_analysis` không bị cắt giới hạn $\le 3$.
5. **Null Contract & Null Matrix (8 tổ hợp)**:
   Xử lý an toàn trường hợp đơn hàng thiếu mốc thời gian hoặc không có dòng sản phẩm (`items = []`, 775 đơn hàng thực tế). Theo chuẩn README section 4, khi `items` rỗng, chỉ 3 trường `expected_total_brl`, `difference_brl`, `reconciled` được gán `None`, còn `item_total_brl` và `freight_total_brl` là `0.0` (tổng mảng rỗng).

### Input, output và contract

| Thành phần | Mô tả |
| ----------------------- | -------------------------------------- |
| Input | `OrderBundle` (chứa `order`, `items`, `payments`) |
| Output | `PaymentReconciliation`, `DeliveryAnalysis`, và envelope `Handoff` |
| Module phụ thuộc | `src/contracts.py`, `src/agents/base.py` |
| Module sử dụng output | `src/policy/rules.py` (M4 Policy Engine), `src/graph.py` (M1 Orchestrator) |
| Điều kiện lỗi cần xử lý | Đơn thiếu timestamp (`None`), đơn không có item (`items = []`), thanh toán split payment nhiều lần, sai lệch số tiền $> 0.10$ BRL |

### Cách xác minh

```bash
python3 -m pytest tests/test_payment.py tests/test_delivery.py -v
```

- **Kết quả mong đợi:** Toàn bộ 25 test cases (bao gồm 8 test payment và 17 test delivery) đều đạt trạng thái `PASSED`.
- **Kết quả thực tế:** 25/25 passed trong 0.13 giây.
- **Artifact/log:** các file test tại `tests/test_payment.py` và `tests/test_delivery.py`.

---

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Xử lý hợp đồng Null (Null Contract) cho trường hợp đơn hàng không có dòng sản phẩm (`items = []` — 775 đơn hàng thực tế).
- **Các phương án đã cân nhắc:**
  1. *Phương án 1*: Gán `None` cho cả 5 trường tổng hợp (`item_total_brl`, `freight_total_brl`, `expected_total_brl`, `difference_brl`, `reconciled`).
  2. *Phương án 2*: Chỉ gán `None` cho 3 trường không xác định (`expected_total_brl`, `difference_brl`, `reconciled`); còn 2 trường `item_total_brl` và `freight_total_brl` giữ giá trị `0.0` vì đây là tổng của danh sách rỗng (sum over empty list).
- **Phương án đã chọn:** Phương án 2.
- **Lý do:** Theo đúng đặc tả README section 4, chỉ có 3 trường là unknown. Kết quả chấm điểm thực tế (grader scoring) xác nhận việc gán `None` cho cả 5 trường làm mất điểm 6 test cases (-12 điểm).
- **Bằng chứng quyết định phù hợp:** Bài test `test_no_item_row_yields_null_matrix` trong `tests/test_payment.py` khẳng định tính đúng đắn của phương án 2.

---

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Lỗi trật tự đếm dòng payment (`payment_ids` / `payment_types`) bị thay đổi khi datastore trả về các dòng payment không theo đúng thứ tự `payment_sequential`.
- **Lệnh tái hiện:** `python3 -m pytest tests/test_payment.py` khi dữ liệu `bundle.payments` bị xáo trộn thứ tự đầu vào.
- **Nguyên nhân gốc:** `PaymentAgent` ban đầu duyệt trực tiếp `bundle.payments` mà không tự sắp xếp, phụ thuộc vào giả định ngầm là datastore luôn trả về danh sách đã sort.
- **Cách xử lý:** Thực hiện defensive sorting `sorted(bundle.payments, key=lambda row: row.payment_sequential)` ngay tại đầu hàm `compute()` và `evidence()`.
- **Cách xác minh sau khi sửa:** Bài test `test_split_payment_preserves_sequential_order` pass 100%.
- **Bài học kỹ thuật:** Không bao giờ phụ thuộc vào thứ tự dữ liệu từ lớp ngoài; domain agent phải tự vệ (defensive code) để đảm bảo tính nhất quán của contract output.

---

## 7. Hiểu biết về luồng end-to-end

1. **Dữ liệu đi từ CSV đến domain agents như thế nào?**
   Dữ liệu thô từ 9 file CSV được `datastore.py` load 1 lần và index vào bộ nhớ (`dict`). Khi có ticket tranh chấp (`case_id`), datastore gom trích toàn bộ order, items, payments, customer thông qua `OrderBundle` và chuyển tới 4 domain agent chạy fan-out song song qua LangGraph.
2. **Evaluation set và fixture được dùng để đo đạc chất lượng ra sao?**
   Bộ 12 fixture bundle đại diện cho 12 kịch bản tranh chấp điển hình (giao trễ seller, giao trễ carrier, hủy đơn đã trả tiền, split payment khớp/lệch, không có item...) giúp kiểm thử độc lập từng agent cũng như đo đạc tỷ lệ đạt 9 hard gates của Verifier trên toàn bộ pipeline.
3. **Quality checks (Verifier) khác gì với monitoring trong bài lab?**
   Quality checks (Verifier 9 hard gates) là quy trình kiểm tra quy tắc bắt buộc (schema, enum, array limit, null consistency, financial matching) để cấp chứng nhận PASS/FAIL cho JSON output; trong khi trace monitoring theo dõi các chỉ số latency, token tiêu thụ và sự kiện runtime trong suốt quá trình agent thực thi.
4. **Vì sao phải dùng cùng test set cho baseline, corrupted và repaired?**
   Việc sử dụng cùng một bộ test set đảm bảo tính nhất quán (reproducibility) và khả năng so sánh đối chứng trực tiếp các chỉ số accuracy/pass rate giữa các phiên bản pipeline.
5. **Repair được xem là thành công dựa trên artifact và metric nào?**
   Một lượt Repair được coi là thành công khi file kết quả JSON chỉnh sửa vượt qua 100% các mã lỗi của `VerifierAgent` (0 error) trong tối đa 2 vòng (`repair_round <= 2`) mà không làm biến đổi thông tin gốc.

---

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Nhật Quang  
**Ngày xác nhận:** 2026-08-05
