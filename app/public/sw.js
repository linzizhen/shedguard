/* 最小的 Service Worker：只缓存应用外壳，保证「加到主屏幕后离线打开不白屏」。
 *
 * 刻意不做的事：
 * - 不缓存 /api/ 的响应：蜕皮判定、提醒、照片都是账号相关的实时数据，
 *   缓存会让人看到过期的结论。
 * - 不做复杂的版本管理：文件名带哈希的资源由浏览器缓存负责，
 *   这里只处理 index.html 这一层。
 */
const CACHE = "shedguard-shell-v1";
const SHELL = ["/", "/index.html", "/favicon.ico"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // 接口与图片一律走网络：它们是账号数据，不能过期。
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/healthz")) return;

  // 导航请求：网络优先，断网时回退到缓存的外壳。
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/index.html").then((hit) => hit || caches.match("/"))),
    );
    return;
  }

  // 静态资源：缓存优先（文件名带哈希，不会变）。
  event.respondWith(
    caches.match(request).then(
      (hit) =>
        hit ||
        fetch(request).then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        }),
    ),
  );
});
