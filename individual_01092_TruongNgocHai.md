 ## 1. Thành viên
 
 Họ và tên | `[Điền họ và tên]` |
| MSSV | `[Điền MSSV]` |
| Khóa/Lớp | `[Điền khóa/lớp]` |
| Vai trò chính | Full-stack Multi-Agent Engineer — thực hiện toàn bộ hệ thống |
| Ngày hoàn thành | 2026-08-05 |

## 2. Vai trò và phạm vi công việc

Tôi trực tiếp thiết kế, triển khai, tích hợp và kiểm thử toàn bộ pipeline Multi-Agent E-commerce Dispute Resolution. Phạm vi bao gồm dữ liệu, contracts, domain agents, orchestration, policy, LLM, verifier, trace, CLI, validator, test và tài liệu.

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Shared contracts | `src/contracts.py` | Schema trong README và SYSTEM_DESIGN | Pydantic models cho bundle, facts, decision, handoff và output | Hoàn thành |
| Datastore | `src/datastore.py` | Các CSV Olist | `OrderBundle` đã join, sort và chuẩn hóa null | Hoàn thành |
| Customer Agent | `src/agents/customer.py` | Bundle và history scope | Customer context và repeat-customer flag | Hoàn thành |
| Order/Product Agent | `src/agents/order_product.py` | Order items và product categories | Item, seller, product, category và count thật | Hoàn thành |
| Payment Agent | `src/agents/payment.py` | Items và payment rows | Payment reconciliation deterministic | Hoàn thành |
| Delivery Agent | `src/agents/delivery.py` | Order timestamps và shipping limits | Delivery/seller-handoff analysis | Hoàn thành |
| Coordinator Agent | `src/agents/coordinator.py` | Input scope và bundle | Bốn nhiệm vụ song song cùng domain handoffs | Hoàn thành |
| Policy Engine | `src/policy/rules.py`, `src/agents/policy.py` | Bốn nhóm facts và bundle | Issue, cause, party, refund, actions và policy handoff | Hoàn thành |
| Qwen integration | `src/llm.py`, `src/config.py`, `prompts/policy.md` | Prompt, facts và locked decision | Rationale/conflict từ Hugging Face Qwen | Hoàn thành |
| Verifier | `src/agents/verifier.py` | Final output và source bundle | Mã lỗi G1–G9 | Hoàn thành |
| LangGraph orchestration | `src/graph.py` | Case payload | Workflow load → coordinate → policy → verify/repair → write | Hoàn thành |
| CLI, trace và metadata | `src/main.py`, `src/trace.py` | `--case`, `--all`, `--no-llm` | Output JSON, trace JSONL và metadata | Hoàn thành |
| Validator độc lập | `tools/validate_output.py` | Output, input và CSV | Báo cáo PASS/FAIL có evidence re-lookup | Hoàn thành |
| Test | `tests/` | Fixtures và dữ liệu thật | Policy, domain, verifier và E2E tests | Hoàn thành |
| Tài liệu | `README.md`, `architecture.md`, `M4_POLICY_ENGINE_GUIDE.md` | Thiết kế và source code | Kế hoạch, kiến trúc, hướng dẫn kỹ thuật | Hoàn thành |

### Việc phối hợp và tích hợp

Do thực hiện toàn bộ hệ thống, tôi chịu trách nhiệm bảo đảm các module dùng cùng contract, không sai key state, không trùng logic tính toán và có thể chạy end-to-end. Tôi cũng xử lý dependency, cấu hình môi trường, trace audit và đóng gói output.

## 3. Kết quả thực hiện

| Nhiệm vụ | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- |
| Load và index dữ liệu Olist | Bundle cho từng claimed order, không filter DataFrame trong vòng lặp | Chạy 50 case bằng `DataStore` |
| Chạy bốn domain agent song song | Customer, order/product, payment và delivery facts | Coordinator trace có worker start/end và handoff |
| Áp dụng EC_POLICY_V2 | Sáu primary issue, năm secondary issue, refund và actions | 20 policy fixtures và precedence tests |
| Tính payment/delivery bằng code | Round hai chữ số, raw reconciliation, strict late threshold | Domain tests |
| Ground evidence | Order/item/payment/seller/policy IDs có thể re-lookup | Validator độc lập trên CSV |
| Điều phối LangGraph | StateGraph có conditional verify/repair route | E2E test và metadata `framework=langgraph` |
| Tích hợp Qwen | LLM chỉ giải thích và báo conflict; decision được khóa | Fake-LLM policy test và provider integration test |
| Kiểm chứng output | Nested Pydantic schema và G1–G9 | Verifier tests và batch validator |
| Audit | Trace lượt chạy mới nhất và runtime metadata | `logging/trace.jsonl`, `logging/metadata.json` |

Kết quả cuối cùng đã kiểm chứng:

```text
34 tests passed
50/50 output PASS
1050 trace events cho batch 50 case
framework = langgraph
```

## 4. Giải thích kỹ thuật

### Bài toán cần giải quyết

Mỗi khiếu nại chỉ cung cấp một `claimed_order_id`, trong khi quyết định phải dựa trên order, customer, item, seller, product, payment và delivery timestamps. Hệ thống cần chia việc cho nhiều agent, tổng hợp evidence, áp dụng policy theo thứ tự ưu tiên và kiểm tra output trước khi nộp.

### Kiến trúc triển khai

```text
input/EC_XXX.json
  → DataStore tạo OrderBundle
  → LangGraph load node
  → Coordinator Agent
      ├─ Customer Agent
      ├─ Order/Product Agent
      ├─ Payment Agent
      └─ Delivery Agent
  → 4 domain Handoff
  → Policy Agent: deterministic rules + Qwen explanation
  → Verifier G1–G9
  → repair tối đa 2 vòng hoặc safe output
  → output JSON + trace + metadata
```

Coordinator sử dụng `ThreadPoolExecutor` để chạy bốn worker độc lập trên cùng `OrderBundle`. Mỗi worker trả Pydantic facts. Coordinator tạo handoff có câu hỏi, facts, evidence và next suggestion.

### Tính toán deterministic

- Item total, freight total và payment total được cộng từ giá trị nguồn rồi round ở đầu ra.
- `reconciled` dùng raw difference với ngưỡng `<= 0.10 BRL`.
- Delivery variance là delivered-customer trừ estimated date.
- Seller handoff variance là carrier-handoff trừ shipping-limit sớm nhất của seller.
- Variance phải lớn hơn 0 mới được tính là trễ.
- Count được tính trước khi cắt array theo output limit.

### Policy và LLM

Primary issue được xét theo thứ tự:

```text
canceled paid
→ unavailable paid
→ late delivery do seller
→ late delivery do logistics
→ valid split payment
→ unsupported late claim
```

Rule engine quyết định issue, cause, party, refund, action và confidence. Qwen nhận facts cùng locked decision, chỉ được trả `rationale` và `conflicts`. Nếu Qwen cố thay issue hoặc refund, các giá trị đó bị bỏ qua. Nếu provider mất kết nối, hệ thống ghi `llm_error` nhưng không làm giảm confidence nghiệp vụ.

### Verifier và validator độc lập

Verifier kiểm:

1. Nested schema.
2. Enum.
3. Array limits.
4. Evidence tồn tại trong bundle/CSV.
5. Evidence format.
6. Rounding.
7. Null matrix.
8. Refund, status, history, seller order và root cause.
9. Secondary/action/rank/timestamp ordering.

`tools/validate_output.py` không import agent Verifier. Nó tự đọc input, dựng bundle và kiểm evidence ngược vào CSV để tạo second opinion.

### Input, output và contract

| Thành phần | Nội dung |
| --- | --- |
| Input | 50 JSON trong `input/`, 9 CSV Olist trong `data/` |
| Internal contract | `OrderBundle`, bốn domain facts, `PolicyDecision`, `Handoff`, LangGraph state |
| Output | 50 JSON theo schema README |
| Audit | `logging/trace.jsonl`, `logging/metadata.json` |
| Failure handling | Structured gate errors, hai repair rounds và safe output |

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Hệ thống cần thể hiện sử dụng LLM nhưng các field chấm điểm gồm nhiều phép tính và rule có thứ tự cứng.
- **Phương án cân nhắc:** để LLM tạo toàn bộ output; dùng rule-only; hoặc kiến trúc hybrid.
- **Phương án chọn:** Python chịu trách nhiệm toàn bộ số học, taxonomy và validation; Qwen chỉ giải thích và phát hiện conflict.
- **Lý do:** bảo đảm correctness, reproducibility, giảm hallucination và vẫn đáp ứng mục tiêu multi-agent có LLM.
- **Trade-off:** LLM không trực tiếp cải thiện các con số; đổi lại provider outage không phá batch.
- **Bằng chứng:** fake LLM cố thay primary/refund nhưng policy test vẫn giữ decision; 50 output pass validator khi chạy `--no-llm`.

## 6. Lỗi và blocker đã xử lý

### Xung đột LangGraph

- **Triệu chứng:** `TypeError: Reviver.__init__() got an unexpected keyword argument 'allowed_objects'`.
- **Nguyên nhân:** `langgraph 1.2.9` và checkpoint 4.x không tương thích với `langchain-core 0.2.43` trong environment `ai-action`.
- **Cách xử lý:** khóa `langchain-core==0.2.43`, `langgraph==0.2.76`, `langgraph-checkpoint<3.0`; gỡ `langgraph-prebuilt 1.1.0` dư.
- **Xác minh:** import `StateGraph` PASS và EC_001 chạy thành công trong đúng environment.

### Lỗi provider LLM

- **Triệu chứng:** trace có `llm_error: ConnectError`.
- **Nguyên nhân:** network/provider không khả dụng trong lượt chạy.
- **Cách xử lý:** fallback về deterministic decision; tách provider error khỏi business conflict; thêm `--no-llm` cho batch audit.
- **Xác minh:** confidence không giảm khi provider lỗi; Qwen được kiểm riêng bằng một case có network.

### Validator PASS giả

- **Triệu chứng:** validator cũ báo PASS dù không truyền bundle nên không chạy G4.
- **Nguyên nhân:** validator import `VerifierAgent` và gọi `verify(output)` không có dữ liệu nguồn.
- **Cách xử lý:** viết lại validator độc lập, đọc input tương ứng và re-lookup evidence trong CSV.
- **Xác minh:** evidence giả `seller:FAKE` bị test và validator từ chối.

## 7. Cách chạy và xác minh

Thiết lập môi trường:

```bash
conda activate ai-action
python -m pip install -r requirements.txt
```

Chạy test:

```bash
python -m pytest tests -q
```

Chạy một case deterministic:

```bash
python -m src.main --case EC_001 --no-llm
```

Chạy batch và validator:

```bash
python -m src.main --all --no-llm
python tools/validate_output.py output input
```

Chạy với Qwen:

```bash
python -m src.main --case EC_001
```

`trace.jsonl` được mở ở mode `w`, nên muốn artifact audit đủ 50 case phải chạy `--all` ở lượt cuối.

## 8. Hiểu biết về luồng end-to-end

1. CLI đọc input, tạo run ID và mở trace mới.
2. LangGraph load claimed order từ datastore.
3. Coordinator fan-out bốn worker, gom facts và handoffs.
4. Policy áp dụng cascade deterministic rồi gọi Qwen tùy cấu hình.
5. Verifier kiểm G1–G9 và LangGraph route PASS/repair/safe output.
6. CLI ghi output tương ứng với case và cập nhật metadata.
7. Validator độc lập kiểm lại toàn bộ output bằng CSV nguồn.
8. Lượt chạy `--all` tạo 50 output và trace audit hoàn chỉnh.

## 9. Cam kết cá nhân

- [x] Tôi trực tiếp thực hiện và có thể giải thích toàn bộ module trong hệ thống.
- [x] Tôi có thể mô tả luồng dữ liệu, agent handoff, policy và repair routing.
- [x] Tôi không sửa JSON output bằng tay.
- [x] Tôi chỉ ghi kết quả đã được kiểm chứng bằng test hoặc artifact.
- [x] Báo cáo không chứa `.env`, token, API key hoặc secret.
- [x] Báo cáo này phản ánh đúng phần việc cá nhân và không sao chép báo cáo của thành viên khác.

**Họ và tên:** `[Điền họ và tên]`

**Ngày xác nhận:** 2026-08-05