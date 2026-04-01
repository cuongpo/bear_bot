"""AI image generation via ShopAIKey + hosted on imgbb."""
import base64
import json
import logging
import httpx
from config import OPENAI_API_KEY, NLP_MODEL

logger = logging.getLogger(__name__)

IMAGE_ENDPOINT = "https://api.shopaikey.com/google/image/generations"
CHAT_ENDPOINT = "https://api.shopaikey.com/v1/chat/completions"
IMAGE_MODEL = "nano-banana"
IMGBB_API_KEY = "e91d7bde789509ec44b6802be35cdad4"
IMGBB_ENDPOINT = "https://api.imgbb.com/1/upload"

DISCLAIMER = "⚠️ _Ảnh này được tạo bởi AI — chỉ mang tính minh hoạ vui vẻ, không phải bằng chứng y tế 😂_"

FORM_TYPE_LABELS = {
    "leave": "nghỉ phép",
    "overtime": "làm thêm giờ",
    "business_trip": "công tác",
    "checkin": "điều chỉnh chấm công",
    "offboarding": "nghỉ việc",
}


async def _build_prompt(form_type: str, form_data: dict) -> str:
    """Use AI to generate an image prompt from the actual user input."""
    label = FORM_TYPE_LABELS.get(form_type, form_type)
    summary_parts = []
    for k, v in form_data.items():
        if v:
            summary_parts.append(f"{k}: {v}")
    summary = ", ".join(summary_parts) or label

    try:
        async with httpx.AsyncClient(verify=False, timeout=15) as client:
            resp = await client.post(
                CHAT_ENDPOINT,
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": NLP_MODEL,
                    "messages": [{
                        "role": "user",
                        "content": (
                            f"Create a short DALL-E image prompt (max 50 words) in English for a realistic photo "
                            f"illustrating this workplace request: {summary}. "
                            "Style: realistic photography, natural lighting, professional. No text in image. "
                            "Return only the prompt, nothing else."
                        ),
                    }],
                    "max_tokens": 80,
                },
            )
            if resp.status_code == 200:
                prompt = resp.json()["choices"][0]["message"]["content"].strip().strip('"')
                logger.info("AI image prompt: %s", prompt)
                return prompt + ", high quality, photorealistic, no text"
    except Exception as e:
        logger.warning("Prompt gen failed, using fallback: %s", e)

    # Fallback: build from form data directly
    return f"anime style, cute character, {summary}, soft pastel colors, kawaii, high quality, digital art, no text"


async def generate_image(form_type: str, form_data: dict) -> str | None:
    """Generate an image and upload to imgbb. Returns public URL or None on failure."""
    if not OPENAI_API_KEY:
        logger.warning("OPENAI_API_KEY not set, skipping image generation")
        return None

    prompt = await _build_prompt(form_type, form_data)
    payload = {
        "model": IMAGE_MODEL,
        "prompt": prompt,
        "size": "1:1",
        "format": "jpeg",
        "response_format": "b64_json",
        "image_urls": [],
    }
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        timeout = httpx.Timeout(connect=10, write=10, read=120, pool=10)
        async with httpx.AsyncClient(verify=False, timeout=timeout) as client:
            # Step 1: generate image
            resp = await client.post(IMAGE_ENDPOINT, json=payload, headers=headers)
            logger.info("Image gen [%s]", resp.status_code)
            if resp.status_code != 200:
                logger.error("Image gen failed [%s]: %s", resp.status_code, resp.text[:200])
                return None

            data = resp.json()
            url_or_b64 = (
                data.get("b64_json")
                or (data.get("data") or [{}])[0].get("b64_json")
                or data.get("url")
                or (data.get("data") or [{}])[0].get("url", "")
            )
            if not url_or_b64:
                logger.error("No image data in response")
                return None

            if url_or_b64.startswith("data:"):
                url_or_b64 = url_or_b64.split(",", 1)[1]

            img_bytes = base64.b64decode(url_or_b64)

        # Step 2: upload to imgbb
        b64_for_upload = base64.b64encode(img_bytes).decode()
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10, write=60, read=60, pool=10)) as client:
            r = await client.post(
                IMGBB_ENDPOINT,
                params={"key": IMGBB_API_KEY},
                data={"image": b64_for_upload},
            )
            if r.status_code == 200:
                url = r.json()["data"]["url"]
                logger.info("Image uploaded: %s", url)
                return url
            logger.error("imgbb upload failed [%s]: %s", r.status_code, r.text[:200])

    except Exception as e:
        logger.error("Image gen error: %s", e, exc_info=True)

    return None
