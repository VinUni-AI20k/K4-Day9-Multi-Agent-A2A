# K4 Day 09 - Multi-Agent E-commerce Dispute Resolution

## 1. Bài toán

Xây dựng một hệ thống multi-agent để điều tra 50 yêu cầu hỗ trợ của khách hàng trên dữ liệu Olist. Với mỗi case, hệ thống phải đối chiếu nhiều nguồn dữ liệu, xác định vấn đề chính và vấn đề phụ, bên chịu trách nhiệm, bằng chứng, khoản hoàn đề xuất và các hành động xử lý.

Trong thực tế, một khiếu nại thương mại điện tử thường không thể được giải quyết chỉ từ nội dung khách hàng cung cấp. Nhân viên chăm sóc khách hàng phải kiểm tra trạng thái đơn, thời hạn seller bàn giao hàng, thời điểm đơn vị vận chuyển giao thực tế, toàn bộ item và payment, lịch sử mua hàng của khách và thông tin sản phẩm. Cùng một phản ánh "giao hàng trễ" nhưng trách nhiệm có thể thuộc về seller, đơn vị vận chuyển hoặc không bên nào nếu dữ liệu cho thấy đơn được giao đúng cam kết.

Quy trình này thường cần nhiều bộ phận phối hợp và trao đổi kết quả với nhau. Bài lab này mô phỏng quy trình đó bằng các agent: mỗi agent phân tích một domain dữ liệu, sau đó handoff bằng chứng cho agent điều phối để đưa ra kết luận cuối cùng. Hệ thống phải ưu tiên dữ liệu có thể kiểm chứng thay vì tin hoàn toàn vào lời khiếu nại hoặc tự tạo ra sự kiện không tồn tại.

## 2. Dữ liệu

https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce

Thư mục `data/` chứa 9 file CSV của Brazilian E-Commerce Public Dataset by Olist. Các khóa join chính:

- `orders.customer_id -> customers.customer_id`
- `orders.order_id -> order_items.order_id`
- `orders.order_id -> order_payments.order_id`
- `orders.order_id -> order_reviews.order_id`
- `order_items.product_id -> products.product_id`
- `order_items.seller_id -> sellers.seller_id`
- Các cột `*_zip_code_prefix` có thể nối với `geolocation_zip_code_prefix` sau khi gộp geolocation theo zip code.

Lưu ý về dữ liệu:

- Mỗi `customer_id` đại diện cho một order; dùng `customer_unique_id` để nhận diện cùng khách hàng qua nhiều order.
- Một order có thể có nhiều item, seller hoặc payment row.
- `payment_value` là số tiền của từng payment row, không phải giá trị của từng installment.
- Olist không có refund ledger, transaction ID, tracking checkpoint theo item hoặc bằng chứng giao sai/giao thiếu. Không cần suy diễn các sự kiện này cho đỡ tốn công.
- Các timestamp được so sánh theo giá trị trong CSV; không cần chuyển múi giờ.

## 3. Input

Thư mục `input/` có:

```text
EC_001.json
EC_002.json
...
EC_050.json
```

Với địngh chuẩn:

```json
{
  "case_id": "EC_001",
  "customer_request": {
    "language": "vi",
    "message": "Hãy điều tra khiếu nại, kiểm tra lịch sử khách hàng và đối soát toàn bộ order.",
    "claimed_order_id": "<olist_order_id>"
  },
  "investigation_scope": {
    "include_customer_history": true,
    "include_product_context": true
  },
  "policy_version": "EC_POLICY_V2"
}
```

Hệ thống dùng `claimed_order_id` để truy xuất và join các CSV. Không đưa các order lịch sử vào `affected_entities`; chúng chỉ xuất hiện trong `customer_context.related_order_ids`.

## 4. Quy tắc nghiệp vụ

Áp dụng `EC_POLICY_V2` theo thứ tự ưu tiên dưới đây. Mọi phép tính tiền và số giờ được làm tròn 2 chữ số thập phân.

| Primary issue             | Điều kiện                                                                          | Responsible party                           |       Refund | Action                        |
| ------------------------- | ---------------------------------------------------------------------------------- | ------------------------------------------- | -----------: | ----------------------------- |
| `canceled_order_paid`     | `order_status = canceled` và tổng payment > 0                                      | `platform` / `OLIST_PLATFORM`               | Tổng payment | `issue_full_refund`           |
| `unavailable_order_paid`  | `order_status = unavailable` và tổng payment > 0                                   | `platform` / `OLIST_PLATFORM`               | Tổng payment | `issue_full_refund`           |
| `late_delivery_seller`    | Giao sau estimated date và carrier nhận hàng sau ít nhất một `shipping_limit_date` | `seller` / các seller vi phạm               | Tổng freight | `refund_freight`              |
| `late_delivery_logistics` | Giao sau estimated date và không seller nào bàn giao muộn                          | `logistics_provider` / `LOGISTICS_PROVIDER` | Tổng freight | `refund_freight`              |
| `valid_split_payment`     | Có từ 2 payment row; tổng payment khớp tổng item + freight trong sai số 0.10 BRL   | Không có                                    |            0 | `explain_valid_split_payment` |
| `unsupported_late_claim`  | Đơn giao không muộn hơn estimated date và payment khớp                             | Không có                                    |            0 | `reject_late_refund`          |

Secondary issues được thêm theo đúng thứ tự sau khi thỏa điều kiện:

1. `multi_item_order`: có từ 2 item row.
2. `multi_seller_order`: có từ 2 seller khác nhau.
3. `split_payment`: có từ 2 payment row.
4. `repeat_customer`: cùng `customer_unique_id` có order khác.
5. `multiple_categories`: có từ 2 category khác nhau.

Root-cause code tương ứng:

- `SELLER_HANDOFF_AFTER_LIMIT`
- `CARRIER_DELIVERED_AFTER_ESTIMATE`
- `ORDER_CANCELED_AFTER_PAYMENT`
- `ORDER_UNAVAILABLE_AFTER_PAYMENT`
- `MULTIPLE_PAYMENTS_RECONCILED`
- `DELIVERY_WITHIN_ESTIMATE`

Công thức phân tích:

```text
delivery_variance_hours
  = order_delivered_customer_date - order_estimated_delivery_date

handoff_variance_hours
  = order_delivered_carrier_date - shipping_limit_date sớm nhất của seller

expected_total_brl
  = sum(order_items.price) + sum(order_items.freight_value)

difference_brl
  = sum(order_payments.payment_value) - expected_total_brl

reconciled
  = abs(difference_brl) <= 0.10 BRL
```

Với order không có item row, `expected_total_brl`, `difference_brl` và `reconciled` phải là `null`; item, seller, product, category và seller handoff để mảng rỗng.

Các action bổ sung được đặt sau action chính theo thứ tự: `review_seller_handoff` hoặc `review_carrier_delay`, `verify_refund_completion`, `coordinate_multi_seller_case`, `verify_payment_allocation`. Không thêm `verify_payment_allocation` khi primary issue là `valid_split_payment` vì action chính đã giải thích split payment.

## 5. Evidence ID

Chỉ được nộp evidence ID có thể dựng trực tiếp từ dữ liệu:

```text
order:<order_id>
item:<order_id>:<order_item_id>
payment:<order_id>:<payment_sequential>
seller:<seller_id>
policy:<root_cause_code>
```

Evidence của case gồm order, các item, các payment, seller chịu trách nhiệm nếu có và policy tương ứng. Evidence không tồn tại trong CSV hoặc sai định dạng bị tính là false positive.

## 6. Output schema

Mỗi input có một output tương ứng vào `output/` (tên file khớp với input):

```json
{
  "case_id": "EC_001",
  "case_assessment": {
    "primary_issue": "late_delivery_seller",
    "secondary_issues": ["multi_item_order", "split_payment"],
    "case_status": "action_required",
    "confidence": 0.92
  },
  "affected_entities": {
    "order_ids": ["<order_id>"],
    "item_ids": ["<order_id>:1"],
    "seller_ids": ["<seller_id>"],
    "payment_ids": ["<order_id>:1", "<order_id>:2"]
  },
  "customer_context": {
    "customer_unique_id": "<customer_unique_id>",
    "related_order_ids": ["<related_order_id>"]
  },
  "product_context": {
    "product_ids": ["<product_id>"],
    "category_names": ["<category_name>"]
  },
  "delivery_analysis": {
    "delivered_at": "2018-03-31 15:23:33",
    "estimated_delivery_at": "2018-03-28 00:00:00",
    "carrier_handoff_at": "2018-03-15 21:33:51",
    "delivery_variance_hours": 87.39,
    "seller_handoff_analysis": [
      {
        "seller_id": "<seller_id>",
        "shipping_limit_at": "2018-03-15 20:31:15",
        "handoff_variance_hours": 1.04,
        "late_handoff": true
      }
    ],
    "late_handoff_seller_ids": ["<seller_id>"]
  },
  "payment_reconciliation": {
    "currency": "BRL",
    "item_total_brl": 194.0,
    "freight_total_brl": 18.27,
    "expected_total_brl": 212.27,
    "payment_total_brl": 212.27,
    "difference_brl": 0.0,
    "reconciled": true,
    "payment_types": ["credit_card", "voucher"]
  },
  "root_cause_analysis": {
    "ranked_causes": [
      { "cause_code": "SELLER_HANDOFF_AFTER_LIMIT", "rank": 1 }
    ],
    "responsible_parties": [
      { "party_type": "seller", "party_id": "<seller_id>" }
    ]
  },
  "evidence_ids": [
    "order:<order_id>",
    "item:<order_id>:1",
    "payment:<order_id>:1",
    "payment:<order_id>:2",
    "seller:<seller_id>",
    "policy:SELLER_HANDOFF_AFTER_LIMIT"
  ],
  "financial_resolution": {
    "currency": "BRL",
    "recommended_refund_brl": 18.27
  },
  "resolution_actions": [
    "refund_freight",
    "review_seller_handoff",
    "verify_payment_allocation"
  ]
}
```

Giới hạn: tối đa 5 order ID, 5 item ID, 3 seller ID, 5 payment ID, 5 related order ID, 5 product ID, 5 category, 3 root causes, 3 responsible parties, 20 evidence và 5 actions. `confidence` nằm trong `[0, 1]`.

`case_status` nhận một trong hai giá trị:

- `action_required`: cần hoàn tiền.
- `no_action`: không có khoản hoàn; chỉ cần giải thích hoặc bác bỏ claim.

Các timestamp giữ nguyên định dạng trong CSV (`YYYY-MM-DD HH:MM:SS`) hoặc `null` nếu dữ liệu không có. Các array phải giữ thứ tự ổn định theo dữ liệu nguồn; riêng secondary issues và actions tuân theo thứ tự nghiệp vụ đã nêu.

## 7. Gợi ý kiến trúc multi-agent

Đây là gợi ý, bạn thoải mái tư duy thiết kế:

- **Coordinator Agent**: nhận case, giao việc và tổng hợp output.
- **Customer Agent**: xác định customer identity và lịch sử order.
- **Order & Product Agent**: kiểm tra order, item, seller, product và category.
- **Payment Agent**: tổng hợp payment row và đối soát với item + freight.
- **Delivery Agent**: tính delivery variance và seller handoff variance.
- **Policy Agent**: áp dụng `EC_POLICY_V2`, xác định taxonomy, responsibility, refund và actions.
- **Verifier Agent**: kiểm tra ID, số tiền, null handling, array limit và schema trước khi ghi file.

Điểm cốt lõi là nên có phân công, handoff và kiểm chứng giữa các agent; không có điểm cho việc chỉ đặt tên nhiều agent nhưng toàn bộ xử lý nằm trong một prompt duy nhất.

## 8. Nộp bài và chấm điểm

Nén folder `output/` thành file zip. Zip phải chứa đúng 50 JSON từ `EC_001.json` đến `EC_050.json`; không chứa các file lạ khác

Điểm mỗi case là tổng có trọng số:

| Thành phần                      | Trọng số |
| ------------------------------- | -------: |
| Primary và secondary issues     |      15% |
| Affected entities               |      15% |
| Customer và product context     |      15% |
| Delivery analysis               |      15% |
| Payment reconciliation          |      15% |
| Root cause và evidence          |      15% |
| Financial resolution và actions |      10% |

Điểm cuối là trung bình của 50 case. Case bị hard gate nhận 0 điểm.

Trong repo phải có thêm:

- `architecture.md`: sơ đồ agent, vai trò, quyền truy cập và luồng handoff (đặt ở root repo)
- `individual_5SoCuoiMHV_HoVaTen.md`: báo cáo cá nhân (đặt ở root repo)
- `trace.jsonl`: trace chạy thật của 50 case (không append, chỉ cần lượt chạy mới nhất)
- `metadata.json`: model, parameter size, framework và runtime

&rarr; Làm chung trên 1 repo nhóm, báo cáo cá nhân để chung trong repo và nộp repo nhóm này, giữ nguyên tên repo không đổi

| Thời gian   | Checkpoint   | Nội dung             |
| ----------- | ------------ | -------------------- |
| 13h-13h30   | Checkpoint 1 | Công bố input đề bài |
| 13h30-17h30 | Checkpoint 2 | Competition          |
| 17h30-18h   | Checkpoint 3 | Chốt leaderboard     |

## 9. Lưu ý

1. Mỗi agent chỉ được sử dụng model dưới hoặc bằng **10B parameters**, chạy local hoặc qua provider tùy ý.
2. Khi nộp bài, chỉ nén folder `output/` thành file zip; không đưa source code, `.env` hoặc các file audit vào zip này.
3. Luôn commit toàn bộ source code lên repo trước khi nộp file output zip để chấm điểm.
4. API key và secret phải đặt trong file `.env` và không được commit. Tên model sử dụng phải được khai báo rõ trong source code, đồng thời ghi lại trong `metadata.json` (Tức là model name không ghi vào .env, cho vào code để chấm)

## 10. Kế hoạch triển khai

### 10.1 Mục tiêu và tiêu chí hoàn thành

Mục tiêu là xây dựng pipeline xử lý đủ 50 case, tạo output đúng schema và có thể kiểm chứng ngược toàn bộ evidence về CSV. Hệ thống được xem là hoàn thành khi:

- `output/` có đúng 50 file từ `EC_001.json` đến `EC_050.json`.
- 50/50 output vượt qua chín gate của Verifier và validator độc lập.
- Mọi phép tính tiền, thời gian và count do Python thực hiện, làm tròn đúng hai chữ số.
- Mọi evidence ID tồn tại trong dữ liệu nguồn và đúng một trong năm định dạng hợp lệ.
- `logging/trace.jsonl` chứa trace của lượt chạy mới nhất và có tối thiểu tám event cho mỗi case.
- `logging/metadata.json`, `architecture.md` và báo cáo cá nhân được hoàn thiện.
- File ZIP cuối chỉ chứa thư mục `output/`, không chứa source, cache hoặc secret.

### 10.2 Nguyên tắc làm việc

1. **Contract-first:** chốt `src/contracts.py` trước khi các thành viên triển khai module riêng.
2. **Disjoint ownership:** mỗi file chỉ có một người sở hữu để tránh merge conflict.
3. **Fixture-driven:** mỗi module phải kiểm thử được bằng fixture mà không chờ module khác.
4. **Hybrid deterministic:** code tính số và áp dụng rule; LLM chỉ phân tích hoặc giải thích.
5. **Grounding:** không có evidence từ CSV thì không được kết luận fact tương ứng.
6. **Root-cause fix:** output sai phải sửa agent/rule rồi chạy lại, không sửa JSON bằng tay.

### 10.3 Phân chia công việc

| Thành viên | Vai trò | File chính | Đầu ra bàn giao |
| --- | --- | --- | --- |
| M1 | Platform & Runtime | `contracts.py`, `datastore.py`, `llm.py`, `trace.py`, `base.py`, `graph.py`, `main.py` | Contract, `OrderBundle`, runtime, graph, CLI, trace và đóng gói |
| M2 | Evidence I & Verifier | `customer.py`, `order_product.py`, `verifier.py`, `validate_output.py` | `CustomerContext`, `OrderFacts`, Verifier G1–G9 và validator độc lập |
| M3 | Evidence II | `payment.py`, `delivery.py`, `architecture.md` | `PaymentReconciliation`, `DeliveryAnalysis` và tài liệu kiến trúc |
| M4 | Policy Engine | `policy/rules.py`, `agents/policy.py`, policy prompt và fixtures | `PolicyDecision`, evidence policy, confidence, actions và handoff tới Verifier |

File `src/contracts.py` là contract chung, được cả nhóm review nhưng chỉ M1 chỉnh sửa sau khi có đồng thuận. Chi tiết ownership nằm trong `WORK_ASSIGNMENT.md`.

### 10.4 Luồng phụ thuộc

```text
Phase 0: freeze contracts + tạo fixture
                  │
        ┌─────────┼─────────┬──────────┐
        ▼         ▼         ▼          ▼
       M1        M2        M3         M4
   datastore   evidence   math       policy
        └─────────┴─────────┴──────────┘
                  │
                  ▼
        tích hợp một case mẫu
                  │
                  ▼
          Verifier G1–G9 PASS
                  │
                  ▼
             chạy 50 case
                  │
                  ▼
       validate, audit và đóng gói
```

M2 và M3 chỉ phụ thuộc contract cùng fixture bundle. M4 chỉ phụ thuộc contract và dùng fact fixture tự tạo. M1 dùng stub agent để phát triển graph trước khi các agent thật hoàn thành.

### 10.5 Timeline 240 phút

| Thời gian | Phase | Công việc | Gate/kết quả |
| ---: | --- | --- | --- |
| 0–30 phút | Đồng bộ | Đọc thiết kế, chốt ambiguity, freeze contract, tạo 12 bundle fixture, tạo branch | Contract được cả nhóm review; fixture sẵn sàng |
| 30–70 phút | Song song 1 | M1 datastore; M2 Customer Agent; M3 Payment Agent; M4 primary rules | Unit test phần lõi chạy độc lập |
| 70–110 phút | Song song 2 | M1 LLM/trace/base; M2 Order Product Agent; M3 Delivery Agent; M4 secondary/action/evidence | Output từng agent validate được bằng contract |
| 110–150 phút | Song song 3 | M1 graph/CLI; M2 Verifier; M3 null matrix; M4 confidence/Policy Agent/20 fixtures | Test của từng seat đạt yêu cầu |
| 150–170 phút | Tích hợp | Merge branch, thay stub bằng agent thật, chạy một case | Gate cứng: một case phải qua G1–G9 |
| 170–200 phút | Batch và triage | Chạy 50 case, validator báo mã lỗi, giao lỗi đúng owner | Không sửa output bằng tay |
| 200–225 phút | Hoàn thiện | Metadata, architecture, báo cáo cá nhân và package tool | Đủ artifact bắt buộc |
| 225–240 phút | Chốt bài | Validate lần cuối, kiểm secret, đếm trace/output và tạo ZIP | 50/50 PASS, ZIP đúng nội dung |

### 10.6 Kế hoạch thực hiện theo phase

#### Phase 0 — Chuẩn bị chung

- Đọc `SYSTEM_DESIGN.md` mục contract, policy, verifier và ambiguity.
- Tạo toàn bộ model dùng chung trong `src/contracts.py`.
- Chốt model LLM có số tham số công bố rõ và không vượt quá 10B.
- Chọn 12 case fixture phủ giao đúng hạn, seller/carrier gây trễ, canceled, unavailable, split payment, no-item, multi-seller và missing order.
- Tạo branch `m1-platform`, `m2-evidence-verify`, `m3-math`, `m4-policy`.

**Gate:** Không tách ra code riêng khi contract hoặc fixture chưa hoàn thành.

#### Phase 1 — Xây dựng module độc lập

- M1 load CSV một lần, chuẩn hóa null, xây index và trả `OrderBundle`.
- M2 tạo customer/order facts, giữ thứ tự nguồn và count thật trước khi cắt array.
- M3 tính tổng tiền, difference, reconcile, delivery variance và handoff variance bằng Python.
- M4 áp dụng cascade policy, dựng secondary issues, actions, confidence và evidence IDs.
- Mỗi thành viên viết unit test trên fixture thuộc module mình.

**Gate:** Mọi output trung gian parse được bằng contract Pydantic.

#### Phase 2 — Orchestration và kiểm chứng

- Graph thực hiện `load → fan-out → join → policy → verify → repair/write`.
- Bốn domain agent chạy song song trên cùng `OrderBundle` với quyền dữ liệu tối thiểu.
- Policy Agent chỉ nhận handoff, không truy cập CSV.
- Verifier chạy G1–G9; repair loop tối đa hai lần.
- Trace ghi `case_start`, `agent_start`, `agent_end`, `handoff`, `policy_decision`, `verify_pass/fail`, `repair`, `case_end/error`.

**Gate:** Một case mẫu phải đi hết pipeline và qua Verifier trước khi chạy batch.

#### Phase 3 — Batch, triage và đóng gói

- Chạy `--all` với số worker nhỏ để tránh rate limit; hỗ trợ `--resume`.
- Chạy validator độc lập, phân loại lỗi theo tiền tố gate và giao đúng owner.
- Chỉ chạy lại case bị ảnh hưởng sau khi sửa nguyên nhân.
- Kiểm đủ output, trace, metadata, architecture và báo cáo cá nhân.
- Tạo ZIP bằng whitelist tên file, không dùng thao tác copy thủ công.

### 10.7 Chiến lược kiểm thử

| Tầng | Phạm vi | Kiểm tra chính |
| --- | --- | --- |
| Unit | Từng agent/rule | Công thức, ordering, null handling, array limits và deterministic output |
| Contract | Output trung gian | Pydantic parse, đúng kiểu và không thiếu trường |
| Integration | Một case mẫu | Handoff, state key, trace, Policy và Verifier |
| Golden | Ba case đại diện | So sánh output kỳ vọng theo từng field |
| Batch validation | 50 output | G1–G9 và evidence re-lookup vào CSV |
| Packaging | ZIP cuối | Đúng 50 JSON, không file lạ hoặc secret |

Các lệnh kiểm tra dự kiến:

```bash
python -m pytest tests -v
python -m src.main --case EC_001
python tools/validate_output.py output/
python -m src.main --all --workers 3
python tools/package.py
```

### 10.8 Gate kiểm chứng G1–G9

| Gate | Nội dung |
| --- | --- |
| G1 | Output parse đúng schema |
| G2 | Enum issue, cause, party, status và action hợp lệ |
| G3 | Mọi array không vượt giới hạn |
| G4 | Evidence ID tồn tại trong CSV |
| G5 | Evidence đúng một trong năm format cho phép |
| G6 | Float được làm tròn tối đa hai chữ số |
| G7 | Null nhất quán, đặc biệt với order không có item |
| G8 | Status, refund và các field liên quan khớp nhau |
| G9 | Secondary, action, rank và timestamp đúng thứ tự/định dạng |

### 10.9 Rủi ro và phương án xử lý

| Rủi ro | Tác động | Phương án |
| --- | --- | --- |
| Contract thay đổi sau khi code song song | Vỡ tích hợp nhiều module | Freeze contract ở phút 30; thay đổi cần cả nhóm review |
| LLM trả JSON lỗi hoặc tự thay số | Quyết định không ổn định | JSON mode, temperature 0, retry và khóa toàn bộ field deterministic |
| Sai số float tại ngưỡng 0.10 BRL | Sai reconcile và primary issue | Cộng giá trị gốc, chỉ round một lần ở bước cuối |
| Timestamp/null không đầy đủ | Sai phân loại giao trễ | Parse format cố định, không suy diễn timestamp thiếu, kiểm null matrix |
| Evidence không tồn tại | Case bị hard gate | Chỉ dựng ID từ bundle và re-lookup bằng Verifier |
| Race condition khi ghi trace | Trace hỏng hoặc thiếu dòng | Dùng writer thread-safe và mở file ở mode `w` |
| Rate limit khi chạy batch | Batch dừng giữa chừng | Giới hạn worker, retry/backoff và hỗ trợ resume |
| Thiếu dependency trong môi trường | Không chạy được test/runtime | Chốt `requirements.txt`, kiểm môi trường trước integration |
| Lộ API key hoặc ZIP chứa file lạ | Vi phạm yêu cầu nộp bài | `.gitignore`, secret scan và package bằng whitelist |

### 10.10 Checklist tích hợp

- [ ] `src/contracts.py` đã freeze và mọi agent dùng cùng model.
- [ ] M1 trả `OrderBundle` đúng null/timestamp contract.
- [ ] M2/M3 trả facts validate được bằng Pydantic.
- [ ] M4 nhận đúng các key `customer`, `order_facts`, `payment`, `delivery`, `bundle`.
- [ ] `PolicyAgent` trả `PolicyDecision` và `Handoff` thật, không còn stub.
- [ ] LLM client và trace writer dùng cùng interface với `BaseAgent`.
- [ ] Verifier kiểm được evidence policy và responsible seller.
- [ ] Một case mẫu vượt qua cả G1–G9.
- [ ] Repair loop dừng sau tối đa hai vòng.

### 10.11 Checklist trước khi nộp

- [ ] `output/` có đúng 50 JSON và tất cả đọc được bằng `json.load()`.
- [ ] Validator báo `50/50 PASS`.
- [ ] Không có order lịch sử trong `affected_entities.order_ids`.
- [ ] No-item case tuân thủ toàn bộ null matrix.
- [ ] Trace có ít nhất 400 dòng và chỉ chứa run mới nhất.
- [ ] Metadata khai báo đúng model, parameter size, framework và runtime.
- [ ] `architecture.md` và báo cáo cá nhân đã hoàn thành.
- [ ] `.env`, API key, token và cache không được commit hoặc đưa vào ZIP.
- [ ] ZIP chỉ chứa đúng 50 file trong `output/`.

## 11. Cấu hình LLM Qwen qua Hugging Face

Pipeline dùng `Qwen/Qwen2.5-7B-Instruct` (7.6B tham số), thỏa giới hạn model không quá 10B. LLM chỉ viết `rationale` và báo `conflicts`; quyết định issue, refund, confidence và action luôn do rule engine xác định.

1. Cài dependency:

   ```bash
   python -m pip install -r requirements.txt
   ```

2. Tạo file `.env` từ `.env.example`, sau đó điền Hugging Face token có quyền inference:

   ```text
   HF_TOKEN=hf_...
   ```

3. Chạy pipeline như bình thường:

   ```bash
   python -m src.main --case EC_001
   python -m src.main --all
   ```

Client dùng Hugging Face Inference Providers với provider `auto`, JSON mode, `temperature=0`, `seed=42` và tối đa 256 output tokens. Nếu `HF_TOKEN` chưa được cấu hình, hệ thống chạy offline bằng deterministic rules. Nếu provider lỗi giữa lúc chạy, decision deterministic vẫn được giữ và trace ghi event `llm_error`.
