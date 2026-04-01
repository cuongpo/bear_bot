"""
Auto offboarding service.
Runs a daily job: when an approved offboarding request's last_working_day == today,
it disables the ERP account, logs the action, and notifies IT admin.
"""
from telegram import Bot
from config import IT_ADMIN_TELEGRAM_ID
from services.erp_service import (
    get_approved_offboarding_due_today,
    disable_employee,
    log_action,
    get_employee_by_id,
)


async def run_offboarding_job(bot: Bot) -> None:
    """Called daily by APScheduler or python-telegram-bot job queue."""
    due = await get_approved_offboarding_due_today()
    if not due:
        return

    for req in due:
        submitter_tid = req["submitter_telegram_id"]
        form_data = req["form_data"]
        req_id = req["id"]

        # Find the employee linked to this submitter
        from services.erp_service import get_user, get_employee_by_id
        user = await get_user(submitter_tid)
        emp_id = user.get("erp_employee_id") if user else None

        emp = await get_employee_by_id(emp_id) if emp_id else None
        emp_name = emp["name"] if emp else f"TelegramID:{submitter_tid}"

        # 1. Disable ERP account
        if emp_id:
            await disable_employee(emp_id)

        # 2. Log audit trail
        await log_action(
            action="offboarding_auto_disable",
            actor_telegram_id=0,  # system
            target_id=req_id,
            details=f"Auto-disabled ERP account for {emp_name} on last working day.",
        )

        # 3. Notify IT admin
        if IT_ADMIN_TELEGRAM_ID:
            checklist = (
                f"🚨 *Offboarding Alert — {emp_name}*\n\n"
                f"📋 Ngày nghỉ chính thức: {form_data.get('official_resign_date', 'N/A')}\n"
                f"✅ Tài khoản ERP đã bị vô hiệu hoá tự động.\n\n"
                f"*Checklist bàn giao (IT):*\n"
                f"☐ Thu hồi thiết bị (laptop, thẻ từ)\n"
                f"☐ Revoke email công ty / chuyển tiếp về HR\n"
                f"☐ Thu hồi quyền truy cập hệ thống nội bộ\n"
                f"☐ Xoá tài khoản các công cụ (Slack, Jira, GitHub...)\n"
                f"☐ Backup dữ liệu cần thiết\n\n"
                f"_Request ID: #{req_id}_"
            )
            try:
                await bot.send_message(
                    chat_id=IT_ADMIN_TELEGRAM_ID,
                    text=checklist,
                    parse_mode="Markdown",
                )
            except Exception:
                pass

        # 4. Notify employee
        try:
            goodbye = (
                f"👋 Chào {emp_name}!\n\n"
                f"Hôm nay là ngày làm việc cuối của bạn. "
                f"Tài khoản ERP đã được vô hiệu hoá.\n"
                f"Cảm ơn bạn đã đồng hành cùng Twendee! 🎊\n"
                f"Chúc bạn thành công trên chặng đường tiếp theo! 💪"
            )
            await bot.send_message(chat_id=submitter_tid, text=goodbye)
        except Exception:
            pass
