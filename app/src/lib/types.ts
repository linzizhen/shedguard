/**
 * 后端领域对象在 App 侧的镜像（只放当前用到的字段）。
 * 字段与 server/src/shedguard_server/api/routes/ 下各路由的序列化保持一致。
 */

export interface Pet {
  id: string;
  name: string;
  species: string | null;
  morph: string | null;
  birth_date: string | null;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface PetListResponse {
  items: Pet[];
}

// ---------- 蜕皮状态（POST /api/v1/pets/{id}/check-photo） ----------

export type ShedState = 'normal' | 'opaque' | 'shedding' | 'unknown';

/** 输入质量门拒绝的原因；非 null 表示这张图根本没送进分类器 */
export type QualityReason = 'too_blurry' | 'too_dark' | 'overexposed' | 'no_subject';

export interface CheckPhotoResult {
  image_id: string;
  state: ShedState;
  confidence: number | null;
  probabilities: Record<string, number> | null;
  advice: string;
  quality_reason: QualityReason | null;
}

// ---------- 蜕皮日志（/api/v1/pets/{id}/shed-records） ----------

export interface ShedRecord {
  id: string;
  pet_id: string;
  started_on: string;
  completed_on: string | null;
  notes: string | null;
  created_at_utc: string;
  updated_at_utc: string;
  /** 蜕完检查（P39④）：null 表示还没检查 */
  check_clean: boolean | null;
  check_toes: boolean | null;
  check_stuck: boolean | null;
  checked_at_utc: string | null;
}

/** 蜕完检查的三个答案：皮脱落了吗、脚趾干净吗、有没有卡皮 */
export interface ShedCheckInput {
  clean: boolean;
  toes: boolean;
  stuck: boolean;
}

// ---------- 本周小结（/api/v1/weekly-summary） ----------

export interface WeeklySummary {
  /** 本周一（本地日期） */
  start: string;
  /** 本周日 */
  end: string;
  /** 有图片的不同日期数 */
  photo_days: number;
  photos: number;
  analysed: number;
  sheds_completed: number;
  sheds_in_progress: number;
  alerts: number;
}

export interface ShedRecordListResponse {
  items: ShedRecord[];
}

export interface ShedRecordInput {
  started_on: string;
  completed_on?: string;
  notes?: string;
}

// ---------- 周期预测（GET /api/v1/pets/{id}/shed-prediction） ----------

export interface ShedPrediction {
  predictable: boolean;
  reason: string;
  median_interval_days: number | null;
  mad_days: number | null;
  next_window_start: string | null;
  next_window_end: string | null;
  based_on_cycles: number;
}

// ---------- 蜕皮提醒（/api/v1/alerts、/api/v1/devices） ----------

export type PushStatus = 'pending' | 'sent' | 'failed' | 'skipped';

export interface AlertItem {
  id: string;
  device_id: string;
  pet_id: string | null;
  kind: string;
  local_date: string;
  state: ShedState;
  image_id: string;
  confidence: number | null;
  created_at_utc: string;
  delivered_at_utc: string | null;
  read_at_utc: string | null;
  push_status: PushStatus;
}

export interface AlertListResponse {
  items: AlertItem[];
}

export interface PushDevice {
  id: string;
  device_id: string | null;
  pet_id: string | null;
  expo_push_token: string;
  platform: 'ios' | 'android' | 'web';
  created_at_utc: string;
  updated_at_utc: string;
}

export interface DeviceRegisterInput {
  expo_push_token: string;
  platform: 'ios' | 'android' | 'web';
  device_id?: string;
  pet_id?: string;
}

// ---------- 知识库（/api/v1/knowledge/topics） ----------

export interface KnowledgeTopicSummary {
  slug: string;
  title: string;
  summary: string;
}

export interface KnowledgeTopicListResponse {
  items: KnowledgeTopicSummary[];
}

export interface KnowledgeSection {
  heading: string;
  bullets: string[];
}

export interface KnowledgeTopicDetail {
  slug: string;
  title: string;
  summary: string;
  sections: KnowledgeSection[];
}

// ---------- 卡皮风险（POST /api/v1/risk-assessment） ----------

export type RiskAnswers = {
  last_shed_complete: 'complete' | 'partial_body' | 'large_retained';
  eye_condition: 'clear' | 'retained_spectacle';
  toe_condition: 'normal' | 'swollen' | 'discolored';
  hydration: 'daily' | 'occasional' | 'rarely_never';
  humidity: 'above_50' | '30_50' | 'below_30_unknown';
  water_bowl: 'fresh_daily' | 'stale_or_absent';
};

export interface RiskFactor {
  key: string;
  points: number;
  detail: string;
}

export interface RiskAssessmentResult {
  score: number;
  level: 'low' | 'moderate' | 'high';
  factors: RiskFactor[];
  vet_warning: string | null;
}

// ---------- 萌照（/api/v1/pets/{id}/portraits、/api/v1/portraits/{id}/feedback） ----------

export interface PortraitShot {
  id: string;
  device_id: string;
  pet_id: string | null;
  local_date: string;
  slot: number;
  source_image_id: string;
  width: number;
  height: number;
  score: number;
  created_at_utc: string;
}

export interface PortraitListResponse {
  items: PortraitShot[];
}

export interface PortraitSetting {
  pet_id: string;
  enabled: boolean;
  per_day: number;
  start_hour: number;
  end_hour: number;
  updated_at_utc: string;
}

export type PortraitFeedbackKind = 'like' | 'skip' | 'crop_head';

export interface PortraitFeedbackInput {
  kind: PortraitFeedbackKind;
  crop_box?: number[];
}

// ---------- 数据贡献（/api/v1/contribution-settings、/api/v1/contributions） ----------

export type ContributionStatus = 'pending' | 'uploaded' | 'failed' | 'withdrawn';

export interface ContributionSetting {
  enabled: boolean;
  include_full: boolean;
  updated_at_utc: string;
}

export interface ContributionSettingsInput {
  enabled: boolean;
  include_full: boolean;
}

export interface ContributionSample {
  id: string;
  local_date: string;
  state: ShedState;
  confidence: number | null;
  has_full: boolean;
  upload_status: ContributionStatus;
  upload_attempts: number;
  uploaded_at_utc: string | null;
  created_at_utc: string;
}

export interface ContributionStats {
  total: number;
  pending: number;
  uploaded: number;
  failed: number;
  withdrawn: number;
}

export interface ContributionListResponse {
  items: ContributionSample[];
  stats: ContributionStats;
}

export interface ContributionExport {
  id: string;
  filename: string;
  sample_count: number;
  byte_size: number;
  created_at_utc: string;
}

export interface ContributionUploadSummary {
  uploaded: number;
  failed: number;
  skipped: number;
}

// ---------- 摄像头（/api/v1/cameras） ----------

export type CameraProvider = 'rtsp' | 'ezviz';

export type CameraStatus = 'never_tested' | 'ok' | 'auth_failed' | 'unreachable';

export interface CameraItem {
  id: string;
  provider: CameraProvider;
  label: string;
  pet_id: string | null;
  enabled: boolean;
  status: CameraStatus;
  last_error: string;
  last_frame_at_utc: string | null;
  consecutive_failures: number;
  config: Record<string, string>;
  has_secret: boolean;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface CameraListResponse {
  items: CameraItem[];
}

export interface CameraCreateInput {
  provider: CameraProvider;
  label: string;
  pet_id?: string | null;
  config: Record<string, string>;
}

export interface CameraUpdateInput {
  label?: string;
  pet_id?: string | null;
  enabled?: boolean;
  config?: Record<string, string>;
}

export interface CameraTestResult {
  ok: boolean;
  kind: string;
  detail: string;
  took_ms: number;
}

/** 摄像头今日状态（/api/v1/cameras/today）：frames_today=0 不等于一切正常 */
export interface CameraTodayItem {
  camera_id: string;
  label: string;
  status: CameraStatus;
  enabled: boolean;
  frames_today: number;
  last_frame_at_utc: string | null;
  gecko_seen: boolean;
  last_error: string | null;
}
