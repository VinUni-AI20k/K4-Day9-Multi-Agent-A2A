# Báo cáo cá nhân — Day 9: Multi-Agent A2A

## 1. Thông tin cá nhân

| Thông tin | Nội dung |
| --- | --- |
| Họ và tên | Nguyễn Lâm Tùng Bách |
| MSSV | 2A202601830 |
| Khóa/Lớp | K4 |
| Vai trò chính | Thiết kế và tích hợp pipeline multi-agent |
| Ngày hoàn thành | 2026-08-05 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Orchestration A2A | `src/coordinator.py` | 50 input JSON và repository | Handoff đã định tuyến | Hoàn thành |
| Policy và kiểm chứng | `src/policies/ec_policy_v2.py`, `src/verifier.py` | Fact bundle từ specialist | Resolution đã xác minh | Hoàn thành |
| Artifact và kiểm thử | `src/runner.py`, `tests/` | Resolution của 50 case | Output, trace, metadata | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Chuẩn hóa truy cập dữ liệu | Tất cả specialist agent | Repository read-only, join theo khóa Olist và giữ source order |
| Tài liệu tích hợp | Nhóm phát triển/chấm bài | `architecture.md` và Quick start trong README |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | Artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Điều phối 50 case qua 6 specialist/verifier | `trace.jsonl` | 50 record, 1 record/case | Pytest trace |
| Áp dụng đủ 6 nhánh policy | `output/EC_*.json` | 50 resolution | Unit test distribution và source-backed verifier |
| Kiểm tra artifact end-to-end | `tests/test_verifier.py` | Đủ 50 JSON và 50 trace record | Source-backed verifier |

Kết quả thực tế gồm 8 canceled paid, 6 unavailable paid, 10 late seller, 10 late
logistics, 8 valid split payment và 8 unsupported late claim. Mỗi case đã qua
verifier trước khi được ghi.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Mỗi khiếu nại phải join order với customer, item, seller, product và payment;
tính đúng delivery/handoff variance; xác định trách nhiệm theo thứ tự policy; và
không tạo evidence không tồn tại. Order có nhiều dòng item/payment và order không
có item là hai tình huống dễ làm sai tổng tiền hoặc nhân bản dữ liệu.

### Cách triển khai

Repository đọc mỗi CSV một lần, tạo index theo khóa và vẫn giữ danh sách theo thứ
tự nguồn. Coordinator gọi Customer và Order/Product Agent, sau đó handoff item
facts cho Payment và Delivery Agent. Policy Agent nhận bundle đã chuẩn hóa, chạy
decision table theo thứ tự ưu tiên và dựng output. Verifier độc lập đối chiếu ID,
null, timestamps, evidence, refund, giới hạn array và chỉ trả `valid=true` nếu
không có lỗi.

Số tiền dùng `Decimal`; reconciled khi trị tuyệt đối difference không quá 0.10
BRL. Số giờ là chênh lệch giây chia 3600. Cả hai được làm tròn hai chữ số bằng
`ROUND_HALF_UP`. Với mỗi seller, shipping limit sớm nhất được dùng để đánh giá
handoff.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | `input/EC_nnn.json`, policy `EC_POLICY_V2`, 9 CSV Olist |
| Output | JSON theo schema README, JSONL trace, metadata và ZIP |
| Module phụ thuộc | `src/data_repository.py`, các module trong `src/agents/` |
| Module sử dụng output | Coordinator, Verifier, CLI writer |
| Điều kiện lỗi | Thiếu order, policy sai, input trùng, ID/evidence giả, sai null/refund/limit |

### Cách xác minh

```bash
python scripts/check_data.py
python -m src.runner --all --zip output.zip
python -m src.runner --validate-only
python -m pytest -v
```

- **Kết quả mong đợi:** 50 output hợp lệ, 50 trace record, ZIP đúng 50 member.
- **Kết quả thực tế:** 42/42 test pass; distribution đủ 50 case.
- **Artifact/log:** `output/`, `trace.jsonl`, `metadata.json`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Policy và công thức đều xác định rõ, trong khi output bị trừ điểm nếu có fact/evidence tự sinh.
- **Phương án cân nhắc:** dùng LLM cho từng specialist; hoặc dùng agent module tất định trao đổi bằng typed message.
- **Phương án chọn:** agent module tất định; Qwen3-8B local chỉ diễn giải kết quả đã verify.
- **Lý do:** phần nghiệp vụ vẫn tái lập chính xác, không cần secret và tránh hallucination; model không thể thay đổi policy, tiền, ID hoặc evidence.
- **Bằng chứng:** hai lần gọi cùng dữ liệu cho cùng nội dung resolution; toàn bộ 50 output qua verifier và 4 test artifact.

## 6. Một lỗi đã xử lý

- **Triệu chứng:** order trạng thái `unavailable` không có item khiến phép đối soát 0 với payment tạo kết luận sai.
- **Tái hiện:** xem `output/EC_012.json` sau khi chạy pipeline.
- **Nguyên nhân gốc:** không thể biết expected item total khi không có item row; giá trị 0 không tương đương dữ liệu chưa có.
- **Cách xử lý:** đặt `expected_total_brl`, `difference_brl`, `reconciled` thành `null`; giữ item/seller/product/category/handoff arrays rỗng.
- **Xác minh:** `test_every_output_passes_independent_verifier` kiểm tra quy tắc cho mọi case.
- **Điều học được:** cần phân biệt “giá trị bằng 0” và “không đủ dữ liệu” trong contract.

## 7. Hiểu biết về luồng end-to-end

Input case cung cấp claimed order ID. Repository dùng ID đó lấy order, nối customer
để tìm unique identity/history, nối items sang seller/product/category và lấy tất
cả payment rows. Các specialist trả facts về Coordinator thay vì tự kết luận toàn
case. Payment và Delivery Agent tính các chỉ số; Policy Agent chọn issue, party,
refund, action và evidence; Verifier quay lại source để chặn kết quả sai trước khi
ghi JSON. Evaluation được thực hiện trên cùng 50 input và cùng snapshot CSV để mọi
lần chạy so sánh được. Quality checks nằm sau bước policy, khác với monitoring dữ
liệu mới: chúng xác minh correctness của artifact hiện tại. Một thay đổi chỉ được
xem là thành công khi 50 output vẫn qua source-backed verifier, trace đủ handoff và
ZIP chỉ chứa đúng file cần nộp.

## 8. Cam kết của thành viên

- [x] Nội dung kỹ thuật phản ánh artifact và lệnh đã xác minh trong repo.
- [x] Có thể giải thích luồng end-to-end và contract giữa các agent.
- [x] Không khai báo thành công cho kiểm tra chưa chạy.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo được viết theo implementation thực tế của project.
- [x] Đã điền và tự xác nhận thông tin định danh cá nhân.

**Họ và tên:** Nguyễn Lâm Tùng Bách

**Ngày xác nhận:** 2026-08-05
