# ALUX SMART - MicroPython Bale client for Cloudflare Worker
import time, json, gc
try:
 import urequests
except ImportError:
 import requests as urequests
try:
 import cloud_config
except ImportError:
 cloud_config = None

def _cfg(name, default=None):
 return getattr(cloud_config, name, default) if cloud_config else default
BASE_URL = _cfg('WORKER_URL', '').rstrip('/')
DEVICE_KEY = _cfg('DEVICE_KEY', '')
POLL_INTERVAL_MS = int(_cfg('POLL_INTERVAL_MS', 2500))
last_poll = time.ticks_add(time.ticks_ms(), -POLL_INTERVAL_MS)
offset = 0
polling_setup_done = False

KEYBOARDS = {
 'main': [
  [{'text':'📊 وضعیت دستگاه'}, {'text':'🔌 کنترل رله‌ها'}],
  [{'text':'⏱ تایمرها'}, {'text':'🌡 کنترل دما'}],
  [{'text':'📅 برنامه هفتگی'}, {'text':'🔔 صدا'}],
  [{'text':'📜 رویدادها'}, {'text':'❔ راهنما'}]
 ],
 'relays': [
  [{'text':'رله ۱ روشن'}, {'text':'رله ۱ خاموش'}],
  [{'text':'رله ۲ روشن'}, {'text':'رله ۲ خاموش'}],
  [{'text':'رله ۳ روشن'}, {'text':'رله ۳ خاموش'}],
  [{'text':'رله ۴ روشن'}, {'text':'رله ۴ خاموش'}],
  [{'text':'⬅️ منوی اصلی'}]
 ],
 'timers': [[{'text':'📋 نمایش تایمرها'}, {'text':'❌ لغو همه تایمرها'}], [{'text':'⬅️ منوی اصلی'}]],
 'temperature': [[{'text':'🌡 نمایش وضعیت دما'}, {'text':'❌ لغو قواعد دما'}], [{'text':'⬅️ منوی اصلی'}]],
 'weekly': [[{'text':'📅 نمایش برنامه‌ها'}, {'text':'❔ راهنمای برنامه'}], [{'text':'⬅️ منوی اصلی'}]],
 'sound': [[{'text':'🔊 روشن کردن صدا'}, {'text':'🔇 خاموش کردن صدا'}], [{'text':'⬅️ منوی اصلی'}]],
}

def configured(): return bool(BASE_URL and DEVICE_KEY and 'YOUR-' not in BASE_URL and DEVICE_KEY != '123456789' and not DEVICE_KEY.startswith('PUT_') and not DEVICE_KEY.startswith('PASTE_'))
def _headers(): return {'x-device-key': DEVICE_KEY, 'content-type': 'application/json'}
def _request(method, path, body=None):
 r = None
 gc.collect()
 try:
  if method == 'GET': r = urequests.get(BASE_URL + path, headers=_headers())
  else: r = urequests.post(BASE_URL + path, data=json.dumps(body or {}).encode('utf-8'), headers=_headers())
  return r.json()
 finally:
  if r:
   try: r.close()
   except: pass

def send_text(chat_id, text, keyboard='main'):
 if not configured(): return False
 markup = None
 if keyboard:
  rows = KEYBOARDS.get(keyboard, KEYBOARDS['main']) if isinstance(keyboard, str) else keyboard
  markup = {'keyboard': rows, 'resize_keyboard': True, 'is_persistent': True, 'one_time_keyboard': False}
 body = {'chat_id':chat_id, 'text':str(text)}
 if markup: body['reply_markup'] = markup
 try: return bool(_request('POST','/send',body).get('ok'))
 except Exception as e:
  print('Cloud send:', e); return False

def _message(update):
 msg = update.get('message') or update.get('edited_message') or {}
 chat = msg.get('chat') or {}; sender = msg.get('from') or {}
 return chat.get('id'), sender.get('id', chat.get('id')), (msg.get('text') or '').strip()

def poll(on_command):
 global last_poll, offset, polling_setup_done
 if not configured(): return
 # Remove a previously configured webhook once so Bale getUpdates polling can work.
 if not polling_setup_done:
  try:
   result = _request('POST', '/setup/polling', {})
   if result.get('ok'):
    polling_setup_done = True
    print('Bale polling initialized')
   else:
    print('Bale polling setup:', result.get('error'))
    return
  except Exception as e:
   print('Bale polling setup error:', e)
   return
 now = time.ticks_ms()
 if time.ticks_diff(now,last_poll) < POLL_INTERVAL_MS: return
 last_poll = now
 try:
  payload = _request('GET','/poll?offset='+str(offset))
  if not payload.get('ok'):
   print('Cloud poll:',payload.get('error')); return
  result = payload.get('result') or {}; updates = result.get('result') or []
  for u in updates:
   if not isinstance(u,dict): continue
   uid = u.get('update_id')
   if isinstance(uid,int) and uid >= offset: offset = uid + 1
   chat_id,user_id,txt = _message(u)
   if chat_id is not None and txt:
    try: on_command(chat_id,user_id,txt)
    except Exception as e: print('Cloud command:',e)
 except Exception as e: print('Cloud poll:',e)

# D1-backed website control: periodic heartbeat + one pending command.
_device_sync_at = time.ticks_add(time.ticks_ms(), -3000)
DEVICE_ID = _cfg('DEVICE_ID', 'alux-1')
def sync_device(relay_states, temperature, sensor_ok, apply_command, telemetry=None, events=None, hist24=None):
 global _device_sync_at
 if not configured(): return
 now = time.ticks_ms()
 if time.ticks_diff(now, _device_sync_at) < int(_cfg('DEVICE_SYNC_INTERVAL_MS', 3000)): return
 _device_sync_at = now
 body = {'device_id': DEVICE_ID, 'relays': [1 if bool(x) else 0 for x in relay_states],
         'temperature': temperature if isinstance(temperature, (int, float)) else None,
         'sensor_ok': bool(sensor_ok), 'telemetry': telemetry or '{}',
         'events': events or '[]', 'hist24': hist24 or '{}'}
 try:
  result = _request('POST', '/device/sync', body)
  cmd = result.get('command')
  if isinstance(cmd, dict):
   action = cmd.get('action')
   if action: apply_command(action)
   else:
    relay = int(cmd.get('relay', 0)); value = int(cmd.get('value', -1))
    if 1 <= relay <= 4 and value in (0, 1): apply_command(relay, value)
 except Exception as e:
  print('Device sync:', e)
