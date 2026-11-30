/**
 * 账号级数据操作。
 *
 * 删除是不可重放的：401 时绝不能自动重新注册（`apiFetch` 默认会那样做），
 * 否则「已经删过一次」的情况下会凭空建一个新账号再把它删掉，用户看到的是一次假成功。
 */
import { apiFetch } from './api';

/** 删除当前账号及其名下全部数据（照片文件、宠物、日志、提醒、摄像头凭据）。 */
export async function deleteAccount(): Promise<void> {
  await apiFetch<void>('/api/v1/users/me', { method: 'DELETE' }, { retryOn401: false });
}
