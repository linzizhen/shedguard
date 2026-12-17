import type { CameraItem, CameraTodayItem, Pet } from './types';

export function camerasForPet(cameras: CameraItem[], petId: string | null): CameraItem[] {
  return cameras.filter((camera) => camera.pet_id === petId);
}

export function cameraPetSelection(pets: Pet[]): { petId: string | null; needsChoice: boolean } {
  if (pets.length === 1) {
    return { petId: pets[0].id, needsChoice: false };
  }
  return { petId: null, needsChoice: pets.length > 1 };
}

export function summarizeCameraObservation(
  cameras: CameraItem[],
  todayItems: CameraTodayItem[] | undefined,
  isPending: boolean,
  isError: boolean,
): { title: string; detail: string } {
  const enabledCameras = cameras.filter((camera) => camera.enabled);
  if (enabledCameras.length === 0) {
    return { title: '采集已暂停', detail: '关联来源当前都已暂停。' };
  }
  if (isError) {
    return { title: '今日画面暂不可获取', detail: '查询失败不能当作今天没有画面。' };
  }

  const matchedItems = enabledCameras.map((camera) =>
    todayItems?.find((item) => item.camera_id === camera.id),
  );
  if (isPending) {
    return { title: '正在确认今日画面', detail: '读取完成前不会显示为零张。' };
  }
  if (matchedItems.some((item) => item === undefined)) {
    return { title: '今日画面暂不可获取', detail: '部分来源没有返回今日状态，不能当作今天没有画面。' };
  }

  const framesToday = matchedItems.reduce((total, item) => total + (item?.frames_today ?? 0), 0);
  const unavailable = enabledCameras.filter((camera) => camera.status !== 'ok');
  if (framesToday === 0) {
    if (unavailable.length > 0) {
      return {
        title: unavailable.some((camera) => camera.status === 'never_tested')
          ? '连接尚未验证'
          : '来源连接测试未成功',
        detail: '当前没有可用的今日画面；这不表示设备实时在线或守宫状态正常。',
      };
    }
    return { title: '今天还没有收到画面', detail: '没有画面不代表守宫状态正常。' };
  }

  const suffix = unavailable.length > 0 ? '部分来源连接测试未成功，仍需单独检查。' : '';
  if (matchedItems.some((item) => item?.gecko_seen)) {
    return {
      title: '今天的画面中见过守宫',
      detail: `共收到 ${framesToday} 张；不代表最新画面清晰或全天持续覆盖。${suffix}`,
    };
  }
  return {
    title: `今天收到 ${framesToday} 张画面`,
    detail: `今天的画面中尚未检出守宫，不能据此判断健康或正常。${suffix}`,
  };
}
