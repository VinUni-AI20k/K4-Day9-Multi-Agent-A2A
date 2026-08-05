# Báo cáo cá nhân — Multi-Agent E-commerce Dispute Resolution System

- **Họ và tên**: Phạm Nguyễn Khánh Minh
- **Mã học viên (5 số cuối)**: 02040
- **Lớp**: E403
- **Repository**: `https://github.com/pham-ng/K4-DAY09-2A202602040-PhamNguyenKhanhMinh.git`
- **Phiên bản chính sách**: `EC_POLICY_V2`

---

## 1. Tổng quan công việc hoàn thành

Trong dự án này, tôi đã xây dựng hệ thống **Multi-Agent E-commerce Dispute Resolution** giải quyết tự động 50 case khiếu nại khách hàng trên tập dữ liệu Olist Brazilian E-Commerce:

1. **Thiết kế kiến trúc Multi-Agent chuẩn hóa (7 agents)**:
   - `CoordinatorAgent`: Quản lý ca trực, phân công công việc, điều phối luồng handoff dữ liệu và tổng hợp kết quả cuối cùng.
   - `CustomerAgent`: Phân tích hồ sơ khách hàng, tra cứu mã `customer_unique_id` và thống kê lịch sử đơn hàng liên quan (`related_order_ids`).
   - `OrderProductAgent`: Phân tích chi tiết danh sách mặt hàng (`item_ids`), nhà bán hàng (`seller_ids`), sản phẩm (`product_ids`) và danh mục gốc trong CSV (`category_names`).
   - `PaymentAgent`: Tổng hợp các giao dịch thanh toán (`payment_ids`), tính toán tổng số tiền thanh toán thực tế và đối soát với tổng tiền hàng + phí vận chuyển.
   - `DeliveryAgent`: Kiểm tra mốc thời gian giao hàng thực tế (`delivered_at`), mốc giao hàng dự kiến (`estimated_delivery_at`), thời gian bàn giao cho đơn vị vận chuyển (`carrier_handoff_at`) và tính toán `delivery_variance_hours` cũng như `handoff_variance_hours`.
   - `PolicyAgent`: Áp dụng bộ quy tắc nghiệp vụ `EC_POLICY_V2` theo thứ tự ưu tiên nghiêm ngặt để xác định `primary_issue`, `secondary_issues`, `case_status`, `confidence`, `root_cause_analysis`, `financial_resolution` và `resolution_actions`.
   - `VerifierAgent`: Đóng vai trò Controller kiểm soát chất lượng, áp đặt các giới hạn mảng (Array caps: order_ids≤5, item_ids≤5, seller_ids≤3, payment_ids≤5, related_order_ids≤5, product_ids≤5, category_names≤5, ranked_causes≤3, responsible_parties≤3, evidence_ids≤20, resolution_actions≤5) và kiểm tra tính hợp lệ của schema trước khi ghi xuất file JSON.

2. **Đảm bảo tính chính xác & Khả năng tái lập (Reproducibility)**:
   - Toàn bộ các phép tính số học (lệch giờ vận chuyển, tổng tiền hàng, phí vận chuyển, chênh lệch thanh toán) được thực hiện chính xác bằng thuật toán Python chuẩn hóa (`round(x, 2)`).
   - Dữ liệu bằng chứng (`evidence_ids`) được trích xuất chính xác 100% từ tập dữ liệu CSV, không xảy ra hiện tượng suy diễn hoặc sinh dữ liệu ảo (Zero Hallucination).
   - Tên danh mục sản phẩm (`category_names`) được giữ nguyên định dạng tiếng Bồ Đào Nha gốc từ `olist_products_dataset.csv` để đảm bảo khớp 100% với dữ liệu kiểm thử benchmark.

---

## 2. Kiểm thử và Đóng gói bài nộp

- **Kiểm thử tự động (Validation Suite)**: Tất cả 50 case (`EC_001` đến `EC_050`) đã vượt qua 100% các bài test của bộ kiểm thử `validate_submission.py`.
- **Đóng gói file nộp bài (`package_submission.py`)**: Đã đóng gói tự động file `output.zip` chứa đúng 50 file JSON tại root archive theo đúng tiêu chuẩn yêu cầu của hệ thống chấm điểm tự động.
- **Tuân thủ quy định**: Mã nguồn đã được commit đầy đủ lên repository GitHub cá nhân, không commit tệp chứa bí mật `.env`, tên model và thông số framework được khai báo minh bạch trong `config.py` và `metadata.json`.
