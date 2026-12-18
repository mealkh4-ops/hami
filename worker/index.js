/**
 * ALUX SMART - stateless Bale bridge.
 * Required secrets: BALE_BOT_TOKEN, DEVICE_KEY
 * Required variable: BALE_ADMIN_IDS (comma-separated numeric user IDs)
 * No D1, KV or Durable Objects.
 */
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
});

function authorized(request, env) {
  const key = request.headers.get("x-device-key") || "";
  return !!env.DEVICE_KEY && key === env.DEVICE_KEY;
}
function adminIds(env) {
  return String(env.BALE_ADMIN_IDS || "").split(",").map(x => x.trim()).filter(Boolean);
}
function isAdmin(update, env) {
  const msg = update.message || update.edited_message || {};
  const from = msg.from || {};
  const chat = msg.chat || {};
  const id = String(from.id ?? chat.id ?? "");
  return id && adminIds(env).includes(id);
}
async function bale(env, method, params = {}) {
  if (!env.BALE_BOT_TOKEN) throw new Error("BALE_BOT_TOKEN is not configured");
  const url = `https://tapi.bale.ai/bot${env.BALE_BOT_TOKEN}/${method}`;
  const response = await fetch(url, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(params)
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(`Bale API error (${response.status})`);
  return data;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health")
      return json({ ok: true, service: "alux-smart-bale-bridge", storage: "stateless" });

    if (!authorized(request, env)) return json({ ok: false, error: "unauthorized" }, 401);
    try {
      if (request.method === "POST" && url.pathname === "/setup/polling") {
        // getUpdates cannot be used while a webhook is active.
        const result = await bale(env, "deleteWebhook", { drop_pending_updates: false });
        return json({ ok: true, polling: true, result });
      }

      if (request.method === "GET" && url.pathname === "/poll") {
        const raw = url.searchParams.get("offset");
        const offset = raw === null ? undefined : Number(raw);
        if (offset !== undefined && (!Number.isSafeInteger(offset) || offset < 0))
          return json({ ok: false, error: "invalid offset" }, 400);
        const result = await bale(env, "getUpdates", { timeout: 0, limit: 20, ...(offset === undefined ? {} : { offset }) });
        const updates = Array.isArray(result.result) ? result.result : [];
        // Never forward messages from users not explicitly listed as administrators.
        const safeUpdates = updates.map(update =>
          isAdmin(update, env) ? update : { update_id: update.update_id }
        );
        return json({ ok: true, result: { ...result, result: safeUpdates } });
      }
      if (request.method === "POST" && url.pathname === "/send") {
        const body = await request.json();
        if (!body || !body.chat_id || typeof body.text !== "string" || !body.text.trim())
          return json({ ok: false, error: "chat_id and text are required" }, 400);
        const params = { chat_id: body.chat_id, text: body.text.slice(0, 4000) };
        if (body.reply_markup && typeof body.reply_markup === 'object') params.reply_markup = body.reply_markup;
        const result = await bale(env, "sendMessage", params);
        return json({ ok: true, result });
      }
      return json({ ok: false, error: "not found" }, 404);
    } catch (error) {
      return json({ ok: false, error: String(error?.message || error) }, 502);
    }
  }
};
