"""Mô-đun [4] — Định tuyến model, chọn khối `SKILL.md` và bật thị giác kệ ảnh.

Luôn dùng model chat rẻ nhất, không nâng bậc: ưu tiên chi phí thấp.
"""
from __future__ import annotations

import re

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

# Khối SKILL.md nhận theo tên đồ vật trong phòng, không theo số màn.
_ROOM_SIGNS = {
    "tien_sanh": r"kiểm thẻ",
    "muc_luc": r"hộp khoá|hộp khóa|ngăn thẻ|tờ dặn|^đèn ",
    "khi_ap": r"khí áp|quy chế|hồ sơ",
    "thu_ngan": r"thu ngân|khay ví|sổ giao dịch",
}


def _context_id(refs: list) -> str | None:
    """Trả None (nạp cả SKILL.md) khi không nhận ra phòng hoặc khớp hơn một phòng."""
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return "thu_ngan"
    # Nút cửa mang tên phòng KẾ TIẾP nên phải bỏ qua.
    names = [
        str(r.get("name", ""))
        for r in refs
        if r.get("region") == "Căn phòng" and not str(r.get("name", "")).startswith(("Cửa", "Cổng"))
    ]
    hits = [ctx for ctx, pat in _ROOM_SIGNS.items() if any(re.search(pat, n, re.IGNORECASE) for n in names)]
    return hits[0] if len(hits) == 1 else None


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Model rẻ nhất, suy luận mức thấp (chỉ gọi khi code không tự làm được); chỉ bật `gemini-decision-1` khi có kệ nhiều ảnh."""
    refs = snapshot.get("refs") or []
    shelf = sum(1 for r in refs if r.get("role") == "img") >= 3
    return {
        "model": cheapest_chat_model(),
        "reasoning_effort": "none",
        "max_output_tokens": None,
        "temperature": 0,
        "send_image": False,
        "use_visual_decision": shelf,
        "context_id": _context_id(refs),
        "subgoal": "",
        "reason": "model rẻ nhất" + (", kệ ảnh bật thị giác" if shelf else ""),
    }
