/**
 * 蜕皮日志与拍照查验 hooks。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as ImagePicker from 'expo-image-picker';
import { Platform } from 'react-native';

import { apiFetch } from '@/lib/api';
import { useServerUrl } from '@/lib/serverUrl';
import { buildPhotoForm } from '@/lib/upload';
import type {
  CheckPhotoResult,
  ShedCheckInput,
  ShedRecord,
  ShedRecordInput,
  ShedRecordListResponse,
  ShedState,
} from '@/lib/types';

export function useShedRecords(petId: string | null) {
  const serverUrl = useServerUrl();
  return useQuery({
    queryKey: ['shed-records', serverUrl, petId],
    queryFn: () =>
      apiFetch<ShedRecordListResponse>(`/api/v1/pets/${petId}/shed-records`),
    enabled: serverUrl !== '' && petId !== null,
  });
}

export function useCreateShedRecord(petId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: ShedRecordInput) =>
      apiFetch<ShedRecord>(`/api/v1/pets/${petId}/shed-records`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['shed-records'] });
    },
  });
}

export function useUpdateShedRecord(petId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ recordId, input }: { recordId: string; input: ShedRecordInput }) =>
      apiFetch<ShedRecord>(`/api/v1/pets/${petId}/shed-records/${recordId}`, {
        method: 'PUT',
        body: JSON.stringify(input),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['shed-records'] });
    },
  });
}

/** 蜕完检查：记录「皮脱落 / 脚趾干净 / 有没有卡皮」三个答案。 */
export function useCheckShedRecord(petId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ recordId, input }: { recordId: string; input: ShedCheckInput }) =>
      apiFetch<ShedRecord>(`/api/v1/pets/${petId}/shed-records/${recordId}/check`, {
        method: 'PUT',
        body: JSON.stringify(input),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['shed-records'] });
    },
  });
}

export function useDeleteShedRecord(petId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (recordId: string) =>
      apiFetch<void>(`/api/v1/pets/${petId}/shed-records/${recordId}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['shed-records'] });
    },
  });
}

/** 用系统相机拍一张（需相机权限）；网页端没有相机 API，退回选图 */
export async function takeCheckPhoto(): Promise<string | null> {
  if (Platform.OS === 'web') {
    return pickCheckPhoto();
  }
  const permission = await ImagePicker.requestCameraPermissionsAsync();
  if (!permission.granted) return null;
  try {
    const result = await ImagePicker.launchCameraAsync({
      mediaTypes: ['images'],
      quality: 0.8,
    });
    if (result.canceled || !result.assets[0]) return null;
    return result.assets[0].uri;
  } catch {
    return pickCheckPhoto();
  }
}

/** 从相册选一张（无需权限） */
export async function pickCheckPhoto(): Promise<string | null> {
  const result = await ImagePicker.launchImageLibraryAsync({
    mediaTypes: ['images'],
    quality: 0.8,
  });
  if (result.canceled || !result.assets[0]) return null;
  return result.assets[0].uri;
}

/** 上传照片做蜕皮查验（multipart） */
export async function checkPhoto(petId: string, uri: string): Promise<CheckPhotoResult> {
  const form = await buildPhotoForm(uri);
  return apiFetch<CheckPhotoResult>(`/api/v1/pets/${petId}/check-photo`, {
    method: 'POST',
    body: form,
  });
}

/** 纠错：告诉服务端「其实是怎样」；同一张图重复提交即覆盖。 */
export interface CorrectionResult {
  id: string;
  image_id: string;
  predicted_state: string;
  corrected_state: string;
  model_was_wrong: boolean;
  note: string | null;
}

export function useSubmitCorrection() {
  return useMutation({
    mutationFn: ({
      imageId,
      correctedState,
    }: {
      imageId: string;
      correctedState: ShedState;
    }) =>
      apiFetch<CorrectionResult>(`/api/v1/shedding/${imageId}/correction`, {
        method: 'POST',
        body: JSON.stringify({ corrected_state: correctedState }),
      }),
  });
}
