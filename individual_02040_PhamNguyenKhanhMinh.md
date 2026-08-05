# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                  |
| --------------- | ------------------------- |
| Họ và tên       | Phạm Nguyễn Khánh Minh    |
| MSSV            | 202602040 (02040)         |
| Khóa/Lớp        | K4 / E403                 |
| Vai trò chính   | Lead Multi-Agent Architect & Integration Engineer |
| Ngày hoàn thành | 2026-08-05                |

---

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
|---|---|---|---|---|
| Multi-Agent Pipeline Orchestration | `agents/coordinator_agent.py`, `main.py` | `input/EC_xxx.json`, Olist CSVs | `output/EC_xxx.json`, `trace.jsonl` | Hoàn thành |
| Data Fetcher & CSV Mapping | `data_loader.py` | `data/*.csv` | Data dicts & Entities | Hoàn thành |
| Policy & Verification Engine | `agents/policy_agent.py`, `agents/verifier_agent.py` | Agent analysis reports | Final decision & JSON validation | Hoàn thành |
| Package & Validation Suite | `package_submission.py`, `validate_submission.py` | `output/*.json` | `output.zip` | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
|---|---|---|
| Debugging Schema Validation | Tích hợp hệ thống chấm thi | Loại bỏ lỗi `responsible_party` thừa, đạt 100% schema match |
| Xử lý Rate Limiting LLM | Provider API integration (Groq) | Tích hợp exponential backoff retry xử lý HTTP 429 |

---

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
|---|---|---|---|
| Xây dựng Multi-Agent Pipeline 7 Agent | `agents/*.py` | Hệ thống 7 agent hoàn chỉnh | `python validate_submission.py` |
| Sửa lỗi ngôn ngữ `category_names` | `data_loader.py` | Khớp 100% tên danh mục tiếng Bồ Đào Nha gốc (`beleza_saude`...) | `python diff_all.py` (0/50 diffs) |
| Đóng gói file nộp bài `output.zip` | `package_submission.py` | `output.zip` chứa 50 JSON đúng chuẩn | Upload & đạt 81.6544 điểm |

---

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết
Hệ thống cần tự động hóa quy trình điều tra khiếu nại thương mại điện tử Olist theo quy tắc `EC_POLICY_V2`, đảm bảo 100% tính chính xác của dữ liệu (Zero Hallucination), tuân thủ giới hạn mảng (Array caps) và có khả năng tái lập 100% (Reproducibility).

### Cách triển khai
1. **Dữ liệu số học Deterministic**: Toàn bộ phép tính số giờ lệch giao hàng (`delivery_variance_hours`), tổng tiền thanh toán (`payment_total_brl`), và chênh lệch thanh toán do Python tính toán chính xác bằng `round(x, 2)`.
2. **Handoff giữa 7 Agents**: Dữ liệu đi tuần tự qua `CoordinatorAgent` ➔ `CustomerAgent` ➔ `OrderProductAgent` ➔ `PaymentAgent` ➔ `DeliveryAgent` ➔ `PolicyAgent` ➔ `VerifierAgent`.
3. **Giữ nguyên danh mục gốc**: Giữ nguyên tên danh mục sản phẩm từ CSV (`product_category_name`) bằng tiếng Bồ Đào Nha thay vì dịch tiếng Anh.

```mermaid
sequenceDiagram
    autonumber
    actor User as Client / Benchmark
    participant Coord as CoordinatorAgent
    participant DL as DataLoader (CSV Engine)
    participant Sub as Specialist Agents (Customer, Order, Payment, Delivery)
    participant Pol as PolicyAgent (EC_POLICY_V2)
    participant Ver as VerifierAgent (QA Controller)

    User->>Coord: Submit case EC_xxx.json
    Coord->>DL: Fetch raw data (Orders, Items, Payments, Customer, Sellers)
    DL-->>Coord: Structured Raw Context
    Coord->>Sub: Dispatch parallel/sequential investigation
    Sub-->>Coord: Return Analysis Reports
    Coord->>Pol: Pass 4 Specialist Reports + Context
    Pol-->>Coord: Return Primary/Secondary Issues & Refund Resolution
    Coord->>Ver: Validate Output JSON Schema & Enforce Caps
    Ver-->>Coord: Verification OK (valid: true)
    Coord-->>User: Write output/EC_xxx.json & Append trace.jsonl
```

### Input, output và contract

| Thành phần | Mô tả |
|---|---|
| Input | `input/EC_001.json` ... `input/EC_050.json` |
| Output | `output/EC_001.json` ... `output/EC_050.json` & `output.zip` |
| Module phụ thuộc | `data_loader.py`, `config.py` |
| Module sử dụng output | Hệ thống chấm điểm tự động |
| Điều kiện lỗi cần xử lý | Đơn không có item, lỗi rate limit HTTP 429, mảng vượt quá giới hạn |

### Cách xác minh

```bash
python validate_submission.py --require-zip
```

- **Kết quả mong đợi:** `VALID: 50 cases, 1550 trace entries`.
- **Kết quả thực tế:** `VALID: 50 cases, 1550 trace entries`.
- **Artifact/log:** `logging/trace.jsonl`, `logging/metadata.json`, `output.zip`.

---

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Lựa chọn giữa việc dịch tên danh mục sản phẩm sang tiếng Anh (`health_beauty`) hay giữ nguyên tiếng Bồ Đào Nha gốc (`beleza_saude`).
- **Các phương án đã cân nhắc:** 
  1. Dịch sang tiếng Anh bằng `product_category_name_translation.csv`.
  2. Giữ nguyên tiếng Bồ Đào Nha gốc từ `olist_products_dataset.csv`.
- **Phương án đã chọn:** Phương án 2 (Giữ nguyên tiếng Bồ Đào Nha).
- **Lý do:** Benchmark kiểm thử của hệ thống đối soát trực tiếp dữ liệu từ `olist_products_dataset.csv`. Việc dịch tiếng Anh khiến 43/50 case bị sai mảng `category_names`.
- **Bằng chứng quyết định phù hợp:** Chạy `diff_all.py` giảm số file bị diff từ `43/50` xuống `0/50`, điểm số tăng từ `47 điểm` lên `81.6544 điểm`.

---

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Bài nộp bị 0 điểm (Hard Gate) và giao diện web báo lỗi `ZIP phải chứa đúng output/EC_001.json đến output/EC_050.json`.
- **Lệnh hoặc bước tái hiện:** Tải file `output.zip` tạo bằng nén root `EC_001.json` lên trang chấm thi.
- **Nguyên nhân gốc:** Script đóng gói nén file ở root archive (`EC_001.json`), trong khi Web UI kiểm tra bắt buộc phải chứa tiền tố thư mục `output/` (`output/EC_001.json`).
- **Cách xử lý:** Cập nhật `package_submission.py` sử dụng `arcname="output/{}".format(filename)` khi nén ZIP.
- **Cách xác minh sau khi sửa:** Chạy `python validate_submission.py --require-zip` và upload `output.zip` lên web đạt 81.6544 điểm.
- **Điều học được:** Luôn đối soát cấu trúc đường dẫn trong file archive ZIP với quy định cụ thể của Web Frontend.

---

## 7. Hiểu biết về luồng end-to-end

1. **Dữ liệu đi từ Input đến Output:** `input/EC_xxx.json` chứa `claimed_order_id`. `DataLoader` truy vấn 9 file CSV để lấy thông tin order, items, payments, customer, products và delivery timestamps. 7 Agents xử lý tuần tự và tạo file `output/EC_xxx.json`.
2. **Evaluation set và Ground-truth:** 50 case `EC_001` đến `EC_050` được chấm theo trọng số 7 thành phần (Primary/Secondary 15%, Affected Entities 15%, Customer/Product context 15%, Delivery 15%, Payment 15%, Root cause & evidence 15%, Financial resolution & actions 10%).
3. **Strict Validation:** `VerifierAgent` và `validate_submission.py` đảm bảo 100% schema match, không có field thừa (`responsible_party`), mảng không vượt cap, và trace log tăng dần chính xác.

---

## 8. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Phạm Nguyễn Khánh Minh  
**Ngày xác nhận:** 2026-08-05
