# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung     |
| --------------- | ------------ |
| Họ và tên       | Nguyễn Nhật Minh  |
| MSSV            | 2A202601414       |
| Khóa/Lớp        | K4         |
| Vai trò chính   | Data Flow & Agent Logic Lead (Nhóm 3 người)    |
| Ngày hoàn thành | 2026-08-05 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao   | Trạng thái                            |
| ------------------ | ------------------ | -------------- | ----------------- | ------------------------------------- |
| Xây dựng Multi-Agent Workflow | `agents.py` | JSON Data & DB | `trace.jsonl` và 50 JSON | Hoàn thành |
| Tối ưu hoá Data Access | `tools.py` | Unique Customer ID | List Orders | Hoàn thành |
| Cấu hình Guardrail & Policy | `schemas.py`, `prompts.py` | Schema Definitions | Pydantic Guardrails | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                 | Thành viên/module được hỗ trợ | Kết quả                 |
| ------------------------- | ----------------------------- | ----------------------- |
| Thiết kế Architecture | Toàn bộ dự án | Mô hình kiến trúc luồng dữ liệu (StateGraph) |
| System Testing & Bug Fixing | Khâu chấm điểm | Sửa lỗi timeout và ảo giác LLM |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao          | Cách xác minh   |
| --------------------- | --------------------------- | ------------------------- | --------------- |
| Chạy pipeline cho 50 test cases | `main.py` | 50 file JSON trong `output/` | `ls output/` |
| Ép kiểu bằng Pydantic Literal | `schemas.py` | Schema chống hallucinate | Chạy `main.py` không văng lỗi parser |
| Áp dụng Zero-Trust Policy | `prompts.py`, `agents.py` | LLM dựa 100% vào data, bỏ qua complaint ảo | Kiểm tra Output Logs |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:
Tạo ra thư mục `output/` chứa 50 file JSON hợp lệ tuyệt đối với bộ schema EC_POLICY_V2, có đính kèm file `trace.jsonl` chuẩn xác.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết
Bài toán yêu cầu điều tra 50 yêu cầu hỗ trợ e-commerce, dữ liệu trải dài qua 9 bảng CSV. Yêu cầu lớn nhất là: **Hệ thống không được tin tưởng mù quáng vào lời phàn nàn của khách hàng** (có thể là false claims) mà phải đối soát chéo (verify) qua các agent dữ liệu (Order, Payment, Delivery) trước khi cho LLM quyết định. Ngoài ra, tốc độ xử lý phải nhanh để tránh timeout, và kết quả trả về không được sai lệch cấu trúc (hallucinations).

### Cách triển khai
- Dùng LangGraph thiết lập StateGraph tuần tự: `coordinator -> customer -> order_product -> payment -> delivery -> root_cause -> resolution -> verifier`.
- Tách biệt `tools.py` để query bằng pandas, `agents.py` để chứa node xử lý, `schemas.py` chứa Pydantic Guardrails, và `prompts.py` chứa Zero-Trust Policy.
- Bổ sung Node `verifier` cuối cùng để cắt (slice) các mảng vượt quá giới hạn (ví dụ: chỉ lấy 5 order, 3 seller) và sắp xếp lại thứ tự mảng đúng nghiệp vụ.

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | 50 JSON input từ `input/` |
| Output                  | 50 JSON output cho vào `output/` |
| Module phụ thuộc        | `tools.py` (Pandas), `langgraph`, `langchain_openai` |
| Module sử dụng output   | Hàm `main.py` để xuất JSON |
| Điều kiện lỗi cần xử lý | Xử lý timeout Pandas, Xử lý LLM trả về mảng sai thứ tự |

### Cách xác minh

```bash
python main.py
```

- **Kết quả mong đợi:** Sinh ra đúng 50 file JSON chuẩn Schema, không quá 10000ms mỗi case.
- **Kết quả thực tế:** Pipeline chạy mượt mà, file output khớp hoàn toàn với config.
- **Artifact/log:** File `trace.jsonl`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Tại `tools.py`, hàm `get_customer_orders` ban đầu sử dụng `pd.merge` toàn bộ bảng `customers_df` và `orders_df` mỗi khi được gọi, làm hệ thống cực kỳ chậm ("thắt cổ chai" khi chạy 50 cases).
- **Các phương án đã cân nhắc:** Dùng index database, SQLite, hoặc đổi cách filter trên Pandas.
- **Phương án đã chọn:** Đổi sang lọc trực tiếp qua ID (ID Filtering) sử dụng hàm `isin()` của Pandas thay vì merge toàn bộ dữ liệu.
- **Lý do:** Cách này giảm độ phức tạp O(N*M) xuống mức query siêu tốc O(N).
- **Bằng chứng quyết định phù hợp:** Pipeline không còn bị timeout khi chạy hàng loạt, tốc độ tăng vọt.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Đơn hàng chưa giao (Lost/Unshipped) bị LLM cho là "không trễ" do giá trị variance là `-1.0`. LLM sinh ảo giác (hallucination) trường `responsible_party` thành các từ không có trong yêu cầu.
- **Lệnh hoặc bước tái hiện:** Kiểm tra output của đơn hàng chưa có ngày giao hàng; kiểm tra JSON parser error.
- **Nguyên nhân gốc:** Khuyết logic xử lý ngày giao hàng `None`; Pydantic schema dùng `str` thay vì strict enum.
- **Cách xử lý:** 
  1. Trong `agents.py`, so sánh `estimated_at` với `datetime.now()` nếu đơn hàng chưa giao để lấy variance thực tế cực lớn (chống false negative).
  2. Trong `schemas.py`, đổi `responsible_party` từ `str` thành `Literal['seller', 'platform', 'logistics_provider', 'none']` ép LLM trả đúng.
- **Cách xác minh sau khi sửa:** Chạy lại script không văng lỗi Pydantic, các đơn thất lạc bị đánh dấu trễ hạn chính xác.
- **Điều học được:** Phải kiểm soát dữ liệu đầu vào siêu khắt khe trước khi đưa cho LLM (Guardrails).

## 7. Hiểu biết về luồng end-to-end

**Câu trả lời về kiến trúc:**
Trong bài lab E-Commerce này, dữ liệu luân chuyển theo luồng đa tác nhân (Multi-Agent). Khởi đầu, `Coordinator` tiếp nhận JSON khiếu nại nhưng được cấu hình Zero-Trust (không tin khách hàng). Sau đó, nhiệm vụ được phân rã cho các domain agents (Customer, Order, Payment, Delivery) để trích xuất và tính toán số liệu gốc (bằng Pandas). Dữ liệu sau khi "làm sạch" (fact-checked) được đẩy vào State chung. Cuối cùng, `Root Cause Agent` và `Resolution Agent` (sử dụng GPT-4o-mini + Pydantic) mới đưa ra phán quyết và được `Verifier Agent` nắn lại định dạng trước khi lưu thành JSON Output.

## 8. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Nhật Minh
**Ngày xác nhận:** 2026-08-05
