// 美股觀測站：FB、Threads 發文網頁。草稿、影片直接讀公開網站上的資料，改過的文字、發布紀錄和加密後的權杖存在 Desk（Durable Object）。
// Secrets：LOGIN_PASSWORD 登入密碼、SESSION_KEY 簽章與加密
import { DurableObject } from "cloudflare:workers";
import PAGE from "./index.html";
import LOGIN from "./login.html";
import PRIVACY from "./privacy.html";
import LOGO from "./logo.png";
import ICON from "./icon.png";

const PAGE_NAME = "美股觀測站24H", THREADS_NAME = "usstock24h", SITE = "https://usstock24.net";
const START = "2026-12-28";      // 這天以前的貼文都是手動發的，不列出來
const SUBSCRIBE = "https://www.youtube.com/@usstock24?sub_confirmation=1";
const DAYS = 30, MAX = 60 * 1024 * 1024, KEEP = 90 * 864e5, WAIT = 15 * 60e3, DAY = 864e5, LIMIT = 500;
const enc = new TextEncoder(), dec = new TextDecoder();
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const b64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b)));
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
class Bad extends Error {}      // 可以直接給使用者看
class Lost extends Error {}     // 連線中斷，不知道對方有沒有收到

async function sign(key, text) {
  const k = await crypto.subtle.importKey("raw", enc.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(text)));
}
const same = async (key, a, b) => crypto.subtle.timingSafeEqual(await sign(key, a), await sign(key, b));
const sessionKey = (env) => env.SESSION_KEY + "\n" + env.LOGIN_PASSWORD;      // 換密碼會讓所有登入失效
const ready = (env) => (env.LOGIN_PASSWORD || "").length >= 12 && (env.SESSION_KEY || "").length >= 32;

async function newSession(env) {
  const v = `${Date.now() + DAYS * 864e5}.${crypto.randomUUID()}`;
  return `${v}.${b64(await sign(sessionKey(env), v)).replace(/[+/=]/g, "")}`;
}
async function loggedIn(req, env) {
  const c = (req.headers.get("Cookie") || "").match(/(?:^|;\s*)__Host-desk=([\w.-]+)/);
  const [exp, id, mac] = c ? c[1].split(".") : [];
  if (!mac || !(Number(exp) > Date.now())) return false;
  const want = b64(await sign(sessionKey(env), `${exp}.${id}`)).replace(/[+/=]/g, "");
  return same(env.SESSION_KEY, mac, want);
}
const HEAD = { "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
  "Strict-Transport-Security": "max-age=31536000", "X-Robots-Tag": "noindex" };
const json = (d, status = 200, more = {}) => new Response(JSON.stringify(d), { status, headers: { ...HEAD, "Content-Type": "application/json; charset=utf-8", ...more } });
function html(t, status = 200) {
  const n = crypto.randomUUID();
  return new Response(t.replaceAll("__NONCE__", n), { status, headers: { ...HEAD, "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": `default-src 'none'; img-src 'self'; media-src 'self' ${SITE}; connect-src 'self'; manifest-src 'self'; worker-src 'self'; style-src 'nonce-${n}'; script-src 'nonce-${n}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` } });
}

// ---- 手機提醒 ----
const AGAIN = 20 * 60e3 - 30e3, STALE = 4 * 3600e3;      // YouTube 一公開就提醒，20 分鐘後還沒發提醒第二次（少 30 秒，避免檢查時間差一點就晚 5 分鐘）；超過 4 小時就不提醒
const PUSH_HOSTS = /^(fcm\.googleapis\.com|([\w-]+\.)*push\.apple\.com|([\w-]+\.)*push\.services\.mozilla\.com|([\w-]+\.)*notify\.windows\.com)$/;
const url64 = (b) => b64(b).replace(/\+/g, "-").replace(/\//g, "_").replace(/=/g, "");
const unurl64 = (s) => unb64(s.replace(/-/g, "+").replace(/_/g, "/"));
const join = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let k = 0; for (const x of a) { o.set(x, k); k += x.length; } return o; };
async function mac(key, data) {
  const k = await crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, data));
}
// 依 RFC 8291 加密通知內容，只有那支手機解得開
async function seal(text, { p256dh, auth }) {
  const EC = { name: "ECDH", namedCurve: "P-256" }, theirs = unurl64(p256dh), one = Uint8Array.of(1);
  const mine = await crypto.subtle.generateKey(EC, true, ["deriveBits"]), pub = new Uint8Array(await crypto.subtle.exportKey("raw", mine.publicKey));
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: await crypto.subtle.importKey("raw", theirs, EC, false, []) }, mine.privateKey, 256));
  const ikm = await mac(await mac(unurl64(auth), shared), join(enc.encode("WebPush: info\0"), theirs, pub, one));
  const salt = crypto.getRandomValues(new Uint8Array(16)), prk = await mac(salt, ikm);
  const cek = (await mac(prk, join(enc.encode("Content-Encoding: aes128gcm\0"), one))).slice(0, 16), iv = (await mac(prk, join(enc.encode("Content-Encoding: nonce\0"), one))).slice(0, 12);
  const k = await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const body = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, k, join(enc.encode(text), Uint8Array.of(2))));
  return join(salt, Uint8Array.of(0, 0, 16, 0, 65), pub, body);
}
// 手機端：收到通知就顯示，點了打開那一則
const SW = `self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch {}
  e.waitUntil(self.registration.showNotification(d.title || "發文提醒", { body: d.body || "有貼文可以發了", icon: "/icon.png", tag: d.id || "desk", renotify: true, data: { id: d.id || "" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const id = e.notification.data.id;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((all) => {
    if (all[0]) { all[0].postMessage({ id }); return all[0].focus(); }
    return self.clients.openWindow("/#" + id);
  }));
});`;
const MANIFEST = { name: "發文｜美股觀測站", short_name: "美股發文", start_url: "/", scope: "/", display: "standalone", background_color: "#f6fbff", theme_color: "#f6fbff",
  icons: [{ src: "/icon.png", sizes: "512x512", type: "image/png" }] };

export default {
  // 每 5 分鐘檢查一次有沒有該發還沒發的
  async scheduled(_, env) { if (ready(env)) await env.DESK.get(env.DESK.idFromName("desk")).remind(); },
  async fetch(req, env) {
    const url = new URL(req.url), path = url.pathname, desk = env.DESK.get(env.DESK.idFromName("desk"));
    if (!ready(env)) return new Response("還沒設定完成", { status: 503, headers: HEAD });
    if (path === "/logo.png") return new Response(LOGO, { headers: { ...HEAD, "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } });
    if (path === "/icon.png") return new Response(ICON, { headers: { ...HEAD, "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } });
    if (path === "/sw.js") return new Response(SW, { headers: { ...HEAD, "Content-Type": "text/javascript; charset=utf-8" } });
    if (path === "/manifest.webmanifest") return new Response(JSON.stringify(MANIFEST), { headers: { ...HEAD, "Content-Type": "application/manifest+json; charset=utf-8" } });
    if (path === "/privacy" && ["GET", "HEAD"].includes(req.method)) return html(PRIVACY);      // 公開，Meta 應用程式要用
    if (req.method === "POST" && req.headers.get("Origin") !== url.origin) return json({ error: "不允許" }, 403);
    if (path === "/login" && req.method === "POST") {
      const ip = req.headers.get("CF-Connecting-IP") || "local", wait = await desk.tries(ip);
      if (wait) return json({ error: `錯誤太多次，請 ${wait} 分鐘後再試` }, 429);
      const { password } = await req.json().catch(() => ({}));
      if (typeof password !== "string" || password.length > 200 || !(await same(env.SESSION_KEY, password, env.LOGIN_PASSWORD))) return json({ error: "密碼不對" }, 401);
      await desk.passed(ip);
      return json({ ok: true }, 200, { "Set-Cookie": `__Host-desk=${await newSession(env)}; Path=/; Max-Age=${DAYS * 86400}; HttpOnly; Secure; SameSite=Strict` });
    }
    if (!(await loggedIn(req, env))) return path === "/" ? html(LOGIN) : json({ error: "請重新登入" }, 401);
    if (path === "/") return html(PAGE);
    if (path === "/logout" && req.method === "POST") return json({ ok: true }, 200, { "Set-Cookie": "__Host-desk=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict" });
    return desk.fetch(req);
  },
};

const clean = (s) => String(s).replace(/(access_token|client_secret|fb_exchange_token)=[^&\s'")]+/g, "$1=…");
const stamp = () => new Date(Date.now() + 8 * 3600e3).toISOString().slice(5, 16).replace("-", "/").replace("T", " ");
const isLive = (url, at) => !!url && !(Date.parse(at) > Date.now());
// Threads 的上限是 500 字，表情符號用 UTF-8 位元組計算
const size = (s) => [...s].reduce((n, c) => n + (/\p{Extended_Pictographic}/u.test(c) ? enc.encode(c).length : 1), 0);

// 要留言的連結，和網站 threads-draft.html 的 findLinks 相同：早上放長影片＋Shorts，下午只放 Shorts
function linksOf(d, videos, short) {
  const noon = Date.parse(d.date + "T12:00:00+08:00"), week = new Date(noon).getUTCDay(), links = [];
  let missing = false;
  if (Number(d.slot.slice(11, 13)) < 12) {
    const recap = week <= 1, date = week === 1 ? new Date(noon - DAY).toISOString().slice(0, 10) : d.date;
    const v = videos.find((x) => x.date === date && (x.series === "美股一週回顧") === recap);
    missing = !isLive(v?.youtube?.url, v?.publishAt);
    if (!missing) links.push({ long: true, url: v.youtube.url, lead: week === 1 ? "上週完整回顧看這支一週回顧影片 👇" : week === 0 ? "上週完整回顧看今早的一週回顧影片 👇" : "完整分析看今早的長影片 👇" });
  }
  if (short?.url) links.push({ url: short.url, lead: "一分鐘重點看這則 Shorts 👇" });
  return { links, missing };
}

export class Desk extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.db = ctx.storage;
    this.busy = new Set();      // 正在補留言的，alarm 不要當成中斷
    const t = env.TEST_BASE;    // 測試用的假網站與假 Meta
    this.site = t || SITE;
    this.graph = t ? t + "/g" : "https://graph.facebook.com/v27.0";
    this.rupload = t ? t + "/up" : "https://rupload.facebook.com/video-upload/v27.0";
    this.threads = t ? t + "/t" : "https://graph.threads.com";
    this.oembed = t ? t + "/oembed" : "https://www.youtube.com/oembed";
    this.poll = t ? 200 : 8000;
    this.again = t ? 1500 : AGAIN;
  }

  // ---- 登入次數：同一個來源 15 分鐘內 5 次，全部來源一小時 60 次 ----
  async tries(ip) {
    const now = Date.now();
    for (const [k, t] of await this.db.list({ prefix: "try:" })) if (now - t.at(-1) > 3600e3) await this.db.delete(k);
    for (const [k, n, span] of [["try:" + ip, 5, 15 * 60e3], ["try:*", 60, 3600e3]]) {
      const t = ((await this.db.get(k)) || []).filter((x) => now - x < span);
      if (t.length >= n) return Math.ceil((span - (now - t[0])) / 60e3);
      await this.db.put(k, [...t, now]);
    }
    return 0;
  }
  async passed(ip) { await this.db.delete("try:" + ip); }

  // ---- 權杖：加密後才存。name 是 page（粉專）或 threads ----
  async box() {
    const h = await crypto.subtle.digest("SHA-256", enc.encode("tokens\n" + this.env.SESSION_KEY));
    return crypto.subtle.importKey("raw", h, "AES-GCM", false, ["encrypt", "decrypt"]);
  }
  async lock(name, p) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    await this.db.put(name, { iv: b64(iv), data: b64(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await this.box(), enc.encode(JSON.stringify(p)))) });
  }
  async open(name) {
    const p = await this.db.get(name);
    if (!p) return null;
    try { return JSON.parse(dec.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(p.iv) }, await this.box(), unb64(p.data)))); } catch { return null; }
  }

  async call(method, url, { form, query, ...o } = {}) {
    const who = url.startsWith(this.threads) ? "Threads" : "Facebook";
    if (query) url += "?" + new URLSearchParams(query);
    if (form) o.body = new URLSearchParams(form);
    let r, d;
    try { r = await fetch(url, { method, redirect: "manual", signal: AbortSignal.timeout(o.body && !form ? 180e3 : 45e3), ...o }); d = await r.json(); }
    catch { throw new Lost(`連不上 ${who}`); }
    if (r.status >= 500) throw new Lost(`${who} 暫時異常（${r.status}）`);
    if (!r.ok || d?.error) {
      const e = typeof d?.error === "object" ? d.error : {};
      throw new Bad(`${who} 不接受：${clean(e.error_user_msg || e.message || d?.error_message || d?.debug_info?.message || r.status)}${e.code ? `（代碼 ${e.code}）` : ""}`);
    }
    return d;
  }

  async connect({ app, secret, token }) {
    [app, secret, token] = [app, secret, token].map((x) => String(x || "").trim());
    if (!/^\d+$/.test(app) || !secret || !token) throw new Bad("三格都要填，應用程式編號是一串數字");
    const long = (await this.call("GET", this.graph + "/oauth/access_token", { query: { grant_type: "fb_exchange_token", client_id: app, client_secret: secret, fb_exchange_token: token } })).access_token;
    const pages = (await this.call("GET", this.graph + "/me/accounts", { query: { fields: "id,name,access_token", limit: 100, access_token: long } })).data || [];
    const hit = pages.filter((p) => String(p.name).replace(/\s/g, "") === PAGE_NAME && p.access_token);
    if (hit.length !== 1) throw new Bad(`這組權杖看得到的粉專是：${pages.map((p) => p.name).join("、") || "沒有"}。產生權杖時要勾選「美股觀測站 24H」`);
    await this.lock("page", { id: hit[0].id, name: hit[0].name, token: hit[0].access_token });      // 不存應用程式密鑰
  }
  async connectThreads({ token, secret }) {
    token = String(token || "").trim(); secret = String(secret || "").trim();
    if (!token) throw new Bad("請貼上 Threads 存取權杖");
    let left = 60 * DAY;
    if (secret) {      // 拿到的是一小時的短期權杖才需要密鑰
      const d = await this.call("GET", this.threads + "/access_token", { query: { grant_type: "th_exchange_token", client_secret: secret, access_token: token } });
      token = d.access_token; left = d.expires_in * 1000;
    }
    const me = await this.call("GET", this.threads + "/v1.0/me", { query: { fields: "id,username", access_token: token } });
    if (me.username !== THREADS_NAME) throw new Bad(`這組權杖是 @${me.username} 的，要用 @${THREADS_NAME}`);
    await this.lock("threads", { id: me.id, name: me.username, token, fresh: Date.now(), until: Date.now() + left });
    if (!(await this.db.getAlarm())) await this.db.setAlarm(Date.now() + DAY);
  }
  async renew() {      // 每週換新一次，避免 60 天到期；失敗就隔天再試
    const t = await this.open("threads");
    if (!t || Date.now() - t.fresh < 7 * DAY) return;
    try {
      const d = await this.call("GET", this.threads + "/refresh_access_token", { query: { grant_type: "th_refresh_token", access_token: t.token } });
      if (await this.db.get("threads")) await this.lock("threads", { ...t, token: d.access_token, fresh: Date.now(), until: Date.now() + d.expires_in * 1000 });
    } catch (e) { console.error("Threads 權杖沒有更新", clean(e.message)); }
  }

  // ---- 草稿：讀網站公開資料，10 秒內不重讀 ----
  async source() {
    if (this.cache && Date.now() - this.cache.at < 10e3) return this.cache;
    const get = async (n) => {
      const r = await fetch(`${this.site}/data/${n}.json?t=${Date.now()}`, { signal: AbortSignal.timeout(20e3) });
      if (!r.ok) throw new Error(n);
      return r.json();
    };
    try {
      const [t, l, r] = await Promise.all(["threads", "longform", "reports"].map(get));
      this.cache = { at: Date.now(), drafts: t.drafts, videos: l.videos, reports: r.reports };
    } catch { if (!this.cache) throw new Bad("讀不到網站上的草稿，請稍後再試"); }
    return this.cache;
  }
  async posts() {      // 每份草稿 → 影片資訊＋可以發的貼文（fb、t0＝Threads）
    const { drafts, videos, reports } = await this.source(), recs = await this.db.list({ prefix: "rec:" }), out = [];
    for (const d of drafts) {
      if (d.date < (this.env.TEST_START || START) || !/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(d.slot || "")) continue;
      const rep = reports.find((r) => r.slot === d.slot), yt = rep?.youtube, { links, missing } = linksOf(d, videos, yt);
      const key = d.slot.slice(0, 10).replaceAll("-", "") + "-" + d.slot.slice(11, 16).replace(":", ""), at = Math.max(Date.parse(d.slot), Date.parse(yt?.publishAt) || 0);
      const join = (...x) => x.filter(Boolean).join("\n\n"), say = (l) => `${l.lead}\n${l.url}`, long = links.find((l) => l.long);
      const video = /^videos\/[\w-]+\.mp4$/.test(rep?.video || "") ? rep.video : null, base = { key, at, video, yt: yt?.id };
      const make = (kind, text, comment, p, more) => {
        const id = `${key}-${kind}`, rec = recs.get("rec:" + id) || {};
        return { ...base, id, kind, original: text, reply0: comment, text: rec.draft ?? text, comment: rec.reply ?? comment, answer: p.answer?.text, rec, ...more };
      };
      const items = [];
      if (d.facebook) items.push(make("fb", join(d.facebook, d.greeting, d.posts[0].question + "\n留言告訴我你的看法。"),
        join(long && say(long), `每天帶你看懂美股，完整影片都在 YouTube，免費訂閱 👇\n${SUBSCRIBE}`), d.posts[0]));
      const t = d.posts[0];
      items.push(make("t0", join(t.body, d.greeting, t.question), links.map(say).join("\n\n"), t, { topic: t.topic }));
      out.push({ key, at, title: d.title, series: d.series || "", video: video && `${SITE}/${video}`, open: !!yt && at <= Date.now(), missing, items });
    }
    return out.sort((a, b) => b.key.localeCompare(a.key));
  }
  async item(id) {
    const i = (await this.posts()).flatMap((p) => p.items).find((x) => x.id === id);
    if (!i) throw new Bad("找不到這則貼文，請重新整理");
    return i;
  }
  save(id, rec) { return this.db.put("rec:" + id, rec); }
  rec(id) { return this.db.get("rec:" + id).then((r) => r || {}); }
  async state() {
    const [p, t, inline, clip] = [await this.open("page"), await this.open("threads"), !!(await this.db.get("inline")), (await this.db.get("clip")) !== false];
    const subs = await this.db.list({ prefix: "push:" }), nudges = await this.db.list({ prefix: "nudge:" });
    const posts = (await this.posts()).map((d) => ({ ...d, nudge: nudges.get("nudge:" + d.key), items: d.items.map(({ id, kind, text, comment, answer, topic, rec }) =>
      ({ id, kind, text, comment, answer, topic, edited: "draft" in rec || "reply" in rec, posted: rec.posted, job: rec.job && { on: rec.job.on, say: rec.job.say, error: rec.job.error } })) }));
    return { posts, page: p && p.name, threads: t && "@" + t.name, until: t && t.until, inline, clip, pushKey: (await this.vapid()).pub, devices: subs.size, phones: [...subs.values()].map((s) => new URL(s.endpoint).hostname) };
  }

  // ---- 手機提醒 ----
  vapid() {      // 推播用的識別金鑰，第一次用到時產生，只留在這裡
    return this.ctx.blockConcurrencyWhile(async () => {
      let v = await this.db.get("vapid");
      if (!v) {
        const k = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
        v = { pub: url64(await crypto.subtle.exportKey("raw", k.publicKey)), key: await crypto.subtle.exportKey("jwk", k.privateKey) };
        await this.db.put("vapid", v);
      }
      return v;
    });
  }
  // 回傳 ok 已送出、gone 手機已取消、fail 沒送成
  async push(sub, msg) {
    const v = await this.vapid(), part = (o) => url64(enc.encode(JSON.stringify(o)));
    const head = part({ typ: "JWT", alg: "ES256" }) + "." + part({ aud: new URL(sub.endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: "https://usstock24.net" });
    const k = await crypto.subtle.importKey("jwk", v.key, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
    const jwt = head + "." + url64(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, k, enc.encode(head)));
    try {
      const r = await fetch(sub.endpoint, { method: "POST", redirect: "manual", signal: AbortSignal.timeout(15e3), body: await seal(JSON.stringify(msg), sub),
        headers: { Authorization: `vapid t=${jwt}, k=${v.pub}`, TTL: "3600", Urgency: "high", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream" } });
      if (!r.ok) console.warn("推播沒有送成", r.status);
      return r.ok ? "ok" : [404, 410].includes(r.status) ? "gone" : "fail";
    } catch (e) { console.warn("推播沒有送成", e.name); return "fail"; }
  }
  // 同一支 Shorts 的 FB 和 Threads 合成一則，只寫還沒發的
  async remind() {
    const now = Date.now(), subs = await this.db.list({ prefix: "push:" });
    if (!subs.size) return;
    let posts;
    try { posts = await this.posts(); } catch (e) { return console.warn("提醒：讀不到草稿", e.name); }
    for (const p of posts) {
      const wait = now - p.at, left = p.items.filter((i) => !i.rec.posted), k = "nudge:" + p.key;
      if (!p.open || wait > STALE || !left.length || p.items.some((i) => i.rec.job?.on)) continue;
      const n = (await this.db.get(k)) || { times: 0, last: 0 };
      if (n.times >= 2 || (n.times && now - n.last < this.again)) continue;
      await this.db.put(k, { times: n.times + 1, last: now });
      const where = left.map((i) => (i.kind === "fb" ? "FB" : "Threads")).join("、");
      const msg = { id: p.key, title: n.times || left.length < p.items.length ? `還沒發到 ${where}` : `可以發 ${where} 了`, body: p.title };
      const got = await Promise.all([...subs].map(async ([key, s]) => { const r = await this.push(s, msg); if (r === "gone") await this.db.delete(key); return r; }));
      const log = [...(n.log || []), { at: now, got }].slice(-5);      // 留紀錄，沒收到時查得到是沒送出還是手機沒顯示
      await this.db.put(k, got.includes("ok") ? { times: n.times + 1, last: now, log } : { ...n, log });      // 全都沒送成，下次再試
    }
    for (const [k] of await this.db.list({ prefix: "nudge:" })) if (!posts.some((p) => "nudge:" + p.key === k)) await this.db.delete(k);
  }
  async device(name, b) {
    const end = String(b.endpoint || ""), key = "push:" + url64(await crypto.subtle.digest("SHA-256", enc.encode(end)));
    if (name === "push-off") return void (await this.db.delete(key));
    if (name === "push-test") {
      const s = await this.db.get(key);
      if (!s) throw new Bad("這支手機還沒開啟提醒");
      const r = await this.push(s, { title: "測試通知", body: "提醒已開啟，到時間還沒發才會通知你" });
      if (r === "gone") await this.db.delete(key);
      if (r !== "ok") throw new Bad(r === "gone" ? "這支手機的提醒已失效，請重新開啟" : "通知沒有送出，請稍後再試");
      return;
    }
    let u;
    try { u = new URL(end); } catch { throw new Bad("手機給的通知網址不對"); }
    const test = this.env.TEST_BASE && end.startsWith(this.env.TEST_BASE + "/push/");
    if (!test && !(u.protocol === "https:" && !u.port && PUSH_HOSTS.test(u.hostname))) throw new Bad("這個瀏覽器的通知服務不支援");
    const { p256dh, auth } = b.keys || {};
    try { if (unurl64(p256dh).length !== 65 || unurl64(auth).length !== 16) throw 0; } catch { throw new Bad("手機給的通知金鑰不對"); }
    if (!(await this.db.get(key)) && (await this.db.list({ prefix: "push:" })).size >= 10) throw new Bad("最多 10 個裝置");
    await this.db.put(key, { endpoint: end, p256dh, auth });
  }

  // 只在真的改過時才存，沒改的會跟著網站上的草稿和連結更新
  async edit(i, b) {
    const r = await this.rec(i.id);
    for (const [k, v, was] of [["draft", b.text, i.original], ["reply", b.comment, i.reply0]]) {
      if (typeof v !== "string") continue;
      if (v === was) delete r[k]; else r[k] = v;
    }
    await this.save(i.id, r);
    return r;
  }

  // ---- 發布：交給 alarm 做，手機關掉也會做完 ----
  async start(id, ai) {
    const inline = !!(await this.db.get("inline")), clip = (await this.db.get("clip")) !== false;      // Threads 的兩個選項
    const i = await this.item(id), fb = i.kind === "fb";
    if (!(await this.open(fb ? "page" : "threads"))) throw new Bad(fb ? "還沒連接粉專" : "還沒連接 Threads");
    if (i.rec.posted) throw new Bad("這則已經發過了，不會重複發");
    if (i.rec.job?.on) throw new Bad("正在發布中");
    if (!i.yt || i.at > Date.now()) throw new Bad("YouTube 還沒公開，等公開後再發");
    if (fb && !i.video) throw new Bad("沒有影片檔");
    if (!i.text.trim()) throw new Bad("貼文是空的");
    const text = !fb && inline && i.comment.trim() ? `${i.text.trim()}\n\n${i.comment.trim()}` : i.text.trim(), reply = !fb && inline ? "" : i.comment.trim();
    if (!fb && Math.max(size(text), size(reply)) > LIMIT) throw new Bad(`文字超過 Threads 的 ${LIMIT} 字上限`);
    const r = await fetch(`${this.oembed}?format=json&url=${encodeURIComponent("https://www.youtube.com/shorts/" + i.yt)}`, { signal: AbortSignal.timeout(15e3) }).catch(() => null);
    if (r && [401, 403, 404].includes(r.status)) throw new Bad("YouTube 上看不到這支影片，可能還沒公開或已改成私人，先不發");
    const now = await this.rec(id);      // 等待期間可能有另一個分頁按了發布
    if (now.posted || now.job?.on) throw new Bad("正在發布，或已經發過了");
    await this.save(id, { ...now, job: { on: true, step: "wait", say: "準備中", text, reply, video: fb || clip ? i.video : null, topic: i.topic, ai } });
  }
  async publish(b) {
    const ids = [...new Set(b.ids)].slice(0, 3), bad = [];
    for (const id of ids) try { await this.start(id, [].concat(b.ai || []).includes(id)); } catch (e) { if (!(e instanceof Bad)) throw e; bad.push((id.endsWith("fb") ? "Facebook：" : "Threads：") + e.message); }
    if (bad.length < ids.length) await this.db.setAlarm(Date.now());
    if (bad.length) throw new Bad(bad.join("\n"));
  }
  async working() { return [...(await this.db.list({ prefix: "rec:" }))].filter(([, r]) => r.job?.on); }
  async alarm() {
    for (const [k, r] of await this.working()) { const id = k.slice(4); if (!this.busy.has(id)) await (id.endsWith("fb") ? this.reel(id, r) : this.thread(id, r)); }
    const left = (await this.working()).length;
    if (!left) {
      await this.renew();
      for (const [k] of await this.db.list({ prefix: "rec:" })) if (Date.now() - Date.parse(k.slice(4, 12).replace(/(....)(..)(..)/, "$1-$2-$3")) > KEEP) await this.db.delete(k);
    }
    await this.db.setAlarm(Date.now() + (left ? this.poll : DAY));
  }
  stop(id, r, error) { r.job = error ? { on: false, error } : { on: false }; return this.save(id, r); }
  step(id, r, step, say) { Object.assign(r.job, { step, say }); return this.save(id, r); }
  // 上次做到一半就中斷：還沒送出的可以重試，已送出的不重送
  broken(id, r) {
    if (r.job.step === "upload") return this.stop(id, r, "準備時中斷，還沒有發出，可以再按一次發布");
    if (r.job.step === "finish") return this.stop(id, r, "送出時中斷，不確定有沒有發出，請先去看一下");
    if (r.job.step === "comment") { r.posted.comment = "unsure"; return this.stop(id, r, "貼文已發布，但不確定留言有沒有送出，請去看一下"); }
  }
  failed(id, r, e) {
    const note = e instanceof Bad || e instanceof Lost ? e.message : "程式出錯：" + e.name;
    return this.stop(id, r, r.posted?.status === "unsure" ? note + "。不確定有沒有發出，請先去看一下" : note);
  }
  async reel(id, r) {
    const p = await this.open("page"), j = r.job;
    if (!p) return this.stop(id, r, "粉專連接已移除");
    const cut = this.broken(id, r); if (cut) return cut;
    try {
      if (j.step === "wait") {
        await this.step(id, r, "upload", "上傳影片");
        const v = await fetch(`${this.site}/${j.video}`, { signal: AbortSignal.timeout(60e3) }).catch(() => null), data = v?.ok && (v.headers.get("Content-Type") || "").startsWith("video/") ? await v.arrayBuffer() : null;
        if (!data || data.byteLength < 1000 || data.byteLength > MAX) throw new Bad("拿不到網站上的影片檔，還沒有發出，請稍後再試");
        const reel = String((await this.call("POST", `${this.graph}/${p.id}/video_reels`, { form: { upload_phase: "start", access_token: p.token } })).video_id);
        if (!/^\d+$/.test(reel)) throw new Bad("Facebook 給的影片編號不正常");
        await this.call("POST", `${this.rupload}/${reel}`, { body: data, headers: { Authorization: `OAuth ${p.token}`, offset: "0", file_size: String(data.byteLength), "Content-Type": "application/octet-stream" } });
        r.posted = { post: reel, url: "https://www.facebook.com/reel/" + reel, status: "unsure", at: stamp() };      // 先記下，之後中斷也不會重複發
        await this.step(id, r, "finish", "送出貼文");
        try {
          await this.call("POST", `${this.graph}/${p.id}/video_reels`, { form: { access_token: p.token, video_id: reel, upload_phase: "finish", video_state: "PUBLISHED", description: j.text, is_ai_generated: String(!!j.ai) } });
        } catch (e) { if (e instanceof Bad) delete r.posted; throw e; }
        j.since = Date.now();
        return await this.step(id, r, "process", "等 Facebook 處理影片");
      }
      let s = {};
      try { s = (await this.call("GET", `${this.graph}/${r.posted.post}`, { query: { fields: "status", access_token: p.token } })).status || {}; } catch (e) { if (!(e instanceof Lost)) throw e; }
      const f = s.publishing_phase || {};
      if (["error", "expired", "upload_failed"].includes(s.video_status) || f.status === "error") throw new Bad("Facebook 處理影片失敗");
      if (!(f.publish_status === "published" || (s.video_status === "ready" && ["complete", "completed"].includes(f.status)))) {
        if (Date.now() - j.since > WAIT) throw new Bad("Facebook 還在處理，請過幾分鐘再看");
        return;
      }
      await this.finish(id, r);
    } catch (e) { await this.failed(id, r, e); }
  }
  async makeThread(t, form) {      // 建立還沒公開的貼文，等它準備好；附影片時 Threads 要先抓檔和轉檔，最多等 5 分鐘
    const id = (await this.call("POST", `${this.threads}/v1.0/me/threads`, { form: { media_type: form.video_url ? "VIDEO" : "TEXT", ...form, access_token: t.token } })).id;
    for (let n = 0; n < (form.video_url ? 150 : 15); n++) {
      await sleep(this.poll / 4);
      const s = await this.call("GET", `${this.threads}/v1.0/${id}`, { query: { fields: "status,error_message", access_token: t.token } });
      if (s.status === "FINISHED") return id;
      if (["ERROR", "EXPIRED"].includes(s.status)) throw new Bad(`Threads 處理${form.video_url ? "影片" : "貼文"}失敗，還沒有發出（${s.error_message || s.status}）`);
    }
    throw new Bad("Threads 處理太久，還沒有發出，請再試一次");
  }
  sendThread(t, id) { return this.call("POST", `${this.threads}/v1.0/me/threads_publish`, { form: { creation_id: id, access_token: t.token } }); }
  async thread(id, r) {
    const t = await this.open("threads"), j = r.job;
    if (!t) return this.stop(id, r, "Threads 連接已移除");
    const cut = this.broken(id, r); if (cut) return cut;
    try {
      await this.step(id, r, "upload", j.video ? "等 Threads 處理影片" : "準備貼文");
      const topic = String(j.topic || "").replace(/[.&]/g, "").slice(0, 50), box = await this.makeThread(t, { text: j.text, ...(topic && { topic_tag: topic }), ...(j.video && { video_url: `${SITE}/${j.video}` }), ...(j.ai && { is_made_with_ai: "true" }) });
      r.posted = { status: "unsure", at: stamp() };
      await this.step(id, r, "finish", "送出貼文");
      try { r.posted.post = (await this.sendThread(t, box)).id; } catch (e) { if (e instanceof Bad) delete r.posted; throw e; }
      r.posted.status = "ok";      // 先記下來，後面讀網址失敗也不會重複發
      await this.save(id, r);
      try { r.posted.url = (await this.call("GET", `${this.threads}/v1.0/${r.posted.post}`, { query: { fields: "permalink", access_token: t.token } })).permalink; } catch {}
      await this.finish(id, r);
    } catch (e) { await this.failed(id, r, e); }
  }
  async finish(id, r) {
    r.posted.status = "ok";
    if (r.job.reply) { await this.step(id, r, "comment", "留言"); await this.reply(id, r, r.job.reply, "comment"); }
    await this.stop(id, r);
  }
  // 在自己的貼文底下留言；slot 是 comment（連結）或 answer（公布答案）
  async reply(id, r, text, slot) {
    const what = slot === "answer" ? "答案" : "留言";
    let sent = false;
    try {
      if (id.endsWith("fb")) { const p = await this.open("page"); sent = true; await this.call("POST", `${this.graph}/${r.posted.post}/comments`, { form: { message: text, access_token: p.token } }); }
      else { const t = await this.open("threads"), box = await this.makeThread(t, { text, reply_to_id: r.posted.post }); sent = true; await this.sendThread(t, box); }
      r.posted[slot] = "ok";
    } catch (e) {
      const lost = sent && e instanceof Lost;
      r.posted[slot] = lost ? "unsure" : "failed";
      throw new Bad(lost ? `貼文已發布，但不確定${what}有沒有送出，請去看一下` : `貼文已發布，但${what}沒有成功。${e.message}`);
    }
  }

  async act(name, b) {
    if (name === "connect") return this.connect(b);
    if (name === "connect-threads") return this.connectThreads(b);
    if (name === "disconnect") return void (await this.db.delete(b.what === "threads" ? "threads" : "page"));
    if (name === "inline" || name === "clip") return this.db.put(name, !!b.on);
    if (name === "publish") return this.publish(b);
    if (["push-on", "push-off", "push-test"].includes(name)) return this.device(name, b);
    const i = await this.item(b.id), r = await this.rec(i.id);
    if (r.job?.on) throw new Bad("正在發布中，請等一下");
    if (name === "save") return this.edit(i, b);
    if (name === "reset") { delete r.draft; delete r.reply; return this.save(i.id, r); }
    if (name === "manual") { r.posted = { ...(r.posted || {}), status: "ok", manual: true, at: stamp() }; return this.stop(i.id, r); }
    if (name === "unmark") { delete r.posted; return this.stop(i.id, r); }
    if (name === "comment" || name === "answer") {
      const text = (name === "answer" ? i.answer : i.comment) || "", p = await this.open(i.kind === "fb" ? "page" : "threads");
      if (!p || !r.posted?.post || r.posted.status !== "ok" || r.posted[name] === "ok" || !text.trim()) throw new Bad("現在不能留言");
      if (i.kind !== "fb" && size(text) > LIMIT) throw new Bad(`文字超過 Threads 的 ${LIMIT} 字上限`);
      this.busy.add(i.id);
      let error;
      r.job = { on: true, step: "comment", say: "留言" };
      await this.save(i.id, r);
      try { await this.reply(i.id, r, text.trim(), name); } catch (e) { error = e.message; throw e; } finally { await this.stop(i.id, r, error); this.busy.delete(i.id); }
      return;
    }
    throw new Bad("沒有這個功能");
  }

  async fetch(req) {
    const a = new URL(req.url).pathname.slice(1);
    try {
      if (req.method === "GET" && a === "state") return json(await this.state());
      if (req.method === "POST") { await this.act(a, await req.json()); return json(await this.state()); }
      return json({ error: "找不到" }, 404);
    } catch (e) {
      if (e instanceof Bad || e instanceof Lost) return json({ error: e.message }, 400);
      console.error(e.name, clean(e.message));
      return json({ error: "沒有成功，請再試一次" }, 500);
    }
  }
}
