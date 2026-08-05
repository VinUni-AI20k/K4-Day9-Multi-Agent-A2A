# Evidence — Role A: Data, Customer, Order & Product

## 1. Phạm vi thực hiện

Role A chịu trách nhiệm cung cấp dữ liệu đã được lập chỉ mục và ngữ cảnh
Customer–Order–Product cho pipeline xử lý tranh chấp.

Các phần triển khai chính:

- `src/data/repository.py`: đọc CSV và cung cấp `OlistRepository`.
- `src/domain/order_product.py`: tổng hợp order, item, seller, product và category.
- `src/domain/customer.py`: tạo customer context (đã được scaffold sẵn).
- `src/agents/customer_agent.py`: wrapper cho customer domain.
- `src/agents/order_product_agent.py`: wrapper cho order/product domain.
- `tests/test_role_a.py`: unit test cho repository và order/product domain.

Role A không xử lý delivery, payment reconciliation, policy, schema verifier
hoặc orchestration trong `main.py`.

## 2. Luồng dữ liệu

```text
Olist CSV files
      |
      v
OlistRepository
      |---- order + customer history ----> Customer Agent
      |
      `---- items + products + category --> Order/Product Agent
                                             |
                                             v
                          CustomerResult + OrderProductResult
                                             |
                                             v
                                      Coordinator (Role D)
```

Chỉ `OlistRepository` đọc CSV. Các domain function không đọc/ghi file và
không gọi LLM.

## 3. Evidence cho `OlistRepository`

Khi khởi tạo, repository đọc sáu file cần thiết:

```text
olist_orders_dataset.csv
olist_order_items_dataset.csv
olist_order_payments_dataset.csv
olist_customers_dataset.csv
olist_products_dataset.csv
product_category_name_translation.csv
```

Các index được tạo một lần:

| Index | Mục đích |
|---|---|
| `order_id -> OrderRow` | Tra cứu order |
| `order_id -> list[ItemRow]` | Tra cứu và sort items |
| `order_id -> list[PaymentRow]` | Tra cứu và sort payments |
| `customer_id -> CustomerRow` | Tra cứu customer |
| `product_id -> ProductRow` | Tra cứu product |
| `customer_unique_id -> list[order_id]` | Tìm lịch sử order |
| category Portuguese → English | Dịch tên category |

Hành vi đã được kiểm chứng:

- `get_order`, `get_customer`, `get_product` raise `KeyError` khi ID không tồn tại.
- `get_items` trả item theo `int(order_item_id)` tăng dần.
- `get_payments` trả payment theo `int(payment_sequential)` tăng dần.
- Order không có item/payment nhận mảng rỗng.
- `get_related_order_ids` loại claimed order và sort ổn định theo `order_id`.
- Category không có translation fallback về category gốc.
- Giá trị CSV được giữ dưới dạng chuỗi; ô trống được giữ là `""` để domain
  xử lý theo ngữ nghĩa của từng field.

### Required case evidence

Lệnh:

```powershell
python -c "from src.data.repository import OlistRepository; r=OlistRepository('data'); print(r.get_order('5d9c5817e278892b7498d90bfa28ade8')['order_status'])"
```

Kết quả:

```text
canceled
```

## 4. Evidence cho Order/Product domain

`analyze_order_product` là pure function và trả đúng contract
`OrderProductResult` trong `src/types.py`:

```python
{
    "order_ids": list[str],
    "item_ids": list[str],
    "seller_ids": list[str],
    "product_ids": list[str],
    "category_names": list[str],
}
```

Các quy tắc được áp dụng:

- `order_ids` chỉ chứa claimed order.
- `item_ids` có dạng `<order_id>:<order_item_id>`.
- Item được sort theo `order_item_id` dạng số.
- Seller được loại trùng, giữ thứ tự xuất hiện đầu tiên theo items đã sort.
- Product và category giữ thứ tự đầu vào từ agent.
- Tất cả mảng được cap bằng constants dùng chung:
  `MAX_ORDER_IDS`, `MAX_ITEM_IDS`, `MAX_SELLER_IDS`,
  `MAX_PRODUCT_IDS`, `MAX_CATEGORY_NAMES`.

Kết quả thực tế của order bắt buộc:

```text
order_status: canceled
order_item_ids: ["1", "2"]
payment_sequential: ["1"]
item_ids:
  - 5d9c5817e278892b7498d90bfa28ade8:1
  - 5d9c5817e278892b7498d90bfa28ade8:2
seller_ids:
  - 340636a908b13bbe0f4fb63fbe1d0c03
category_names:
  - pet_shop
```

## 5. Customer context

Customer Agent sử dụng `customer_unique_id`, không dùng `customer_id`, để tìm
các order khác của cùng một khách hàng.

Quy tắc:

- Nếu `include_customer_history = false`, `related_order_ids` là `[]`.
- Nếu bật history, related orders được repository sort và domain cap bằng
  `MAX_RELATED_ORDER_IDS`.
- Claimed order bị loại khỏi `related_order_ids`.
- Related orders chỉ nằm trong `customer_context`, không được thêm vào
  `affected_entities.order_ids`.

## 6. Empty/null handling

Repository không chuyển đổi hàng loạt ô trống sang `None`, vì CSV row contract
là `dict[str, str]` và timestamp phải giữ nguyên định dạng nguồn.

| Loại dữ liệu | Hành vi |
|---|---|
| Không có item/payment row | Trả `[]` |
| Timestamp trống | Repository trả `""`; delivery domain chuyển thành `None` |
| Category không có translation | Trả category gốc |
| Category gốc trống | Hiện giữ `""`; không tự tạo tên category |
| ID lookup không tồn tại | Raise `KeyError` |
| Giá trị tiền trống | Không tự đổi thành `0` để tránh tạo dữ liệu tài chính giả |

## 7. Unit-test evidence

Test bao phủ:

- Load và index CSV fixture.
- Sort item/payment bằng giá trị số.
- Customer unique ID và related orders.
- Category translation và fallback.
- Hành vi với ID/order không tồn tại.
- Order không có item/payment.
- Entity ID builders.
- Sort, stable deduplication và array caps của order/product domain.

Lệnh verify Role A:

```powershell
python -m py_compile src/data/repository.py src/domain/order_product.py tests/test_role_a.py
python -m pytest tests/test_role_a.py tests/test_contracts.py -q
```

Kết quả tại thời điểm hoàn thành Role A:

```text
7 passed
```

Kiểm tra toàn bộ test hiện có:

```powershell
python -m pytest -q
```

## 8. Integration checkpoint

Sau khi Role B và Role C hoàn thành các domain/policy/schema phụ thuộc, chạy:

```powershell
python -m src.main --case EC_004
```

Kỳ vọng tối thiểu cho case này:

```text
primary_issue = canceled_order_paid
order_status = canceled
secondary_issues = [multi_item_order]
case_status = action_required
root_cause = ORDER_CANCELED_AFTER_PAYMENT
main_action = issue_full_refund
```
