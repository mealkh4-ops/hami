/**
 * ALUX SMART — stateless Bale bridge for Cloudflare Workers
 *
 * Routes:
 *   GET  /health
 *   GET  /poll?offset=<integer>       (ESP32 device key required)
 *   POST /send                         (ESP32 device key required)
 *
 * Required Worker secrets/variables:
 *   BALE_BOT_TOKEN  Secret
 *   DEVICE_KEY      Secret (long random value; same value in cloud_config.py)
 *   BALE_ADMIN_IDS  Variable: comma-separated numeric Bale user/chat IDs
 *
 * No D1, KV, Durable Objects, or persistent cloud storage.
 */
const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8",
               "cache-control": "no-store" }
  });

function authorized(request, env) {
  const key = request.headers.get("x-device-key") || "";
  return !!env.DEVICE_KEY && key === env.DEVICE_KEY;
}

async function bale(env, method, params = {}) {
  if (!env.BALE_BOT_TOKEN) throw new Error("BALE_BOT_TOKEN is not configured");
  const url = `https://tapi.bale.ai/bot${env.BALE_BOT_TOKEN}/${method}`;
  const response = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(params)
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) {
    throw new Error(`Bale API error (${response.status}): ${JSON.stringify(data)}`);
  }
  return data;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "alux-smart-bale-bridge", storage: "stateless" });
    }
    if (!authorized(request, env)) return json({ ok: false, error: "unauthorized" }, 401);

    try {
      if (request.method === "GET" && url.pathname === "/poll") {
        const raw = url.searchParams.get("offset");
        const offset = raw === null ? undefined : Number(raw);
        if (offset !== undefined && (!Number.isSafeInteger(offset) || offset < 0))
          return json({ ok: false, error: "invalid offset" }, 400);

        const params = { timeout: 0, limit: 20 };
        if (offset !== undefined) params.offset = offset;
        const result = await bale(env, "getUpdates", params);
        return json({ ok: true, result });
      }

      if (request.method === "POST" && url.pathname === "/send") {
        const body = await request.json();
        if (!body || !body.chat_id || typeof body.text !== "string" || !body.text.trim())
          return json({ ok: false, error: "chat_id and text are required" }, 400);
        const result = await bale(env, "sendMessage", {
          chat_id: body.chat_id,
          text: body.text.slice(0, 4000)
        });
        return json({ ok: true, result });
      }

      return json({ ok: false, error: "not found" }, 404);
    } catch (error) {
      return json({ ok: false, error: String(error?.message || error) }, 502);
    }
  }
};
