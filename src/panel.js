// Remote web panel (served at "/"). Avoid backticks and dollar-brace in the HTML below.
export const PANEL = String.raw`<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#05080b"><title>Alux Smart | کنترل از راه دور</title>
<style>
:root{--a:#2fd48a;--bg:#05080b;--c:#121a22;--l:#26323f;--t:#edf2f7;--m:#93a3b5}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(700px 400px at 90% -5%,#2fd48a33,transparent 65%),var(--bg);color:var(--t);font:15px/1.7 system-ui,Tahoma,sans-serif;text-align:center}
main{max-width:560px;margin:auto;padding:18px}
h1{margin:6px 0 2px;font-size:24px}.sub{color:var(--m);font-size:13px}
.pill{display:inline-block;margin:10px 0;padding:5px 14px;border-radius:99px;border:1px solid var(--l);font-size:13px;font-weight:700}
.pill.on{color:var(--a);border-color:var(--a)}.pill.off{color:#ff6673;border-color:#ff6673}
.temp{font-size:64px;font-weight:300;direction:ltr}.temp small{font-size:20px;color:var(--a)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px}
.dev{background:var(--c);border:1px solid var(--l);border-radius:24px;padding:18px 10px}
.dev.is{border-color:var(--a);box-shadow:0 14px 34px -18px var(--a)}
.dev h3{margin:0 0 10px;font-size:17px}.st{color:var(--m);font-weight:700;margin-bottom:12px}.dev.is .st{color:var(--a)}
.sw{width:58px;height:32px;border:0;border-radius:32px;background:#2a3440;position:relative;cursor:pointer}
.sw:after{content:"";position:absolute;top:4px;right:4px;width:24px;height:24px;border-radius:50%;background:#fff;transition:right .15s}
.sw.on{background:var(--a)}.sw.on:after{right:30px}.sw:disabled{opacity:.5}
.row{display:flex;gap:10px;margin-top:14px}
button.b{flex:1;padding:13px;border-radius:16px;border:1px solid var(--l);background:var(--c);color:var(--t);font:inherit;font-weight:700;cursor:pointer}
button.b.p{background:var(--a);color:#06140d;border:0}
.card{background:var(--c);border:1px solid var(--l);border-radius:24px;padding:22px;margin-top:40px}
input{width:100%;padding:14px;border-radius:14px;border:1px solid var(--l);background:#0c1218;color:var(--t);text-align:center;font-size:22px;letter-spacing:8px;margin:14px 0}
.err{color:#ff6673;min-height:22px;font-size:13px}
.tm{display:flex;gap:8px;margin-top:10px;align-items:center;justify-content:center;flex-wrap:wrap}
.tm select,.tm input{width:auto;padding:10px;font-size:15px;letter-spacing:0;margin:0;border-radius:12px;border:1px solid var(--l);background:#0c1218;color:var(--t)}
.tm input{width:80px}
[hidden]{display:none!important}
</style></head><body><main>
<div id="login" class="card"><h1>Alux Smart</h1><div class="sub">رمز ۴ رقمی پنل را وارد کنید</div>
<input id="pin" type="tel" inputmode="numeric" maxlength="4" autocomplete="off"><div class="err" id="err"></div>
<button class="b p" style="width:100%" onclick="doLogin()">ورود</button></div>
<div id="app" hidden>
<h1>Alux Smart</h1><div class="sub">کنترل از راه دور</div>
<div class="pill off" id="pill">در حال اتصال…</div>
<div class="temp"><span id="temp">--</span><small>°C</small></div>
<div class="grid" id="grid"></div>
<div class="card" style="margin-top:14px;padding:16px"><div class="sub">تایمر سریع</div>
<div class="tm"><select id="tch"><option value="1">کانال ۱</option><option value="2">کانال ۲</option><option value="3">کانال ۳</option><option value="4">کانال ۴</option></select>
<input id="tmin" type="number" min="1" max="720" value="30" inputmode="numeric"><span class="sub">دقیقه دیگر</span>
<select id="tmode"><option value="1">روشن شود</option><option value="0">خاموش شود</option></select></div>
<div class="row"><button class="b p" onclick="timer()">ثبت تایمر</button></div></div>
<div class="row"><button class="b" onclick="allOff()">⛔ خاموش کردن همه</button><button class="b" onclick="logout()">خروج</button></div>
</div>
<script>
var tok=localStorage.getItem("alux-r-token")||"",st=null,busy=false;
function $(i){return document.getElementById(i)}
function api(path,body){
  return fetch(path,{method:body?"POST":"GET",headers:{"authorization":"Bearer "+tok,"content-type":"application/json"},body:body?JSON.stringify(body):undefined})
   .then(function(r){if(r.status===401){logout();throw new Error("auth")}return r.json()});
}
function fa(n){return String(n).replace(/[0-9]/g,function(d){return "۰۱۲۳۴۵۶۷۸۹"[d]})}
function norm(s){return s.replace(/[۰-۹]/g,function(d){return d.charCodeAt(0)-1776})}
function doLogin(){
  var pin=norm($("pin").value);$("err").textContent="";
  fetch("/api/login",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({pin:pin})})
   .then(function(r){return r.json().then(function(j){return [r.status,j]})})
   .then(function(x){
     if(x[1].token){tok=x[1].token;localStorage.setItem("alux-r-token",tok);show()}
     else{$("err").textContent=x[0]===429?"چند بار اشتباه زدید؛ یک دقیقه صبر کنید":"رمز اشتباه است";$("pin").value=""}
   }).catch(function(){$("err").textContent="خطای ارتباط"});
}
$("pin").addEventListener("input",function(){this.value=norm(this.value).replace(/\D/g,"").slice(0,4);if(this.value.length===4)doLogin()});
function logout(){tok="";localStorage.removeItem("alux-r-token");$("app").hidden=true;$("login").hidden=false;$("pin").value=""}
function show(){$("login").hidden=true;$("app").hidden=false;build();poll()}
function build(){
  var h="";for(var i=1;i<=4;i++)h+='<div class="dev" id="d'+i+'"><h3>کانال '+fa(i)+'</h3><div class="st" id="s'+i+'">—</div><button class="sw" id="w'+i+'" onclick="toggle('+i+')"></button></div>';
  $("grid").innerHTML=h;
}
function draw(){
  if(!st)return;
  var p=$("pill");p.className="pill "+(st.online?"on":"off");
  p.textContent=st.online?"● دستگاه آنلاین":"● دستگاه آفلاین"+(st.age!==null?" ("+fa(st.age)+" ثانیه پیش)":"");
  $("temp").textContent=(st.temp===null||!st.ok)?"--":Number(st.temp).toFixed(1);
  for(var i=1;i<=4;i++){var on=!!st.relays[i-1];
    $("d"+i).className="dev"+(on?" is":"");$("s"+i).textContent=on?"روشن":"خاموش";$("w"+i).className="sw"+(on?" on":"");}
}
function poll(){
  if(!tok||$("app").hidden||document.hidden)return;
  api("/api/state").then(function(s){if(!busy){st=s;draw()}}).catch(function(){});
}
function send(c){
  busy=true;
  return api("/api/cmd",c).then(function(){setTimeout(function(){busy=false;poll()},3500)}).catch(function(){busy=false});
}
function toggle(i){
  if(!st)return;var v=st.relays[i-1]?0:1;
  st.relays[i-1]=!!v;draw();$("w"+i).disabled=true;setTimeout(function(){$("w"+i).disabled=false},3500);
  send({t:"relay",ch:i,v:v});
}
function allOff(){if(confirm("همه کانال‌ها خاموش شوند؟"))send({t:"alloff"})}
function timer(){
  var m=parseInt($("tmin").value,10);if(!(m>=1&&m<=720)){alert("زمان باید بین ۱ تا ۷۲۰ دقیقه باشد");return}
  send({t:"timer",ch:parseInt($("tch").value,10),v:parseInt($("tmode").value,10),sec:m*60}).then(function(){alert("تایمر ارسال شد")});
}
setInterval(poll,3000);document.addEventListener("visibilitychange",poll);
if(tok)show();
</script></main></body></html>`;
