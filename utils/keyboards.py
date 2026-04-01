"""Inline keyboard builders for Telegram bot."""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📝 Tạo đơn", callback_data="menu_create"),
            InlineKeyboardButton("✅ Duyệt đơn", callback_data="menu_approve"),
        ],
        [
            InlineKeyboardButton("🏆 Leaderboard", callback_data="menu_leaderboard"),
            InlineKeyboardButton("⚙️ Cài đặt", callback_data="menu_settings"),
        ],
    ])


def form_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏖️ Nghỉ phép", callback_data="form_leave")],
        [InlineKeyboardButton("⏰ Làm thêm giờ (OT)", callback_data="form_overtime")],
        [InlineKeyboardButton("🕐 Điều chỉnh Check-in/out", callback_data="form_checkin")],
        [InlineKeyboardButton("✈️ Công tác", callback_data="form_business_trip")],
        [InlineKeyboardButton("👋 Nghỉ việc (Offboarding)", callback_data="form_offboarding")],
        [InlineKeyboardButton("🔙 Quay lại", callback_data="menu_back")],
    ])


def choices_keyboard(choices: list[str], prefix: str = "choice") -> InlineKeyboardMarkup:
    """Build a keyboard from a list of string choices (max 2 per row).
    Uses index as callback_data to stay within Telegram's 64-byte limit.
    The caller must store the choices list so it can resolve the index back to a value.
    """
    rows = []
    for i in range(0, len(choices), 2):
        row = [
            InlineKeyboardButton(c, callback_data=f"{prefix}:{idx}")
            for idx, c in enumerate(choices[i:i+2], start=i)
        ]
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def approver_keyboard(employees: list[dict], optional: bool = False) -> InlineKeyboardMarkup:
    rows = []
    for emp in employees:
        rows.append([
            InlineKeyboardButton(
                f"{emp['name']} ({emp['department']})",
                callback_data=f"approver:{emp['id']}",
            )
        ])
    if optional:
        rows.append([InlineKeyboardButton("⏭️ Bỏ qua", callback_data="approver:skip")])
    return InlineKeyboardMarkup(rows)


def confirm_keyboard(show_image_btn: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("✅ Xác nhận gửi đơn", callback_data="confirm:yes"),
            InlineKeyboardButton("❌ Hủy", callback_data="confirm:cancel"),
        ],
    ]
    if show_image_btn:
        rows.insert(0, [
            InlineKeyboardButton("🎨 Tạo ảnh AI minh hoạ", callback_data="confirm:gen_image"),
        ])
    return InlineKeyboardMarkup(rows)


def approval_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Duyệt", callback_data=f"approve:{request_id}"),
            InlineKeyboardButton("❌ Từ chối", callback_data=f"reject:{request_id}"),
        ]
    ])


def language_mode_keyboard(current_mode: str) -> InlineKeyboardMarkup:
    modes = [
        ("normal", "🗂️ Normal"),
        ("boss", "🙏 Sếp ơi"),
        ("kawaii", "🌸 Kawaii"),
    ]
    rows = []
    for mode, label in modes:
        check = " ✓" if mode == current_mode else ""
        rows.append([InlineKeyboardButton(label + check, callback_data=f"lang:{mode}")])
    rows.append([InlineKeyboardButton("👤 Đổi người duyệt mặc định", callback_data="setup_approvers")])
    rows.append([InlineKeyboardButton("🔙 Quay lại", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)


def leaderboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("😴 Đi muộn", callback_data="lb:late"),
            InlineKeyboardButton("⏰ Đúng giờ", callback_data="lb:perfect"),
            InlineKeyboardButton("💸 Bị phạt", callback_data="lb:fine"),
        ],
        [InlineKeyboardButton("🔙 Quay lại", callback_data="menu_back")],
    ])


def regen_image_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎲 Tạo lại ảnh", callback_data="confirm:regen_image"),
            InlineKeyboardButton("✅ Xác nhận gửi đơn", callback_data="confirm:yes"),
        ],
        [InlineKeyboardButton("❌ Hủy", callback_data="confirm:cancel")],
    ])
