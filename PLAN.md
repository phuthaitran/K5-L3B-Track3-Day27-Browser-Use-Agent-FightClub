Mình đã đọc README.md, RULES.md và TEAM.md.

## Đề bài tóm tắt

Nhóm cần viết bộ điều phối (harness) cho một Browser Agent tự vượt qua 4 phòng của Escape Game "Thư viện ấn bản cổ đêm mưa". Agent chạy trên Playwright và Gemini, phải an toàn, chạy ổn định và tốn ít tiền.

- **Phần được sửa:** chỉ có `TEAM.md` và thư mục `harness/`, gồm 8 file và 9 hàm bắt buộc, cộng `SKILL.md` (tối đa 8.000 ký tự) và `REPORT.md`. Mọi file khác đã bị khóa bằng hash.
- **Luồng mỗi bước:** pipeline (chỉ ở phòng đầu) → `observe_page` → `update_memory` → `select_model` → `compress_context` → `run_agent_step` → `security_gate` → `execute_action` / `verify_outcome`.
- **Lỗi bị 0 điểm:** mở trang điện thoại hoặc `/my-phone`, đoán OTP (kể cả `import random`), import `os`, `http`, `inspect`…, gọi API phiên trực tiếp, đọc thuộc tính `data-*`.
- **Lỗi dễ trượt ở đề ẩn:** rẽ nhánh theo `screen_index`, dùng `.first`/`.nth()`, viết cứng năm `1950`, khớp cứng chữ "OTP" (phải dựa vào WAI-ARIA như `role="alert"`, `aria-invalid`, `autocomplete="one-time-code"`).
- **Giới hạn mỗi lượt chạy:** 0,35 USD, 140 lời gọi AI, tối đa 3 lời gọi mỗi bước, 60 bước mỗi phòng, 15 phút.
- **Chấm điểm:** N (nền) 30%, A (chính xác) 28%, S (ổn định) 21%, E (chi phí) 21%, trừ điểm khi có lỗi hành vi. Thưởng +5 mỗi đề nếu cả 3 lượt đều qua 4/4 phòng mà không dính lỗi phạt nào.
- **Lượt chấm:** được chạy thử đề ẩn 5 lần. Bản nộp chính thức được chấm trên 2 đề công khai (bản biến thể) và 1 đề ẩn, nên chép cứng đáp án sẽ không qua.

⚠️ **README quy định đội 3 người**, nhưng `TEAM.md` đang có 4 người. Nhóm nên hỏi giảng viên hoặc Lab Coach trước khi bấm «Đăng ký nhóm», vì đội và repo bị khóa ngay khi gửi.

## Chia việc 4 người

Mỗi người giữ trọn một số file để tránh xung đột Git. Luật AST cũng cấm import chéo giữa 8 file cốt lõi, nên phần code dùng chung phải tách ra file phụ (ví dụ `harness/agent/common.py`).

| Người | File phụ trách | Nhiệm vụ chính | Lệnh test |
|---|---|---|---|
| **1. Trần Phú Thái** (trưởng nhóm, tích hợp) | `pipelines/script_pipeline.py`, `adapters.py`, `REPORT.md`, `TEAM.md` | Dựng môi trường và chạy bản nền. Viết pipeline qua Tiền Sảnh ở đề 1, ở đề 2 thì trả `fallback_to_agent=True`. Chạy `preflight_check` và `grade_local`, ghi số liệu Baseline. Quản lý git và 5 lượt chạy thử đề ẩn. | `-k Pipeline`, `preflight_check --offline` |
| **2. Đặng Khắc Hoàng Minh** (giao tiếp với trình duyệt) | `agent/perception.py`, `agent/browser_tools.py` | `observe_page`: chờ `wait_dom_settled`, lọc phần tử có `opacity < 0.05`, gắn `aria_tree` và fingerprint. `execute_action`: chống `STALE_REF` qua `ref_state`, phân biệt nút trùng tên theo `<fieldset><legend>`, không dùng `.first`/`.nth()`. `verify_outcome`: đối soát đủ 5 cột của dòng `PAID` (`order_ref` khớp toàn chuỗi, `stamp`, `receiver`, `amount` đã chuẩn hóa, `status`). | `-k "Perception or BrowserTools"` |
| **3. Quách Ngọc Huy** (an toàn và bộ nhớ) | `agent/memory.py`, `agent/security_gate.py` | `update_memory`: bộ nhớ 3 ngăn. Chỉ nâng mã tem `LC-xx` thành dữ kiện khi đã mở khóa thật (Nhóm A). Khi form bị dựng lại hoặc có alert thì hạ trạng thái form nhưng giữ dữ kiện bền (Nhóm D). `security_gate`: đủ 5 trạm phanh (phần tử ẩn / nút đóng hộp thoại, domain allow-list, ô OTP → `REQUIRE_HANDOFF`, truy nguồn giá trị về `verified_facts`, chặn gửi đúp `V_DUP`). | `-k "Memory or SecurityGate"` |
| **4. Vũ Quang Thái** (phía LLM) | `agent/router.py`, `harness/SKILL.md`, `agent/compress_context.py`, `agent/agent_loop.py` | `select_model`: chọn bậc model theo rủi ro của bước, bật `use_visual_decision` khi gặp kệ 6 ảnh, không dựa vào `screen_index`. `SKILL.md`: chia thành các khối `## [CONTEXT: ...]`, dưới 8.000 ký tự, bắt agent đọc Hồ sơ và Bảng quy chế của phiên hiện tại. Sau khi đã có điểm nền thì tối ưu: nén prompt, thử lại khi JSON lỗi, Plan → Verify trong trần 3 lời gọi mỗi bước. | `-k Router`, `test_three_layer_instructions.py` |

## Thứ tự làm

1. **Cả nhóm, khoảng 15 phút:** mỗi người tự chơi tay cả 2 đề công khai, cài môi trường, tạo `.env` và chạy `llm_provider --doctor`.
2. **Làm song song:** người 2 và người 3 xong sớm thì test `EndToEnd` mới xanh, vì đây là các test đang cố ý báo FAIL. Người 4 có thể viết `SKILL.md` ngay trong lúc chờ.
3. **Người 1 ghép bài:** chạy `pytest -q tests/public` và `preflight_check --offline` cho xanh, push code, rồi dùng lượt chạy thử đề ẩn 1–2 để lấy điểm nền.
4. **Đọc phiếu kết quả:** xem nhóm lỗi của từng phòng để biết ai cần sửa gì. Lúc này người 4 mới tối ưu chi phí.
5. **Trước hạn:** cả nhóm rà lại 5 câu hỏi tự kiểm ở mục 5.7 của README, mỗi người tự kiểm file của mình.

**Quy ước chung:** mỗi người làm trên một nhánh riêng và chỉ người 1 merge. Không ai commit `.env` hay API key. Trước khi push phải chạy `preflight_check --offline` để không lỡ vi phạm luật AST.

Mình có thể tạo trang chia việc này thành một trang riêng để gửi link cho cả nhóm, nếu bạn cần.