# Báo cáo cá nhân — Multi-Agent E-commerce Dispute Resolution

- **Họ và tên**: Phạm Nguyễn Khánh Minh
- **Mã học viên (5 số cuối)**: 02040
- **Lớp**: E403
- **Repository**: `https://github.com/pham-ng/K4-DAY09-2A202602040-PhamNguyenKhanhMinh.git`

---

## 1. Công việc hoàn thành

1. **Thiết kế hệ thống Multi-Agent**:
   - Xây dựng mô hình 6 agent phối hợp theo luồng handoff tuần tự.
   - Sử dụng model `llama-3.1-8b-instant` (8B parameters ≤ 10B) phục vụ đánh giá ngữ nghĩa và phân loại chính sách.
   - Tích hợp Python Deterministic Engine cho các phép tính tài chính và mốc thời gian logistics.

2. **Tối ưu hóa chính xác & Tuân thủ quy định**:
   - Đảm bảo 100% Schema Compliance cho toàn bộ 50 output JSON.
   - Đạt giới hạn mảng (Array caps) theo quy định đề bài.
   - Cấu hình Retry/Backoff tự động xử lý Rate Limiting (HTTP 429).
