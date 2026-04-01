"""Voice message handler — transcribes OGG via Groq Whisper then routes as text."""
import logging
import httpx
from telegram import Update
from telegram.ext import ContextTypes

from config import GROQ_API_KEY

logger = logging.getLogger(__name__)

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"


async def _transcribe(ogg_bytes: bytes) -> str | None:
    """Transcribe audio via Groq whisper-large-v3."""
    if not GROQ_API_KEY:
        logger.error("GROQ_API_KEY not set")
        return None
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                GROQ_ENDPOINT,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                files={"file": ("voice.ogg", ogg_bytes, "audio/ogg")},
                data={"model": "whisper-large-v3", "language": "vi", "response_format": "json"},
            )
            resp.raise_for_status()
            return resp.json().get("text", "").strip()
    except Exception as e:
        logger.error("Groq transcription error: %s", e)
        return None


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Download voice message, transcribe, then re-route as a text message."""
    voice = update.message.voice
    thinking = await update.message.reply_text("🎙️ Đang nhận dạng giọng nói...")

    try:
        tg_file = await context.bot.get_file(voice.file_id)
        ogg_bytes = await tg_file.download_as_bytearray()
    except Exception as e:
        logger.error("Failed to download voice: %s", e)
        await thinking.edit_text("❌ Không tải được file giọng nói.")
        return

    text = await _transcribe(bytes(ogg_bytes))

    if not text:
        await thinking.edit_text(
            "❌ Không nhận dạng được giọng nói. Vui lòng thử lại sau hoặc nhập text."
        )
        return

    await thinking.edit_text(f'🎙️ _"{text}"_', parse_mode="Markdown")

    context.user_data["_voice_text"] = text

    from bot import handle_text
    await handle_text(update, context)
