/** ALUX SMART Cloudflare Worker: D1-backed device control + Bale bridge.
 * Secrets: DEVICE_KEY, ADMIN_TOKEN, BALE_BOT_TOKEN
 * Variables: BALE_ADMIN_IDS
 * D1 binding: DB
 */
const headers = {"content-type":"application/json; charset=utf-8","cache-control":"no-store","access-control-allow-origin":"*","access-control-allow-methods":"GET,POST,OPTIONS","access-control-allow-headers":"content-type,authorization,x-device-key"};
const json=(v,s=200)=>new Response(JSON.stringify(v),{status:s,headers});
const bad=(m,s=400)=>json({ok:false,error:m},s);
function deviceAuth(r,e){return !!e.DEVICE_KEY && r.headers.get('x-device-key')===e.DEVICE_KEY;}
function adminAuth(r,e){const h=r.headers.get('authorization')||'';return !!e.ADMIN_TOKEN && h===`Bearer ${e.ADMIN_TOKEN}`;}
function adminIds(e){return String(e.BALE_ADMIN_IDS||'').split(',').map(x=>x.trim()).filter(Boolean);}
function isAdmin(u,e){const m=u.message||u.edited_message||{};return adminIds(e).includes(String((m.from||{}).id??(m.chat||{}).id??''));}
async function bale(e,method,params={}){if(!e.BALE_BOT_TOKEN)throw Error('BALE_BOT_TOKEN is not configured');const r=await fetch(`https://tapi.bale.ai/bot${e.BALE_BOT_TOKEN}/${method}`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(params)});const d=await r.json();if(!r.ok||d.ok===false)throw Error(`Bale API error (${r.status})`);return d;}
export default {async fetch(request,env){
 const u=new URL(request.url),p=u.pathname;
 if(request.method==='OPTIONS')return new Response(null,{status:204,headers});
 if(request.method==='GET'&&p==='/health')return json({ok:true,service:'alux-smart-worker',storage:'D1'});
 try{
  // ESP32 reports telemetry and receives one queued command.
  if(request.method==='POST'&&p==='/device/sync'){
   if(!deviceAuth(request,env))return bad('unauthorized',401);
   const b=await request.json();
   const id=String(b.device_id||'alux-1').slice(0,64),r=Array.isArray(b.relays)?b.relays:[];
   if(r.length!==4||r.some(x=>x!==0&&x!==1))return bad('invalid relays');
   const temp=Number.isFinite(b.temperature)?b.temperature:null,ok=b.sensor_ok?1:0,now=Math.floor(Date.now()/1000);
   await env.DB.prepare(`INSERT INTO device_state(device_id,relay1,relay2,relay3,relay4,temperature,sensor_ok,online,last_seen,updated_at) VALUES(?,?,?,?,?,?,?,1,?,CURRENT_TIMESTAMP) ON CONFLICT(device_id) DO UPDATE SET relay1=excluded.relay1,relay2=excluded.relay2,relay3=excluded.relay3,relay4=excluded.relay4,temperature=excluded.temperature,sensor_ok=excluded.sensor_ok,online=1,last_seen=excluded.last_seen,updated_at=CURRENT_TIMESTAMP`).bind(id,...r,temp,ok,now).run();
   const cmd=await env.DB.prepare(`SELECT id,relay,value FROM device_commands WHERE device_id=? AND status='pending' ORDER BY id LIMIT 1`).bind(id).first();
   if(cmd)await env.DB.prepare(`UPDATE device_commands SET status='sent',executed_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending'`).bind(cmd.id).run();
   return json({ok:true,command:cmd?{id:cmd.id,relay:cmd.relay,value:cmd.value}:null});
  }
  if(p.startsWith('/api/')){
   if(!adminAuth(request,env))return bad('unauthorized',401);
   if(request.method==='GET'&&p==='/api/status'){
    const row=await env.DB.prepare(`SELECT * FROM device_state WHERE device_id='alux-1'`).first();
    if(row){row.online=(Math.floor(Date.now()/1000)-Number(row.last_seen||0))<15?1:0;}
    return json({ok:true,device:row||null});
   }
   if(request.method==='POST'&&p==='/api/command'){
    const b=await request.json(),relay=Number(b.relay),value=Number(b.value);
    if(!Number.isInteger(relay)||relay<1||relay>4||![0,1].includes(value))return bad('relay must be 1..4 and value 0/1');
    const result=await env.DB.prepare(`INSERT INTO device_commands(device_id,relay,value,status) VALUES('alux-1',?,?,'pending')`).bind(relay,value).run();
    return json({ok:true,id:result.meta.last_row_id,status:'queued'});
   }
   return bad('not found',404);
  }
  // Existing Bale bridge (kept compatible with current ESP32 cloud.py)
  if(!deviceAuth(request,env))return bad('unauthorized',401);
  if(request.method==='POST'&&p==='/setup/polling')return json({ok:true,polling:true,result:await bale(env,'deleteWebhook',{drop_pending_updates:false})});
  if(request.method==='GET'&&p==='/poll'){
   const raw=u.searchParams.get('offset'),offset=raw===null?undefined:Number(raw);
   if(offset!==undefined&&(!Number.isSafeInteger(offset)||offset<0))return bad('invalid offset');
   const result=await bale(env,'getUpdates',{timeout:0,limit:20,...(offset===undefined?{}:{offset})});
   const updates=Array.isArray(result.result)?result.result:[];
   return json({ok:true,result:{...result,result:updates.map(x=>isAdmin(x,env)?x:{update_id:x.update_id})}});
  }
  if(request.method==='POST'&&p==='/send'){
   const b=await request.json();if(!b?.chat_id||typeof b.text!=='string'||!b.text.trim())return bad('chat_id and text are required');
   const params={chat_id:b.chat_id,text:b.text.slice(0,4000)};if(b.reply_markup&&typeof b.reply_markup==='object')params.reply_markup=b.reply_markup;
   return json({ok:true,result:await bale(env,'sendMessage',params)});
  }
  return bad('not found',404);
 }catch(e){return json({ok:false,error:String(e?.message||e)},502);}
}};
