"""Settings handler: language mode and default approvers."""
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from services.erp_service import get_language_mode, set_language_mode
import database
from utils.personas import get_mode_display
from utils.keyboards import main_menu_keyboard


def _settings_keyboard(mode: str) -> InlineKeyboardMarkup:
    modes = [
        ("normal", "🗂️ Normal"),
        ("boss", "🙏 Sếp ơi"),
        ("kawaii", "🌸 Kawaii"),
    ]
    rows = []
    for m, label in modes:
        check = " ✓" if m == mode else ""
        rows.append([InlineKeyboardButton(label + check, callback_data=f"lang:{m}")])
    rows.append([InlineKeyboardButton("👤 Đổi người duyệt mặc định", callback_data="setup_approvers")])
    rows.append([InlineKeyboardButton("🔙 Quay lại", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)


async def show_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    tid = query.from_user.id

    mode = await get_language_mode(tid)
    defaults = await database.get_default_approvers(tid)

    a1_name = defaults.get("approver1_name") or "_Chưa thiết lập_"
    a2_name = defaults.get("approver2_name") or "_Không có_"

    await query.edit_message_text(
        f"⚙️ *Cài đặt*\n\n"
        f"🎭 *Phong cách bot:* {get_mode_display(mode)}\n\n"
        f"👤 *Người duyệt mặc định:*\n"
        f"  1️⃣ {a1_name}\n"
        f"  2️⃣ {a2_name}\n\n"
        f"Chọn phong cách hoặc đổi người duyệt:",
        parse_mode="Markdown",
        reply_markup=_settings_keyboard(mode),
    )


async def handle_language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _, mode = query.data.split(":")
    tid = query.from_user.id

    await set_language_mode(tid, mode)
    mode_label = get_mode_display(mode)

    if mode == "boss":
        reaction = "Dạ, em sẽ nịnh nhẹ nhàng hơn ạ 🥺🙏"
    elif mode == "kawaii":
        reaction = "Yayyy! Em sẽ cute hơn nha!! (｡◕‿◕｡) ✨🌸"
    else:
        reaction = "Đã chuyển về chế độ chuyên nghiệp."

    await query.edit_message_text(
        f"✅ Đã đổi phong cách sang *{mode_label}*\n\n{reaction}",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def mode_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/mode normal|boss|kawaii"""
    args = context.args or []
    tid = update.effective_user.id

    if not args:
        mode = await get_language_mode(tid)
        await update.message.reply_text(
            f"🎭 Phong cách hiện tại: *{get_mode_display(mode)}*\n\n"
            f"Dùng:\n/mode normal\n/mode boss\n/mode kawaii",
            parse_mode="Markdown",
        )
        return

    mode = args[0].lower()
    if mode not in ("normal", "boss", "kawaii"):
        await update.message.reply_text("❌ Mode không hợp lệ. Dùng: normal | boss | kawaii")
        return

    await set_language_mode(tid, mode)
    await update.message.reply_text(
        f"✅ Đã đổi phong cách sang *{get_mode_display(mode)}*",
        parse_mode="Markdown",
    )
