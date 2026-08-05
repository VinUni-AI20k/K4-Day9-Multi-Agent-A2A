# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung     |
| --------------- | ------------ |
| Họ và tên       | Ngô Văn Kiệt |
| MSSV            | 2A202601524 |
| Khóa/Lớp        | K4           |
| Vai trò chính   | Role B — Delivery + Payment |
| Ngày hoàn thành | 2026-08-05   |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao   | Trạng thái                            |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Phân tích tiến độ giao hàng và thời điểm seller bàn giao | `src/domain/delivery.py` — `parse_timestamp`, `hours_between`, `analyze_delivery` | Một `OrderRow` và danh sách `ItemRow` của đơn | `DeliveryResult` gồm chênh lệch giờ giao hàng, phân tích từng seller và seller bàn giao muộn | Hoàn thành |
| Đối soát thanh toán với giá item và phí vận chuyển | `src/domain/payment.py` — `reconcile_payment` | Danh sách `ItemRow` và `PaymentRow` | `PaymentResult` gồm các tổng BRL, chênh lệch, trạng thái reconciliation và loại thanh toán | Hoàn thành |

Chỉ nhận ownership cho phần bạn trực tiếp thực hiện. Liên hệ rõ phần việc của bạn với đầu vào, đầu ra và các thành viên phụ thuộc vào phần đó.

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                 | Thành viên/module được hỗ trợ | Kết quả                 |
| ------------------------- | ----------------------------- | ----------------------- |
| Viết kiểm thử domain bằng dữ liệu mock | `tests/test_delivery_payment.py` | 4 test bao phủ nhiều seller, timestamp thiếu, làm tròn tiền, và đơn không có item |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao          | Cách xác minh   |
| --------------------- | --------------------------- | ------------------------- | --------------- |
| Gom item theo seller, lấy mốc `shipping_limit_date` sớm nhất và tính độ trễ bàn giao | `src/domain/delivery.py` | `seller_handoff_analysis` có thứ tự ổn định; `late_handoff_seller_ids` chỉ gồm seller trễ | `pytest tests/test_delivery_payment.py -q` |
| Cộng giá item, freight và payment; áp dụng ngưỡng đối soát 0.10 BRL | `src/domain/payment.py` | `PaymentResult` đúng schema, số tiền làm tròn 2 chữ số và `payment_types` unique theo thứ tự nguồn | `pytest tests/test_delivery_payment.py -q` |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:

Artifact cụ thể là 4 test trong `tests/test_delivery_payment.py`. Khi chạy cùng contract test bằng `pytest tests/test_delivery_payment.py tests/test_contracts.py -q`, kết quả là **7 passed**. Test xác nhận ví dụ delivery variance là `87.39` giờ, seller-a trễ `1.04` giờ và ví dụ payment có chênh lệch `0.01` BRL được đối soát thành công.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Role B biến dữ liệu order, item và payment đã được repository truy xuất thành hai kết quả có thể dùng trực tiếp cho policy: đơn có giao trễ hay seller bàn giao trễ không, và số tiền thanh toán có khớp giá hàng cộng phí vận chuyển không. Điều này giúp phân biệt trách nhiệm seller/logistics và tránh hoàn tiền khi số liệu payment chưa được đối soát.

### Cách triển khai

Ở delivery, tôi giữ thứ tự seller theo lần đầu xuất hiện trong item rows. Với mỗi seller, tôi lưu `shipping_limit_date` sớm nhất, rồi tính `order_delivered_carrier_date - shipping_limit_date`. Giá trị dương nghĩa là seller bàn giao muộn. Độ trễ giao cho khách được tính bằng `order_delivered_customer_date - order_estimated_delivery_date`. Timestamp rỗng được chuyển thành `null` thay vì phát sinh lỗi hoặc tự suy diễn thời điểm.

Ở payment, tôi cộng riêng `price`, `freight_value` và `payment_value`, làm tròn 2 chữ số BRL. Nếu có item, `difference_brl = payment_total_brl - expected_total_brl`; khoản chênh lệch tuyệt đối không quá `0.10` BRL được xem là reconciled. Nếu đơn không có item, các trường phụ thuộc item được trả `null`, còn tổng payment và danh sách loại thanh toán vẫn được tính. Danh sách `payment_types` loại trùng nhưng giữ thứ tự xuất hiện.

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | `OrderRow`, `list[ItemRow]`, `list[PaymentRow]` theo contract `src/types.py` |
| Output                  | `DeliveryResult` và `PaymentResult` với timestamp CSV hoặc `null`, tiền/giờ làm tròn 2 chữ số |
| Module phụ thuộc        | `src/types.py`, `src/constants.py`; dữ liệu được inject từ repository, không tự đọc CSV |
| Module sử dụng output   | `src/agents/delivery_agent.py`, `src/agents/payment_agent.py`, policy agent và coordinator |
| Điều kiện lỗi cần xử lý | Timestamp thiếu; không có item; nhiều item của cùng seller; số payment rỗng hoặc nhiều loại payment |

### Cách xác minh

```bash
pytest tests/test_delivery_payment.py tests/test_contracts.py -q
```

- **Kết quả mong đợi:** Delivery/payment domain đúng công thức README và không vi phạm contract chung.
- **Kết quả thực tế:** `7 passed in 0.03s`.
- **Artifact/log:** `tests/test_delivery_payment.py`; không chứa secret.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Một seller có thể có nhiều item, mỗi item có `shipping_limit_date` khác nhau; policy yêu cầu xác định seller có bàn giao trễ hay không.
- **Các phương án đã cân nhắc:** Dùng deadline của item đầu tiên; dùng deadline muộn nhất; hoặc dùng deadline sớm nhất cho từng seller.
- **Phương án đã chọn:** Giữ một entry mỗi seller và dùng `shipping_limit_date` sớm nhất.
- **Lý do:** Đây là deadline chặt nhất; carrier handoff sau mốc này phải được đánh dấu trễ. Cách này đồng thời khớp công thức và giữ output gọn, ổn định theo thứ tự item nguồn.
- **Bằng chứng quyết định phù hợp:** Test `test_analyze_delivery_groups_sellers_and_uses_earliest_shipping_limit` kiểm tra seller-a có hai deadline nhưng output dùng `2018-03-15 20:31:15` và variance `1.04` giờ.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** `NotImplementedError: Person A: implement OlistRepository.__init__ — load & index CSVs` khi chạy toàn bộ case `EC_004`.
- **Lệnh hoặc bước tái hiện:** `python -m src.main --case EC_004`.
- **Nguyên nhân gốc:** `src/data/repository.py` chưa implement việc tải và lập chỉ mục CSV. Đây là dependency Role A, ngoài phạm vi ownership Role B.
- **Cách xử lý:** Tôi không sửa chéo module của Role A; xác minh độc lập phần Role B qua mock-based unit tests và contract tests.
- **Cách xác minh sau khi sửa:** `pytest tests/test_delivery_payment.py tests/test_contracts.py -q` trả `7 passed`.
- **Điều học được:** Tách domain function thuần khỏi I/O cho phép kiểm thử đúng công thức ngay cả khi integration dependency chưa sẵn sàng.

## 7. Hiểu biết về luồng end-to-end

Giải thích ngắn gọn bằng lời của bạn:

1. Dữ liệu đi từ Crossref đến vector index như thế nào?
2. Evaluation set và ground-truth document IDs dùng để đo retrieval/answer quality ra sao?
3. Quality checks khác freshness monitoring ở điểm nào trong bài lab?
4. Vì sao phải dùng cùng test set cho baseline, corrupted và repaired?
5. Repair được xem là thành công dựa trên artifact và metric nào?

**Câu trả lời:**

Năm câu hỏi trong mẫu này thuộc một lab Crossref/vector index, không áp dụng trực tiếp cho Day 9 Multi-Agent A2A. Với pipeline thực tế của bài này: (1) `main` đọc input case, repository truy xuất và join dữ liệu Olist; các customer, order/product, delivery và payment agents phân tích từng domain; coordinator chuyển kết quả cho policy và schema/verifier để tạo output JSON. (2) Chất lượng được kiểm bằng expected values/contract/evidence IDs, không dùng ground-truth document IDs hay retrieval metric. (3) Quality check là xác nhận schema, công thức, thứ tự mảng và evidence ID; freshness monitoring không được triển khai trong lab vì CSV là snapshot cố định. (4) Nếu so sánh baseline/corrupted/repaired thì phải dùng cùng test set để mọi khác biệt chỉ do thay đổi hệ thống, nhưng repo hiện không có workflow đó. (5) Với bài này, một repair chỉ thành công khi output JSON qua verifier/hard gate và test liên quan pass; riêng Role B đã xác nhận được bằng unit test và contract test, còn end-to-end bị chặn bởi repository chưa hoàn thiện.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Ngô Văn Kiệt
**Ngày xác nhận:** 2026-08-05
