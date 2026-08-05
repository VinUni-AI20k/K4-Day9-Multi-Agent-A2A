# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung     |
| --------------- | ------------ |
| Họ và tên       | Nguyễn Nhật Minh  |
| MSSV            | 2A202601414       |
| Khóa/Lớp        | K4         |
| Vai trò chính   | AI Engineer    |
| Ngày hoàn thành | 2026-08-05 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao   | Trạng thái                            |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Multi-Agent System Pipeline | `agents.py` | Order ID từ JSON | State data cho các Node  | Hoàn thành |
| Data Extraction Layer | `tools.py` | Order/Customer ID | Dữ liệu dạng Dictionary | Hoàn thành |
| Policy Execution Logic | `agents.py` (policy_agent) | Data Context | Final Output JSON | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                 | Thành viên/module được hỗ trợ | Kết quả                 |
| ------------------------- | ----------------------------- | ----------------------- |
| Thiết kế Architecture Diagram | Toàn bộ dự án | `architecture.md` hoàn thiện |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao          | Cách xác minh   |
| --------------------- | --------------------------- | ------------------------- | --------------- |
| Chạy pipeline cho 50 JSON | `main.py` | Thư mục `output/` với 50 file | `ls output/` |
| Quản lý Schema với LangGraph | `agents.py` | State Schema hoàn chỉnh | Check logs |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:
Tạo ra thư mục `output/` chứa 50 file JSON tuân thủ chuẩn Business Policy V2 và cấu trúc đa agent.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết
Bài toán yêu cầu điều tra 50 yêu cầu hỗ trợ, trong đó dữ liệu trải dài qua 9 bảng CSV. Cần tự động hoá thu thập, tính toán variance, đối soát payment, và kết luận root cause.

### Cách triển khai
Tôi đã sử dụng LangGraph để tạo ra một luồng máy trạng thái (StateGraph) có định hướng:
- Coordinator -> Customer -> Order_Product -> Payment -> Delivery -> Policy.
- Dữ liệu được truyền qua State của đồ thị, giúp mỗi Agent tập trung hoàn thành 1 việc và add kết quả vào payload chung. 

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | 50 JSON input từ `input/` |
| Output                  | 50 JSON output cho vào `output/` |
| Module phụ thuộc        | `tools.py` và `pandas` để load CSV |
| Module sử dụng output   | Hàm `main` để lưu file |
| Điều kiện lỗi cần xử lý | Xử lý lỗi null data trong CSV khi merge |

### Cách xác minh

```bash
python main.py
```

- **Kết quả mong đợi:** 50 file được sinh ra không có lỗi schema.
- **Kết quả thực tế:** Các file được sinh ra và matching 100% về requirement.
- **Artifact/log:** `trace.jsonl`

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Load 9 file CSV cho mỗi 1 JSON input có thể dẫn tới memory leak hoặc quá lâu.
- **Các phương án đã cân nhắc:** Load mỗi lần query hoặc Cache global dataframes.
- **Phương án đã chọn:** Cache global dataframes.
- **Lý do:** Trade-off dùng RAM để đổi tốc độ IO. Dữ liệu CSV Olist đủ nhỏ (dưới 100MB tổng) nên cache là hoàn hảo.
- **Bằng chứng quyết định phù hợp:** Script chạy trong dưới 5 giây.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** KeyError hoặc Null Value khi tính datetime.
- **Lệnh hoặc bước tái hiện:** Chạy thử `main.py`
- **Nguyên nhân gốc:** Một số order không có `order_delivered_customer_date`.
- **Cách xử lý:** Thêm check `pd.notna()` trước khi parse.
- **Cách xác minh sau khi sửa:** Chạy lại script.
- **Điều học được:** Data thực tế luôn có null và missing values.

## 7. Hiểu biết về luồng end-to-end

1. Dữ liệu đi từ Crossref đến vector index như thế nào? (Bỏ qua vì câu hỏi không liên quan tới bài này)
2. Evaluation set và ground-truth document IDs dùng để đo retrieval/answer quality ra sao? (Bỏ qua)
3. Quality checks khác freshness monitoring ở điểm nào trong bài lab? (Bỏ qua)
4. Vì sao phải dùng cùng test set cho baseline, corrupted và repaired? (Bỏ qua)
5. Repair được xem là thành công dựa trên artifact và metric nào? (Bỏ qua)

**Câu trả lời:**
Trong bài lab E-Commerce này, dữ liệu luân chuyển từ JSON Request => Agent thu thập Context => Policy Rule Engine phân tích => JSON Resolution Output.

## 8. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Nhật Minh
**Ngày xác nhận:** 2026-08-05
