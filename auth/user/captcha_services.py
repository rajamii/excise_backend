import uuid
import base64
import hmac
import os
from django.core.cache import cache
from django.utils.crypto import get_random_string
from django.conf import settings
from captcha.image import ImageCaptcha


def generate_redis_captcha():
    """Generates a CAPTCHA, stores the text in Redis, and returns a base64 image."""
    linux_font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    fonts = [linux_font_path] if os.path.exists(linux_font_path) else None
    image_generator = ImageCaptcha(width=160, height=60, fonts=fonts)
    captcha_text = get_random_string(length=5, allowed_chars='ABCDEFGHJKLMNPQRSTUVWXYZ23456789')
    hashkey = uuid.uuid4().hex

    # Expire in 5 minutes (300 seconds)
    cache_timeout = int(getattr(settings, 'CAPTCHA_REDIS_TIMEOUT', 300))
    cache.set(f"captcha_{hashkey}", captcha_text, timeout=cache_timeout)

    image_data = image_generator.generate(captcha_text)
    base64_image = base64.b64encode(image_data.getvalue()).decode('utf-8')

    return {
        'key': hashkey,
        'image_url': f"data:image/png;base64,{base64_image}",
    }


def verify_redis_captcha(hashkey: str, response: str) -> bool:
    """
    Single-use server-side CAPTCHA check.
    Deletes the CAPTCHA key immediately on verification attempt (pass or fail)
    to prevent replay or brute-force reuse of the same hashkey.
    """
    if not hashkey or not response:
        return False

    clean_hashkey = str(hashkey).strip()
    clean_response = str(response).strip().lower()
    if not clean_hashkey or not clean_response:
        return False

    cache_key = f"captcha_{clean_hashkey}"
    stored_captcha = cache.get(cache_key)

    # Always invalidate immediately so the token cannot be reused
    cache.delete(cache_key)

    if not stored_captcha:
        return False

    return hmac.compare_digest(str(stored_captcha).strip().lower(), clean_response)