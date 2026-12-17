import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  cameraPetSelection,
  camerasForPet,
  summarizeCameraObservation,
} from './monitoringCopy.ts';
import type { CameraItem, CameraTodayItem, Pet } from './types.ts';

const petOne: Pet = {
  id: 'pet-one',
  name: '小橘',
  species: null,
  morph: null,
  birth_date: null,
  created_at_utc: '',
  updated_at_utc: '',
};

const petTwo: Pet = { ...petOne, id: 'pet-two', name: '小灰' };

function camera(id: string, overrides: Partial<CameraItem> = {}): CameraItem {
  return {
    id,
    provider: 'rtsp',
    label: id,
    pet_id: 'pet-one',
    enabled: true,
    status: 'ok',
    last_error: '',
    last_frame_at_utc: null,
    consecutive_failures: 0,
    config: {},
    has_secret: false,
    created_at_utc: '',
    updated_at_utc: '',
    ...overrides,
  };
}

function today(cameraId: string, overrides: Partial<CameraTodayItem> = {}): CameraTodayItem {
  return {
    camera_id: cameraId,
    label: cameraId,
    status: 'ok',
    enabled: true,
    frames_today: 1,
    last_frame_at_utc: null,
    gecko_seen: false,
    last_error: null,
    ...overrides,
  };
}

test('多宠物只显示当前宠物关联的来源', () => {
  const cameras = [camera('one'), camera('two', { pet_id: 'pet-two' }), camera('free', { pet_id: null })];

  assert.deepEqual(camerasForPet(cameras, 'pet-one').map((item) => item.id), ['one']);
  assert.deepEqual(camerasForPet(cameras, 'pet-two').map((item) => item.id), ['two']);
});

test('单宠物自动关联，多宠物要求选择，无宠物保持不关联', () => {
  assert.deepEqual(cameraPetSelection([petOne]), { petId: 'pet-one', needsChoice: false });
  assert.deepEqual(cameraPetSelection([petOne, petTwo]), { petId: null, needsChoice: true });
  assert.deepEqual(cameraPetSelection([]), { petId: null, needsChoice: false });
});

test('查询失败与缺失来源条目不等于今天零张', () => {
  const cameras = [camera('one')];

  assert.match(summarizeCameraObservation(cameras, undefined, false, true).title, /暂不可获取/);
  assert.match(summarizeCameraObservation(cameras, [], false, false).title, /暂不可获取/);
  assert.match(summarizeCameraObservation(cameras, undefined, true, false).title, /正在确认/);
});

test('暂停来源优先于历史状态，且不宣称监测正常', () => {
  const result = summarizeCameraObservation([camera('one', { enabled: false })], [], false, false);

  assert.equal(result.title, '采集已暂停');
  assert.doesNotMatch(`${result.title} ${result.detail}`, /正常|在线/);
});

test('零张与已收到但未检出分开描述', () => {
  const cameras = [camera('one')];
  const noFrames = summarizeCameraObservation(cameras, [today('one', { frames_today: 0 })], false, false);
  const noGecko = summarizeCameraObservation(cameras, [today('one', { gecko_seen: false })], false, false);

  assert.match(noFrames.title, /还没有收到画面/);
  assert.match(noGecko.title, /收到 1 张画面/);
  assert.match(noGecko.detail, /尚未检出守宫/);
});

test('曾检出守宫只描述今日画面事实，且累计所有启用来源', () => {
  const cameras = [camera('one'), camera('two', { status: 'unreachable' }), camera('off', { enabled: false })];
  const result = summarizeCameraObservation(
    cameras,
    [today('one', { frames_today: 2 }), today('two', { frames_today: 3, status: 'unreachable', gecko_seen: true })],
    false,
    false,
  );

  assert.equal(result.title, '今天的画面中见过守宫');
  assert.match(result.detail, /共收到 5 张/);
  assert.match(result.detail, /连接测试未成功/);
  assert.doesNotMatch(`${result.title} ${result.detail}`, /健康|在线/);
});
