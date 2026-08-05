# Member Role Report — Day 9: Multi-Agent A2A

## 1. Thông tin cá nhân

| Thông tin       | Nội dung                                              |
| --------------- | ----------------------------------------------------- |
| Họ và tên       | Nguyễn Hùng Phát                                      |
| MSSV            | 010194                                                 |
| Khóa/Lớp        | K4 / E403                                             |
| Vai trò chính   | Data Access Layer, Verifier Agent và đóng gói nộp bài |
| Ngày hoàn thành | 2026-08-05                                            |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable    | File/hàm phụ trách                                                                                                        | Input nhận vào                           | Output bàn giao                                  | Trạng thái |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- | ------------------------------------------------ | ---------- |
| Data Access Layer     | `src/data_loader.py` — `get_order_context`, `get_payment_reconciliation`, `get_delivery_timelines`, `get_customer_history` | `claimed_order_id` từ Coordinator        | Facts đã join từ 7 CSV Olist, thứ tự ổn định     | Hoàn thành |
| Chống hallucination   | `src/agents/nodes.py` — `_verified_subset()`                                                                              | List ID do LLM trả về + ground truth CSV | List ID đã lọc, mọi phần tử tồn tại trong CSV    | Hoàn thành |
| Verifier / kiểm chứng | `validate.py` — `validate_file()`, `validate_against_data()`                                                              | 50 file `output/EC_XXX.json`             | Report lỗi schema + lỗi đối chiếu dữ liệu        | Hoàn thành |
| Đóng gói nộp bài      | `package.py`                                                                                                              | Thư mục `output/`                        | `output.zip` phẳng, đúng 50 entry                | Hoàn thành |
| Cấu hình LLM provider | `src/agents/llm_utils.py`                                                                                                 | `LLM_PROVIDER` trong `.env`              | Client LangChain cho OpenRouter hoặc Groq        | Hoàn thành |
| Tài liệu kiến trúc    | `architecture.md`                                                                                                         | Source code thực tế trong `src/`         | Sơ đồ và bảng quyền truy cập khớp với code       | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động                          | Thành viên/module được hỗ trợ | Kết quả                                                                        |
| ---------------------------------- | ----------------------------- | ------------------------------------------------------------------------------ |
| Debug lượt nộp bị 0 điểm           | Toàn nhóm                     | Tìm ra nguyên nhân layout zip cộng 5 lỗi dữ liệu; điểm từ 0 lên 67.5909         |
| Viết script đối chiếu ground truth | Policy Agent / Delivery Agent | Phát hiện `seller_handoff_analysis` sai ở 26/50 case                            |
| Sửa `architecture.md`              | Toàn nhóm                     | Loại bỏ mô tả MCP Server và tool không tồn tại trong code                       |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện                              | File/hàm/artifact liên quan             | Kết quả bàn giao                                                            | Cách xác minh                         |
| -------------------------------------------------- | --------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------- |
| Gộp `seller_handoff_analysis` theo seller duy nhất | `data_loader.get_delivery_timelines`    | Mỗi seller đúng 1 dòng, dùng `shipping_limit_date` sớm nhất                  | `python validate.py`                  |
| Sắp xếp ổn định item và payment row                | `data_loader._items_of`, `_payments_of` | `item_ids`, `payment_ids` theo `order_item_id` / `payment_sequential`        | So sánh với CSV bằng script đối chiếu |
| Chặn ID do LLM bịa ra                              | `nodes._verified_subset`                | Mọi ID trong output đều tồn tại trong CSV                                    | `validate_against_data()`             |
| Sửa layout zip nộp bài                             | `package.py`                            | `output.zip` chứa đúng 50 entry phẳng, có assert layout                      | `python package.py`                   |

**Kết quả đo được của lượt chạy cuối (2026-08-05):**

| Chỉ số                                       | Giá trị                                     |
| -------------------------------------------- | ------------------------------------------- |
| Case chạy thành công                         | 50/50, `status: "success"` trong `trace.jsonl` |
| File output sinh ra                          | 50                                          |
| `validate.py` — file có lỗi                  | 0/50, in `ALL CLEAR`                        |
| Điểm leaderboard lượt nộp đầu (zip lồng thư mục) | 0.0000                                  |
| Điểm leaderboard sau khi sửa                 | **67.5909**                                 |

Một output cụ thể mà phần việc của tôi tạo ra: hàm `validate_against_data()` dựng lại tập ID hợp lệ cho từng case trực tiếp từ CSV (`true_items`, `true_pays`, `true_sellers`, `true_products`, `true_related`) rồi đối chiếu với từng mảng trong file output. Đây là thứ đã bắt được lỗi mà validator schema thuần không thấy — chi tiết ở mục 6.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Phần của tôi giải quyết hai vấn đề nằm ở hai đầu của pipeline.

Đầu vào: các agent chuyên trách cần facts đã join sẵn từ các CSV, và những facts đó phải có **thứ tự xác định**, vì README yêu cầu "các array phải giữ thứ tự ổn định theo dữ liệu nguồn". Pandas giữ nguyên thứ tự dòng trong CSV chứ không tự sắp theo khóa nghiệp vụ, nên nếu không sắp tường minh thì `payment_ids` có thể ra `:2, :1`.

Đầu ra: LLM 8B được dùng cho phần suy luận, nhưng model cỡ này thỉnh thoảng bịa ID. Nếu ghi thẳng kết quả LLM vào file nộp thì mỗi ID bịa là một false positive theo mục 5 của đề bài. Cần một lớp kiểm chứng bắt buộc giữa LLM và file output.

### Cách triển khai

**Data Access Layer.** Mỗi hàm `get_*` nhận `order_id` và trả về dict facts thuần Python, không để object pandas rò rỉ ra ngoài. Hai helper `_items_of()` và `_payments_of()` là điểm truy cập duy nhất tới `order_items` và `order_payments`, và cả hai đều `sort_values()` trước khi trả về, nên mọi consumer phía sau tự động có thứ tự nhất quán.

Riêng `get_delivery_timelines()` triển khai đúng công thức của đề: `handoff_variance_hours = order_delivered_carrier_date - shipping_limit_date sớm nhất của seller`. Điểm mấu chốt là "của seller", không phải "của item row". Một order có 4 item cùng một seller thì chỉ được sinh **một** dòng phân tích, lấy `min()` các `shipping_limit_date` của seller đó:

```python
for seller_id in dict.fromkeys(items['seller_id'].tolist()):
    seller_items = items[items['seller_id'] == seller_id]
    limits = pd.to_datetime(seller_items['shipping_limit_date'], errors='coerce').dropna()
    shipping_limit = limits.min() if not limits.empty else None
```

Dùng `dict.fromkeys()` thay cho `set()` để giữ thứ tự xuất hiện của seller trong CSV — `set` cho thứ tự không xác định giữa các lần chạy, phá vỡ yêu cầu reproducibility.

**Lớp kiểm chứng LLM.** Nguyên tắc là *verify-then-trust*: agent vẫn hỏi LLM, nhưng kết quả LLM chỉ được chấp nhận nếu mọi phần tử đều nằm trong tập ground truth dựng từ CSV. Nếu LLM trả về ID lạ hoặc thiếu phần tử, hệ thống rơi về ground truth:

```python
def _verified_subset(llm_values, allowed):
    if not isinstance(llm_values, list):
        return list(allowed)
    kept = list(dict.fromkeys([v for v in llm_values if v in allowed]))
    return kept if len(kept) == len(allowed) else list(allowed)
```

Hàm này được dùng cho `product_ids`, `category_names`, `related_order_ids` và `payment_types` — đúng bốn chỗ mà LLM được phép sinh danh sách ID.

### Input, output và contract

| Thành phần              | Mô tả                                                                                                                                                                                                                                                                                                        |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Input                   | `claimed_order_id` (string) từ `input/EC_XXX.json`; các CSV Olist trong `data/`                                                                                                                                                                                                                               |
| Output                  | Dict facts: `order_context`, `payment_reconciliation`, `delivery_timelines`, `customer_history`                                                                                                                                                                                                              |
| Module phụ thuộc        | `pandas`; các CSV Olist phải có mặt trong `data/`                                                                                                                                                                                                                                                            |
| Module sử dụng output   | `nodes.order_agent_node`, `customer_agent_node`, `payment_agent_node`, `delivery_agent_node`                                                                                                                                                                                                                  |
| Điều kiện lỗi cần xử lý | Order không có item row → `expected_total_brl`, `difference_brl`, `reconciled` phải là `null`; `shipping_limit_date` hoặc `order_delivered_carrier_date` là NaN → `handoff_variance_hours` là `null` và không được coi là late; `difference_brl` bằng `-0.0` phải chuẩn hóa về `0.0` |

### Cách xác minh

```bash
conda activate lab9
python main.py         # sinh 50 output + trace.jsonl
python validate.py     # schema + đối chiếu ID với CSV cho cả 50 case
python package.py      # dựng output.zip và assert layout
```

- **Kết quả mong đợi:** `validate.py` in `ALL CLEAR`; `package.py` in `50 entries, flat layout`.
- **Kết quả thực tế:** `validate.py` in `Files with errors: 0/50` và `ALL CLEAR! Ready to submit.`; `package.py` chạy qua `assert names == EXPECTED`; `trace.jsonl` parse được đúng 50 dòng JSON, cả 50 đều `status: "success"`, từ `EC_001` tới `EC_050`.
- **Artifact/log:** `run.log`, `trace.jsonl`, `output/EC_001.json` … `output/EC_050.json`. Không file nào chứa secret; API key nằm trong `.env` và `.env` đã được `.gitignore`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Đề bài yêu cầu hệ multi-agent thật, nhưng model bị giới hạn ≤ 10B parameters. Model 8B đủ để phân loại và tóm tắt, nhưng không đáng tin khi phải chép lại chính xác các hash 32 ký tự của Olist.
- **Các phương án đã cân nhắc:**
  1. Tin hoàn toàn output LLM, dùng prompt chặt và few-shot để ép định dạng.
  2. Bỏ LLM ở các trường ID, chỉ dùng LLM cho phần diễn giải.
  3. Giữ LLM ở mọi agent nhưng thêm lớp kiểm chứng bắt buộc đối chiếu với CSV trước khi ghi file.
- **Phương án đã chọn:** phương án 3.
- **Lý do:** Phương án 1 để lọt false positive như đã thấy ở mục 6. Phương án 2 làm mất phần handoff giữa các agent, mà đề bài nói rõ "không có điểm cho việc chỉ đặt tên nhiều agent nhưng toàn bộ xử lý nằm trong một prompt duy nhất". Phương án 3 giữ được luồng A2A đầy đủ mà vẫn đảm bảo mọi ID ghi ra file đều dựng được từ dữ liệu — đúng tinh thần "ưu tiên dữ liệu có thể kiểm chứng thay vì tin hoàn toàn vào lời khiếu nại".
- **Bằng chứng quyết định phù hợp:** Trước khi có lớp kiểm chứng, script đối chiếu ground truth tìm được 2 case có ID không tồn tại trong CSV. Sau khi thêm `_verified_subset()`, `validate_against_data()` chạy trên cả 50 file không còn báo lỗi false positive nào.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng:** Lượt nộp đầu tiên chấm được nhưng ra **0.0000 điểm** trên toàn bộ 50 case, trong khi `validate.py` lúc đó báo tất cả file hợp lệ.

- **Lệnh tái hiện:**

  ```bash
  python -c "import zipfile; print(zipfile.ZipFile('output.zip').namelist()[:3])"
  # ['output/', 'output/EC_001.json', 'output/EC_002.json']
  ```

- **Nguyên nhân gốc:** hai nhóm nguyên nhân độc lập.

  1. **Layout zip.** File nộp có 51 entry: một entry thư mục `output/` cộng 50 file nằm bên trong nó. Đề bài yêu cầu "Zip phải chứa đúng 50 JSON từ `EC_001.json` đến `EC_050.json`; không chứa các file lạ khác". Grader tìm `EC_001.json` ở gốc zip nên không khớp file nào. Đây là nguyên nhân chính của điểm 0.
  2. **Sai lệch dữ liệu.** Script đối chiếu từng field với CSV cho kết quả: `seller_handoff_analysis` sinh một dòng cho mỗi *item row* thay vì mỗi *seller* (26/50 case, EC_006 có 4 dòng giống hệt nhau cho cùng 1 seller); `payment_ids` sai thứ tự do pandas giữ thứ tự dòng CSV (9/50 case); `related_order_ids` của EC_010 chứa hai giá trị do LLM bịa ra là `"1234567890"` và `"abcdefg"`; `product_ids` của EC_038 lặp lại cùng một product; `category_names` dùng bản dịch tiếng Anh thay vì cột gốc `product_category_name`.

- **Cách xử lý:** `package.py` được viết lại để nén phẳng và `assert names == EXPECTED` trước khi kết thúc; `get_delivery_timelines()` gộp theo seller; `_items_of`/`_payments_of` sắp xếp tường minh; `_verified_subset()` lọc mọi list ID do LLM sinh ra.

- **Cách xác minh sau khi sửa:** thêm `validate_against_data()` vào `validate.py`, chạy lại toàn bộ pipeline rồi nộp lại. Kết quả: `0/50` file có lỗi, và điểm leaderboard đi từ **0.0000 lên 67.5909**.

- **Điều học được:** validator chỉ kiểm tra *hình dạng* schema là không đủ. Chuỗi `"1234567890"` là một string hợp lệ trong một mảng hợp lệ, nên validator cũ cho pass; chỉ khi đối chiếu với dữ liệu nguồn mới thấy nó không tồn tại. Bài học thứ hai là artifact nộp bài cũng phải được kiểm tra tự động: layout zip nằm ngoài mọi test của pipeline nhưng lại quyết định toàn bộ điểm số.

## 7. Phần điểm còn thiếu và hướng cải thiện

Điểm cuối là 67.5909, tức vẫn còn khoảng 32 điểm chưa lấy được. Các giả thuyết dưới đây **chưa được kiểm chứng** vì đề bài không công bố ground truth; xếp theo mức ảnh hưởng ước lượng.

1. **Ngôn ngữ của `category_names`.** Đề bài chỉ mô tả join `order_items.product_id -> products.product_id` nên tôi chọn cột gốc `product_category_name` (tiếng Bồ Đào Nha, ví dụ `beleza_saude`). Nếu grader dùng `product_category_name_english` thì 43/50 case sai trường này. Đã để sẵn cờ `USE_ENGLISH_CATEGORY` trong `data_loader.py` để thử lại bằng một dòng.
2. **Thứ tự mảng.** Tôi sắp payment theo `payment_sequential` và item theo `order_item_id`. Nếu "thứ tự ổn định theo dữ liệu nguồn" nghĩa là giữ nguyên thứ tự dòng CSV thì cách hiểu này ngược lại.
3. **`related_order_ids`.** Hiện lấy 5 order đầu theo thứ tự merge. Grader có thể kỳ vọng sắp theo `order_purchase_timestamp`.
4. **`confidence`.** Đang lấy từ LLM và clamp về `[0,1]`, chưa gắn với một thang tin cậy có căn cứ nào.

Bước tiếp theo có thể kiểm chứng được: chạy hai biến thể chỉ khác nhau ở cờ `USE_ENGLISH_CATEGORY`, nộp lần lượt, và so chênh lệch điểm để chốt cách hiểu đúng.

## 8. Hiểu biết về luồng end-to-end

> Ghi chú: bộ câu hỏi in sẵn trong template thuộc về lab RAG/Crossref, không áp dụng cho lab này. Dưới đây là các câu hỏi tương ứng cho pipeline Multi-Agent A2A.

**1. Dữ liệu đi từ `input/EC_XXX.json` đến `output/EC_XXX.json` như thế nào?**
`main.py` đọc từng file input và lấy `customer_request.claimed_order_id`. Coordinator dùng ID này gọi Data Access Layer để nạp order context, customer history, payment reconciliation và delivery timeline vào state chung của LangGraph. Bốn agent chuyên trách lần lượt đọc phần state của mình, hỏi LLM, rồi ghi facts đã kiểm chứng trở lại state. Policy Agent đọc toàn bộ facts, áp `EC_POLICY_V2` và chốt primary issue, refund, evidence. Verifier Agent lắp ráp thành JSON đúng schema rồi `main.py` ghi ra `output/`.

**2. Vì sao thứ tự ưu tiên của policy lại quan trọng?**
Một order có thể thỏa nhiều điều kiện cùng lúc — ví dụ đơn bị canceled *và* có 2 payment row *và* giao trễ. Đề bài quy định áp rule đầu tiên khớp theo đúng thứ tự bảng, nên `canceled_order_paid` phải được xét trước `late_delivery_seller`, và `late_delivery_seller` trước `late_delivery_logistics`. Nếu duyệt sai thứ tự thì refund và responsible party đều sai theo.

**3. Vì sao mỗi agent phải trả facts thay vì trả thẳng kết luận?**
Vì Policy Agent cần bằng chứng nguyên bản để quyết định, và Verifier cần dựng lại evidence ID từ chính những facts đó. Nếu agent trả kết luận, chuỗi bằng chứng bị đứt và không còn cách nào kiểm chứng ngược lại CSV.

**4. Null handling ảnh hưởng gì tới điểm số?**
Order không có item row phải để `expected_total_brl`, `difference_brl`, `reconciled` là `null` và các mảng item/seller/product là rỗng. Nếu điền `0.0` thay vì `null` thì vừa sai payment reconciliation vừa kéo theo `reconciled = true` sai, ảnh hưởng cả primary issue nếu rơi vào nhánh `valid_split_payment`.

**5. Dựa vào artifact nào để kết luận một lượt chạy là thành công?**
`trace.jsonl` phải có đủ 50 dòng `status: success`; `validate.py` phải in `ALL CLEAR` cho cả schema lẫn đối chiếu CSV; `package.py` phải assert được đúng 50 entry phẳng trong `output.zip`. Lượt chạy cuối đạt cả ba điều kiện này.

## 9. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Nguyễn Hùng Phát
**Ngày xác nhận:** 2026-08-05
