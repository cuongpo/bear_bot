"""Account linking: connect Telegram ID to mock ERP employee."""
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from services.erp_service import (
    get_all_employees,
    get_user,
    link_user,
    log_action,
)


async def link_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_user(update.effective_user.id)
    if user and user.get("is_linked"):
        await update.message.reply_text(
            f"✅ Tài khoản của bạn đã được liên kết.\n"
            f"Nếu muốn liên kết lại, nhấn /relink"
        )
        return
    await _show_employee_list(update, context)


async def relink_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _show_employee_list(update, context)


async def _show_employee_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    employees = await get_all_employees()
    rows = []
    for emp in employees:
        rows.append([
            InlineKeyboardButton(
                f"{emp['name']} ({emp['department']})",
                callback_data=f"link_emp:{emp['id']}",
            )
        ])
    markup = InlineKeyboardMarkup(rows)
    await update.message.reply_text(
        "👤 *Liên kết tài khoản ERP*\n\nChọn tên của bạn trong danh sách:",
        parse_mode="Markdown",
        reply_markup=markup,
    )


async def handle_link_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _, emp_id_str = query.data.split(":")
    emp_id = int(emp_id_str)

    tid = query.from_user.id
    await link_user(tid, emp_id)
    await log_action("link_account", tid, emp_id, "User linked Telegram to ERP employee")

    from services.erp_service import get_employee_by_id
    emp = await get_employee_by_id(emp_id)
    name = emp["name"] if emp else "Unknown"

    await query.edit_message_text(
        f"✅ Đã liên kết thành công!\n\n"
        f"👤 ERP account: *{name}*\n\n"
        f"Bây giờ bạn có thể dùng /rank để xem rank cá nhân.",
        parse_mode="Markdown",
    )
