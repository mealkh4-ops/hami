import gc
gc.collect()
import network, socket, time, os, json, ubinascii, machine, math
from machine import Pin, I2C, ADC, PWM
# Bring the Wi-Fi driver up FIRST, while the most memory is free
gc.collect()
_ap0 = network.WLAN(network.AP_IF)
_ap0.active(True)
del _ap0
gc.collect()
import ssd1306
import framebuf
try:
 machine.freq(240000000)   # fastest CPU speed: quicker pages and temperature reading
except Exception:
 pass
SSID = "Alux_Smart"
PASSWORD = "alux1389"
SITE_PASSWORD = "1389"
MASTER_PASSWORD = "aluuxaluux"
PINS = [25, 26, 27, 33]
ON, OFF = 0, 1
states = [False] * 4
relays = [Pin(p, Pin.OUT, value=OFF) for p in PINS]
time.sleep(2)
oled = None
for attempt in range(5):
 try:
  i2c = I2C(scl=Pin(22), sda=Pin(21), freq=400000)
  oled = ssd1306.SSD1306_I2C(128, 64, i2c)
  break
 except Exception as e:
  print("OLED:", e)
  time.sleep(1)
adc = ADC(Pin(34))
adc.atten(ADC.ATTN_11DB)  # NTC divider gives about 0.2-2.5 V for 0-100 C, so the full range is needed
adc2 = None
# ---- XH-W1209 probe (NTC 10K, B=3950) in a voltage divider ----
# wiring: 3V3 --[R_FIXED 10K]--+-- GPIO34 --+-- NTC probe -- GND   (+ 100nF capacitor from GPIO34 to GND)
R_FIXED = 10000.0    # fixed resistor value in ohm (measure it with a multimeter for best accuracy)
R_NTC_25 = 10000.0   # NTC resistance at 25 C
B_VALUE = 3950.0     # beta of the XH-W1209 probe
VCC = 3.3            # real voltage of the ESP32 3V3 pin (measure it and write it here)
sensor_ok = True     # False when the probe is disconnected or shorted
# Relays pulling current can make the 3V3 rail sag, and the temperature then jumps up. Two protections:
RELAY_SETTLE_MS = 1500   # after any relay change the reading is paused and the old value is kept
VCC_SENSE = False        # True = also measure the 3V3 rail so the sag cancels out (needs the extra wiring below)
VCC_DIV = 2.0            # (Ra+Rb)/Rb of the sense divider: 3V3 -[Ra 10K]- GPIO35 -[Rb 10K]- GND
relay_change = time.ticks_add(time.ticks_ms(), -10000)
if VCC_SENSE:
 adc2 = ADC(Pin(35))
 adc2.atten(ADC.ATTN_11DB)
# ---- temperature accuracy / stability settings ----
TEMP_OFFSET = 0.0    # calibration: real - shown (C). Example: shows 29.5, real 28.8 -> -0.7
TEMP_GAIN = 1.0      # fine calibration (rarely needed)
MAINS_HZ = 50        # mains frequency (Germany/Iran 50, USA 60): one burst spans exactly one mains cycle
BURST = 100          # ADC samples per reading (outliers are dropped)
SAMPLE_MS = 100      # a new reading every 100 ms
MEDIAN_N = 7         # median of the last 7 readings
HOLD = 0.08          # shown value moves only after a real change bigger than this
filtered_temp = None # stable value: used by OLED, website, rules and timers
smooth = None
recent = []
last_sample = time.ticks_ms()
history = []
last_log = 0
hist24 = []          # one value (tenths of a degree) per 15 minutes, up to 24 hours
acc_sum = 0.0
acc_n = 0
events = []          # the last 20 output changes: (time, channel, on, source)
ev_count = 0

def rect(x, y, w, h):
 # this ssd1306 only has fill/text/show; drawing goes through oled.framebuf
 oled.framebuf.fill_rect(x, y, w, h, 1)

def big_text(text, x, y, scale):
 w = len(text) * 8
 buf = bytearray(w)
 fb = framebuf.FrameBuffer(buf, w, 8, framebuf.MONO_VLSB)
 fb.text(text, 0, 0, 1)
 for i in range(w):
  for j in range(8):
   if fb.pixel(i, j):
    rect(x + i * scale, y + j * scale, scale, scale)
touches = [Pin(n, Pin.IN, Pin.PULL_DOWN) for n in (32, 13, 14, 19)]   # channels 1-4
buzzer = Pin(18, Pin.OUT, value=0)
linked = False
touched = [t.value() for t in touches]
touch_time = [0] * 4

CONNECT_SOUND = ((1319, 90), (0, 40), (1568, 90), (0, 40), (2093, 170))      # rising chime
DISCONNECT_SOUND = ((1568, 110), (0, 40), (1047, 110), (0, 40), (698, 240))   # falling chime

sound_on = True
try:
 with open('sound.txt') as f:
  sound_on = f.read().strip() != '0'
except OSError:
 pass

def set_sound(on):
 global sound_on
 sound_on = on
 write_file('sound.txt', '1' if on else '0')

def melody(notes):
 if not sound_on:
  return
 pwm = PWM(buzzer, freq=1000, duty_u16=0)
 for f, ms in notes:
  if f:
   pwm.freq(f)
   pwm.duty_u16(32768)
  else:
   pwm.duty_u16(0)
  time.sleep_ms(ms)
 pwm.deinit()
 buzzer.init(Pin.OUT, value=0)

def wifi_icon():
 for x, y, w in ((117, 0, 8), (115, 1, 2), (125, 1, 2), (119, 3, 4), (117, 4, 2), (123, 4, 2)):
  rect(x, y, w, 1)
 rect(120, 6, 2, 2)

def check_touch():
 now = time.ticks_ms()
 for i in range(4):
  if touches[i].value() != touched[i] and time.ticks_diff(now, touch_time[i]) > 60:
   touched[i] = not touched[i]
   touch_time[i] = now   # B pad: every change of the output is one tap
   release(i)
   set_output(i, not states[i], 'T')

def check_link():
 global linked
 if network.WLAN(network.AP_IF).isconnected() != linked:
  linked = not linked
  show_oled()
  melody(CONNECT_SOUND if linked else DISCONNECT_SOUND)

def show_oled():
 if oled is None:
  return
 try:
  oled.fill(0)
  if linked:
   wifi_icon()
  oled.text("Temperature:", 12, 10)
  if not sensor_ok:
   oled.text("No sensor!", 24, 34)
  elif filtered_temp is None:
   oled.text("Reading...", 24, 34)
  else:
   value = "{:.1f}C".format(filtered_temp)
   big_text(value, (128 - len(value) * 16) // 2, 30, 2)
  oled.show()
 except Exception as e:
  print("OLED:", e)
def trimmed(v):
 v.sort()
 cut = len(v) // 4          # drop the lowest and highest quarter, average the middle
 mid = v[cut:len(v) - cut]
 return sum(mid) / len(mid)
def read_burst():
 # samples are spread over exactly one mains cycle (20 ms at 50 Hz), so 50 Hz pickup on the probe wires averages out
 # returns the divider ratio (probe voltage / supply voltage), 0..1
 v = []
 w = []
 step = 1000000 // (MAINS_HZ * BURST)
 t = time.ticks_us()
 for _ in range(BURST):
  v.append(adc.read_uv())
  if adc2:
   w.append(adc2.read_uv())
  t = time.ticks_add(t, step)
  d = time.ticks_diff(t, time.ticks_us())
  if d > 0:
   time.sleep_us(d)
 supply = trimmed(w) * VCC_DIV if adc2 else VCC * 1000000
 return trimmed(v) / supply
def ntc_temp(ratio):
 # divider ratio -> NTC resistance -> temperature in C (beta equation)
 if ratio < 0.015 or ratio > 0.985:
  return None                       # probe open or shorted
 r = R_FIXED * ratio / (1 - ratio)
 return 1 / (1 / 298.15 + math.log(r / R_NTC_25) / B_VALUE) - 273.15
def update_temp():
 global filtered_temp, smooth, last_sample, last_log, sensor_ok, acc_sum, acc_n
 if time.ticks_diff(time.ticks_ms(), last_sample) < SAMPLE_MS:
  return
 if time.ticks_diff(time.ticks_ms(), relay_change) < RELAY_SETTLE_MS:
  return                                             # a relay just switched: ignore the supply disturbance
 last_sample = time.ticks_ms()
 recent.append(read_burst())
 if len(recent) > MEDIAN_N:
  recent.pop(0)
 middle = sorted(recent)[len(recent) // 2]          # median kills spikes
 temperature = ntc_temp(middle)
 if temperature is None:                             # no probe: show an error, rules and timers keep waiting
  if sensor_ok:
   sensor_ok = False
   filtered_temp = None
   smooth = None
   del recent[:]
   show_oled()
  return
 temperature = temperature * TEMP_GAIN + TEMP_OFFSET
 if not sensor_ok:
  sensor_ok = True
 if smooth is None:
  smooth = temperature
 else:
  diff = abs(temperature - smooth)
  if diff > 2:                                       # real fast change: follow it at once
   smooth = temperature
  else:                                              # small change = noise: move very slowly
   smooth += (0.04 if diff < 0.3 else 0.12 if diff < 1 else 0.3) * (temperature - smooth)
 if filtered_temp is not None and abs(smooth - filtered_temp) < HOLD:
  return                                             # no real change: keep the same number
 filtered_temp = round(smooth, 1)
 if not history or time.ticks_diff(time.ticks_ms(), last_log) >= 60000:
  last_log = time.ticks_ms()
  history.append(filtered_temp)
  acc_sum += filtered_temp
  acc_n += 1
  if acc_n >= 15:
   hist24.append(int(round(acc_sum / acc_n * 10)))
   if len(hist24) > 96:
    hist24.pop(0)
   acc_sum = 0.0
   acc_n = 0
  if len(history) > 61:
   history.pop(0)
 show_oled()
CHANNEL = 6
def wifi():
 # Keep the local ALUX access point active and connect STA to the internet
 # using optional INTERNET_SSID / INTERNET_PASSWORD in cloud_config.py.
 ap = network.WLAN(network.AP_IF)
 ap.active(True)
 ap.config(essid=SSID, password=PASSWORD, authmode=3, channel=CHANNEL, hidden=False, max_clients=3)
 while not ap.active():
  time.sleep_ms(20)
 print("Local WiFi:", SSID, "IP: http://192.168.4.1")
 try:
  import cloud_config
  internet_ssid = str(getattr(cloud_config, 'INTERNET_SSID', '')).strip()
  internet_password = str(getattr(cloud_config, 'INTERNET_PASSWORD', ''))
  if internet_ssid:
   sta = network.WLAN(network.STA_IF)
   sta.active(True)
   if not sta.isconnected():
    sta.connect(internet_ssid, internet_password)
    for _ in range(30):
     if sta.isconnected(): break
     time.sleep_ms(500)
   print("Internet WiFi connected:", sta.isconnected())
   if sta.isconnected(): print("STA IP:", sta.ifconfig()[0])
  else:
   print("Internet WiFi not configured: set INTERNET_SSID in cloud_config.py")
 except Exception as e:
  print("STA WiFi error:", e)
TOKEN = ubinascii.hexlify(os.urandom(8)).decode()
fails = 0
blocked_at = 0
reboot = False
def write_file(name, text):
 with open('tmp.txt', 'w') as f:
  f.write(text)
 try:
  os.rename('tmp.txt', name)
 except OSError:
  os.remove(name)
  os.rename('tmp.txt', name)
def load():
 global SSID, PASSWORD, SITE_PASSWORD
 try:
  with open('config.txt') as f:
   SITE_PASSWORD, SSID, PASSWORD = json.load(f)
 except (OSError, ValueError):
  pass
 if len(SITE_PASSWORD) != 4 or not SITE_PASSWORD.isdigit():
  SITE_PASSWORD = '1389'
def check(word, real, good):
 global fails, blocked_at
 if fails >= 5:
  if time.ticks_diff(time.ticks_ms(), blocked_at) < 30000:
   return '{"error":"wait"}'
  fails = 0
 if word == real:
  fails = 0
  return good
 fails += 1
 blocked_at = time.ticks_ms()
 return '{"error":"password"}'
def valid(text, low):
 ok = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-'
 return low <= len(text) <= 32 and all([ch in ok for ch in text])
def change_settings(site, ssid, wpass):
 if site != '~' and not (len(site) == 4 and site.isdigit()):
  return '{"error":"value"}'
 global SITE_PASSWORD, reboot, TOKEN
 new = [SITE_PASSWORD, SSID, PASSWORD]
 for i, (value, low) in enumerate(((site, 4), (ssid, 1), (wpass, 8))):
  if value != '~':
   if not valid(value, low):
    return '{"error":"value"}'
   new[i] = value
 write_file('config.txt', json.dumps(new))
 SITE_PASSWORD = new[0]
 TOKEN = ubinascii.hexlify(os.urandom(8)).decode()
 reboot = ssid != '~' or wpass != '~'
 return '{"ok":true}'
def send_all(c, data):
 if isinstance(data, str):
  data = data.encode()
 while data:
  n = c.send(data)
  if not n:
   break
  data = data[n:]
etags = {}
def etag_of(name, size):
 # fingerprint of the file, computed once: lets the browser keep its copy and skip re-downloading
 t = etags.get(name)
 if t and t[0] == size:
  return t[1]
 try:
  import hashlib
  h = hashlib.sha1()
  with open(name, 'rb') as f:
   while True:
    chunk = f.read(2048)
    if not chunk:
     break
    h.update(chunk)
  tag = '"' + ubinascii.hexlify(h.digest()[:6]).decode() + '"'
 except Exception:
  tag = '"%x"' % size
 etags[name] = (size, tag)
 return tag
def send_file(c, name, req=''):
 gz = False
 try:
  os.stat(name + '.gz')          # a compressed copy (index.html.gz) is about 4x smaller and loads much faster
  name += '.gz'
  gz = True
 except OSError:
  pass
 size = os.stat(name)[6]
 tag = etag_of(name, size)
 if tag in req:
  send_all(c, "HTTP/1.1 304 Not Modified\r\nETag: %s\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n" % tag)
  return
 head = "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\n%sETag: %s\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n" % (size, "Content-Encoding: gzip\r\n" if gz else "", tag)
 with open(name, 'rb') as f:
  data = head.encode() + f.read(1024)   # header and first chunk in one packet
  while data:
   send_all(c, data)
   data = f.read(4096)
def response(c, body, typ):
 if isinstance(body, str):
  body = body.encode()
 h = ("HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\nAccess-Control-Allow-Origin: *\r\nCache-Control: no-store\r\n\r\n" % (typ, len(body))).encode()
 send_all(c, h + body)            # one packet: avoids the delayed-ACK pause between header and body
def set_output(i, value, src='S'):
 # src: S = website, T = touch key, M = timer, R = temperature control, W = weekly schedule
 global relay_change, ev_count
 if states[i] != value:
  events.append((time.time(), i, value, src))
  ev_count += 1
  if len(events) > 20:
   events.pop(0)
 states[i] = value
 relays[i].value(ON if value else OFF)
 relay_change = time.ticks_ms()
 del recent[:]
# many commands at once; a conflicting new one is refused
timers = []      # [id, mask, end_ms, on]
rules = []       # [id, low, high, on_mask, off_mask, inside]
next_id = 1
CONFLICT = '{"error":"conflict"}'

def rule_mask():
 m = 0
 for r in rules:
  m |= r[3] | r[4]
 return m

def start_timer(mode, seconds, mask):
 global next_id
 if mode not in ('on', 'off') or not 1 <= seconds <= 43200 or not 1 <= mask <= 15:
  raise ValueError('timer')
 on = mode == 'on'
 end = time.ticks_add(time.ticks_ms(), seconds * 1000)
 if mask & rule_mask():
  return False
 for t in timers:
  if t[1] & mask and (t[3] == on or abs(time.ticks_diff(t[2], end)) < 5000):
   return False
 timers.append([next_id, mask, end, on])
 next_id += 1
 return True

def set_rule(lo, hi, on_mask, off_mask):
 global next_id
 if not (-400 <= lo < hi <= 1500 and 0 <= on_mask <= 15 and 0 <= off_mask <= 15
   and on_mask | off_mask and not on_mask & off_mask):
  raise ValueError('rule')
 mask = on_mask | off_mask
 for i in range(4):   # per output: at most one ON range and one OFF range, not overlapping
  bit = 1 << i
  if mask & bit:
   for r in rules:
    if (r[3] | r[4]) & bit and (bool(r[3] & bit) == bool(on_mask & bit) or not (hi / 10 < r[1] or lo / 10 > r[2])):
     return False
 for t in timers:
  if t[1] & mask:
   return False
 if mask & weekly_mask():
  return False
 rules.append([next_id, lo / 10, hi / 10, on_mask, off_mask, False])
 next_id += 1
 return True

def release(i):
 global held   # a manual command takes this output away from timers and rules
 bit = 1 << i
 for t in timers:
  t[1] &= ~bit
 for r in rules:
  r[3] &= ~bit
  r[4] &= ~bit
 timers[:] = [t for t in timers if t[1]]
 rules[:] = [r for r in rules if r[3] | r[4]]
 held |= 1 << i   # a manual change is respected until the weekly time range ends

def remove(items, ident):
 items[:] = [x for x in items if x[0] != ident]

def update_timers():
 for t in timers[:]:
  if time.ticks_diff(t[2], time.ticks_ms()) <= 0:
   for i in range(4):
    if t[1] & (1 << i):
     set_output(i, t[3], 'M')
   timers.remove(t)

def update_rule():
 if filtered_temp is None:
  return
 for r in rules:
  gap = 0.5 if r[5] else 0
  r[5] = r[1] - gap <= filtered_temp <= r[2] + gap
 for i in range(4):
  bit = 1 << i
  mine = [r for r in rules if (r[3] | r[4]) & bit]
  value = None
  if len(mine) == 1:
   value = mine[0][5] if mine[0][3] & bit else not mine[0][5]
  else:   # two ranges: act inside them, keep the state in between
   for r in mine:
    if r[1] <= filtered_temp <= r[2]:
     value = bool(r[3] & bit)
  if value is not None and states[i] != value:
   set_output(i, value, 'R')

def timers_json():
 now = time.ticks_ms()
 return json.dumps([[t[0], t[1], max(0, time.ticks_diff(t[2], now) + 999) // 1000, int(t[3])] for t in timers])

def rules_json():
 return json.dumps([r[:5] + [int(r[5])] for r in rules])

# WEEKLY PROGRAM  (day 0 = Saturday). Two separate kinds of rules, each with days + outputs
wtime = []    # [id, days, start_min, end_min, act, mask]   act 1 = ON during the range, 0 = OFF
wtemp = []    # [id, days, low*10, high*10, act, mask]
wants = {}
clock_base = None
last_minute = None
RULE_MAX = 8
in_range = 0   # outputs inside an active weekly time range
held = 0       # outputs changed by hand during that range

def good(items):
 return [r for r in items if isinstance(r, list) and len(r) == 6 and isinstance(r[0], int) and isinstance(r[1], int)]

try:
 with open('week.json') as f:
  saved = json.load(f)
 wtime, wtemp = good(saved[0]), good(saved[1])
except (OSError, ValueError, IndexError, TypeError):
 pass
for r in wtime + wtemp:
 if r[0] >= next_id:
  next_id = r[0] + 1

def save_week():
 write_file('week.json', json.dumps([wtime, wtemp]))

def weekly_mask():
 m = 0
 for r in wtime + wtemp:
  m |= r[5]
 return m

def weekly_clash(days, mask, a, b, own):
 for r in wtime + wtemp:
  if r[1] & days and r[5] & mask:
   if r not in own or (a <= r[3] and r[2] <= b):
    return True   # other kind on the same output and day, or overlapping range of the same kind
 return False

def add_time(days, start, end, act, mask):
 global next_id
 if not (1 <= days <= 127 and 0 <= start < end <= 1439 and act in (0, 1) and 1 <= mask <= 15) or len(wtime) >= RULE_MAX:
  raise ValueError('time')
 if mask & rule_mask() or weekly_clash(days, mask, start, end, wtime):
  return False
 wtime.append([next_id, days, start, end, act, mask])
 next_id += 1
 save_week()
 return True

def add_temp(days, lo, hi, act, mask):
 global next_id
 if not (1 <= days <= 127 and -400 <= lo < hi <= 1500 and act in (0, 1) and 1 <= mask <= 15) or len(wtemp) >= RULE_MAX:
  raise ValueError('temp')
 if mask & rule_mask() or weekly_clash(days, mask, lo, hi, wtemp):
  return False
 wtemp.append([next_id, days, lo, hi, act, mask])
 next_id += 1
 save_week()
 return True

def del_week(ident):
 remove(wtime, ident)
 remove(wtemp, ident)
 wants.clear()
 save_week()

def minute_of_week():
 if clock_base is None:
  return -1
 return (time.time() - clock_base) % 604800 // 60

def apply(mask, value):
 for i in range(4):
  if mask & (1 << i):
   set_output(i, value, 'W')

def set_clock(day, hour, minute, second):
 global clock_base, last_minute
 clock_base = time.time() - (day * 86400 + hour * 3600 + minute * 60 + second)
 last_minute = minute_of_week()

def update_week():
 global last_minute, in_range, held
 now = minute_of_week()
 if now < 0:
  return
 day, minute = now // 1440, now % 1440
 if now != last_minute:
  last_minute = now
  for r in wtime:   # a range just ended: the opposite state follows
   if r[1] & (1 << day) and minute == r[3]:
    apply(r[5], not r[4])
    held &= ~r[5]
 cur = {}
 for r in wtime:   # ranges that are active right now
  if r[1] & (1 << day) and r[2] <= minute < r[3]:
   for i in range(4):
    if r[5] & (1 << i):
     cur[i] = bool(r[4])
 for i in range(4):
  bit = 1 << i
  if i in cur:
   if not in_range & bit:
    held &= ~bit   # the range has just started (or the clock was just set)
   in_range |= bit
   if not held & bit and states[i] != cur[i]:
    set_output(i, cur[i], 'W')   # keep the output in the chosen state for the whole range
  else:
   in_range &= ~bit
   held &= ~bit
 if filtered_temp is None:
  return
 for i in range(4):
  bit = 1 << i
  mine = [r for r in wtemp if r[1] & (1 << day) and r[5] & bit]
  value = None
  if len(mine) == 1:   # one range: inside = its action, outside = the opposite
   r = mine[0]
   gap = 0.5 if wants.get(i) == bool(r[4]) else 0
   inside = r[2] / 10 - gap <= filtered_temp <= r[3] / 10 + gap
   value = inside if r[4] else not inside
  else:   # several ranges: act inside each of them, keep the state in between
   for r in mine:
    if r[2] / 10 <= filtered_temp <= r[3] / 10:
     value = bool(r[4])
  if not mine:
   wants.pop(i, None)
  elif value is not None and wants.get(i) != value:   # act only when a range is entered or left
   wants[i] = value
   set_output(i, value, 'W')

def status_json():
 t = 'null' if filtered_temp is None else '%.1f' % filtered_temp
 r = ','.join(['true' if x else 'false' for x in states])
 h = ','.join(['%.1f' % v for v in history])
 return '{"relays":[%s],"temp":%s,"history":[%s],"timers":%s,"rules":%s,"wtime":%s,"wtemp":%s,"sound":%d,"clock":%d,"ev":%d}' % (r, t, h, timers_json(), rules_json(), json.dumps(wtime), json.dumps(wtemp), int(sound_on), minute_of_week(), ev_count)
def events_json():
 # newest first: [channel, on, second of the week (-1 = clock not set), seconds ago, source]
 now = time.time()
 out = []
 for ts, i, v, src in reversed(events):
  w = -1 if clock_base is None else int((ts - clock_base) % 604800)
  out.append('[%d,%d,%d,%d,"%s"]' % (i + 1, 1 if v else 0, w, now - ts, src))
 return '[' + ','.join(out) + ']'
def hist24_json():
 # a = minutes since the newest 15-minute point was closed, h = temperatures in tenths of a degree
 return '{"a":%d,"h":[%s]}' % (acc_n, ','.join([str(v) for v in hist24]))
def handle(c):
 try:
  req = c.recv(1024)
  if not req:
   return
  text = req.decode()
  parts = text.split(' ')[1].split('?')
  path = parts[0]
  query = parts[1] if len(parts) > 1 else ''
  if path == '/':
   send_file(c, 'index.html', text)
  elif path == '/favicon.ico':
   send_all(c, "HTTP/1.1 204 No Content\r\nCache-Control: max-age=86400\r\nConnection: close\r\n\r\n")
  elif path.startswith('/login/'):
   response(c, check(path[7:], SITE_PASSWORD, '{"token":"%s"}' % TOKEN), 'application/json')
  elif query != 'k=' + TOKEN:
   response(c, '{"error":"auth"}', 'application/json')
  elif path == '/events':
   response(c, events_json(), 'application/json')
  elif path == '/hist24':
   response(c, hist24_json(), 'application/json')
  elif path.startswith('/unlock/'):
   response(c, check(path[8:], MASTER_PASSWORD, '{"ok":true}'), 'application/json')
  elif path.startswith('/set/'):
   _, _, master, site, ssid, wpass = path.split('/')
   error = check(master, MASTER_PASSWORD, '')
   response(c, error or change_settings(site, ssid, wpass), 'application/json')
  elif path.startswith('/clock/'):
   _, _, day, hour, minute, second = path.split('/')
   set_clock(int(day), int(hour), int(minute), int(second))
   response(c, status_json(), 'application/json')
  elif path.startswith('/sound/'):
   set_sound(path[7:] == '1')
   response(c, status_json(), 'application/json')
  elif path.startswith('/week/'):
   v = path.split('/')
   if v[2] == 'del':
    del_week(int(v[3]))
    ok = True
   elif v[2] == 'time':
    ok = add_time(int(v[3]), int(v[4]), int(v[5]), int(v[6]), int(v[7]))
   else:
    ok = add_temp(int(v[3]), int(v[4]), int(v[5]), int(v[6]), int(v[7]))
   response(c, status_json() if ok else CONFLICT, 'application/json')
  elif path == '/status':
   response(c, status_json(), 'application/json')
  elif path == '/timer/cancel':
   timers.clear()
   response(c, status_json(), 'application/json')
  elif path == '/temp/cancel':
   rules.clear()
   response(c, status_json(), 'application/json')
  elif path.startswith('/timer/del/'):
   remove(timers, int(path[11:]))
   response(c, status_json(), 'application/json')
  elif path.startswith('/temp/del/'):
   remove(rules, int(path[10:]))
   response(c, status_json(), 'application/json')
  elif path.startswith('/temp/'):
   _, _, _, lo, hi, on_mask, off_mask = path.split('/')
   ok = set_rule(int(lo), int(hi), int(on_mask), int(off_mask))
   update_rule()
   response(c, status_json() if ok else CONFLICT, 'application/json')
  elif path.startswith('/timer/'):
   _, _, mode, seconds, mask = path.split('/')
   ok = start_timer(mode, int(seconds), int(mask))
   response(c, status_json() if ok else CONFLICT, 'application/json')
  elif path.startswith('/relay/'):
   p = path.split('/')
   if len(p) == 4:
    i = int(p[2]) - 1
    action = p[3]
    if 0 <= i < 4:
     if action == 'on':
      new = True
     elif action == 'off':
      new = False
     else:
      raise ValueError('action')
     release(i)
     set_output(i, new)
     response(c, status_json(), 'application/json')
    else:
     response(c, '{"error":"channel"}', 'application/json')
   else:
    response(c, '{"error":"path"}', 'application/json')
  else:
   response(c, '{"error":"not found"}', 'application/json')
 except Exception as e:
  print("Request:", e)
 finally:
  try:
   c.close()
  except:
   pass
# ---------------- CLOUD WEB ACTION EXECUTOR ----------------
def execute_cloud_action(path):
 # Cloudflare forwards only validated paths; this function reuses the same
 # in-memory logic as the local web interface.
 try:
  v = path.split('/')
  if path == '/status': return status_json()
  if path == '/timer/cancel': timers.clear()
  elif path == '/temp/cancel': rules.clear()
  elif v[1] == 'relay' and len(v) == 4:
   i = int(v[2]) - 1
   if not 0 <= i < 4: raise ValueError('channel')
   release(i); set_output(i, v[3] == 'on', 'S')
  elif v[1] == 'timer' and v[2] == 'del': remove(timers, int(v[3]))
  elif v[1] == 'timer':
   if not start_timer(v[2], int(v[3]), int(v[4])): raise ValueError('conflict')
  elif v[1] == 'temp' and v[2] == 'del': remove(rules, int(v[3]))
  elif v[1] == 'temp' and v[2] == 'set':
   if not set_rule(int(v[3]), int(v[4]), int(v[5]), int(v[6])): raise ValueError('conflict')
   update_rule()
  elif v[1] == 'week' and v[2] == 'del': del_week(int(v[3]))
  elif v[1] == 'week' and v[2] == 'time':
   if not add_time(int(v[3]), int(v[4]), int(v[5]), int(v[6]), int(v[7])): raise ValueError('conflict')
  elif v[1] == 'week' and v[2] == 'temp':
   if not add_temp(int(v[3]), int(v[4]), int(v[5]), int(v[6]), int(v[7])): raise ValueError('conflict')
  elif v[1] == 'clock': set_clock(int(v[2]), int(v[3]), int(v[4]), int(v[5]))
  elif v[1] == 'unlock':
   if check(v[2], MASTER_PASSWORD, '{\"ok\":true}') != '{\"ok\":true}': raise ValueError('password')
  elif v[1] == 'set':
   error = check(v[2], MASTER_PASSWORD, '')
   if error: raise ValueError('password')
   result = change_settings(v[3], v[4], v[5])
   if result != '{"ok":true}': raise ValueError('settings')
  elif v[1] == 'sound': set_sound(v[2] == '1')
  else: raise ValueError('unsupported action')
  return status_json()
 except Exception as e:
  print('Cloud action:', e)
  return None

# ---------------- BALE ADMIN COMMANDS ----------------
cloud = None   # imported inside main() after Wi-Fi is up (saves memory at boot)

BALE_HELP = """پنل مدیریت ALUX SMART
از دکمه‌های منو استفاده کنید.

فرمان‌های پیشرفته:
• رله 1 روشن  |  رله 1 خاموش
• تایمر روشن 600 1   (۶۰۰ ثانیه، خروجی ۱)
• تایمر خاموش 300 3  (۳۰۰ ثانیه، خروجی‌های ۱ و ۲)
• تایمر لغو
• دما 200 250 1 0   (۲۰ تا ۲۵ درجه؛ ماسک روشن ۱، خاموش ۰)
• دما لغو
• هفتگی زمان 127 480 600 1 1
  (همه روزها، دقیقه شروع/پایان، روشن=1، ماسک خروجی)
• هفتگی دما 127 200 250 1 1
• حذف برنامه 3
• ساعت 0 12 30 0  (روز ۰ شنبه، ساعت، دقیقه، ثانیه)
• صدا روشن / صدا خاموش
"""

def _fa_num(value):
 trans = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
 return value.translate(trans)

def _bale_status():
 out = ['وضعیت ALUX SMART']
 for i in range(4): out.append('رله %d: %s' % (i+1, 'روشن' if states[i] else 'خاموش'))
 out.append('دما: %s' % ('نامشخص' if filtered_temp is None else ('%.1f °C' % filtered_temp)))
 out.append('صدا: %s' % ('روشن' if sound_on else 'خاموش'))
 out.append('تایمرهای فعال: %d' % len(timers))
 for t in timers: out.append('  #%d | خروجی‌ها: %s | %s ثانیه | %s' % (t[0], str(t[1]), max(0,time.ticks_diff(t[2],time.ticks_ms())//1000), 'روشن' if t[3] else 'خاموش'))
 out.append('قواعد دمایی: %d | برنامه‌های هفتگی: %d' % (len(rules),len(wtime)+len(wtemp)))
 out.append('ساعت داخلی: %s' % ('تنظیم نشده' if minute_of_week()<0 else 'تنظیم شده'))
 return '\n'.join(out)

def _bale_week():
 lines=['برنامه‌های هفتگی (روزها به‌صورت ماسک ۱ تا ۱۲۷):']
 for r in wtime: lines.append('#%d زمان | روزها=%d | %02d:%02d تا %02d:%02d | %s | ماسک=%d' % (r[0],r[1],r[2]//60,r[2]%60,r[3]//60,r[3]%60,'روشن' if r[4] else 'خاموش',r[5]))
 for r in wtemp: lines.append('#%d دما | روزها=%d | %.1f تا %.1f | %s | ماسک=%d' % (r[0],r[1],r[2]/10,r[3]/10,'روشن' if r[4] else 'خاموش',r[5]))
 return '\n'.join(lines) if len(lines)>1 else 'هیچ برنامه هفتگی ثبت نشده است.'

def _bale_events():
 lines=['آخرین رویدادها:']
 for e in reversed(events[-10:]): lines.append('رله %d %s | منبع: %s' % (e[1]+1,'روشن' if e[2] else 'خاموش',e[3]))
 return '\n'.join(lines) if len(lines)>1 else 'هنوز رویدادی ثبت نشده است.'

def bale_command(chat_id, user_id, raw):
 # Worker must have filtered non-admin users before this point; this check is repeated on device.
 try:
  import cloud_config
  allowed = [x.strip() for x in str(getattr(cloud_config,'BALE_ADMIN_IDS','')).split(',') if x.strip()]
  if allowed and str(user_id) not in allowed:
   cloud.send_text(chat_id,'دسترسی غیرمجاز.',False); return
 except Exception:
  pass
 text = _fa_num(raw).strip()
 low = text.lower()
 if low in ('/start','/admin','/menu','منوی مدیریت','بازگشت','⬅️ منوی اصلی'):
  cloud.send_text(chat_id,'به پنل مدیریت ALUX SMART خوش آمدید.\nاز دکمه‌های زیر برای مدیریت دستگاه استفاده کنید.','main'); return
 if text in ('📊 وضعیت دستگاه','وضعیت','/status'):
  cloud.send_text(chat_id,_bale_status()); return
 if text in ('🔌 کنترل رله‌ها','رله‌ها'):
  cloud.send_text(chat_id,'کنترل چهار خروجی: برای هر رله دکمه روشن یا خاموش را بزنید.','relays'); return
 if text in ('⏱ تایمرها','تایمرها'):
  cloud.send_text(chat_id,'مدیریت تایمرها\nبرای ساخت تایمر، این قالب را ارسال کنید: تایمر روشن 600 1\nیعنی خروجی ۱ پس از ۶۰۰ ثانیه روشن شود.','timers'); return
 if text in ('📋 نمایش تایمرها',):
  cloud.send_text(chat_id,'تایمرهای فعال:\n'+('\n'.join(['#%d | ماسک %d | %d ثانیه | %s'%(t[0],t[1],max(0,time.ticks_diff(t[2],time.ticks_ms())//1000),'روشن' if t[3] else 'خاموش') for t in timers]) if timers else 'هیچ تایمری فعال نیست.'),'timers'); return
 if text in ('❌ لغو همه تایمرها','تایمر لغو'):
  timers[:] = []; cloud.send_text(chat_id,'تمام تایمرها لغو شدند.','timers'); return
 if text in ('🌡 کنترل دما','کنترل دما'):
  cloud.send_text(chat_id,'مدیریت کنترل دما\nافزودن قاعده: دما 200 250 1 0\n(۲۰ تا ۲۵ درجه، خروجی ۱ روشن و بدون خروجی خاموش)؛ برای مشاهده یا لغو از دکمه‌ها استفاده کنید.','temperature'); return
 if text in ('🌡 نمایش وضعیت دما',):
  cloud.send_text(chat_id,'دمای فعلی: '+('نامشخص' if filtered_temp is None else '%.1f °C'%filtered_temp)+'\nقواعد: '+rules_json(),'temperature'); return
 if text in ('❌ لغو قواعد دما','دما لغو'):
  rules[:] = []; cloud.send_text(chat_id,'تمام قواعد کنترل دما لغو شدند.','temperature'); return
 if text in ('📅 برنامه هفتگی','برنامه هفتگی'):
  cloud.send_text(chat_id,'مدیریت برنامه هفتگی\nبرای افزودن: هفتگی زمان days start end act mask\nبرای حذف: حذف برنامه ID\nبرای روزها از ماسک ۱ تا ۱۲۷ استفاده کنید.','weekly'); return
 if text in ('📅 نمایش برنامه‌ها',):
  cloud.send_text(chat_id,_bale_week(),'weekly'); return
 if text in ('❔ راهنمای برنامه',):
  cloud.send_text(chat_id,'قالب زمان: هفتگی زمان 127 480 600 1 1\nقالب دما: هفتگی دما 127 200 250 1 1\nحذف: حذف برنامه 3','weekly'); return
 if text in ('🔔 صدا','صدا'):
  cloud.send_text(chat_id,'وضعیت صدا: '+('روشن' if sound_on else 'خاموش'),'sound'); return
 if text in ('🔊 روشن کردن صدا','صدا روشن'):
  set_sound(True); cloud.send_text(chat_id,'صدای دستگاه روشن شد.','sound'); return
 if text in ('🔇 خاموش کردن صدا','صدا خاموش'):
  set_sound(False); cloud.send_text(chat_id,'صدای دستگاه خاموش شد.','sound'); return
 if text in ('📜 رویدادها','رویدادها'):
  cloud.send_text(chat_id,_bale_events(),'main'); return
 if text in ('❔ راهنما','راهنما','/help'):
  cloud.send_text(chat_id,BALE_HELP,'main'); return
 parts=text.replace('،',' ').split()
 try:
  if len(parts)>=3 and parts[0]=='رله':
   i=int(parts[1])-1
   if not 0<=i<4: raise ValueError('شماره رله باید ۱ تا ۴ باشد')
   action=parts[2]
   if action not in ('روشن','خاموش','on','off'): raise ValueError('عملیات باید روشن یا خاموش باشد')
   release(i); set_output(i,action in ('روشن','on'),'B')
   cloud.send_text(chat_id,'رله %d با موفقیت %s شد.'%(i+1,'روشن' if states[i] else 'خاموش')); return
  if parts[:2]==['تایمر','لغو']:
   timers[:] = []; cloud.send_text(chat_id,'تمام تایمرها لغو شدند.'); return
  if len(parts)==4 and parts[0]=='تایمر':
   mode=parts[1]; seconds=int(parts[2]); mask=int(parts[3])
   ok=start_timer('on' if mode in ('روشن','on') else 'off' if mode in ('خاموش','off') else '',seconds,mask)
   cloud.send_text(chat_id,'تایمر ثبت شد.' if ok else 'تایمر به‌دلیل تداخل یا مقادیر نامعتبر ثبت نشد.'); return
  if parts[:2]==['دما','لغو']:
   rules[:] = []; cloud.send_text(chat_id,'تمام قواعد کنترل دما لغو شدند.'); return
  if len(parts)==5 and parts[0]=='دما':
   ok=set_rule(int(parts[1]),int(parts[2]),int(parts[3]),int(parts[4])); cloud.send_text(chat_id,'قاعده دمایی ثبت شد.' if ok else 'قاعده دمایی با تداخل روبه‌روست یا مقادیر نامعتبرند.'); return
  if len(parts)==3 and parts[:2]==['حذف','برنامه']:
   ident=int(parts[2]); del_week(ident); cloud.send_text(chat_id,'درخواست حذف برنامه #%d انجام شد.'%ident); return
  if len(parts)==7 and parts[:2]==['هفتگی','زمان']:
   ok=add_time(int(parts[2]),int(parts[3]),int(parts[4]),int(parts[5]),int(parts[6])); cloud.send_text(chat_id,'برنامه زمانی ثبت شد.' if ok else 'برنامه به‌دلیل تداخل یا محدودیت ثبت نشد.'); return
  if len(parts)==7 and parts[:2]==['هفتگی','دما']:
   ok=add_temp(int(parts[2]),int(parts[3]),int(parts[4]),int(parts[5]),int(parts[6])); cloud.send_text(chat_id,'برنامه دمایی ثبت شد.' if ok else 'برنامه به‌دلیل تداخل یا محدودیت ثبت نشد.'); return
  if len(parts)==5 and parts[0]=='ساعت':
   set_clock(int(parts[1]),int(parts[2]),int(parts[3]),int(parts[4])); cloud.send_text(chat_id,'ساعت داخلی تنظیم شد.'); return
  if parts==['صدا','روشن']:
   set_sound(True); cloud.send_text(chat_id,'صدای دستگاه روشن شد.'); return
  if parts==['صدا','خاموش']:
   set_sound(False); cloud.send_text(chat_id,'صدای دستگاه خاموش شد.'); return
 except Exception as e:
  cloud.send_text(chat_id,'خطا در فرمان: '+str(e)+'\nبرای راهنما «راهنما» را بفرستید.'); return
 cloud.send_text(chat_id,'فرمان شناخته نشد. برای مشاهده راهنما «راهنما» را بفرستید.')

def cloud_apply_command(*args):
 if len(args) == 1: execute_cloud_action(args[0])
 elif len(args) == 2: set_output(int(args[0])-1, bool(args[1]), 'S')

def main():
 global linked, cloud
 load()
 gc.collect()
 wifi()
 gc.collect()
 try:
  import cloud as _cloud
  cloud = _cloud
 except Exception as e:
  print('Cloud module unavailable:', e)
 gc.collect()
 linked = network.WLAN(network.AP_IF).isconnected()
 show_oled()
 gc.collect()
 s = socket.socket()
 s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
 s.bind(('0.0.0.0', 80))
 s.listen(5)
 s.settimeout(0.01)   # short wait so the loop (and temperature) runs fast
 print("Alux smart READY")
 while True:
  try:
   if cloud and cloud.configured():
    cloud.poll(bale_command)
    cloud.sync_device(states, filtered_temp, sensor_ok, cloud_apply_command, telemetry=status_json(), events=events_json(), hist24=hist24_json())
   update_timers()
   update_temp()
   update_rule()
   update_week()
   check_touch()
   check_link()
   if reboot:
    time.sleep(1)
    machine.reset()
   try:
    c, addr = s.accept()
   except OSError:
    continue
   c.settimeout(1)
   handle(c)
   gc.collect()
  except Exception as e:
   print("Server:", e)
   time.sleep_ms(100)
try:
 main()
except Exception as e:
 print("CRASH:", e)
 import sys
 sys.print_exception(e)
 with open('error.txt', 'w') as f:
  f.write(repr(e))
 time.sleep(10)
 machine.reset()
