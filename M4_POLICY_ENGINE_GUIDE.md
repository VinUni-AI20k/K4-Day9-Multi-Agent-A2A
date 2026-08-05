# Giải thích code base M4 — Policy Engine

Tài liệu này giải thích các file thuộc phần việc thứ 4 (M4) được xây dựng dựa trên `SYSTEM_DESIGN.md` và `WORK_ASSIGNMENT.md`.

## 1. Tổng quan

M4 chịu trách nhiệm biến bốn nhóm dữ kiện đã được các agent khác thu thập thành một quyết định xử lý tranh chấp:

```text
CustomerContext ───────┐
OrderFacts ────────────┤
PaymentReconciliation ├──> rules.decide() ──> PolicyDecision
DeliveryAnalysis ──────┘                              │
                                                     ▼
                                         LLM chỉ viết rationale
                                                     │
                                                     ▼
                                           Handoff tới Verifier
```

Các nguyên tắc chính:

- Mọi phân loại, số tiền hoàn, confidence và action đều do Python quyết định.
- Sáu primary issue được kiểm tra theo đúng thứ tự ưu tiên.
- LLM không được sửa kết quả của rule engine.
- Evidence ID chỉ được tạo từ dữ liệu có thật trong `OrderBundle`.
- `rules.py` không đọc CSV, không ghi file, không gọi mạng và không gọi LLM.

## 2. `src/policy/rules.py`

Đây là phần lõi deterministic của Policy Engine.

### Các kiểu kết quả

File định nghĩa ba dataclass:

- `RankedCauseResult`: mã nguyên nhân và thứ hạng.
- `ResponsiblePartyResult`: loại và ID của bên chịu trách nhiệm.
- `DecisionResult`: toàn bộ quyết định policy.

`DecisionResult.model_dump()` cung cấp cách serialize tương tự Pydantic. Giải pháp này cho phép M4 chạy độc lập khi `src/contracts.py` của M1 chưa được tạo. Khi contract chung xuất hiện, `PolicyAgent` sẽ chuyển kết quả sang `PolicyDecision` chính thức.

### Hàm `_primary()`

Hàm kiểm tra sáu bậc theo đúng thứ tự và dừng ở kết quả đầu tiên:

1. Đơn bị hủy nhưng đã thanh toán → `canceled_order_paid`.
2. Đơn unavailable nhưng đã thanh toán → `unavailable_order_paid`.
3. Giao trễ và seller bàn giao muộn → `late_delivery_seller`.
4. Giao trễ nhưng không seller nào bàn giao muộn → `late_delivery_logistics`.
5. Có từ hai payment và tổng tiền khớp → `valid_split_payment`.
6. Không khớp các trường hợp trên → `unsupported_late_claim`.

Mỗi bậc trả về:

```text
(primary_issue, root_cause, responsible_parties, refund, main_action)
```

Thứ tự này quan trọng. Ví dụ, một đơn vừa bị hủy vừa giao trễ vẫn phải được phân loại là `canceled_order_paid`.

### Hàm `_secondary()`

Secondary issue được thêm theo thứ tự cố định:

1. `multi_item_order`
2. `multi_seller_order`
3. `split_payment`
4. `repeat_customer`
5. `multiple_categories`

Hàm dùng `item_count`, `seller_count`, `payment_row_count` và `category_count` thay vì độ dài các mảng đã bị cắt giới hạn. Điều này bảo đảm kết quả đúng với đơn có nhiều hơn năm item.

### Hàm `_confidence()`

Confidence bắt đầu ở `1.00` rồi bị trừ điểm theo các dữ kiện thiếu hoặc mâu thuẫn:

- Không có item: trừ `0.15`.
- Primary giao trễ nhưng thiếu delivery variance: trừ `0.20`.
- Payment không reconcile: trừ `0.10`.
- Seller bị quy trách nhiệm nhưng thiếu carrier handoff: trừ `0.15`.
- Delivery variance sát ngưỡng: trừ `0.05`.
- LLM phát hiện mâu thuẫn: trừ `0.10`.

Kết quả được giới hạn trong `[0.05, 1.00]` và làm tròn hai chữ số. Riêng order không tồn tại có confidence đúng `0.10` theo quyết định ambiguity Q9.

### Hàm `decide()`

Đây là API chính của rule engine:

```python
decision = decide(
    order_facts,
    payment,
    delivery,
    customer,
    bundle=bundle,
    llm_flagged_conflict=False,
    rationale="",
)
```

Hàm thực hiện lần lượt:

1. Chọn primary issue, root cause, party, refund và main action.
2. Tạo secondary issues.
3. Làm tròn refund hai chữ số.
4. Tạo resolution actions theo thứ tự policy.
5. Tính `case_status` từ refund.
6. Tính confidence.
7. Trả về `DecisionResult`.

`case_status` là `action_required` khi refund lớn hơn 0; ngược lại là `no_action`.

### Hàm `build_evidence_ids()`

Evidence được dựng theo thứ tự:

1. `order:<order_id>`
2. Tối đa năm `item:<order_id>:<order_item_id>`
3. Tối đa năm `payment:<order_id>:<payment_sequential>`
4. `seller:<seller_id>` chỉ với seller thực sự chịu trách nhiệm
5. `policy:<ROOT_CAUSE_CODE>`

Danh sách được loại trùng nhưng giữ nguyên thứ tự, sau đó cắt tối đa 20 phần tử. Nếu order không tồn tại, hàm trả về danh sách rỗng.

## 3. `src/agents/policy.py`

File này là lớp bao quanh rule engine để tích hợp LLM và luồng handoff.

### `PolicyAgent.__init__()`

Constructor nhận LLM client và trace writer tùy chọn, sau đó đọc prompt từ `prompts/policy.md`.

```python
agent = PolicyAgent(llm=my_llm_client, trace=trace_writer)
```

Nếu không truyền LLM, agent vẫn chạy được hoàn toàn bằng rule engine và sử dụng rationale mặc định.

LLM client có thể là callable hoặc cung cấp phương thức `invoke()`/`complete()`.

### `PolicyAgent.run(state)`

Luồng xử lý:

`run()` nhận trực tiếp `CaseState` gồm `case_id`, `bundle`, `customer`, `order_facts`, `payment` và `delivery`.

Luồng thực thi:

1. Phát trace `agent_start` và gọi `rules.decide()` để tạo quyết định khóa cứng.
2. Gửi facts và quyết định đó cho LLM.
3. Chỉ đọc hai trường từ phản hồi LLM: `rationale` và `conflicts`.
4. Bỏ qua mọi primary issue, refund hoặc action mà LLM cố trả về.
5. Nếu có conflict, tính lại confidence với mức trừ `0.10`.
6. Dựng evidence IDs.
7. Chuyển kết quả sang `PolicyDecision` và `Handoff` khi contract chung tồn tại.
8. Phát `policy_decision`, `handoff`, `agent_end`, rồi trả decision và handoff cho Verifier.

Handoff có cấu trúc:

```json
{
  "ticket_id": "EC_001",
  "from_agent": "policy_agent",
  "to_agent": "verifier_agent",
  "question": "Verify the EC_POLICY_V2 decision against grounded evidence.",
  "facts": {},
  "evidence_ids": [],
  "missing_or_conflicting": [],
  "next_suggestion": "Run verifier gates G1-G9; do not alter source evidence."
}
```

### Các helper

- `_dump()`: chuyển Pydantic model, dataclass-like object hoặc fixture object thành dictionary.
- `_call_llm()`: tương thích với client dạng callable, `invoke()` hoặc `complete()`.
- `_parse_response()`: nhận dictionary, JSON string hoặc object có `content`/`text`; phản hồi hỏng trở thành `{}`.
- `_to_decision_contract()`: chuyển `DecisionResult` sang `PolicyDecision` khi contract chung tồn tại.
- `_to_handoff_contract()`: chuyển dữ liệu handoff sang model `Handoff` của contract chung.

## 4. `prompts/policy.md`

Prompt yêu cầu LLM chỉ trả về:

```json
{
  "rationale": "giải thích ngắn dựa trên evidence",
  "conflicts": []
}
```

Prompt cấm LLM:

- Tự tính số.
- Thay đổi issue hoặc root cause.
- Thay đổi responsible parties.
- Thay đổi refund, confidence hoặc actions.
- Bịa evidence.

Nhờ vậy LLM chỉ đóng vai trò giải thích và phát hiện mâu thuẫn, không phải nguồn quyết định nghiệp vụ.

## 5. `src/policy/EC_POLICY_V2.md`

Đây là tài liệu policy dành cho con người và prompt integration. File ghi lại:

- Thứ tự sáu bậc primary issue.
- Quy định rule engine là nguồn quyết định chính thức.
- Mười quyết định ambiguity trong `SYSTEM_DESIGN.md`.
- Giới hạn quyền của LLM.

Một số quyết định đáng chú ý:

- Category giữ tên gốc tiếng Bồ Đào Nha.
- Trường hợp seller gây trễ hoàn toàn bộ freight của order.
- Variance phải lớn hơn 0 mới được tính là trễ.
- Chỉ thêm `verify_refund_completion` khi refund dương.
- Order không tồn tại có confidence `0.10` và không có evidence.

## 6. `tests/fixtures/facts/policy_cases.json`

File chứa 20 bộ facts tự tạo, không phụ thuộc CSV. Các fixture phủ:

- Hai biến thể canceled paid.
- Hai biến thể unavailable paid.
- Ba trường hợp seller gây trễ.
- Hai trường hợp logistics gây trễ.
- Hai trường hợp split payment hợp lệ.
- Split payment không reconcile.
- Giao đúng hạn và đúng chính xác estimated time.
- Order chưa giao.
- Order không có item.
- Order không tồn tại.
- Tổ hợp đầy đủ secondary issues.
- Canceled và unavailable nhưng chưa thanh toán.

Mỗi fixture có trường `expected` để chỉ định primary issue mong đợi.

## 7. `tests/test_policy.py`

File kiểm thử có các nhóm chính:

### Kiểm thử 20 fixture

`test_twenty_policy_fixtures` chạy toàn bộ 20 trường hợp và kiểm tra:

- Primary issue đúng kỳ vọng.
- `case_status` khớp với refund.
- Root cause có rank bắt đầu từ 1.
- Actions không vượt quá 5.
- Confidence nằm trong phạm vi hợp lệ.
- Order không tồn tại có confidence đúng `0.10`.

### Kiểm thử precedence và ordering

`test_precedence_secondary_order_and_action_order` xác nhận:

- Canceled paid thắng late delivery do có độ ưu tiên cao hơn.
- Secondary issues đúng thứ tự cố định.
- Resolution actions đúng thứ tự policy.

### Kiểm thử split payment

`test_valid_split_excludes_payment_allocation` bảo đảm `verify_payment_allocation` không được thêm khi primary đã là `valid_split_payment`.

### Kiểm thử evidence

`test_evidence_is_grounded_limited_and_responsible_seller_only` kiểm tra:

- Item và payment bị giới hạn ở năm phần tử.
- Chỉ seller chịu trách nhiệm xuất hiện trong evidence.
- Policy root cause được thêm ở cuối.
- Thứ tự evidence không bị thay đổi.

### Kiểm thử giới hạn quyền LLM

`test_llm_can_only_add_rationale_and_conflict_penalty` dùng LLM giả cố thay primary issue và refund. Test xác nhận:

- Primary issue deterministic không thay đổi.
- Refund deterministic không thay đổi.
- Rationale của LLM được chấp nhận.
- Conflict làm confidence giảm `0.10`.
- Conflict được đưa vào handoff.

## 8. Cách chạy kiểm thử

Sau khi cài `pytest`, chạy:

```bash
python -m pytest tests/test_policy.py -v
```

Có thể kiểm tra syntax và import mà không cần pytest:

```bash
python -m compileall -q src
python -c "from src.policy.rules import decide; from src.agents.policy import PolicyAgent; print('PASS')"
```

## 9. Điểm tích hợp với các thành viên khác

- M2 cung cấp `CustomerContext` và `OrderFacts`.
- M3 cung cấp `PaymentReconciliation` và `DeliveryAnalysis`.
- M1 cung cấp `OrderBundle`, `PolicyDecision`, LLM client, trace và graph.
- M4 trả `PolicyDecision` cùng handoff cho Verifier của M2.

Khi `src/contracts.py` được thêm vào repo, `PolicyAgent` tự động tạo `PolicyDecision` theo contract chung. Rule engine không cần sửa nếu các trường contract vẫn đúng với `SYSTEM_DESIGN.md`.

## 10. Những phần M4 không thực hiện

Theo nguyên tắc phân quyền file, M4 không:

- Đọc hoặc join CSV.
- Tính payment total, freight total hoặc delivery variance.
- Xác minh evidence trực tiếp với CSV.
- Ghi output JSON cuối cùng.
- Điều phối LangGraph.

Các phép tính dữ liệu thuộc M3; datastore và orchestration thuộc M1; kiểm chứng độc lập thuộc M2.
