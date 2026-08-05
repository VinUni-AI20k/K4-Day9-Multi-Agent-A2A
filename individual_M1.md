# INDIVIDUAL REPORT — M1: PLATFORM & RUNTIME

## 1. Thông tin cá nhân
- **Seat**: M1 — Platform & Runtime
- **Branch**: `m1-platform` (hoặc `dev/nghia`)

## 2. Các file sở hữu & đã hoàn thành
- [src/contracts.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/contracts.py): Đã freeze Pydantic Data Contracts & LangGraph State với Reducers.
- [src/config.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/config.py): Khai báo auditable `Qwen2.5-7B-Instruct` (7.6B), `temperature=0`, `seed=42`, timeout và token cap.
- [src/datastore.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/datastore.py): Load một lần các CSV cần cho contract, chuẩn hoá null, và pre-index O(1) tra cứu `OrderBundle`; khóa lazy-load cho batch nhiều worker.
- [src/llm.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/llm.py): Client OpenAI-compatible có JSON mode, request timeout, exponential backoff và deterministic fallback.
- [src/trace.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/trace.py): `TraceWriter` thread-safe, sequence tăng đơn điệu và validate theo `TraceRecord`.
- [src/agents/base.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/agents/base.py): Base class `BaseAgent` đo latency và tự động emit events.
- [src/graph.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/graph.py): Workflow LangGraph fan-out 4 agent, join, policy, verifier, repair tối đa 2 vòng, safe skeleton và write node.
- [src/main.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/main.py): CLI Runner (--case, --all, --resume, --workers).
- [tools/make_fixtures.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/make_fixtures.py): Sinh deterministic 12 bundle phủ đủ kịch bản §9.0.
- [tools/package.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/package.py): Hard gate đúng `EC_001..EC_050`, ZIP chỉ có `output/`, metadata đúng schema §8.2.

## 3. Kiểm thử & Nghiệm thu
- `uv run pytest tests/test_datastore.py -q -p no:cacheprovider`: 30/30 pass.
- E2E stub chạy qua `process_case(EC_001)` trong thư mục tạm: output parse được bằng `CaseOutput`, trace bắt đầu `case_start` và kết thúc `case_end` với một `run_id`.
- Fixture test kiểm trực tiếp 12 predicate bắt buộc: on-time, seller/carrier late, canceled/unavailable paid, split khớp/lệch, no-item, multi-seller, repeat customer, >5 item, not-found.

## 4. Quyết định kỹ thuật
- Dùng index dictionary dựng một lần thay vì lọc DataFrame theo từng case.
- Giữ timestamp nguyên chuỗi CSV và chỉ chuyển `NaN`/chuỗi rỗng thành `None` tại boundary datastore.
- Tách `TraceManager` khỏi `TraceWriter`: các module giữ một proxy ổn định, còn CLI khởi tạo đúng một writer/run.
- Repair có node riêng để tăng `repair_round`; sau hai vòng vẫn lỗi thì ghi safe skeleton thay vì loop vô hạn.

## 5. Khó khăn và cách xử lý
- Bộ fixture cũ chỉ lấy 12 input đầu, thiếu ba kịch bản. Đã chuyển sang mapping order ID cố định và thêm test predicate theo §9.0.
- Trace cũ không khớp contract (`timestamp`, thiếu `seq`, event sai). Writer mới validate mọi record bằng Pydantic trước khi ghi.
- Packaging cũ chỉ cảnh báo thiếu output. Tool mới fail trước khi tạo ZIP nếu không đúng chính xác 50 tên file.

## 6. Giới hạn và bàn giao tích hợp
- `graph.py` vẫn dùng stub theo nhiệm vụ A10 vì repository chưa có agent thật của M2/M3/M4. Khi các branch đó được merge, M1 chỉ thay wiring/import trong file mình sở hữu; không sửa implementation của seat khác.
- Không chạy batch 50 cho đến khi một case đi qua verifier thật và đạt gate T+170.
- `logging/trace.jsonl` hiện là thay đổi có sẵn từ trước; không bị ghi đè trong quá trình kiểm thử này.
