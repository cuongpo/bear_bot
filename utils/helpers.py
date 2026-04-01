"""Utility helpers: date parsing, form summary formatting, etc."""
import re
from datetime import date, timedelta

# Vietnamese weekday names → Python weekday (Mon=0 … Sun=6)
_VN_WEEKDAYS = {
    "thứ 2": 0, "thứ hai": 0, "t2": 0,
    "thứ 3": 1, "thứ ba": 1, "t3": 1,
    "thứ 4": 2, "thứ tư": 2, "t4": 2,
    "thứ 5": 3, "thứ năm": 3, "t5": 3,
    "thứ 6": 4, "thứ sáu": 4, "t6": 4,
    "thứ 7": 5, "thứ bảy": 5, "t7": 5,
    "chủ nhật": 6, "cn": 6,
}


def _parse_weekday(text: str) -> str | None:
    """Parse 'thứ X [tuần này/tới/sau]' → YYYY-MM-DD."""
    today = date.today()
    today_wd = today.weekday()  # Mon=0

    for name, target_wd in _VN_WEEKDAYS.items():
        if not text.startswith(name):
            continue
        suffix = text[len(name):].strip()
        next_week = suffix in ("tuần tới", "tuần sau", "tuan toi", "tuan sau")
        # "tuần này" or no suffix → nearest occurrence this week (or today/future)
        if next_week:
            # always land in next calendar week
            days_ahead = 7 + (target_wd - today_wd) % 7
        else:
            # this week (or today); if already passed, still return that day this week
            days_ahead = (target_wd - today_wd) % 7
        return (today + timedelta(days=days_ahead)).isoformat()

    return None


def parse_date(text: str) -> str | None:
    """Parse a Vietnamese-style date input to YYYY-MM-DD. Returns None if unparseable."""
    text = text.strip().lower()

    today = date.today()
    if text in ("hôm nay", "today"):
        return today.isoformat()
    if text in ("ngày mai", "mai", "tomorrow"):
        return (today + timedelta(days=1)).isoformat()
    if text in ("hôm qua", "yesterday"):
        return (today - timedelta(days=1)).isoformat()

    # weekday expressions: "thứ 6", "thứ 6 tuần này", "thứ 6 tuần tới", ...
    wd = _parse_weekday(text)
    if wd:
        return wd

    # dd/mm/yyyy or dd-mm-yyyy
    m = re.match(r"^(\d{1,2})[/\-\.](\d{1,2})[/\-\.](\d{4})$", text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    # dd/mm (assume current year)
    m = re.match(r"^(\d{1,2})[/\-\.](\d{1,2})$", text)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        try:
            return date(today.year, mo, d).isoformat()
        except ValueError:
            return None

    return None


def parse_time(text: str) -> str | None:
    """Parse HH:MM time string."""
    text = text.strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h < 24 and 0 <= mi < 60:
            return f"{h:02d}:{mi:02d}"
    # handle "18h", "18h30"
    m = re.match(r"^(\d{1,2})h(\d{0,2})$", text.lower())
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or "0")
        if 0 <= h < 24 and 0 <= mi < 60:
            return f"{h:02d}:{mi:02d}"
    return None


def format_date_vn(iso_date: str) -> str:
    """Convert YYYY-MM-DD to dd/mm/yyyy."""
    try:
        d = date.fromisoformat(iso_date)
        return d.strftime("%d/%m/%Y")
    except Exception:
        return iso_date


def format_request_summary(form_type: str, form_data: dict, submitter_name: str) -> str:
    from utils.form_definitions import FORMS

    form_def = FORMS.get(form_type, {})
    title = form_def.get("title", form_type)
    lines = [f"*{title}*", f"👤 Người nộp: {submitter_name}", ""]

    for field in form_def.get("fields", []):
        key = field["key"]
        label = field["label"]
        value = form_data.get(key)
        if value and value != "-":
            # pretty-print dates
            if field["type"] == "date":
                value = format_date_vn(value)
            lines.append(f"• *{label}:* {value}")

    return "\n".join(lines)


def format_vnd(amount: int) -> str:
    return f"{amount:,}đ".replace(",", ".")
