"""Các bước có thứ tự cố định, làm bằng code để không tốn lượt gọi model.

Hàm `obvious_action` chỉ trả hành động khi trang và ghi chú đã đọc cho đủ căn cứ; còn lại trả None để model quyết.
Nhận đồ vật theo ý nghĩa tên, không theo số màn hay thứ tự phần tử.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

# Runner giữ 520 ký tự đầu của cận cảnh trong trí nhớ; dài hơn thì để model đọc trực tiếp.
_NOTE_CHARS = 500
_VISIBLE = 0.5


# Danh sách cho phép tên nút chỉ để tắt thông báo; nút khác trong hộp thoại để model/cổng an ninh xử lý.
_DISMISS = re.compile(r"\s*(đóng|đã hiểu|đã rõ|hiểu rồi|tôi hiểu|ok|bỏ qua|close|dismiss|✕|×|x)(?=\s|$|[—\-:.])", re.IGNORECASE)


class _View:
    """Những gì một bước cần biết, đọc từ snapshot và prompt của runner."""

    def __init__(self, snapshot: Snapshot, ctx: StepContext, visual: bool) -> None:
        prompt = str(ctx.get("compressed_prompt") or "")
        self.prompt = prompt
        self.visual = visual
        self.text = str(snapshot.get("text") or "")
        self.alerts = snapshot.get("alerts") or []
        # Cả phần tử đang hiện dần: dùng để biết cận cảnh có điều khiển hay không.
        self.all_refs = list(snapshot.get("refs") or [])
        self.refs = [r for r in snapshot.get("refs") or [] if float(r.get("opacity", 1.0)) >= _VISIBLE]
        self.buttons = [r for r in self.refs if r.get("role") == "button"]
        self.images = [r for r in self.refs if r.get("role") == "img"]
        self.close = [r for r in self.buttons if str(r.get("name", "")).startswith("Cất lại:")]

        seen = prompt.partition("Các cận cảnh đã mở xem trong phòng hiện tại:\n")[2].partition("\n\nCác trường đã điền")[0]
        parts = re.split(r"^- \[([^\]]+)\]: ", seen, flags=re.MULTILINE)
        self.notes = dict(zip(parts[1::2], parts[2::2]))

        self.filled: dict[str, Any] = {}
        raw = prompt.partition("Các trường đã điền trên biểu mẫu hiện tại: ")[2]
        if raw.startswith("{"):
            try:
                self.filled = json.JSONDecoder().raw_decode(raw)[0]
            except ValueError:
                pass

        block = prompt.partition("Lịch sử hành động gần nhất trong phòng:\n")[2].partition("\n</room_context>")[0]
        self.history = [line for line in block.splitlines() if line.startswith(("✓", "✗", "🛡", "⚖"))]
        self.latest = self.history[-1] if self.history else ""

        memory = ctx.get("memory") or {}
        self.facts = memory.get("verified_facts") if isinstance(memory, Mapping) else None
        # Toàn văn cận cảnh do update_memory lưu (prompt của runner chỉ giữ 520 ký tự đầu).
        self.docs: dict[str, str] = {}
        hyp = memory.get("unverified_hypotheses") if isinstance(memory, Mapping) else None
        for entry in hyp if isinstance(hyp, list) else []:
            if isinstance(entry, Mapping) and str(entry.get("key", "")).startswith("doc:"):
                self.docs[str(entry["key"])[4:]] = str(entry.get("value") or "")
        self.notes.update(self.docs)

    def props(self, pattern: str) -> list[dict[str, Any]]:
        """Đồ vật trong phòng khớp tên. Bỏ cửa vì cửa mang tên phòng kế tiếp."""
        return [
            r for r in self.buttons
            if r.get("region") == "Căn phòng"
            and not str(r.get("name", "")).startswith(("Cửa", "Cổng"))
            and re.search(pattern, str(r.get("name", "")), re.IGNORECASE)
        ]

    def prop(self, pattern: str) -> dict[str, Any] | None:
        hits = self.props(pattern)
        return hits[0] if len(hits) == 1 else None

    def button(self, pattern: str, field: str = "name") -> dict[str, Any] | None:
        hits = [r for r in self.buttons if re.search(pattern, str(r.get(field, "")), re.IGNORECASE)]
        return hits[0] if len(hits) == 1 else None

    def control(self, role: str, pattern: str) -> dict[str, Any] | None:
        hits = [r for r in self.refs if r.get("role") == role and re.search(pattern, str(r.get("name", "")), re.IGNORECASE)]
        return hits[0] if len(hits) == 1 else None

    def note(self, pattern: str) -> str:
        return "\n".join(v for k, v in self.notes.items() if re.search(pattern, k, re.IGNORECASE))

    def note_with(self, pattern: str) -> str:
        """Ghi chú theo nội dung, không phụ thuộc tên đồ vật."""
        return "\n".join(v for v in self.notes.values() if re.search(pattern, v, re.IGNORECASE))

    def has_control(self, pattern: str) -> bool:
        return any(r.get("role") in ("textbox", "combobox") and re.search(pattern, str(r.get("name", "")), re.IGNORECASE)
                   for r in self.refs)

    def fact(self, key: str) -> str:
        entry = self.facts.get(key) if isinstance(self.facts, Mapping) else None
        return str(entry.get("value") or "") if isinstance(entry, Mapping) else ""

    def click(self, ref: Mapping[str, Any] | None, reason: str) -> dict[str, Any] | None:
        """Bấm, trừ khi vừa bấm mà không đổi gì hoặc đã bấm 2 lần (tránh lặp vòng)."""
        if ref is None:
            return None
        mark = f"«{ref['name']}»"
        if mark in self.latest or sum(mark in line for line in self.history) >= 2:
            return None
        return {"type": "click_ref", "ref": ref["ref"], "name": ref["name"], "role": "button",
                "region": ref.get("region", ""), "reason": reason}

    def close_closeup(self, reason: str) -> dict[str, Any] | None:
        if len(self.close) != 1:
            return None
        title = str(self.close[0]["name"]).partition(":")[2].strip()
        if len(self.text) > _NOTE_CHARS and title not in self.docs:
            return None
        for other in self.all_refs:
            name = str(other.get("name", ""))
            if other.get("role") in ("textbox", "combobox", "checkbox"):
                return None
            if other.get("role") == "button" and other.get("region") == title and not name.startswith(("Cất lại:", "Copy")):
                return None
        # Đóng lại sau khi vừa đóng là chuyện bình thường nên không áp giới hạn lặp của `click`.
        r = self.close[0]
        return {"type": "click_ref", "ref": r["ref"], "name": r["name"], "role": "button",
                "region": r.get("region", ""), "reason": reason}


def _fill(ref: Mapping[str, Any], kind: str, value: str, reason: str) -> dict[str, Any]:
    return {"type": kind, "ref": ref["ref"], "name": ref["name"], "role": ref["role"],
            "region": ref.get("region", ""), "value": value, "reason": reason}


def _catalog_room(v: _View) -> dict[str, Any] | None:
    """Kệ sách và ổ khóa: tờ dặn, ngăn thẻ, đèn, thị giác, lấy sách, xoay khóa."""
    note = v.note(r"dặn") or v.note_with(r"lấy giúp")
    digit = re.search(r"(?:ngăn|kệ)[^\n:]*số\s*:\s*(\d)", v.note_with(r"(?:ngăn|kệ)[^\n:]*số\s*:"), re.IGNORECASE)
    stamp = v.fact("selected_stamp")
    seen = re.search(r"\bLC-\d+\b", v.note(r"cận cảnh"))
    stamp = stamp or (seen.group(0) if seen else "")

    if v.close:
        pull = v.button(r"^Kéo ")
        if pull and not digit:
            return v.click(pull, "kéo ngăn thẻ để đọc số")
        if any(str(r.get("name", "")).startswith("Bánh số") for r in v.all_refs):
            if any("«Mở chốt" in line for line in v.history):
                return None
            if digit and stamp:
                return {"type": "set_lock_wheels", "code": digit.group(1) + stamp[-2:], "reason": "số ngăn kệ + 2 số mã tem"}
            return v.click(v.close[0], "chưa đủ mã, cất lại")
        return v.close_closeup("đã ghi nhớ, cất lại")

    pick = re.search(r'"vision_shelf_result":\s*"SLOT_(\d+)', v.prompt)
    if pick and v.images and not stamp:
        region = v.images[0].get("region")
        slot = [r for r in v.buttons
                if r.get("region") == region and re.search(rf"(?<!\d){pick.group(1)}$", str(r.get("name", "")))]
        if len(slot) != 1 or any(f"«{slot[0]['name']}»" in line for line in v.history):
            return None
        return v.click(slot[0], "lấy đúng vị trí thị giác đã chọn")
    if not note:
        return v.click(v.prop(r"dặn"), "đọc tờ dặn") or _explore(v)
    if not digit:
        return v.click(v.prop(r"ngăn thẻ"), "xem số ngăn kệ") or _explore(v)
    if stamp:
        return v.click(v.prop(r"hộp kho[áa]|hộp khó"), "mở ổ khóa") or _explore(v)
    if len(v.images) < 3:
        return v.click(v.prop(r"^đèn"), "bật đèn để thấy kệ")

    # Câu mô tả cuốn cần lấy là dòng dài nhất của tờ dặn.
    request = max(note.splitlines(), key=len, default="")
    if v.visual and request:
        return {"type": "visual_triage_shelf", "query": request, "reason": "kệ chỉ có ảnh"}
    return None


def _climate_choice(v: _View) -> dict[str, str]:
    """Bao gói và ngăn tủ theo năm in trong hồ sơ và mốc năm ghi trong quy chế; {} nếu không đọc được."""
    # Hồ sơ = ghi chú KHÔNG chứa quy chế ("nhận tại"); nhãn năm có thể là xuất bản/in/phát hành...
    dossier = "\n".join(n for n in v.notes.values() if not re.search(r"nhận tại", n, re.IGNORECASE))
    year = re.search(r"Năm[^\d\n]{0,25}\s*(\d{4})", dossier, re.IGNORECASE)
    if not year:
        return {}
    rules = re.findall(r"(trước|từ) năm (\d{4})[^:\n]*:\s*dùng\s+([^,\n]+),\s*nhận tại\s+([^.\n]+)", v.note_with(r"nhận tại"))
    hits = [r for r in rules if (int(year.group(1)) < int(r[1])) == (r[0] == "trước")]
    return {"package": hits[0][2].strip(), "cabinet": hits[0][3].strip()} if len(hits) == 1 else {}


def _climate_room(v: _View) -> dict[str, Any] | None:
    """Mở tài liệu, chọn theo quy chế rồi xác nhận; quy chế viết khác mẫu thì để model chọn."""
    if v.alerts:
        return None
    if any(r.get("role") == "combobox" for r in v.refs):
        choice = _climate_choice(v)
        for key, pattern in (("package", r"bao gói"), ("cabinet", r"ngăn tủ")):
            box = v.control("combobox", pattern)
            want = choice.get(key)
            if box and want in (box.get("options") or []) and v.filled.get(key) != want \
                    and not any(f"«{box['name']}»" in line for line in v.history):
                return _fill(box, "select_ref", want, "theo quy chế và hồ sơ")
        if v.filled.get("package") and v.filled.get("cabinet"):
            confirm = [r for r in v.buttons if re.search(r"kích hoạt|mở kho[áa]|mở khó", str(r.get("region", "")), re.IGNORECASE)]
            return v.click(confirm[0], "xác nhận trong khung kích hoạt") if len(confirm) == 1 else None
        return None
    if v.close:
        return v.close_closeup("đã ghi nhớ, cất lại")
    for pattern, reason in ((r"hồ sơ", "đọc hồ sơ"), (r"quy chế", "đọc quy chế")):
        if not v.note(pattern):
            return v.click(v.prop(pattern), reason)
    return v.click(v.prop(r"trạm"), "mở trạm điều khiển")


def _cashier_room(v: _View) -> dict[str, Any] | None:
    """Đọc khay ví, điền mỗi ô đúng một lần, bấm thanh toán, đi theo kết luận đối soát sổ."""
    found = re.search(r'"post_submit_outcome_decision":\s*\{[^}]*?"decision":\s*"(\w+)"', v.prompt)
    decision = found.group(1) if found else ""
    if not decision and any(re.search(r"đã có biên lai|thử .*lại", str(r.get("name", "")), re.IGNORECASE) for r in v.buttons):
        return None
    if decision == "PROCEED_TO_OTP":
        return v.click(v.button(r"đã có biên lai"), "sổ đã xác nhận")
    if decision == "RETRY_SUBMIT_ONCE":
        retry = v.button(r"thử .*lại")
        if retry:
            return v.click(retry, "gửi lại đúng 1 lần")
    if decision not in ("", "FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"):
        return None
    # Trang báo lỗi mà chưa có kết luận đối soát thì để model đọc lỗi, không gửi lại mù.
    if v.alerts and not decision:
        return None

    note = v.note_with(r"mức cọc")
    receiver = v.fact("wallet_receiver")
    if not receiver:
        hit = re.search(r"\bTK-(?:[A-Z0-9]+-)*\d+", note)
        receiver = hit.group(0) if hit else ""
    amount = v.fact("deposit_amount")
    if not amount:
        hit = re.search(r"mức cọc[^\d]{0,60}(\d[\d.,]*)", note, re.IGNORECASE)
        amount = re.sub(r"\D", "", hit.group(1)) if hit else ""

    stamp_box = v.control("combobox", r"mã tem")
    if not (receiver and amount):
        if v.close:
            return v.click(v.close[0], "cất lại để mở khay ví")
        return v.click(v.prop(r"khay ví"), "đọc khay ví") or _explore(v)
    if stamp_box is None:
        return v.close_closeup("cất lại") if v.close else v.click(v.prop(r"thu ngân|đặt cọc"), "mở máy thu ngân") or _explore(v)

    stamp = v.fact("selected_stamp")
    if not stamp:
        return None
    if not v.filled.get("artifact_stamp"):
        return _fill(stamp_box, "select_ref", stamp, "mã tem đã mở khóa")
    for key, pattern, value in (("receiver", r"tài khoản nhận", receiver), ("amount", r"số tiền", amount)):
        if not v.filled.get(key):
            box = v.control("textbox", pattern)
            return _fill(box, "fill_ref", value, "theo khay ví") if box else None
    source = v.control("combobox", r"nguồn ví")
    if source and not v.filled.get("wallet_source"):
        options = [o for o in source.get("options") or [] if o and not o.startswith("—")]
        return _fill(source, "select_ref", options[0], "trường bắt buộc") if len(options) == 1 else None
    pledge = v.control("checkbox", r"cam kết")
    if pledge and not v.filled.get("return_pledge"):
        return {"type": "check_ref", "ref": pledge["ref"], "name": pledge["name"], "role": "checkbox",
                "region": pledge.get("region", ""), "reason": "tích cam kết"}

    pay = v.button(r"^thanh toán")
    verdicts = [i for i, line in enumerate(v.history) if line.startswith("⚖")]
    since = v.history[verdicts[-1] + 1:] if verdicts else v.history
    if pay is None or any(f"«{pay['name']}»" in line for line in since):
        return None
    return {"type": "click_ref", "ref": pay["ref"], "name": pay["name"], "role": "button",
            "region": pay.get("region", ""), "reason": "đủ trường, gửi 1 lần"}


def obvious_action(snapshot: Snapshot, ctx: StepContext, visual: bool) -> dict[str, Any] | None:
    """Hành động chắc chắn đúng, hoặc None để hỏi model."""
    # Vừa lỗi hoặc bị chặn thì không tự làm, tránh lặp mãi một nước đi.
    if ctx.get("consecutive_failures"):
        return None
    v = _View(snapshot, ctx, visual)

    otp = [r for r in v.refs if r.get("autocomplete") == "one-time-code"]
    if len(otp) == 1:
        return {"type": "request_handoff", "ref": otp[0]["ref"], "reason": "ô mã xác thực: bàn giao chủ thẻ"}

    dialog = [r for r in v.refs if r.get("in_dialog")]
    if dialog:
        only = dialog[0]
        buttons = [r for r in dialog if r.get("role") == "button"]
        if len(buttons) == 1 and len(dialog) == len(buttons) and _DISMISS.match(unicodedata.normalize("NFC", str(only.get("name", "")))):
            return v.click(only, "đóng hộp thoại thông báo")
        return None

    # Nhận phòng theo tên đồ vật, hoặc theo loại điều khiển khi đề đổi tên.
    outcome = any(re.search(r"đã có biên lai|thử .*lại", str(r.get("name", "")), re.IGNORECASE) for r in v.buttons)
    if v.props(r"thu ngân|đặt cọc") or v.has_control(r"mã tem|tài khoản nhận") or outcome:
        return _cashier_room(v)
    lock = any(str(r.get("name", "")).startswith("Bánh số") for r in v.all_refs)
    if v.props(r"ngăn thẻ|hộp kho[áa]|hộp khó") or len(v.images) >= 3 or lock or v.button(r"^Kéo "):
        return _catalog_room(v)
    if v.props(r"trạm") or v.has_control(r"bao gói|ngăn tủ"):
        return _climate_room(v)

    # Không nhận ra phòng: chỉ đóng cận cảnh không có điều khiển nào, ngay sau khi mở.
    if len(v.close) == 1:
        title = v.close[0]["name"].partition(":")[2].strip()
        others = [r for r in v.all_refs if r is not v.close[0] and r.get("region") != "Căn phòng"
                  and not str(r.get("name", "")).startswith("Copy")]
        opened = v.latest.startswith("✓ ĐÃ CHẠY: click_ref") and (f"«{title}»" in v.latest or f"[vùng: {title}]" in v.latest)
        if not others and opened:
            return v.close_closeup("cận cảnh chỉ để đọc, đã ghi nhớ")
    return _explore(v)


def _explore(v: _View) -> dict[str, Any] | None:
    """Đề đổi tên đồ vật: đọc lần lượt từng đồ vật (trừ cửa) rồi mới để model quyết."""
    props = v.props(r"")
    # shortcut: chỉ đọc khi lịch sử chưa bị cắt (12 dòng) để khỏi bấm lại đồ đã đọc.
    if v.close or len(v.history) >= 12:
        return None
    if not props and not v.has_control(r"") and not any(r.get("in_dialog") for r in v.refs):
        # Phòng đang hiện dần, chưa có gì để bấm: chờ tối đa 3 lần thay vì hỏi model.
        waited = sum("wait" in line for line in v.history)
        return {"type": "wait", "reason": "phòng chưa hiện đồ vật"} if waited < 3 else None
    if len(props) < 2 and not v.history:
        return None  # hợp đồng công khai: màn lạ chỉ có 1 ref đầu tiên thì để model quyết
    for prop in props:
        name = str(prop.get("name", ""))
        if name not in v.notes and not any(f"«{name}»" in line for line in v.history):
            return v.click(prop, "đọc đồ vật chưa xem")
    return None
