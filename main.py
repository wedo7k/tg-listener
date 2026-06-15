import asyncio
import os
import json
import aiohttp
import aiofiles
import tempfile
import random
from telethon import TelegramClient, events
from telethon.tl.types import MessageMediaPhoto, MessageMediaDocument, DocumentAttributeVideo

# ==============================
# НАСТРОЙКИ — заменить в Railway Variables
# ==============================
API_ID = int(os.environ.get("TG_API_ID", "0"))
API_HASH = os.environ.get("TG_API_HASH", "")
PHONE = os.environ.get("TG_PHONE", "")
N8N_WEBHOOK_URL = os.environ.get("N8N_WEBHOOK_URL", "")
SOURCE_CHANNELS = os.environ.get("SOURCE_CHANNELS", "").split(",")

# Прокси (опционально, но рекомендуется)
# Формат: socks5://ЛОГИН:ПАРОЛЬ@HOST:PORT
PROXY_URL = os.environ.get("PROXY_URL", "")

MAX_VIDEO_MB = 50  # видео тяжелее этого — пропускаем
# ==============================

def parse_proxy(proxy_url):
    """Парсим прокси из строки socks5://user:pass@host:port"""
    if not proxy_url:
        return None
    try:
        from urllib.parse import urlparse
        p = urlparse(proxy_url)
        return (p.scheme, p.hostname, p.port, True, p.username, p.password)
    except:
        return None

proxy = parse_proxy(PROXY_URL)
client = TelegramClient("session", API_ID, API_HASH, proxy=proxy)


async def upload_to_webhook(payload):
    """Отправляем данные в N8N"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                N8N_WEBHOOK_URL,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                print(f"[{payload['message_id']}] → N8N статус {resp.status}")
    except Exception as e:
        print(f"[{payload['message_id']}] Ошибка отправки в N8N: {e}")


@client.on(events.NewMessage(chats=SOURCE_CHANNELS))
async def handler(event):
    msg = event.message

    # Случайная задержка — выглядим как человек
    delay = random.uniform(3, 15)
    print(f"Новый пост, ждём {delay:.1f}с перед обработкой...")
    await asyncio.sleep(delay)

    text = msg.text or msg.message or ""
    channel = str(event.chat_id)
    message_id = str(msg.id)
    date = str(msg.date)

    media_b64 = None
    mime_type = None
    file_name = None
    media_type = "text"

    if msg.media:
        if isinstance(msg.media, MessageMediaPhoto):
            media_type = "photo"
            mime_type = "image/jpeg"
            file_name = f"{message_id}.jpg"

        elif isinstance(msg.media, MessageMediaDocument):
            doc = msg.media.document
            is_video = any(
                isinstance(attr, DocumentAttributeVideo)
                for attr in doc.attributes
            )
            if is_video:
                # Проверяем размер — не качаем тяжёлые видео
                size_mb = doc.size / (1024 * 1024)
                if size_mb > MAX_VIDEO_MB:
                    print(f"[{message_id}] Видео {size_mb:.1f}MB — слишком большое, пропускаем")
                    # Публикуем только текст если есть
                    if text and len(text) > 20:
                        media_type = "text"
                    else:
                        return
                else:
                    media_type = "video"
                    mime_type = "video/mp4"
                    file_name = f"{message_id}.mp4"
            else:
                # Не видео и не фото — пропускаем если нет текста
                if not text or len(text) < 20:
                    return
                media_type = "text"

    elif not text or len(text) < 20:
        # Совсем пустой пост — пропускаем
        return

    # Скачиваем медиа если есть
    if media_type in ("photo", "video") and msg.media:
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_name.split('.')[-1]}") as tmp:
                tmp_path = tmp.name

            print(f"[{message_id}] Скачиваем {media_type}...")
            await client.download_media(msg, file=tmp_path)

            import base64
            async with aiofiles.open(tmp_path, "rb") as f:
                raw = await f.read()
                media_b64 = base64.b64encode(raw).decode("utf-8")

            os.unlink(tmp_path)
            print(f"[{message_id}] {media_type} скачан, размер base64: {len(media_b64)//1024}KB")

        except Exception as e:
            print(f"[{message_id}] Ошибка скачивания: {e}")
            media_type = "text"
            media_b64 = None

    payload = {
        "channel": channel,
        "message_id": message_id,
        "date": date,
        "text": text,
        "media_type": media_type,
        "mime_type": mime_type,
        "file_name": file_name,
        "media_base64": media_b64,
    }

    await upload_to_webhook(payload)


async def main():
    print("=" * 40)
    print("Telegram Media Listener запущен")
    print(f"Каналы: {SOURCE_CHANNELS}")
    print(f"Прокси: {'да' if proxy else 'нет (рекомендуется добавить!)'}")
    print(f"Макс. размер видео: {MAX_VIDEO_MB}MB")
    print("=" * 40)

    await client.start(phone=PHONE)
    print("✅ Подключились к Telegram!")
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
