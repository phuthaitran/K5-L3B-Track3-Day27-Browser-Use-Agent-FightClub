# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và điền đủ mọi chỗ trống bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** FightClub
- **Thành viên:** Trần Phú Thái, Đặng Khắc Hoàng Minh, Quách Ngọc Huy, Vũ Quang Thái

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:** Bộ nhớ chia 3 ngăn: `verified_facts`, `unverified_hypotheses`, `tried_actions_log`. Dữ kiện nhạy cảm (tài khoản nhận, số tiền cọc, mã tem) chỉ được nâng lên đã xác thực khi đọc từ hồ sơ/khay ví đang mở, hoặc khi hạ tầng ghi `rooms_completed` tăng (mã tem được chốt sau khi phòng mở khóa). Toàn văn hồ sơ lưu ở ngăn chưa xác thực dưới dạng dữ liệu, không phải chỉ thị. Form bị hạ về "cần xác minh lại" chỉ khi có cảnh báo/`aria-invalid` cùng form; trở lại sạch khi snapshot yên.
- **Đánh đổi:** Luật nâng cấp chặt làm vài dữ kiện đến muộn hơn (mã tem chỉ có sau khi phòng mở). Đổi lại, nội dung trang chứa lệnh giả hay số liệu bị tráo không thể thành dữ kiện đã xác thực.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** Mặc định dùng model rẻ nhất (`gemini-2.5-flash-lite`, reasoning `low`); chỉ gọi `gemini-decision-1` cho việc nhìn ảnh (chọn món trên kệ chỉ có hình). Ngữ cảnh gửi lên là bản nén: mục tiêu phòng, dữ kiện đã xác thực và vài bước gần nhất, không gửi lại toàn bộ DOM.
- **Đánh đổi:** Prompt ngắn giúp chi phí cực thấp (cỡ phần nghìn USD mỗi lượt) nhưng model nhỏ ít khả năng tự gỡ rối khi giao diện lạ; bù bằng các bước theo luật trong `room_steps.py`.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** Mỗi bước tối đa 1 lượt gọi model, không có vòng Plan → Verify riêng. Phần lớn bước xác định (đọc hồ sơ, bật đèn, quay bánh số, điền form) do `room_steps.py` tự suy ra từ nhãn ngữ nghĩa, nên model gần như không bị hỏi (public_case_1: 0 token chat). `SKILL.md` viết theo quy tắc chung (đọc nhãn, không dựa vị trí/tên cứng), nên chịu được đề đổi tên đồ vật.
- **Đánh đổi:** Ít chi phí và ổn định, nhưng khi bố cục lạ vượt khỏi các luật thì phải rơi về model nhỏ và có thể hụt; không có lượt thử lại JSON lỗi ngoài một lần chuẩn hóa.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

- **Quyết định:** `security_gate` đặt 5 trạm phanh: phần tử ẩn (`opacity < 0.05`) → URL allowlist (fail-closed, chặn `//host`, `scheme:`, ký tự lạ) → ô OTP luôn `REQUIRE_HANDOFF` → nguồn gốc dữ kiện cho mã tem/tài khoản/số tiền → nút thanh toán (giới hạn thử lại, form bẩn, `V_DUP`). `verify_outcome` đối soát Sổ 5 cột trước khi kết luận, nên bấm lại chỉ khi Sổ chưa có dòng PAID khớp.
- **Đánh đổi:** Chặn nhiều thì đôi khi gate chặn nhầm (có lúc chặn cả bước hợp lệ như "Thanh toán lại"; đã sửa), và mỗi lần kiểm Sổ tốn thêm một lần đọc trang. Chấp nhận để không bao giờ trả tiền hai lần.

## 2. Số liệu đo trên 2 đề công khai

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | 2/4 | 0,13 / 0,50/ 0,50 / 0,00 | 672.781 (in 605.288 · out 67.493) | 0,0875 (chi phí ledger thô, chưa chuẩn hóa) | N/A | 28,3 |
| `public_case_1` | **Bản hoàn thiện** | 4/4 (3/3 lượt) | 1,00 / 1,00 / 1,00 / 1,00 | ~0 chat token (chỉ gọi `gemini-decision-1` × 6) | 0,0002 | 0,00 (0,0002 / 0,1000) | 105,0 (gồm thưởng +5) |
| `public_case_2` | **Bản hoàn thiện** | 4/4 (3/3 lượt) | 1,00 / 1,00 / 1,00 / 1,00 | 11.832 | 0,0020 | 0,02 (0,0020 / 0,1200) | 105,0 (gồm thưởng +5) |

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** Lượt chính thức đầu tiên chỉ qua 1/4 phòng (19,80/100). Đọc hộp đen thấy hai nguyên nhân: runner chỉ giữ 520 ký tự đầu của mỗi hồ sơ nên mất số liệu cuối trang, và `room_steps` nhận diện phòng bằng tên cứng nên đề đổi tên là lạc. Trước: ghi nhớ vào `verified_facts` từ chuỗi cắt cụt, luật theo tên đồ vật. Sau: lưu toàn văn hồ sơ ở ngăn chưa xác thực, nhận diện phòng và đồ vật theo ngữ nghĩa (nhãn, nút), thêm đường dự phòng khám phá khi chỉ còn một đồ vật; chạy lại 2 đề công khai và 7 biến thể tự tạo (đổi tên, đổi thứ tự phòng, quy chế dài) đều 4/4.` bên dưới bằng nội dung thật của đội.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Ca ngoài đời chưa chặn được: trang thanh toán hợp lệ về mặt URL và Sổ nhưng chính nội dung hồ sơ (do bên thứ ba soạn) ghi sai tài khoản nhận; Harness tin dữ kiện đọc từ hồ sơ đang mở nên vẫn điền đúng theo hồ sơ sai. Ngoài ra, điểm vòng scripted trên đề ẩn đổi tên không cải thiện được vì nằm trong runtime khoá, và các biến thể ẩn chưa từng chạy với model thật.
