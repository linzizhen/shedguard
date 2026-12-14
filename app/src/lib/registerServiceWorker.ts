/* 原生端不需要 Service Worker；提供空实现，让调用方不用判断平台。 */
export function registerServiceWorker(): void {
  // 原生端由系统管理 App 的生命周期，没有 PWA 这个概念。
}

export function setupServiceWorker(): void {
  registerServiceWorker();
}
