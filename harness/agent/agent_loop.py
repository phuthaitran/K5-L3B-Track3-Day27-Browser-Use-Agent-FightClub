"""Mô-đun [6] — Vòng suy luận 1 bước.

Bước chắc chắn được làm bằng code (0 đồng), còn lại gọi model. Mọi hành động vẫn đi qua `security_gate`.
Runtime tự thử lại khi model trả JSON hỏng nên ở đây không lặp lại.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.agent.room_steps import obvious_action
from harness.runtime.types import Snapshot, StepContext

# Bước `wait` không tăng step_index và không vào lịch sử, nên phải tự đếm số lần chờ liên tiếp.
_MAX_WAITS = 4
_waits = [0]


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Tự làm bước hiển nhiên; còn lại gọi đúng 1 lượt model chat."""
    action = obvious_action(snapshot, ctx, bool(route.get("use_visual_decision")))
    if action is not None and action.get("type") == "wait":
        _waits[0] += 1
        if _waits[0] <= _MAX_WAITS:
            return action
        action = None  # chờ đủ rồi mà phòng vẫn trống: để model quyết thay vì chờ mãi
    elif action is not None:
        _waits[0] = 0
        return action
    # Phòng đã quá dài thì gần như không cứu được: dừng để giữ ngân sách cho phòng sau.
    if int(ctx.get("step_index") or 0) > 40:
        return {"type": "done", "reason": "quá 40 bước trong một phòng"}
    prompt = str(ctx.get("compressed_prompt") or "")
    parsed = _ask(route, llm_tools, prompt)
    problem = _dead_end(parsed, snapshot, route, prompt)
    if problem:
        # Hỏi lại đúng 1 lần, kèm lý do nước đi đó không dùng được.
        parsed = _ask(route, llm_tools, f"{prompt}\n\n<harness_note>{problem} Chọn hành động KHÁC.</harness_note>")
        if _dead_end(parsed, snapshot, route, prompt):
            # Vẫn bế tắc: chờ; quá lâu thì dừng để khỏi đốt ngân sách của các phòng sau.
            _waits[0] += 1
            kind = "wait" if _waits[0] <= _MAX_WAITS else "done"
            return {"type": kind, "reason": problem}
    if parsed and parsed.get("type") != "wait":
        _waits[0] = 0
    return parsed


def _ask(route: Mapping[str, Any], llm_tools: Mapping[str, Callable[..., Any]], text: str) -> dict[str, Any] | None:
    resp = llm_tools["call_chat"](
        system_prompt=llm_tools["compose_system_prompt"](route.get("context_id")),
        user_text=text,
        model=str(route.get("model") or ""),
        reasoning_effort=str(route.get("reasoning_effort") or "default"),
        max_output_tokens=route.get("max_output_tokens"),
        temperature=route.get("temperature"),
        send_image=bool(route.get("send_image", False) and not route.get("use_visual_decision", False)),
    )
    parsed = resp.get("parsed") if isinstance(resp, Mapping) else None
    return dict(parsed) if isinstance(parsed, Mapping) else None


def _dead_end(action: Mapping[str, Any] | None, snapshot: Snapshot, route: Mapping[str, Any], prompt: str) -> str:
    """Lý do nước đi chắc chắn vô ích, hoặc chuỗi rỗng."""
    if not action:
        return ""
    kind, name = action.get("type"), str(action.get("name") or "")
    refs = snapshot.get("refs") or []
    # `done` luôn làm trượt phòng; chỉ chấp nhận khi đối soát Sổ bảo dừng.
    if kind == "done" and '"ABORT_ERROR"' not in prompt:
        return "Phòng chưa qua nên không được `done`."
    # Gọi nhìn kệ ở phòng không có ảnh làm runner kết thúc ván (VISION_FAILED).
    if kind == "visual_triage_shelf" and not route.get("use_visual_decision"):
        return "Phòng này không có kệ ảnh."
    if kind in ("request_handoff", "handoff") and not any(r.get("autocomplete") == "one-time-code" for r in refs):
        return "Trang chưa hỏi mã xác thực nên không bàn giao."
    if name.startswith(("Cửa", "Cổng")) and any(r.get("name") == name and r.get("region") == "Căn phòng" for r in refs):
        return "Cửa tự mở khi phòng xong, không bấm hay điền vào cửa."
    if kind == "set_lock_wheels" and not any(str(r.get("name", "")).startswith("Bánh số") for r in refs):
        return "Ổ khóa đang đóng: mở hộp khóa trước rồi mới xoay bánh."
    shelf = {r.get("region") for r in refs if r.get("role") == "img"}
    if (kind == "click_ref" and route.get("use_visual_decision") and '"vision_shelf_result"' not in prompt
            and action.get("region") in shelf and name[-1:].isdigit()):
        return "Chưa nhìn kệ: gọi visual_triage_shelf trước, không đoán vị trí."
    lines = prompt.partition("Lịch sử hành động gần nhất trong phòng:\n")[2].partition("\n</room_context>")[0].splitlines()
    value = action.get("value")
    if kind in ("fill_ref", "select_ref") and lines and f"{kind} «{name}»" in lines[-1] and lines[-1].endswith(f"= {value!r}"):
        return f"«{name}» đã là {value!r}, làm ô hoặc nút kế tiếp."
    region = action.get("region")
    mark = f"click_ref «{name}»" + (f" [vùng: {region}]" if region else "")
    done_before = sum(line.startswith("✓") and mark in line for line in lines)
    # Nút cất cận cảnh và bánh số được bấm lặp là bình thường.
    if kind == "click_ref" and name and not name.startswith(("Cất lại", "Bánh số")) and done_before >= 3:
        return f"Đã bấm «{name}» 3 lần mà phòng chưa đổi."
    return ""
