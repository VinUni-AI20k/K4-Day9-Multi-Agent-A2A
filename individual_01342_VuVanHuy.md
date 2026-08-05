# Member Role Report — Day 9: Multi Agent A2A

> Mỗi thành viên trong nhóm tự hoàn thành mẫu này để báo cáo đúng vai trò, phần việc và mức hiểu của mình. Không sao chép nguyên báo cáo chung hoặc báo cáo của thành viên khác. Thay nội dung trong dấu `[ ]` và xóa các dòng hướng dẫn không cần thiết trước khi nộp.

## 1. Thông tin cá nhân

| Thông tin       | Nội dung      |
| --------------- |---------------|
| Họ và tên       | Vũ Văn Huy    |
| MSSV            | 2A202601342   |
| Khóa/Lớp        | K4            |
| Vai trò chính   | Evidence I + Verifier (M2) |
| Ngày hoàn thành | 2026-08-05    |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao   | Trạng thái                            |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Customer Agent | `src/agents/customer.py` | `OrderBundle` | `CustomerContext` (cho M4) | Hoàn thành |
| Order & Product Agent | `src/agents/order_product.py` | `OrderBundle` | `OrderFacts` (cho M4) | Hoàn thành |
| Verifier G1-G9 | `src/agents/verifier.py` | Quyết định từ M4 | Mã lỗi cấu trúc (cho Repair loop) | Hoàn thành |
| Validator Script | `tools/validate_output.py` | Thư mục `output/` | Bảng PASS/FAIL + Mã lỗi | Hoàn thành |
| Test E2E & Golden | `tests/test_e2e.py` | Fixture JSON | Báo cáo test E2E | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                 | Thành viên/module được hỗ trợ | Kết quả                 |
| ------------------------- | ----------------------------- | ----------------------- |
| Cung cấp schema & Verifier code | M1 (Graph) | Node Verifier được tích hợp thành công vào LangGraph pipeline |
| Hỗ trợ phân loại mã lỗi | M4 (Policy) | Phân loại chính xác 50 outputs để M4 điều phối |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao          | Cách xác minh   |
| --------------------- | --------------------------- | ------------------------- | --------------- |
| Xử lý Customer Context | `src/agents/customer.py` | Lịch sử order (cắt 5), không có order hiện tại | `pytest tests/test_customer.py -v` |
| Xử lý Order Facts | `src/agents/order_product.py` | Thông tin items, sellers, counts gốc | `pytest tests/test_order.py -v` |
| Viết Verifier G1-G9 | `src/agents/verifier.py` | Component kiểm tra output | `pytest tests/test_verifier.py -v` |
| Xây dựng Validator | `tools/validate_output.py` | Script kiểm chứng độc lập | `python tools/validate_output.py output/` |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:

Script `tools/validate_output.py` hoạt động độc lập, giúp kiểm chứng 50 JSON outputs ở thư mục đầu ra so với 9 rules (G1-G9), tạo ra một bảng báo cáo 50 dòng in ra console PASS/FAIL và chi tiết các mã lỗi. Việc này đóng vai trò quyết định trong việc Triage lỗi cuối cùng.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Cung cấp thông tin nền tảng về khách hàng và sản phẩm (Customer Context & Order Facts) một cách chính xác, tuân thủ nghiêm ngặt các giới hạn cắt (cut-off) để đưa vào Policy Engine (M4). Đồng thời, xây dựng một hệ thống Verifier "gác cổng" độc lập (không thuộc Policy) nhằm đảm bảo các quyết định, bằng chứng từ M4 thoả mãn toàn bộ 9 rule (G1-G9).

### Cách triển khai

- **CustomerAgent**: Lọc `related_order_ids` dựa trên `customer_unique_id`, loại bỏ order hiện tại, sort tăng dần theo `order_purchase_timestamp` và lấy tối đa 5 phần tử đầu tiên.
- **OrderProductAgent**: Áp dụng `dict.fromkeys()` để deduplicate danh sách items/sellers/products mà vẫn giữ nguyên thứ tự xuất hiện ban đầu (thay vì dùng `set()`). Đếm `_count` bằng dữ liệu gốc trước khi array bị cắt bớt.
- **Verifier**: Xây dựng hàm kiểm chứng bao phủ 9 nhóm (G1-schema, G2-enum, G3-array limit, G4-lookup, G5-format, G6-rounding, G7-null handling, G8-cross field, G9-ordering) và sinh ra list mã lỗi có cấu trúc.

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | `OrderBundle` chứa dữ liệu CSV gốc     |
| Output                  | `CustomerContext`, `OrderFacts`, Error Codes |
| Module phụ thuộc        | DataStore từ M1 cung cấp input         |
| Module sử dụng output   | M4 dùng Context/Facts; Graph(M1) dùng Error Codes |
| Điều kiện lỗi cần xử lý | Xử lý triệt để array bị over-limit, category null |

### Cách xác minh

```bash
pytest tests/test_customer.py tests/test_order.py tests/test_verifier.py -v
```

- **Kết quả mong đợi:** Tất cả các test cases đều PASS, không có assertion error nào.
- **Kết quả thực tế:** 100% test pass.
- **Artifact/log:** Result report trên terminal khi chạy pytest.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Deduplicate danh sách sản phẩm và người bán cần loại bỏ phần tử trùng lặp nhưng bắt buộc phải giữ lại thứ tự xuất hiện theo dữ liệu gốc.
- **Các phương án đã cân nhắc:** Dùng `set()` hoặc dùng `list(dict.fromkeys())`.
- **Phương án đã chọn:** Sử dụng `list(dict.fromkeys())`.
- **Lý do:** Trade-off correctness. Dù `set()` có tốc độ tính toán nhanh hơn một chút, nó không giữ được thứ tự thêm vào, làm mất tính deterministic, dẫn đến vi phạm yêu cầu giữ nguyên thứ tự xuất hiện.
- **Bằng chứng quyết định phù hợp:** Vượt qua test `tests/test_order.py` kiểm tra field thứ tự array elements so khớp đúng với CSV.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** M4 tính toán sai logic vì trường `item_count` / `seller_count` không khớp số lượng thực tế.
- **Lệnh hoặc bước tái hiện:** Chạy test e2e với order có lớn hơn 5 items.
- **Nguyên nhân gốc:** Ở file `order_product.py`, thao tác tính độ dài (len) mảng lại được thực hiện **sau khi** mảng đã bị cắt giới hạn (≤5 cho item, ≤3 cho seller).
- **Cách xử lý:** Sửa lại luồng: tính toán `_count` ngay trên data ban đầu trước khi tiến hành cắt mảng.
- **Cách xác minh sau khi sửa:** Chạy lại `pytest tests/test_order.py` đảm bảo giá trị `count` bằng đúng số lượng row thực tế.
- **Điều học được:** Data analysis/metrics calculation luôn cần được tính trên toàn bộ tập raw thay vì các view đã bị transform.

## 7. Hiểu biết về luồng end-to-end

Giải thích ngắn gọn bằng lời của bạn về luồng hệ thống Multi-Agent E-Commerce:

**Câu trả lời:**

1. Từ đầu vào (CSV), `DataStore` đọc lên và phân phối dữ liệu cho 4 Agent chạy song song.
2. 4 Agents (bao gồm Customer và OrderProduct do M2 phụ trách) trích xuất Context và Facts, loại bỏ thông tin rác.
3. Policy Engine (M4) tập hợp tất cả dữ liệu lại, chạy bộ rules (không gọi LLM ở bước phân tích rules) để ra quyết định xử lý, sau đó mới gọi LLM giải thích.
4. Đầu ra của Policy Engine đi qua `Verifier` (do M2 phụ trách) để kiểm tra chéo (9 gates). Nếu không hợp lệ, trả về mã lỗi vào Repair Loop.
5. Nếu hợp lệ, hệ thống sinh ra file JSON lưu vào thư mục `output/`, toàn bộ log được ghi ở `trace.jsonl`.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Vũ Văn Huy
**Ngày xác nhận:** 2026-08-05
