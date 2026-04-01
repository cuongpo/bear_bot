"""
BEAR BOT — Back-office Efficiency Agent & Ranking
Main entry point: registers all handlers and starts polling.
"""
import asyncio
import logging
from datetime import time as dt_time

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from config import TELEGRAM_BOT_TOKEN
from database import init_db
from seed_data import run_seed
from services.offboarding_service import run_offboarding_job

from handlers.start import start, help_command, cancel
from handlers.setup import start_setup, handle_setup_a1, handle_setup_a2
from handlers.link import link_command, relink_command, handle_link_callback
from handlers.login import build_login_handler, logout_command, status_command
from handlers.form_handler import (
    show_form_menu,
    start_form,
    handle_form_text,
    handle_form_callback,
)
from handlers.approval import (
    show_pending,
    handle_approve,
    handle_reject_start,
    handle_reject_reason,
    handle_detail,
    setup_approval_polling,
)
from handlers.offboard import (
    offboard_command,
    handle_offboard_confirm,
    handle_offboard_cancel,
    handle_offboard_search_input,
    setup_offboarding_polling,
)
from handlers.leaderboard import (
    show_leaderboard,
    handle_leaderboard_callback,
    rank_command,
    leaderboard_subcommand,
)
from handlers.settings import show_settings, handle_language_callback, mode_command
from handlers.report import build_report_handler, handle_notion_export
from handlers.voice_handler import handle_voice

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ── Master text handler ────────────────────────────────────────────────────────

async def handle_text(update: Update, context) -> None:
    """Routes text messages based on conversation state."""
    # 1. Rejection reason flow
    if await handle_reject_reason(update, context):
        return
    # 2. Offboard search input flow
    if await handle_offboard_search_input(update, context):
        return
    # 3. Form field collection flow
    await handle_form_text(update, context)


# ── Master callback handler ────────────────────────────────────────────────────

async def handle_callback(update: Update, context) -> None:
    """Routes all callback queries by prefix."""
    data = update.callback_query.data

    if data.startswith("menu_"):
        action = data.replace("menu_", "")
        if action == "create":
            await show_form_menu(update, context)
        elif action == "approve":
            await show_pending(update, context)
        elif action == "leaderboard":
            await show_leaderboard(update, context)
        elif action == "settings":
            await show_settings(update, context)
        elif action == "back":
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(
                "🐻 *BEAR BOT* — Menu chính\n\nChọn chức năng:",
                parse_mode="Markdown",
                reply_markup=_main_menu(),
            )

    elif data == "setup_approvers":
        await start_setup(update, context)

    elif data.startswith("setup_a1:"):
        await handle_setup_a1(update, context)

    elif data.startswith("setup_a2:"):
        await handle_setup_a2(update, context)

    elif data.startswith("form_"):
        await start_form(update, context)

    elif data.startswith("choice:") or data.startswith("approver:") or data.startswith("confirm:"):
        await handle_form_callback(update, context)

    elif data.startswith("erp_approve:"):
        await handle_approve(update, context)

    elif data.startswith("erp_reject:"):
        await handle_reject_start(update, context)

    elif data.startswith("erp_detail:"):
        await handle_detail(update, context)

    elif data.startswith("offboard_confirm:"):
        await handle_offboard_confirm(update, context)

    elif data == "offboard_cancel":
        await handle_offboard_cancel(update, context)

    elif data.startswith("report_notion_"):
        await handle_notion_export(update, context)

    elif data.startswith("lb:"):
        await handle_leaderboard_callback(update, context)

    elif data.startswith("lang:"):
        await handle_language_callback(update, context)

    elif data.startswith("link_emp:"):
        await handle_link_callback(update, context)

    else:
        await update.callback_query.answer("❓ Lệnh không được hỗ trợ.")


def _main_menu():
    from utils.keyboards import main_menu_keyboard
    return main_menu_keyboard()


# ── Application setup ──────────────────────────────────────────────────────────

async def post_init(application: Application) -> None:
    """Run after application starts."""
    await init_db()
    await run_seed()
    logger.info("✅ Database initialised and seeded.")


def main() -> None:
    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Login conversation (must be before generic command handlers)
    app.add_handler(build_login_handler())

    # Report conversation
    app.add_handler(build_report_handler())

    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("logout", logout_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("link", link_command))
    app.add_handler(CommandHandler("relink", relink_command))
    app.add_handler(CommandHandler("rank", rank_command))
    app.add_handler(CommandHandler("leaderboard", leaderboard_subcommand))
    app.add_handler(CommandHandler("mode", mode_command))
    app.add_handler(CommandHandler("setup", start_setup))
    app.add_handler(CommandHandler("duyetdon", show_pending))
    app.add_handler(CommandHandler("offboard", offboard_command))

    # Inline keyboard callbacks (single handler, routes internally)
    app.add_handler(CallbackQueryHandler(handle_callback))

    # Text messages
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    # Voice messages
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))

    # Approval polling every 60s
    setup_approval_polling(app, interval=60)
    # Offboarding polling every 120s
    setup_offboarding_polling(app, interval=120)

    # Daily offboarding job at 08:00
    job_queue = app.job_queue
    if job_queue:
        job_queue.run_daily(
            lambda ctx: asyncio.create_task(run_offboarding_job(ctx.bot)),
            time=dt_time(hour=8, minute=0),
            name="offboarding_daily",
        )
        logger.info("📅 Offboarding daily job scheduled at 08:00.")

    logger.info("🐻 BEAR BOT is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
