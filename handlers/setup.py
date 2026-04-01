"""Approver setup: configure default Approver 1 & 2 after first login or via Settings."""
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import database
from erp_client import ERPClient
from utils.keyboards import main_menu_keyboard

logger = logging.getLogger(__name__)


def _approver_name(a: dict) -> str:
    return (
        a.get("fullName")
        or f"{a.get('firstName', '')} {a.get('lastName', '')}".strip()
        or a.get("email", str(a.get("id", "?")))
    )


def _approver_keyboard(approvers: list, prefix: str, exclude_id: str = "") -> InlineKeyboardMarkup:
    rows = []
    for a in approvers:
        if str(a.get("id", "")) == exclude_id:
            continue
        name = _approver_name(a)
        rows.append([InlineKeyboardButton(name, callback_data=f"{prefix}:{a['id']}")])
    if prefix == "setup_a2":
        rows.append([InlineKeyboardButton("⏭️ Bỏ qua (không có Approver 2)", callback_data=f"{prefix}:skip")])
    return InlineKeyboardMarkup(rows)


async def start_setup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Entry point — fetch real ERP approvers and ask for Approver 1."""
    chat_id = update.effective_chat.id

    client = ERPClient(chat_id)
    try:
        approvers = await client.get_potential_approvers()
    except Exception as e:
        logger.warning("Could not fetch ERP approvers: %s", e)
        approvers = []

    if not approvers:
        text = "⚠️ Không thể tải danh sách người duyệt từ ERP. Vui lòng thử lại sau.\n/setup để thử lại."
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(text)
        else:
            await update.message.reply_text(text)
        return

    context.user_data["in_setup"] = True
    context.user_data["setup_approvers_cache"] = approvers

    text = (
        "⚙️ *Thiết lập người duyệt mặc định*\n\n"
        "Chọn *Người duyệt 1* (bắt buộc):\n"
        "_Bạn có thể thay đổi bất cứ lúc nào qua ⚙️ Cài đặt._"
    )

    markup = _approver_keyboard(approvers, "setup_a1")

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
    else:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)


async def handle_setup_a1(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Approver 1 selected — ask for Approver 2."""
    query = update.callback_query
    await query.answer()

    approver_id = query.data.split(":", 1)[1]
    approvers = context.user_data.get("setup_approvers_cache", [])

    approver = next((a for a in approvers if str(a.get("id")) == approver_id), None)
    name = _approver_name(approver) if approver else approver_id

    context.user_data["setup_a1_id"] = approver_id
    context.user_data["setup_a1_name"] = name

    markup = _approver_keyboard(approvers, "setup_a2", exclude_id=approver_id)

    await query.edit_message_text(
        f"✅ Người duyệt 1: *{name}*\n\n"
        f"👤 *Chọn Người duyệt 2 (tùy chọn):*",
        parse_mode="Markdown",
        reply_markup=markup,
    )


async def handle_setup_a2(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Approver 2 selected (or skipped) — save and continue."""
    query = update.callback_query
    await query.answer()

    raw = query.data.split(":", 1)[1]
    chat_id = query.from_user.id

    a1_id = context.user_data.get("setup_a1_id", "")
    a1_name = context.user_data.get("setup_a1_name", "")

    if raw == "skip":
        a2_id, a2_name = "", ""
    else:
        approvers = context.user_data.get("setup_approvers_cache", [])
        approver = next((a for a in approvers if str(a.get("id")) == raw), None)
        a2_id = raw
        a2_name = _approver_name(approver) if approver else raw

    await database.save_default_approvers(chat_id, a1_id, a1_name, a2_id, a2_name)

    context.user_data.pop("in_setup", None)
    context.user_data.pop("setup_a1_id", None)
    context.user_data.pop("setup_a1_name", None)
    context.user_data.pop("setup_approvers_cache", None)

    a2_line = f"👤 Người duyệt 2: *{a2_name}*" if a2_name else "👤 Người duyệt 2: _(không có)_"

    await query.edit_message_text(
        f"✅ *Thiết lập hoàn tất!*\n\n"
        f"👤 Người duyệt 1: *{a1_name}*\n"
        f"{a2_line}\n\n"
        f"Bạn có thể thay đổi bất cứ lúc nào qua ⚙️ Cài đặt.\n\n"
        f"Giờ hãy bắt đầu nào! 🚀",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )
