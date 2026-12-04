/**
 * 账号级数据操作。
 *
 * 删除是不可重放的：401 时绝不能自动重新注册（`apiFetch` 默认会那样做），
 * 否则「已经删过一次」的情况下会凭空建一个新账号再把它删掉，用户看到的是一次假成功。
 */
import { apiFetch } from './api';
import { saveToken } from './auth';

/** 删除当前账号及其名下全部数据（照片文件、宠物、日志、提醒、摄像头凭据）。 */
export async function deleteAccount(): Promise<void> {
  await apiFetch<void>('/api/v1/users/me', { method: 'DELETE' }, { retryOn401: false });
}

/** 在已登录状态下生成新的恢复码；旧码立即作废，令牌不变。 */
export async function issueRecoveryCode(): Promise<string> {
  const body = await apiFetch<{ recovery_code: string }>('/api/v1/users/me/recovery-code', {
    method: 'POST',
  });
  return body.recovery_code;
}

/**
 * 用恢复码换回账号：服务端会换发新令牌与新恢复码，旧令牌与旧码同时失效。
 * 这里不能走 401 自动重注册，否则拿错码时会凭空建一个新账号。
 */
export async function recoverAccount(recoveryCode: string): Promise<string> {
  const body = await apiFetch<{ token: string; recovery_code: string }>(
    '/api/v1/users/recover',
    {
      method: 'POST',
      body: JSON.stringify({ recovery_code: recoveryCode }),
    },
    { retryOn401: false },
  );
  await saveToken(body.token);
  return body.recovery_code;
}
