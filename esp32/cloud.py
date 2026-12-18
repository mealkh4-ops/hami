# ALUX SMART — ESP32 MicroPython cloud client
# Requires urequests.py installed on the ESP32 filesystem.
import time
import json
import urequests

try:
    import cloud_config
except ImportError:
    cloud_config = None

def _cfg(name, default=None):
    return getattr(cloud_config, name, default) if cloud_config else default

BASE_URL = _cfg("WORKER_URL", "").rstrip("/")
DEVICE_KEY = _cfg("DEVICE_KEY", "")
POLL_INTERVAL_MS = int(_cfg("POLL_INTERVAL_MS", 5000))
last_poll = time.ticks_ms()
offset = 0

def configured():
    return bool(BASE_URL and DEVICE_KEY)

def _headers():
    return {"x-device-key": DEVICE_KEY, "content-type": "application/json"}

def send_text(chat_id, text):
    if not configured():
        return False
    response = None
    try:
        response = urequests.post(BASE_URL + "/send",
            data=json.dumps({"chat_id": chat_id, "text": str(text)}),
            headers=_headers())
        data = response.json()
        return bool(data.get("ok"))
    except Exception as exc:
        print("Cloud send:", exc)
        return False
    finally:
        if response:
            response.close()

def _message(update):
    # Bale updates generally carry message or edited_message.
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat") or {}
    sender = msg.get("from") or {}
    text = msg.get("text") or ""
    chat_id = chat.get("id")
    user_id = sender.get("id", chat_id)
    return chat_id, user_id, text.strip()

def poll(on_command):
    """Call from the main loop. on_command(chat_id, user_id, text) handles commands."""
    global last_poll, offset
    if not configured():
        return
    now = time.ticks_ms()
    if time.ticks_diff(now, last_poll) < POLL_INTERVAL_MS:
        return
    last_poll = now
    response = None
    try:
        response = urequests.get(
            BASE_URL + "/poll?offset=" + str(offset),
            headers=_headers())
        payload = response.json()
        if not payload.get("ok"):
            print("Cloud poll:", payload.get("error"))
            return
        result = payload.get("result") or {}
        updates = result.get("result") or result.get("updates") or []
        max_id = offset
        for update in updates:
            if not isinstance(update, dict):
                continue
            update_id = update.get("update_id")
            if isinstance(update_id, int) and update_id >= max_id:
                max_id = update_id + 1
            chat_id, user_id, text = _message(update)
            if chat_id is not None and text:
                try:
                    on_command(chat_id, user_id, text)
                except Exception as exc:
                    print("Cloud command:", exc)
        if max_id > offset:
            offset = max_id
    except Exception as exc:
        print("Cloud poll:", exc)
    finally:
        if response:
            response.close()
