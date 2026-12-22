/* 부동산 시장 한눈에 · 오프라인과 빠른 열기를 위한 서비스 워커
   화면(index.html)과 data/ 는 늘 새것을 먼저 받고, 안 되면(지하철·비행기) 마지막으로 받은 것을 보여 준다.
   지도 경계(geo)와 아이콘은 저장본을 바로 쓰고 뒤에서 새로 받아 둔다.
   글씨체 조각(fonts/*.woff2)은 내용이 바뀌지 않으므로 한 번 받으면 그대로 쓴다. */
const V = "mr-v3", F = "mr-fonts-1";
const SHELL = ["./", "index.html", "geo.json", "geo/outline.json", "manifest.webmanifest", "icons/icon-192.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V && k !== F).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const r = e.request;
  if (r.method !== "GET") return;
  const u = new URL(r.url);
  if (u.origin !== location.origin) return;
  if (/\/fonts\/[^/]+\.woff2$/.test(u.pathname)) e.respondWith(cacheFirst(r));
  else if (/\/geo\/|\/geo\.json$|\/icons\/|\/manifest\.webmanifest$|\/fonts\//.test(u.pathname)) e.respondWith(staleFirst(r));
  else e.respondWith(netFirst(r));
});
async function netFirst(r) {
  const c = await caches.open(V);
  try {
    // 화면(HTML)은 GitHub 쪽 10분 캐시를 건너뛰고 늘 새로 확인한다(바뀐 게 없으면 304로 가볍게)
    const res = await fetch(r.mode === "navigate" ? new Request(r.url, { cache: "no-cache", credentials: "same-origin" }) : r);
    if (res.ok) c.put(r, res.clone());
    return res;
  } catch (x) {
    const m = await c.match(r, { ignoreSearch: true }) || (r.mode === "navigate" ? await c.match("index.html") : null);
    if (m) return m;
    throw x;
  }
}
async function staleFirst(r) {
  const c = await caches.open(V), m = await c.match(r);
  const f = fetch(r).then(res => { if (res.ok) c.put(r, res.clone()); return res; }).catch(() => m);
  return m || f;
}
async function cacheFirst(r) {
  const c = await caches.open(F), m = await c.match(r);
  if (m) return m;
  const res = await fetch(r);
  if (res.ok) c.put(r, res.clone());
  return res;
}
