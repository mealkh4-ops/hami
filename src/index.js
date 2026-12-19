// Alux Smart - Cloudflare Worker: web panel + Bale bot + device sync (D1)
import { PANEL } from "./panel.js";

const enc = new TextEncoder();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const J = (o, s = 200) =>
  new Response(JSON.stringify(o), {
    status: s,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

let ready = false;

async function ensureSchema(db) {
  await db.batch([
    db.prepare("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK (id=1), relays TEXT, temp REAL, ok INTEGER, clk INTEGER, seen INTEGER)"),
    db.prepare("CREATE TABLE IF NOT EXISTS cmds (id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT, created INTEGER, delivered INTEGER DEFAULT 0)"),
    db.prepare("CREATE TABLE IF NOT EXISTS users (chat_id TEXT PRIMARY KEY, name TEXT, added INTEGER)"),
    db.prepare("CREATE TABLE IF NOT EXISTS fails (k TEXT PRIMARY KEY, n INTEGER, t INTEGER)"),
  ]);
}

/* ---------- crypto helpers ---------- */
async function hmacHex(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function sha256Hex(s) {
  const h = await crypto.subtle.digest("SHA-256", enc.encode(s));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function makeToken(env) {
  const exp = Date.now() + 30 * 86400000;
  return exp + "." + (await hmacHex(env.DEVICE_KEY + "|panel", String(exp)));
}
async function checkToken(env, tok) {
  const [exp, sig] = String(tok || "").split(".");
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  return sig === (await hmacHex(env.DEVICE_KEY + "|panel", exp));
}

/* ---------- brute-force guard ---------- */
async function limited(env, k) {
  const r = await env.DB.prepare("SELECT n,t FROM fails WHERE k=?").bind(k).first();
  return !!r && r.n >= 5 && Date.now() - r.t < 60000;
}
async function addFail(env, k) {
  const now = Date.now();
  await env.DB.prepare(
    "INSERT INTO fails(k,n,t) VALUES(?,1,?) ON CONFLICT(k) DO UPDATE SET n=CASE WHEN ?-t>60000 THEN 1 ELSE n+1 END, t=?"
  ).bind(k, now, now, now).run();
}
async function clearFail(env, k) {
  await env.DB.prepare("DELETE FROM fails WHERE k=?").bind(k).run();
}

/* ---------- device state / commands ---------- */
const fa2en = (s) => String(s).replace(/[۰-۹]/g, (d) => d.charCodeAt(0) - 1776).replace(/[٠-٩]/g, (d) => d.charCodeAt(0) - 1632);

function cleanCmd(c) {
  if (!c || typeof c !== "object") return null;
  const ch = Number(c.ch);
  if (c.t === "alloff") return { t: "alloff" };
  if (c.t === "relay" && ch >= 1 && ch <= 4) return { t: "relay", ch, v: c.v ? 1 : 0 };
  if (c.t === "timer" && ch >= 1 && ch <= 4) {
    const sec = Math.floor(Number(c.sec));
    if (sec >= 1 && sec <= 43200) return { t: "timer", ch, v: c.v ? 1 : 0, sec };
  }
  return null;
}
async function queueCmd(env, cmd) {
  const r = await env.DB.prepare("INSERT INTO cmds(body,created) VALUES(?,?)").bind(JSON.stringify(cmd), Date.now()).run();
  return r.meta.last_row_id;
}
async function getState(env) {
  const r = await env.DB.prepare("SELECT * FROM state WHERE id=1").first();
  if (!r) return { online: false, relays: [false, false, false, false], temp: null, ok: false, age: null };
  const age = Math.round((Date.now() - r.seen) / 1000);
  return { online: age < 25, relays: JSON.parse(r.relays), temp: r.temp, ok: !!r.ok, age };
}
function tehranNow() {
  const t = new Date(Date.now() + 12600000); // UTC+3:30, day 0 = Saturday
  return [(t.getUTCDay() + 1) % 7, t.getUTCHours(), t.getUTCMinutes(), t.getUTCSeconds()];
}
async function deviceSync(req, env) {
  const b = await req.json().catch(() => null);
  if (!b || !env.DEVICE_KEY || b.key !== env.DEVICE_KEY) return J({ error: "auth" }, 401);
  const now = Date.now();
  await env.DB.prepare(
    "INSERT INTO state(id,relays,temp,ok,clk,seen) VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET relays=excluded.relays,temp=excluded.temp,ok=excluded.ok,clk=excluded.clk,seen=excluded.seen"
  ).bind(JSON.stringify((b.relays || []).map(Boolean)), b.temp ?? null, b.ok ? 1 : 0, b.clock ?? -1, now).run();
  const { results } = await env.DB.prepare("SELECT id,body FROM cmds WHERE delivered=0 AND created>? ORDER BY id LIMIT 10").bind(now - 120000).all();
  const cmds = [];
  for (const r of results) {
    try { cmds.push(JSON.parse(r.body)); } catch (e) {}
  }
  if (results.length) {
    await env.DB.prepare("UPDATE cmds SET delivered=1 WHERE id IN (" + results.map(() => "?").join(",") + ")").bind(...results.map((r) => r.id)).run();
  }
  if (Math.random() < 0.02) await env.DB.prepare("DELETE FROM cmds WHERE created<?").bind(now - 3600000).run();
  return J({ cmds, now: tehranNow() });
}

/* ---------- Bale bot ---------- */
async function bale(env, method, payload) {
  const r = await fetch("https://tapi.bale.ai/bot" + env.BALE_TOKEN + "/" + method, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  return r.json().catch(() => ({}));
}
const say = (env, chat, text, extra) => bale(env, "sendMessage", Object.assign({ chat_id: chat, text }, extra || {}));

function statusText(s) {
  const lines = [s.online ? "🟢 دستگاه آنلاین است" : "🔴 دستگاه آفلاین است" + (s.age !== null ? " (آخرین ارتباط " + s.age + " ثانیه پیش)" : "")];
  lines.push(s.temp === null || !s.ok ? "🌡 دما: —" : "🌡 دما: " + Number(s.temp).toFixed(1) + " °C");
  s.relays.forEach((on, i) => lines.push((on ? "🟢" : "⚪") + " کانال " + (i + 1) + ": " + (on ? "روشن" : "خاموش")));
  return lines.join("\n");
}
function keyboard(s) {
  const b = (i) => ({ text: (s.relays[i] ? "🟢 " : "⚪ ") + "کانال " + (i + 1), callback_data: "t:" + (i + 1) });
  return {
    inline_keyboard: [
      [b(0), b(1)],
      [b(2), b(3)],
      [{ text: "⛔ خاموش کردن همه", callback_data: "a" }, { text: "🔄 بروزرسانی", callback_data: "r" }],
    ],
  };
}
async function sendStatus(env, chat, prefix) {
  const s = await getState(env);
  await say(env, chat, (prefix ? prefix + "\n\n" : "") + statusText(s), { reply_markup: keyboard(s) });
}
async function followUp(env, chat, id) {
  for (let i = 0; i < 12; i++) {
    await sleep(1000);
    const r = await env.DB.prepare("SELECT delivered FROM cmds WHERE id=?").bind(id).first();
    if (r && r.delivered) break;
    if (i === 11) {
      await say(env, chat, "⚠️ دستگاه پاسخ نداد؛ احتمالاً آفلاین است. فرمان تا ۲ دقیقه معتبر می‌ماند.");
      return;
    }
  }
  await sleep(3500);
  await sendStatus(env, chat, "✅ فرمان اجرا شد");
}
async function send(env, ctx, chat, cmd, note) {
  const id = await queueCmd(env, cmd);
  const s = await getState(env);
  await say(env, chat, (s.online ? "⏳ " : "⚠️ دستگاه الان آفلاین است. ") + note);
  ctx.waitUntil(followUp(env, chat, id));
}
const HELP =
  "راهنما:\n/status وضعیت و دکمه‌ها\n/on 1 روشن کردن کانال\n/off 1 خاموش کردن کانال\n/alloff خاموش کردن همه\n/timer 1 on 30 یعنی کانال ۱ بعد از ۳۰ دقیقه روشن شود (on یا off)\n/logout خروج";

async function baleUpdate(env, ctx, u) {
  const cb = u.callback_query;
  const msg = u.message || (cb && cb.message);
  if (!msg) return;
  const chat = String(msg.chat.id);
  if (cb) await bale(env, "answerCallbackQuery", { callback_query_id: cb.id });
  const raw = cb ? "cb:" + cb.data : fa2en((msg.text || "").trim());
  const parts = raw.split(/\s+/);
  const cmd = parts[0].toLowerCase().replace(/@.*/, "");

  if (cmd === "/login") {
    const k = "bale:" + chat;
    if (await limited(env, k)) return void (await say(env, chat, "⏳ چند بار اشتباه زدید؛ یک دقیقه صبر کنید."));
    if (parts[1] && parts[1] === String(env.PANEL_PIN)) {
      await clearFail(env, k);
      const name = (msg.from && (msg.from.first_name || msg.from.username)) || "";
      await env.DB.prepare("INSERT OR REPLACE INTO users(chat_id,name,added) VALUES(?,?,?)").bind(chat, name, Date.now()).run();
      await say(env, chat, "✅ وارد شدید. پیام رمز را از چت پاک کنید.");
      return void (await sendStatus(env, chat));
    }
    await addFail(env, k);
    return void (await say(env, chat, "❌ رمز اشتباه است."));
  }
  const user = await env.DB.prepare("SELECT chat_id FROM users WHERE chat_id=?").bind(chat).first();
  if (!user) return void (await say(env, chat, "برای استفاده، رمز پنل را بفرستید:\n/login 1234"));

  if (cmd === "/logout") {
    await env.DB.prepare("DELETE FROM users WHERE chat_id=?").bind(chat).run();
    return void (await say(env, chat, "از ربات خارج شدید."));
  }
  if (cmd === "/start" || cmd === "/menu" || cmd === "/status" || raw === "cb:r") return void (await sendStatus(env, chat));
  if (cmd === "/help") return void (await say(env, chat, HELP));
  if (cmd === "/alloff" || raw === "cb:a") return void (await send(env, ctx, chat, { t: "alloff" }, "فرمان خاموش کردن همه ارسال شد..."));
  if (raw.startsWith("cb:t:")) {
    const n = Number(raw.slice(5));
    const s = await getState(env);
    if (n >= 1 && n <= 4) return void (await send(env, ctx, chat, { t: "relay", ch: n, v: s.relays[n - 1] ? 0 : 1 }, "فرمان کانال " + n + " ارسال شد..."));
    return;
  }
  if (cmd === "/on" || cmd === "/off") {
    const c = cleanCmd({ t: "relay", ch: parts[1], v: cmd === "/on" });
    if (!c) return void (await say(env, chat, "شماره کانال ۱ تا ۴ است. مثال: /on 2"));
    return void (await send(env, ctx, chat, c, "فرمان کانال " + c.ch + " ارسال شد..."));
  }
  if (cmd === "/timer") {
    const mode = (parts[2] || "").toLowerCase();
    const c = cleanCmd({ t: "timer", ch: parts[1], v: mode === "on", sec: Number(parts[3]) * 60 });
    if (!c || (mode !== "on" && mode !== "off")) return void (await say(env, chat, "مثال: /timer 1 on 30\n(کانال ۱ بعد از ۳۰ دقیقه روشن شود، حداکثر ۷۲۰ دقیقه)"));
    return void (await send(env, ctx, chat, c, "تایمر کانال " + c.ch + " ثبت شد (" + parts[3] + " دقیقه دیگر " + (c.v ? "روشن" : "خاموش") + ")..."));
  }
  await say(env, chat, HELP);
}

/* ---------- main router ---------- */
export default {
  async fetch(req, env, ctx) {
    try {
      if (!env.DB || !env.DEVICE_KEY || !env.PANEL_PIN)
        return J({ error: "missing DB binding or secrets (DEVICE_KEY, PANEL_PIN)" }, 500);
      if (!ready) { await ensureSchema(env.DB); ready = true; }
      const url = new URL(req.url);
      const p = url.pathname;

      if (req.method === "GET" && p === "/")
        return new Response(PANEL, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });

      if (p === "/api/device/sync" && req.method === "POST") return deviceSync(req, env);

      if (p === "/api/login" && req.method === "POST") {
        const ip = req.headers.get("cf-connecting-ip") || "x";
        const k = "web:" + ip;
        if (await limited(env, k)) return J({ error: "wait" }, 429);
        const b = await req.json().catch(() => ({}));
        if (String(fa2en(b.pin || "")) === String(env.PANEL_PIN)) {
          await clearFail(env, k);
          return J({ token: await makeToken(env) });
        }
        await addFail(env, k);
        return J({ error: "pin" }, 401);
      }

      if (p === "/api/state" || p === "/api/cmd") {
        const tok = (req.headers.get("authorization") || "").replace(/^Bearer /, "");
        if (!(await checkToken(env, tok))) return J({ error: "auth" }, 401);
        if (p === "/api/state") return J(await getState(env));
        const c = cleanCmd(await req.json().catch(() => null));
        if (!c) return J({ error: "bad" }, 400);
        await queueCmd(env, c);
        return J({ ok: true });
      }

      if (env.BALE_TOKEN && p === "/bale/" + (await sha256Hex(env.BALE_TOKEN)).slice(0, 24) && req.method === "POST") {
        const u = await req.json().catch(() => null);
        if (u) ctx.waitUntil(baleUpdate(env, ctx, u).catch((e) => console.log("bale", e)));
        return J({ ok: true });
      }

      if (env.BALE_TOKEN && p === "/setup" && req.method === "GET") {
        const k = "setup";
        if (await limited(env, k)) return J({ error: "wait" }, 429);
        if (url.searchParams.get("pin") !== String(env.PANEL_PIN)) { await addFail(env, k); return J({ error: "pin" }, 401); }
        const hook = url.origin + "/bale/" + (await sha256Hex(env.BALE_TOKEN)).slice(0, 24);
        return J({ webhook: hook, bale: await bale(env, "setWebhook", { url: hook }) });
      }

      return J({ error: "not found" }, 404);
    } catch (e) {
      console.log("ERR", e && e.stack || e);
      return J({ error: "server" }, 500);
    }
  },
};
