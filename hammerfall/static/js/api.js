const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const money = (v) => "Rs " + Number(v).toLocaleString("en-PK");
const tokens = {
  get: (k) => localStorage.getItem(k),
  set: (d) => Object.entries(d).forEach(([k, v]) => localStorage.setItem(k, v)),
  clear: () => ["access", "refresh", "username"].forEach((k) => localStorage.removeItem(k)),
};

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (el.hidden = true), 4500);
}

function errorText(data) {
  if (!data || typeof data !== "object") return "Something went wrong. Try again.";
  return Object.entries(data)
    .map(([k, v]) => (["detail", "non_field_errors"].includes(k) ? "" : k.replace(/_/g, " ") + ": ") + [].concat(v).join(" "))
    .join(" ");
}

async function api(url, { method = "GET", body, retry = true } = {}) {
  const headers = {};
  if (tokens.get("access")) headers.Authorization = "Bearer " + tokens.get("access");
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const res = await fetch(url, { method, headers, body });
  if (res.status === 401 && retry && tokens.get("refresh")) {
    const r = await fetch("/api/auth/token/refresh/", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: tokens.get("refresh") }),
    });
    if (r.ok) tokens.set(await r.json());
    else { tokens.clear(); renderNav(); }
    return api(url, { method, body: body instanceof FormData ? body : body && JSON.parse(body), retry: false });
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorText(data));
  return data;
}

let clockOffset = 0; // server time minus this device's time
function duration(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m ${s % 60}s`;
}
function timing(start, end) {
  const now = Date.now() + clockOffset;
  if (now < Date.parse(start)) return { status: "upcoming", text: "Opens in " + duration(Date.parse(start) - now) };
  if (now >= Date.parse(end)) return { status: "ended", text: "Ended" };
  const left = Date.parse(end) - now;
  return { status: "live", text: duration(left) + " left", urgent: left < 60000 * 5 };
}
function tick() {
  document.querySelectorAll("[data-end]").forEach((el) => {
    const t = timing(el.dataset.start, el.dataset.end);
    el.textContent = t.text;
    el.classList.toggle("urgent", !!t.urgent);
  });
}
setInterval(tick, 1000);

function card(a) {
  const image = a.image ? ` style="background-image:url('${esc(encodeURI(a.image))}')"` : "";
  return `<a class="lot" href="/auctions/${a.id}/">
    <div class="pic"${image}>${a.image ? "" : esc(a.category_label)}</div>
    <h3>${esc(a.title)}</h3>
    <div class="row"><span class="price">${money(a.current_price ?? a.starting_price)}</span>
    <span class="time" data-start="${a.start_time}" data-end="${a.end_time}"></span></div>
    <span class="time">${a.bid_count} bid${a.bid_count === 1 ? "" : "s"}</span></a>`;
}

function renderNav() {
  const inside = !!tokens.get("access");
  document.querySelectorAll("[data-auth]").forEach((el) => (el.hidden = el.dataset.auth !== (inside ? "in" : "out")));
}
renderNav();
$("#logout").addEventListener("click", () => { tokens.clear(); location.href = "/"; });
