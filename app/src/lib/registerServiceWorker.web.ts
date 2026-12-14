/* 只在网页版注册 Service Worker（原生端没有这个概念）。
 *
 * 为什么放在这里而不是每个页面各写一遍：
 * 注册只能发生一次，且必须等页面加载完；失败时不能影响正常使用
 * （例如局域网用 http 访问时浏览器不允许注册 SW）。
 */
export function registerServiceWorker(): void {
  if (!("serviceWorker" in navigator) || window.location.protocol !== "https:") {
    return;
  }
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // 注册失败只意味着「不能离线打开」，不影响在线使用。
    });
  });
}

export function setupServiceWorker(): void {
  registerServiceWorker();
}
