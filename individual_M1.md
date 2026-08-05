# INDIVIDUAL REPORT — M1: PLATFORM & RUNTIME

## 1. Thông tin cá nhân
- **Seat**: M1 — Platform & Runtime
- **Branch**: `m1-platform` (hoặc `dev/nghia`)

## 2. Các file sở hữu & đã hoàn thành
- [src/contracts.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/contracts.py): Đã freeze Pydantic Data Contracts & LangGraph State với Reducers.
- [src/config.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/config.py): Cấu hình đường dẫn và tham số LLM (`temperature=0`, `seed=42`).
- [src/datastore.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/datastore.py): Load 9 CSVs 1 lần, pre-index O(1) tra cứu `OrderBundle`.
- [src/llm.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/llm.py): Client OpenAI-compatible chịu lỗi với exponential backoff retry.
- [src/trace.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/trace.py): Thread-safe `TraceWriter` ghi `logging/trace.jsonl`.
- [src/agents/base.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/agents/base.py): Base class `BaseAgent` đo latency và tự động emit events.
- [src/graph.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/graph.py): Workflow LangGraph hỗ trợ Fan-Out 4 agents song song, Stub agents và Repair loop.
- [src/main.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/src/main.py): CLI Runner (--case, --all, --resume, --workers).
- [tools/make_fixtures.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/make_fixtures.py): Sinh 12 JSON fixture bundles.
- [tools/package.py](file:///d:/VSC/VinAI_ThucChien/Lab/K4-3HQN-Multi-Agent-A2A/tools/package.py): Đóng gói zip submission và tạo `logging/metadata.json`.

## 3. Kiểm thử & Nghiệm thu
- `pytest tests/test_datastore.py -v`: Pass 100%.
- `python -m src.main --case EC_001`: Chạy E2E thành công, tạo `output/EC_001.json` & trace log.
