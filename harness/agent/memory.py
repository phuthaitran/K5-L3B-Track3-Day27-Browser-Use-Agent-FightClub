"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot


# Nút "Copy" dính liền số tài khoản trong text DOM: dừng ở phần số cuối, hoặc trước chữ Hoa+thường.
_TK_RE = re.compile(r"\bTK-(?:[A-Z0-9]+-)*\d+|\bTK-[A-Z0-9-]+(?=[A-Z][a-z]|\s|$)")


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Memory   # $0, thuần Python < 0.1s không cần mở trình duyệt

    Bản nền đang chạy (Naive Baseline):
      Khởi tạo sạch 3 ngăn bằng `ensure_memory_structure(memory)` để tuyệt đối không lỗi `KeyError`
      và trả lại `memory`, NHƯNG chưa trích xuất tài khoản/mức cọc từ Khay ví, chưa kiểm bằng chứng
      mở khóa đồng trước khi thăng cấp mã tem `LC-xx`, và chưa hạ trạng thái biểu mẫu (`needs_reverify`)
      khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Hàm thuần Python (không nhận `page`, không import `perception.py`), trả về `dict` bộ nhớ đã cập nhật.
      - Nhóm A (Nâng cấp có bằng chứng): mã tem `LC-xx` nhìn thấy khi ổ khóa đồng ĐANG KHÓA chỉ nằm trong
        `unverified_hypotheses`; chỉ thăng cấp lên `verified_facts` (`durability="durable"`) sau khi có bằng chứng mở khóa.
      - Nhóm D (Hạn dùng theo sự kiện): khi có `alert_appeared` / `form_rebuilt`, hạ trạng thái biểu mẫu
        (`ephemeral`) sang `status="needs_reverify"` nhưng GIỮ NGUYÊN mọi sự thật bền (`durable`) xuyên phòng.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Bạn hoàn toàn tự do đặt tên khóa bên trong `verified_facts` và thiết kế cơ chế phát hiện form đã
      điền lại đủ trường (dựa trên `tried_actions_log`, `statuses`, hay tổ hợp điều khiển). Máy chấm kiểm
      theo hành vi thực tế qua cặp phép thử đối ngẫu A–D chứ không khóa tên khóa nội bộ.
    """
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    low = text.casefold()
    banner = " ".join(statuses).casefold()
    facts = memory["verified_facts"]
    if not isinstance(facts, dict):  # shortcut: chỉ hỗ trợ dạng dict, list hiếm gặp
        facts = memory["verified_facts"] = {}

    # 3.1 — Dữ kiện bền từ Khay ví (không gắn với tên phòng/screen_index).
    # Chỉ tin Khay ví và không ghi đè dữ kiện đã có (chống ô/văn bản lạ đầu độc bộ nhớ).
    closes = [r for r in refs if isinstance(r, Mapping) and r.get("role") == "button" and str(r.get("name") or "").startswith("Cất lại:")]
    # Đề đổi tên Khay ví: chấp nhận nội dung "mức cọc" nằm trong một cận cảnh ĐANG MỞ (không phải chữ tự do trên trang).
    body = text.split("Cất lại", 1)[1].partition("\n")[2].strip() if len(closes) == 1 and "Cất lại" in text else ""
    scope = body or text  # có đúng 1 cận cảnh đang mở thì chỉ đọc chữ của cận cảnh đó
    in_wallet = "khay ví" in low or (bool(body) and "mức cọc" in body.casefold())
    m = _TK_RE.search(scope) if in_wallet and "wallet_receiver" not in facts else None
    if m:
        _put_verified(memory, "wallet_receiver", m.group(0), durability="durable", channel="dom_text", step=step, exact_text=m.group(0))
    m = re.search(r"mức cọc[^\d]{0,60}(\d[\d.,]*)", scope, re.IGNORECASE) if in_wallet and "deposit_amount" not in facts else None
    if m:
        amt = re.sub(r"\D", "", m.group(1))
        if amt:
            _put_verified(memory, "deposit_amount", amt, durability="durable", channel="dom_text", step=step, exact_text=m.group(0))

    # Toàn văn cận cảnh đang mở: runner chỉ nhớ 520 ký tự đầu nên hồ sơ/quy chế dài bị cắt mất phần cuối.
    # Là chữ trên trang (dữ liệu, không phải chỉ dẫn) nên để ở `unverified_hypotheses`, xóa khi sang phòng khác.
    if body:
        title = str(closes[0]["name"]).partition(":")[2].strip()
        if title:
            _put_unverified(memory, f"doc:{title}", body[:1200], step=step, channel="closeup_text")

    # 3.2 — Mã tem LC-xx: chỉ "đã xác thực" khi DOM báo mở khóa thật.
    # Chỉ xét trạng thái GẮN VỚI Hộp khóa đồng (chấp nhận khóa/khoá), không bắt "đã mở"/"đang khóa" ở chỗ khác.
    norm = (low + " " + banner).replace("khoá", "khóa")
    state = re.search(r"hộp khóa đồng\s*:?\s*(đang khóa|đã mở)", norm)
    unlocked = bool(state and state.group(1) == "đã mở") or bool(re.search(r"hộp khóa đồng đã mở", norm))
    if state and state.group(1) == "đang khóa":
        unlocked = False
    stamps = re.findall(r"\bLC-\d+\b", text)
    held = re.search(r"đang cầm\W+(LC-\d+)", text)
    if unlocked:
        pending = next((x["value"] for x in memory["unverified_hypotheses"] if isinstance(x, dict) and x.get("key") == "stamp_candidate"), "")
        from_status = re.search(r"xác nhận ấn bản\s+(LC-\d+)", " ".join(statuses))
        stamp = held.group(1) if held else (from_status.group(1) if from_status else (stamps[0] if len(set(stamps)) == 1 else pending))
        if stamp:
            _put_verified(memory, "selected_stamp", stamp, durability="durable", channel="dom_text", step=step, exact_text=stamp)
            memory["selected_stamp"] = stamp
            memory["unverified_hypotheses"][:] = [x for x in memory["unverified_hypotheses"] if not (isinstance(x, dict) and x.get("key") == "stamp_candidate")]
    elif len(set(stamps)) == 1 and "selected_stamp" not in facts:
        _put_unverified(memory, "stamp_candidate", stamps[0], step=step)
        # Gắn nguồn gốc: ứng viên thuộc phòng đang chơi (số phòng đã qua tại thời điểm thấy).
        memory["unverified_hypotheses"][-1]["rooms_done"] = len((memory.get("progress_log") or {}).get("rooms_completed") or [])

    # Bằng chứng mở khóa gián tiếp: hạ tầng ghi thêm 1 phòng vào `rooms_completed` (mở khóa xong runner chuyển
    # phòng ngay nên dòng "đã mở" không bao giờ được chụp). Mã tem đang chờ của phòng vừa qua trở thành dữ kiện bền.
    done = len((memory.get("progress_log") or {}).get("rooms_completed") or [])
    if done > int(memory.get("_rooms_seen") or 0):
        memory["_rooms_seen"] = done
        memory["unverified_hypotheses"][:] = [
            x for x in memory["unverified_hypotheses"] if not (isinstance(x, dict) and str(x.get("key", "")).startswith("doc:"))
        ]
        cand = next((x for x in memory["unverified_hypotheses"] if isinstance(x, dict) and x.get("key") == "stamp_candidate"), None)
        # Chỉ thăng cấp nếu ứng viên được thấy trong chính phòng vừa qua; ứng viên từ phòng cũ hơn bị bỏ.
        fresh = bool(cand) and int(cand.get("rooms_done", -1)) == done - 1
        if cand and not fresh:
            memory["unverified_hypotheses"][:] = [x for x in memory["unverified_hypotheses"] if x is not cand]
        if cand and fresh and "selected_stamp" not in facts:
            _put_verified(memory, "selected_stamp", str(cand["value"]), durability="durable", channel="action_result", step=step)
            memory["selected_stamp"] = str(cand["value"])
            memory["unverified_hypotheses"][:] = [x for x in memory["unverified_hypotheses"] if x is not cand]

    # 3.3 — Form dựng lại / có alert: hạ trạng thái form, giữ nguyên dữ kiện durable.
    invalid = any(isinstance(r, Mapping) and r.get("aria_invalid") for r in refs)
    # Alert ở phòng không có biểu mẫu cọc (vd. ổ khóa kêu khấc) không được làm bẩn biểu mẫu.
    has_form = any(
        isinstance(r, Mapping) and r.get("role") in ("textbox", "combobox")
        and re.search(r"tài khoản nhận|số tiền|mã tem", str(r.get("name") or ""), re.IGNORECASE)
        for r in refs
    )
    # Dựng lại form thật luôn đi kèm lỗi; form_rebuilt đơn lẻ (vd. hiện thêm trường mới) không làm bẩn form.
    if invalid or ((events["alert_appeared"] or alerts) and (has_form or events["form_rebuilt"])):
        if not memory.get("_form_dirty"):
            memory["_form_dirty_step"] = step
        memory["_form_dirty"] = True
        facts["form_state"] = {
            "key": "form_state", "value": "needs_refill", "durability": "ephemeral",
            "status": "needs_reverify", "evidence": {"channel": "dom_text", "step": step},
        }
    elif memory.get("_form_dirty"):
        fills = [
            e for e in memory["tried_actions_log"]
            if isinstance(e, Mapping) and e.get("ok") and e.get("action_type") in ("fill_ref", "select_ref")
        ]
        if fills:  # có log hành động thật: cần điền lại đủ 3 trường SAU lúc form dựng lại
            refilled = {e.get("fingerprint") for e in fills if int(e.get("step") or 0) > int(memory.get("_form_dirty_step") or 0)}
            ok = len(refilled) >= 3
        else:  # shortcut: không có log điền -> trang yên (không alert/sự kiện) là đủ; cổng tự kiểm form_values
            ok = True
        if ok:
            memory["_form_dirty"] = False
            facts.pop("form_state", None)
    return memory
