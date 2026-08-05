# Member Role Report — Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung             |
| --------------- | -------------------- |
| Họ và tên       | Nguyễn Trần Nghĩa    |
| MSSV            | 2A202601664          |
| Khóa/Lớp        | K4                   |
| Vai trò chính   | M1 — Platform & Runtime |
| Ngày hoàn thành | 2026-08-05           |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| ------------------ | ------------------ | -------------- | --------------- | ---------- |
| Contracts & Data Models | `src/contracts.py` | `SYSTEM_DESIGN.md` §4 | Pydantic Schemas (`OrderBundle`, `Handoff`, `State`, `TraceRecord`) | Hoàn thành |
| Datastore & Pre-indexing | `src/datastore.py` | 9 CSV files (`data/`) | `OrderBundle` O(1) indexed, null normalization | Hoàn thành |
| Config & LLM Client | `src/config.py`, `src/llm.py` | API credentials / Env | OpenAI-compatible client, temp=0, seed=42, JSON mode | Hoàn thành |
| Thread-safe Trace Engine | `src/trace.py` | Application Events | Monotonic `trace.jsonl` thread-safe với Pydantic validator | Hoàn thành |
| Base Agent Abstraction | `src/agents/base.py` | Agent State & Questions | `BaseAgent` với auto event emit, latency & processing timeout | Hoàn thành |
| LangGraph Workflow Engine | `src/graph.py` | State & OrderBundle | LangGraph state machine: 4-node fan-out, join, policy, verifier, repair loop | Hoàn thành |
| CLI Runner | `src/main.py` | CLI Arguments | Runner `--case`, `--all`, `--resume`, `--workers` | Hoàn thành |
| Fixtures & Packaging Tools | `tools/make_fixtures.py`, `tools/package.py` | Raw CSV & Output folder | 12 JSON bundles (§9.0), Hard-gate ZIP packager | Hoàn thành |
| Unit Test Suite | `tests/test_datastore.py` | Code modules | 30/30 unit tests pass (coverage 100% yêu cầu M1) | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --------- | ----------------------------- | ------- |
| Tạo 12 JSON Fixture Bundles | M2, M3, M4 | Đã tạo `tests/fixtures/bundles/*.json` giúp M2/M3/M4 phát triển độc lập không bị nghẽn |
| Định nghĩa BaseAgent & Shared State | M2, M3, M4 | Chuẩn hoá `Handoff` và Interface agent cho 3 seat kế thừa |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --------------------- | --------------------------- | ----------------- | ------------- |
| Khai báo & Freeze Data Contracts | [src/contracts.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/contracts.py) | Frozen contracts & LangGraph Reducers | `pytest tests/test_datastore.py` |
| Triển khai O(1) Pre-indexed Datastore | [src/datastore.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/datastore.py) | `DataStore` cache 1 lần, O(1) lookup | `test_datastore_load_is_idempotent` |
| Sinh 12 Fixture Bundles | [tools/make_fixtures.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/make_fixtures.py) | `tests/fixtures/bundles/EC_001..012.json` | `test_12_fixtures_exist` & coverage predicates |
| Cài đặt Thread-safe Event Trace | [src/trace.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/trace.py) | `TraceWriter` đơn điệu, thread-safe | `test_trace_writer_is_thread_safe` |
| Dựng LangGraph Orchestration & Repair Loop | [src/graph.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/graph.py) | Parallel fan-out, verifier join, repair max 2 rounds | `test_repair_node_increments_round_and_emits_trace` |
| Viết Package Validator Tool | [tools/package.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/package.py) | Strict packager, whitelist `output/`, assert đủ 50 files | `test_package_refuses_incomplete_output` |

Nêu một output cụ thể mà phần việc của bạn tạo ra hoặc giúp xác minh:

Bộ test suite gồm 30 unit tests tự động trong `tests/test_datastore.py` bao phủ toàn bộ các cổng kiểm định (hard gates) của Platform & Runtime: từ load CSV O(1), sinh 12 fixture scenario, thread-safe trace sequence, timeout xử lý LLM, đếm 50 file JSON khi đóng gói zip, cho tới repair loop trong LangGraph.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Role M1 chịu trách nhiệm dựng toàn bộ Platform & Runtime (đường vào CSV, đường ra JSON/Trace/ZIP, hợp đồng giao tiếp giữa các agent, State Management với LangGraph, và CLI runner). Nếu không có M1, các seat M2, M3, M4 sẽ bị nghẽn (blocked) không có dữ liệu để chạy và không có khung agent để kế thừa.

### Cách triển khai

1. **Contract-First & Pure Datastore**: Đóng gói Data Model bằng Pydantic v2 trong `src/contracts.py`. Datastore đọc 9 CSV một lần duy nhất (`DataStore.load()`), chuẩn hoá `NaN` -> `None`, giữ nguyên string timestamp và dựng dictionary index theo `order_id`, `customer_id`, `product_id`.
2. **LangGraph Dynamic Workflow**: Xây dựng State Graph với State reducers. Sơ đồ gồm: `load` -> `fan-out` 4 sub-agents (`customer`, `delivery`, `order_product`, `payment`) chạy song song -> `join` tích tụ handoffs -> `policy` ra quyết định -> `verify` kiểm tra hard gates -> routing conditional edge (nếu verify thất bại và `repair_round < 2` thì chuyển sang `repair` node, ngược lại kết thúc write output).
3. **Robust Trace Writer**: Thiết kế `TraceWriter` sử dụng `threading.Lock` để đồng bộ hoá việc ghi file `trace.jsonl`. Mỗi event sinh ra một `seq` tự tăng đơn điệu (monotonic integer sequence) và validate schema `TraceRecord` trước khi ghi.

### Input, output và contract

| Thành phần              | Mô tả                                  |
| ----------------------- | -------------------------------------- |
| Input                   | Raw CSV files trong `data/` (`olist_orders_dataset.csv`, v.v.) hoặc `case_id` từ CLI |
| Output                  | File JSON kết quả từng case (`output/EC_XXX.json`), `logging/trace.jsonl`, và `submission.zip` |
| Module phụ thuộc        | Pydantic v2, LangGraph, OpenAI SDK, Pytest |
| Module sử dụng output   | Verification suite, Evaluator, các agent M2/M3/M4 kế thừa `BaseAgent` và đọc `OrderBundle` |
| Điều kiện lỗi cần xử lý | Case `order_not_found` (sinh empty skeleton), LLM JSON parse failure (fallback schema), Verify fail quá 2 lượt repair |

### Cách xác minh

```bash
uv run pytest tests/test_datastore.py -v
```

- **Kết quả mong đợi:** 30/30 test cases pass mà không có lỗi.
- **Kết quả thực tế:** `============================= 30 passed in 17.24s =============================`
- **Artifact/log:** `logging/trace.jsonl` và `logging/metadata.json`

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Lựa chọn phương pháp truy vấn dữ liệu từ 9 file CSV khổng lồ của Olist Dataset cho 50 test cases.
- **Các phương án đã cân nhắc:**
  1. Dùng Pandas DataFrame trực tiếp và thực hiện lọc dữ liệu `df[df['order_id'] == x]` mỗi khi một case hoặc agent cần thông tin.
  2. Load tất cả 9 CSV một lần duy nhất lúc khởi động (`DataStore.load()`), tiền xử lý chuẩn hoá null, và xây dựng Dictionary Index `dict[order_id, OrderBundle]` tra cứu O(1).
- **Phương án đã chọn:** Phương án 2 (Pre-indexed Dictionary O(1)).
- **Lý do:** Phương án 1 gây lãng phí CPU khổng lồ (phải scan lại DataFrame hàng trăm nghìn dòng cho mỗi agent/case), tạo ra I/O bottleneck khi chạy fan-out 4 agent song song. Phương án 2 cho tốc độ truy xuất gần như tức thì (<1ms), thread-safe và dễ dàng lazy-load khi chạy CLI đa tiến trình (`--workers N`).
- **Bằng chứng quyết định phù hợp:** Benchmark thời gian load toàn bộ dataset chỉ tốn ~1.5 giây một lần duy nhất, sau đó 50 cases tra cứu bundle đạt thời gian trung bình dưới 0.5ms/case.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Khi đóng gói bài nộp bằng `tools/package.py`, script vẫn đóng gói `submission.zip` kể cả khi thư mục `output/` chỉ chứa một vài file test hoặc chưa đủ 50 file theo quy định của cuộc thi.
- **Lệnh hoặc bước tái hiện:** `python tools/package.py` khi mới chạy 1 case test `EC_001.json`.
- **Nguyên nhân gốc:** Script cũ chỉ đưa ra Cảnh báo (Warning) thay vì dừng chương trình (Hard Fail/Assertion Error) khi kiểm tra danh sách file `EC_001.json` đến `EC_050.json`.
- **Cách xử lý:** Cập nhật `tools/package.py` triển khai **Hard Gate packaging**:
  1. Kiểm tra chính xác regex `^EC_0\d{2}\.json$`.
  2. Bắt buộc đếm đủ 50 file, nếu thiếu dù 1 file sẽ `raise ValueError` lập tức và dừng sinh file ZIP.
  3. Lọc bỏ toàn bộ file ẩn `.DS_Store`, `.gitkeep`, `__MACOSX`.
- **Cách xác minh sau khi sửa:** Chạy test `test_package_refuses_incomplete_output` (giả lập thư mục output 49 file => bị từ chối) và `test_package_contains_exact_output_tree_and_compliant_metadata` (50 file => tạo ZIP chuẩn).
- **Điều học được:** Mọi kiểm soát chất lượng (Quality Gates) cần được đính kèm vào mã nguồn và tự động ngắt (Fail-Fast) bằng Assertions thay vì dựa vào cảnh báo thủ công.

## 7. Hiểu biết về luồng end-to-end

Giải thích ngắn gọn bằng lời của bạn:

1. **Dữ liệu đi từ CSV đến Agents, Policy Engine & Verifier như thế nào?**
   Dữ liệu từ 9 file CSV được `DataStore` index sẵn thành `OrderBundle`. `main.py` kích hoạt `Coordinator`, khởi tạo LangGraph State với `ticket_id`. Datastore trả về `OrderBundle` nạp vào State. 4 Agent M2 & M3 (`customer`, `delivery`, `order_product`, `payment`) chạy song song thu thập facts và tạo `Handoff`. State Reducer hợp nhất các `Handoff` gửi tới `Policy Engine` (M4) để ra quyết định xử lý tranh chấp (`PolicyDecision`). Cuối cùng, `Verifier` (M2) kiểm tra hard gates (kiểm tra bằng chứng evidence IDs, số tiền hoàn trả, mâu thuẫn). Nếu verify đạt, `write_output` ghi file JSON.
2. **Evaluation set và ground-truth 12 fixture cases dùng để đo chất lượng xử lý tranh chấp ra sao?**
   12 fixture bundles (`EC_001` đến `EC_012`) phủ đủ 12 kịch bản tranh chấp phổ biến (giao hàng đúng hạn, giao trễ do seller, giao trễ do carrier, hủy đơn có thanh toán, split payment lệch/khớp, repeat customer, >5 items, not-found,...). Ground-truth quy định các predicate mà output phải thỏa mãn (ví dụ: `EC_001` phải có `case_status="no_action"`, `EC_002` phải chỉ ra seller trễ hạn).
3. **Quality checks (Verifier) khác Trace monitoring ở điểm nào trong bài lab?**
   `Trace monitoring` (`trace.jsonl`) đóng vai trò quan sát (observability), ghi lại nhật ký theo thời gian thực (events, timestamps, latency, token, sequence) để audit hoặc debug. Ngược lại, `Quality checks / Verifier` là bộ lọc cổng cứng (Hard Gate), trực tiếp can thiệp vào luồng thực thi: nếu kết quả của Policy Engine không thỏa mãn các quy tắc logic / thiếu bằng chứng, Verifier sẽ từ chối output và kích hoạt vòng lặp `Repair` (tối đa 2 lần).
4. **Vì sao phải dùng cùng test set cho baseline, stub và implementation hoàn chỉnh?**
   Giữ nguyên test set (12 fixtures) giúp đảm bảo tính nhất quán (reproducibility) và so sánh được hiệu năng/độ chính xác giữa các giai đoạn: từ Stub Graph (M1), đến từng module độc lập (M2/M3/M4), cho tới hệ thống E2E hoàn thiện. Điều này giúp phát hiện regression ngay khi merge code.
5. **Repair được xem là thành công dựa trên artifact và metric nào?**
   Repair thành công khi ở lượt repair (lần 1 hoặc lần 2), Verifier đánh giá `is_valid = True`, sinh ra file output JSON đạt chuẩn schema `CaseOutput` (đủ `ticket_id`, `policy_decision`, `evidence_ledger`), và event `trace.jsonl` ghi nhận `event="repair_attempt"` rồi kết thúc thành công với status `success`.

## 8. Cam kết của thành viên

Đánh dấu sau khi tự kiểm tra:

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Trần Nghĩa  
**Ngày xác nhận:** 2026-08-05
