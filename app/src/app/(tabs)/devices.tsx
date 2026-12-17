/** 设备入口：展示正式硬件进度与当前兼容采集来源。 */
import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Badge, Divider, EmptyState, PageHeader, PrimaryButton, Screen, TextLink } from '@/components/ui';
import { useCameras } from '@/hooks/useCameras';
import { useServerUrl } from '@/lib/serverUrl';
import { clayPress, colors, hairline, radius, space, type } from '@/lib/theme';

export default function DevicesScreen() {
  const serverUrl = useServerUrl();
  const cameras = useCameras();
  const cameraCount = cameras.data?.items.length ?? 0;

  return (
    <Screen>
      <PageHeader title="设备" subtitle="正式硬件与兼容采集来源" />
      <View style={styles.productBlock}>
        <View style={styles.productHeader}>
          <View style={styles.icon}>
            <Ionicons name="hardware-chip-outline" size={22} color={colors.foreground} />
          </View>
          <View style={styles.productTitleBlock}>
            <Text style={styles.productTitle}>shedguard 监测设备</Text>
            <Badge label="待硬件与协议联调" tone="neutral" />
          </View>
        </View>
        <Text style={styles.body}>
          正式设备按软硬件一体产品设计。目前尚无 App 配网、认领或远程控制流程。
        </Text>
        <Text style={styles.caption}>
          原型固件已有定时拍摄和断网补传代码，尚未完成实物上板验证。
        </Text>
      </View>
      <Divider />
      <View style={styles.sectionHead}>
        <View style={styles.sectionCopy}>
          <Text style={styles.sectionTitle}>兼容摄像头</Text>
          <Text style={styles.caption}>用于现阶段采集与软件联调</Text>
        </View>
        {serverUrl !== '' && !cameras.isPending && !cameras.isError ? (
          <Text style={styles.count}>{cameraCount} 个来源</Text>
        ) : null}
      </View>
      {serverUrl === '' ? (
        <EmptyState title="还没连接服务端" subtitle="设置服务地址后，可管理兼容摄像头来源。" />
      ) : cameras.isPending ? (
        <Text style={styles.body}>正在读取来源…</Text>
      ) : cameras.isError ? (
        <View style={styles.errorBlock}>
          <EmptyState title="暂时无法读取来源" subtitle="检查网络或服务地址后再试。" />
          <TextLink title="重试" onPress={() => void cameras.refetch()} />
        </View>
      ) : cameraCount === 0 ? (
        <EmptyState title="还没有兼容来源" subtitle="支持 RTSP 网络摄像头与萤石云，也可以稍后再接。" />
      ) : (
        <View style={styles.sourceSummary}>
          <Text style={styles.body}>已配置 {cameraCount} 个摄像头来源。</Text>
          <Text style={styles.caption}>连接测试只代表本次取帧成功，不表示持续在线。</Text>
        </View>
      )}
      {serverUrl !== '' ? (
        <>
          <Pressable
            onPress={() => router.push('/cameras')}
            accessibilityRole="button"
            style={({ pressed }) => [styles.linkRow, pressed && clayPress]}
          >
            <Text style={styles.linkText}>管理兼容摄像头</Text>
            <Ionicons name="chevron-forward" size={18} color={colors.mutedForeground} />
          </Pressable>
          <PrimaryButton title="添加兼容来源" onPress={() => router.push('/camera-new')} />
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  productBlock: { gap: space.md, paddingVertical: space.lg },
  productHeader: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  icon: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    backgroundColor: colors.muted,
    alignItems: 'center',
    justifyContent: 'center',
  },
  productTitleBlock: { flex: 1, gap: space.xs },
  productTitle: { ...type.heading, color: colors.foreground },
  body: { ...type.body, color: colors.body },
  caption: { ...type.caption, fontSize: 13, lineHeight: 20, color: colors.mutedForeground },
  sectionHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
    paddingVertical: space.lg,
  },
  sectionCopy: { gap: space.xxs },
  sectionTitle: { ...type.title, color: colors.foreground },
  count: { ...type.caption, color: colors.mutedForeground },
  sourceSummary: { gap: space.xs },
  errorBlock: { gap: space.sm },
  linkRow: {
    minHeight: 52,
    marginVertical: space.md,
    paddingHorizontal: space.md,
    borderTopWidth: hairline,
    borderBottomWidth: hairline,
    borderColor: colors.divider,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  linkText: { ...type.bodySm, color: colors.foreground, fontWeight: '600' },
});
