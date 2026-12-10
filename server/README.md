# shedguard-server

爬宠蜕皮预警系统的后端服务。负责接收设备上传的照片、按日期与设备归档、把元数据写入 SQLite，并把每天的照片收敛成可供每日对比分析消费的序列，同时记录人工标注的蜕皮事件、计算体表指标、判定蜕皮状态。App 上线后新增宠物档案、手动蜕皮日志、下一次蜕皮预测、拍照查验、护理知识库与卡皮风险评估六组接口。

设计依据：

- [`../docs/specs/2026-11-02-server-image-ingest-design.md`](../docs/specs/2026-11-02-server-image-ingest-design.md)（M1/M2 图片接入）
- [`../docs/specs/2026-11-02-series-and-events-design.md`](../docs/specs/2026-11-02-series-and-events-design.md)（M3 时序输入层）
- [`../docs/specs/2026-11-02-shed-detection-core-design.md`](../docs/specs/2026-11-02-shed-detection-core-design.md)（M5 信号层）
- [`../docs/specs/2026-11-02-shed-judgement-design.md`](../docs/specs/2026-11-02-shed-judgement-design.md)（M6 判定层）
- [`../docs/specs/2026-11-04-shedding-state-design.md`](../docs/specs/2026-11-04-shedding-state-design.md)（蜕皮状态识别）
- [`../docs/specs/2026-11-09-app-and-firmware-design.md`](../docs/specs/2026-11-09-app-and-firmware-design.md)（App 与固件配套接口）

## 当前进度

- M1（工程骨架）：配置校验、结构化日志、统一错误契约、健康检查——已完成。
- M2（图片接入）：上传、幂等去重、按天列表、取原图与元数据、Alembic 迁移——已完成。
- M3（时序输入层）：每日代表帧选择、区间序列查询、蜕皮事件记录——已完成。
- M5（信号层）：检测器抽象、六项体表指标、光照归一化、指标落库与查询——已完成。
- M4（定位模型）：YOLOv8n 训练完成，测试集 mAP50 0.902，ONNX 已接入。
- M6（判定层）：稳健 Z 分数、方向性判定、告警状态与趋势端点——已完成。
- M7（蜕皮状态识别）：定位 + 独立分类器、四态判定、每日投票聚合、事件由状态转换推导——已完成，分类模型为二态占位。
- M8（App 配套接口）：宠物档案、手动蜕皮日志、下一次蜕皮预测、拍照查验聚合、护理知识库、卡皮风险评估——已完成。
- P8/P9（提醒链路）：上传后自动流水线、蜕皮跃迁提醒、Expo 推送、设备与提醒接口——已完成。
- P16（账号与隔离）：匿名账号令牌、宠物按用户隔离、图片 `?token=` 访问——已完成。
- P17（设备健康兜底）：设备静默与连续未检出提醒——已完成。
- P22–P24（工程加固）：鲁棒性标定、照片保留策略、请求限流（后两者默认关闭）——已完成。
- P25（萌照）：每日自动近景选片与成品图——已完成。
- P29（数据贡献）：自愿分享、自动上传到私有收件箱、撤回与打包——已完成。
- P30（摄像头接入）：RTSP/萤石云适配器、定时抓拍、失败兜底与脱敏——已完成。
- P33（公网可达）：托管前端构建产物，同一地址既是页面也是接口——已完成。
- P35（输入质量门）：太糊/太暗/过曝/没拍到守宫时直接回「看不清」+ 原因——已完成，默认关闭。当前 **64 个配置项、551 个测试、覆盖率 93.79%**。

## 运行

```powershell
# 在仓库根目录（按 pyproject 的版本区间安装，与 CI 一致）
.\.venv\Scripts\python.exe -m pip install -e "server[dev]"

# 如需复现本地验证过的精确版本（Python 3.14）：pip install -r server\requirements.lock

# 启动服务（默认 127.0.0.1:8000）
$env:PYTHONPATH = "server\src"
.\.venv\Scripts\python.exe -m shedguard_server
```

服务启动时自动执行 `alembic upgrade head`，无需手工建表。检查存活与就绪：

### 设备模拟器（没有开发板也能跑通上传链路）

```powershell
# 自建账号/宠物/设备，上传一张蜕皮图，验证「检测 → 判定 → 提醒」
.\.venv\Scripts\python.exe server\scripts\device_sim.py --pet-name 测试守宫

# 只上传（App 里已绑定好设备与宠物时用）
.\.venv\Scripts\python.exe server\scripts\device_sim.py --device-id gecko-eye-01 --image <某张.jpg>
```

```powershell
curl.exe http://127.0.0.1:8000/healthz
curl.exe http://127.0.0.1:8000/readyz
```

### 数据贡献收件箱自检（P29）

配好 `SHEDGUARD_CONTRIBUTION_UPLOAD_REPO` 与 `..._TOKEN` 之后，用它一条命令验完「token 有效 → 仓库存在且私有 → 能写能读能删」：

```powershell
$env:HF_HOME = "D:\temp\hf-home"   # 必须指到可写目录，否则 Xet 缓存写不进去
.\.venv\Scripts\python.exe server\scripts\hf_inbox_check.py --create
```

`--create` 会在仓库不存在时建一个私有 dataset；`--keep` 保留探针文件（默认上传后立刻删掉）。完整流程见 `docs/contribution-setup.md`。

## 接口

所有响应都带 `X-Request-Id`；错误响应体统一为：

```json
{"error": {"code": "NOT_FOUND", "message": "资源不存在", "request_id": "01JC..."}}
```

### 上传图片

`POST /api/v1/images`，支持两种请求体：

1. `multipart/form-data`，文件字段名 `file`；
2. 裸请求体，`Content-Type` 为 `image/*`。

可选请求头：

| 头 | 说明 |
|---|---|
| `X-Device-Id` | 设备标识，`^[A-Za-z0-9_-]{1,64}$`，缺省 `unknown` |
| `X-Captured-At` | 拍摄时间，RFC 3339；缺省取服务端接收时间 |

- 新建返回 `201`，同一张图（按 SHA-256 判定）重复上传返回 `200` 且 `duplicate: true`。
- 扩展名由文件魔数决定（JPEG / PNG），不信任 `Content-Type`。

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/images -H "X-Device-Id: cam-1" -F "file=@shed.jpg"
```

### 按天查询

`GET /api/v1/images?date=YYYY-MM-DD&device_id=cam-1&limit=100&offset=0`

`date` 缺省为服务端当天，`limit` 取值 1–500。响应为 `{items, total, limit, offset}`。

### 取原图与元数据

- `GET /api/v1/images/{id}`：返回原图字节，带 `ETag`（SHA-256）与 `Cache-Control: immutable`。
- `GET /api/v1/images/{id}/metadata`：返回该图的元数据 JSON。

### 每日序列

`GET /api/v1/series?device_id=cam-1&from=2026-11-01&to=2026-11-14`

把区间内每一天收敛成一条代表帧，无图日也返回（`image_id` 为 `null`）：

```json
{
  "device_id": "cam-1",
  "from": "2026-11-01",
  "to": "2026-11-03",
  "days": [
    {"date": "2026-11-01", "image_id": "01J...", "captured_at_utc": "2026-11-01T12:03:00Z", "in_window": true, "total_images": 3},
    {"date": "2026-11-02", "image_id": null, "captured_at_utc": null, "in_window": false, "total_images": 0}
  ],
  "total_days": 3,
  "missing_days": 1
}
```

代表帧规则：取离当天目标时刻（`SHEDGUARD_CAPTURE_HOUR`，默认 20:00，按 `SHEDGUARD_TIMEZONE` 解释）最近的一张，窗口为 ±`SHEDGUARD_CAPTURE_WINDOW_MINUTES`（默认 180 分钟）。

- 窗口内有图：`in_window: true`。
- 窗口内无图：仍返回当天最近的一张，但标 `in_window: false`，由消费方决定是否降级使用。
- 区间天数上限 366。

### 蜕皮事件

- `PUT /api/v1/shed-events/{device_id}/{event_date}`：写入或覆盖，请求体 `{"outcome": "...", "notes": "..."}`。新建 `201`，覆盖 `200` 且 `id` 不变。
- `GET /api/v1/shed-events?device_id=cam-1&from=2026-10-01&to=2026-11-30`：按设备与区间查询，按日期降序。

`outcome` 四选一：`completed`（蜕完）、`partial`（有残留）、`stuck`（卡皮）、`unknown`（事后补录）。`notes` 上限 2000 字符。

```powershell
curl.exe -X PUT http://127.0.0.1:8000/api/v1/shed-events/cam-1/2026-11-05 -H "Content-Type: application/json" -d '{\"outcome\":\"completed\",\"notes\":\"整体顺利\"}'
```

## 图像分析

### 计算单帧指标

`POST /api/v1/analysis/{image_id}`，同步返回该帧的体表指标。同一张图、同一检测器、同一指标版本重复调用直接返回已有记录（幂等）。

```json
{
  "image_id": "0f1e...",
  "device_id": "cam-1",
  "local_date": "2026-11-02",
  "detected": true,
  "box": [120, 88, 501, 402],
  "detector_name": "onnx:gecko-det",
  "detector_confidence": 0.91,
  "normalized": true,
  "exposure_scale": 0.93,
  "lightness_mean": 62.4,
  "lightness_std": 14.1,
  "saturation_mean": 0.28,
  "high_light_ratio": 0.07,
  "edge_density": 0.11,
  "color_entropy": 2.94,
  "background_lightness": 58.2,
  "computed_at_utc": "2026-11-02T12:30:00Z",
  "metrics_version": "1"
}
```

- 检测不到守宫时 `detected: false`，六项指标与 `box` 均为 `null`。
- `lightness_*` 是 CIE L\*（0–100），不是 0–255 亮度。
- `exposure_scale` 是「当天背景亮度 ÷ 近 7 天背景亮度中位数」，用来抵消灯光与曝光漂移；`normalized: true` 表示做了校正。

`SHEDGUARD_DETECTOR_MODEL` 为空时使用空检测器，整张图当作身体，只适合验证链路、不适合真实判断。

## 判定信号

### 查询逐日判定

`GET /api/v1/series/{device_id}/signals?from=2026-11-01&to=2026-11-14`

返回区间内每一天的判定状态。基线会越过区间左端向前回看 `SHEDGUARD_BASELINE_DAYS` 天，因此查询「最近七天」也能拿到足够样本：

```json
{
  "device_id": "cam-1",
  "from": "2026-11-01",
  "to": "2026-11-03",
  "days": [
    {
      "date": "2026-11-01",
      "image_id": "0f1e...",
      "metrics": {"lightness_mean": 62.4, "...": 0.0},
      "z_scores": {"lightness_mean": 0.41, "...": 0.0},
      "hits": [],
      "state": "normal",
      "baseline_samples": 12
    }
  ],
  "alert_days": 0,
  "current_state": "normal"
}
```

四种状态：

| 状态 | 含义 |
|---|---|
| `insufficient` | 基线样本不足 `SHEDGUARD_MIN_BASELINE_SAMPLES`，还判断不了 |
| `normal` | 没有命中 |
| `watch` | 命中数达标，但还没连续够天数 |
| `alert` | 连续 `SHEDGUARD_ALERT_CONSECUTIVE_DAYS` 天，每天命中 ≥ `SHEDGUARD_ALERT_MIN_SIGNALS` 个指标 |

判定细节：

- 偏离度用中位数 + MAD 的稳健 Z 分数，不用标准差——蜕皮当天本身就是离群点，会把标准差撑大。
- 只认符合蜕皮方向的越界：亮度升高、饱和度降低、高光增多、纹理变密。亮度大幅**下降**不算命中。
- 无图日与未检出守宫的日子会清空连续计数，不会跨过缺口累积。
- 区间天数上限 366，`from` 不得晚于 `to`。

## 蜕皮状态识别

判定层回答「指标有没有异常偏移」，状态识别回答「守宫现在处于蜕皮的哪个阶段」。两者独立：前者是纯统计，后者是一个独立训练的视觉分类器。

### 识别单张图片

`POST /api/v1/shedding/{image_id}`：取图 → 定位守宫 → 按框裁剪（外扩 `SHEDGUARD_STATE_CROP_PADDING`）→ 缩放到 224×224 → 分类 → 落库。

```json
{
  "image_id": "0f1e...",
  "device_id": "cam-1",
  "date": "2026-11-04",
  "state": "shedding",
  "confidence": 0.9969,
  "probabilities": {"normal": 0.0031, "shedding": 0.9969},
  "detector_name": "onnx:gecko-det",
  "classifier_name": "onnx:gecko-state",
  "state_version": "1",
  "box": [120, 88, 402, 310],
  "computed_at_utc": "2026-11-04T02:15:11Z"
}
```

四种状态：

| 状态 | 含义 | 谁判定 |
|---|---|---|
| `normal` | 体色正常，没有蜕皮迹象 | 分类器 |
| `opaque` | 蒙白：体色发白、图案对比度下降，皮还完整 | 分类器 |
| `shedding` | 蜕皮中：皮正在脱落 | 分类器 |
| `unknown` | 判断不了 | 服务层：未检出守宫、最高置信度低于 `SHEDGUARD_STATE_MIN_CONFIDENCE`、或没过输入质量门 |

`unknown` 不是模型的输出类别。分类器永远只能输出具体状态，降级到 `unknown` 由服务层做——这样「模型没把握」和「模型认为正常」不会被混为一谈。降级时 `confidence` 为 `null`，但 `probabilities` 完整保留，便于排查模型到底看到了什么。

#### 输入质量门

打开 `SHEDGUARD_QUALITY_GATE_ENABLED` 后，服务层在**分类器之前**先量一遍裁剪图，任一条不达标就直接回 `unknown` 并带上 `quality_reason`，不让模型去猜：

| 原因 | 判据 | 建议 |
|---|---|---|
| `too_blurry` | 灰度拉普拉斯方差 `< SHEDGUARD_QUALITY_MIN_SHARPNESS`（默认 25） | 拿稳、等对上焦 |
| `too_dark` | CIE L\* 均值 `< SHEDGUARD_QUALITY_MIN_LIGHTNESS`（默认 18） | 开灯或换个亮处 |
| `overexposed` | 任一通道 ≥250 的像素占比 `> SHEDGUARD_QUALITY_MAX_SATURATED`（默认 0.20） | 避开直射灯与反光 |
| `no_subject` | 检测器没找到守宫 | 把它放进取景框 |

指标统一在「检测框外扩 8% 后缩放到 `SHEDGUARD_QUALITY_MEASURE_SIZE`（默认 224）」的图上算，与分类器看到的输入一致。

**注意：这道门的作用是「看不清时拒绝发言」，不是提高准确率。** 实测（`ml/eval_quality_gate.py`）显示，被门拒掉的那批图里模型的错误率并不比通过的更高——糊图会让模型塌缩到预测 `normal`，而 `normal` 在数据集里占 74%。所以验收只能写成行为断言（纯色块必须被拒、棋盘格必须通过），不能写成「准确率提升」。

**默认关闭**：现有测试大量用纯色块当上传图（拉普拉斯方差恒为 0），一开门会集体被拒。生产与演示环境请在 `.env` 里显式设 `SHEDGUARD_QUALITY_GATE_ENABLED=true`，启动日志会打印「输入质量门已启用/未启用」。

同一张图重复调用返回既有结果，幂等键是 `(state_version, classifier_name)`：换了模型或改了判定规则都会重新识别（质量门落地时 `state_version` 已从 `1` 升到 `2`），不换就复用。

### 查询逐日状态

`GET /api/v1/series/{device_id}/shedding?from=2026-11-01&to=2026-11-14`

```json
{
  "device_id": "cam-1",
  "from": "2026-11-01",
  "to": "2026-11-03",
  "days": [
    {"date": "2026-11-01", "state": "normal", "votes": {"normal": 2, "opaque": 0, "shedding": 0}, "image_count": 2},
    {"date": "2026-11-02", "state": "opaque", "votes": {"normal": 0, "opaque": 3, "shedding": 1}, "image_count": 4},
    {"date": "2026-11-03", "state": "shedding", "votes": {"normal": 0, "opaque": 0, "shedding": 2}, "image_count": 2}
  ],
  "events": [
    {"type": "shed_started", "date": "2026-11-02", "previous": "normal", "current": "opaque"}
  ],
  "current_state": "shedding"
}
```

聚合与事件规则：

- 当天所有已识别图片投票，`unknown` 不参与；取众数，平票按 `shedding > opaque > normal` 排序——漏报一次蜕皮的代价高于让用户多看一眼。
- 当天没有可用图片时 `state` 为 `null`，不是 `normal`。「无法判断」和「一切正常」是两回事。
- 事件由状态转换推导，不单独存表：`normal` → `opaque`/`shedding` 记 `shed_started`；反向记 `shed_completed`；`opaque` ↔ `shedding` 不算事件（同一次蜕皮的内部阶段变化）。
- 「已蜕完」不是视觉状态，而是「蜕皮中 → 正常」这次转换。
- 缺图日不打断序列，只被跳过；但连续两天状态相同不会重复发事件。
- 区间天数上限 366，`from` 不得晚于 `to`。

### 类别顺序由模型决定

服务端不硬编码 `normal/opaque/shedding`，而是从 `SHEDGUARD_STATE_MODEL` 同名的 `.labels.json` 读取：

```json
{"labels": ["normal", "shedding"], "input_size": 224}
```

所以换模型只换文件：当前是二态（没有蒙白数据），等蒙白样本到位后重新训练三态模型、替换 `.onnx` 与 `.labels.json`，服务端代码一行不改。

### 已知限制

当前分类模型是在公开爬宠数据集上训的二态占位模型（`ml/README.md` 有训练细节）：训练集物种混杂、没有红外图、**蒙白类样本为零**。它能证明链路通，不能当作产品精度。详见规格第 9 节。

## 宠物档案与蜕皮日志（App 接口）

面向手机 App 的六组接口，设计依据见规格 `2026-11-09-app-and-firmware-design.md`。

### 宠物档案

- `GET /api/v1/pets`：列表，按创建时间倒序。
- `POST /api/v1/pets`：新建，请求体 `{"name": "小橘", "species": "豹纹守宫", "morph": "橘化", "birth_date": "2025-06-01"}`，只有 `name` 必填（非空、≤64 字符），上限 20 只。
- `GET /api/v1/pets/{pet_id}`、`PUT /api/v1/pets/{pet_id}`、`DELETE /api/v1/pets/{pet_id}`（级联删除蜕皮记录）。

### 蜕皮日志

- `GET /api/v1/pets/{pet_id}/shed-records`：按开始日倒序。
- `POST /api/v1/pets/{pet_id}/shed-records`：`{"started_on": "2026-10-25", "completed_on": "2026-10-27", "notes": "完整蜕皮"}`。`completed_on` 可空（进行中），早于 `started_on` 报 400，同宠物同开始日报 `409 CONFLICT`。
- `PUT /api/v1/pets/{pet_id}/shed-records/{record_id}`、`DELETE .../{record_id}`。

### 下一次蜕皮预测

`GET /api/v1/pets/{pet_id}/shed-prediction?today=YYYY-MM-DD`（`today` 缺省取服务端当天）：

```json
{
  "pet_id": "01M6...",
  "predictable": true,
  "reason": null,
  "median_interval_days": 27,
  "mad_days": 3,
  "next_window_start": "2026-11-18",
  "next_window_end": "2026-11-24",
  "based_on_cycles": 2,
  "today": "2026-11-09"
}
```

- 至少 3 条**完整**记录（有 `completed_on`）才能算出 ≥2 个间隔；不足时 `predictable: false` 并说明原因。
- 预测窗口 = 最后一次开始日 + (中位间隔 − MAD) 到 (中位间隔 + MAD)；窗口已过则判不可预测并提示确认是否有漏记。

### 拍照查验（聚合端点）

`POST /api/v1/pets/{pet_id}/check-photo`，`multipart/form-data`（字段 `file`）或裸 `image/*` 请求体。一次调用完成：上传（`device_id` 为 `pet-{pet_id}`）→ 定位 → 分类 → 返回状态与照护建议：

```json
{
  "image_id": "01M6...",
  "state": "shedding",
  "confidence": 0.9985,
  "probabilities": {"normal": 0.0015, "shedding": 0.9985},
  "advice": "守宫正在蜕皮。保持饲养箱湿度在 50% 以上，提供湿润躲避穴，切勿强行撕扯皮肤；..."
}
```

`advice` 按四态映射：正常给观察要点、蒙白给加湿建议、蜕皮中给环境管理提醒、未知建议重拍。状态分类模型未配置时返回 `503 MODEL_UNAVAILABLE`。

### 护理知识库

- `GET /api/v1/knowledge/topics`：话题列表（overview / environment / feeding / shedding-basics / stuck-shed / hydration），静态内容不走数据库。
- `GET /api/v1/knowledge/topics/{slug}`：话题详情，`sections` 为标题+要点数组。未知 slug 返回 404。

内容来源 `docs/gecko-params.md`（已核实修订，来源分级见该文档）。

### 卡皮风险评估

`POST /api/v1/risk-assessment`，请求体六道单选题：

```json
{
  "last_shed_complete": "complete | partial | stuck | unknown",
  "eye_condition": "clear | dull | retained_spectacle",
  "toe_condition": "normal | discolored | swollen",
  "hydration": "daily | occasional | rarely_never",
  "humidity": "below_30 | unknown | above_50",
  "water_bowl": "fresh_daily | stale_or_absent"
}
```

规则引擎打分（部分残留/大片残留 +3、眼部残留 +3 且附带就医警告、脚趾肿胀 +3 / 变色 +2、饮水极少 +2、湿度不足或未知 +1、水碗不洁 +1），0–1 `low`、2–4 `moderate`、≥5 `high`；响应含逐项 `factors` 说明与 `vet_warning`（仅眼部残留触发）。

### 蜕皮检测提醒链路

上传图片成功后，服务端会**自动**在后台跑「算指标 → 判蜕皮状态」两步（`SHEDGUARD_AUTO_PROCESS`，默认开），无需再手工调分析接口。若判定为「正在蜕皮」且该设备上一个有状态日不是蜕皮，则生成一条提醒并尝试推送。

- `POST /api/v1/devices`：App 上报推送 token，`{expo_push_token, platform, device_id?, pet_id?}`；同 token 重复上报做 upsert，返回 201 与设备记录。
- `DELETE /api/v1/devices/{id}`：注销设备，204；不存在 404。
- `GET /api/v1/alerts?device_id=&pet_id=&limit=`：按设备或宠物拉提醒列表（时间倒序），App 打开时兜底拉取。
- `PATCH /api/v1/alerts/{id}`：`{"read": true}` 标记已读，返回更新后的提醒。

提醒规则与去重：唯一键 `(device_id, local_date, kind=shedding_detected)`，同设备同一天只建一条；`SHEDGUARD_ALERT_COOLDOWN_HOURS`（默认 24）内的已投递提醒会跳过重复推送。推送状态 `push_status` 取值 `pending / sent / failed / skipped`；`DeviceNotRegistered` 会清理失效 token。推送关闭（`SHEDGUARD_PUSH_ENABLED=false`）时提醒仍入库，仅 `push_status=skipped`。

### 设备健康兜底提醒

除了「检测到蜕皮」，服务端还会主动发现两类沉默故障，避免「没提醒 = 没事」的误判：

| kind | 触发条件 | 推送标题 |
|---|---|---|
| `device_silent` | 活跃时段（默认 08:00–20:00）内超过 `SHEDGUARD_DEVICE_SILENCE_HOURS`（默认 6）小时没有新上传 | 设备可能离线 |
| `no_detection` | 同一设备连续 `SHEDGUARD_NO_DETECTION_STREAK`（默认 5）次上传都没检出守宫 | 看不到守宫 |

- 后台任务每 `SHEDGUARD_HEALTH_SCAN_MINUTES`（默认 10）分钟扫描一次已注册设备；`SHEDGUARD_HEALTH_MONITOR_ENABLED=false` 可关闭。
- 从未上传过的设备不判静默（避免设备还没配置就报警）；夜间不判静默。
- 同一设备同一天同一类提醒只建一条（唯一键去重）。

### 萌照（今日近景）

系统每天自动从当天上传的照片里挑一张「主体够大、够清晰」的守宫照，裁成正方形成品图，在首页与相册展示。选片完全基于已有指标，不需要新硬件。

选片流程：

1. 取当天该设备已分析过、且检出守宫的图片；
2. 硬门槛：检测置信度 ≥ `SHEDGUARD_PORTRAIT_MIN_DETECTOR_CONFIDENCE`（默认 0.45）、主体占比 ≥ `SHEDGUARD_PORTRAIT_MIN_SUBJECT_RATIO`（默认 0.10）、高光占比 ≤ 0.35；
3. 相对清晰度门槛：边缘密度低于当天候选中位数 × 0.8 的直接淘汰（避免「全体一样糊」时把好图也筛掉）；
4. 打分排序：`0.45 × 主体占比 + 0.35 × 清晰度 + 0.20 × 居中程度`；
5. 与最近若干张做 dHash 比对（汉明距离 ≤ 6 视为重复），按分数从高到低取第一张不重复的；
6. 以检测框为中心、留 35% 余量裁正方形，缩放并编码成 `SHEDGUARD_PORTRAIT_MAX_OUTPUT_PX` 的正方形 JPEG。

接口：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/pets/{pet_id}/portraits?day=&limit=` | 相册列表（按日期倒序） |
| GET | `/api/v1/pets/{pet_id}/portraits/today` | 今天那一张 |
| GET | `/api/v1/pets/{pet_id}/portrait-settings` | 读设置（无记录时返回默认：开、每天 1 张、08:00–20:00） |
| PUT | `/api/v1/pets/{pet_id}/portrait-settings` | 改设置，非法时间窗返回 400 |
| POST | `/api/v1/portraits/{shot_id}/feedback` | 反馈 `like` / `skip` / `crop_head`（带 `crop_box`） |
| GET | `/api/v1/portraits/{shot_id}/image` | 成品图（`?token=` 或 Bearer） |

说明：

- `per_day`（0–6）把白天时段均分成若干「槽位」，每个槽位最多生成一张；`per_day = 0` 只关闭生成，不删除已有照片。
- 提醒复用 `alerts`，`kind = portrait_ready`；由于提醒唯一键是 `(device_id, local_date, kind)`，**每天只有第一张会推送**，其余只入库。
- 成品图是二次编码的 JPEG，不能当证据图；原图仍按原样保存在 `data/images/`。
- 后台任务每 `SHEDGUARD_PORTRAIT_SCAN_MINUTES`（默认 10）分钟扫一次；`SHEDGUARD_PORTRAIT_ENABLED=false` 可整体关闭。

### 数据贡献（自愿分享）

默认**关闭**。用户在 App 里打开开关后，服务端会把每次判为「正在蜕皮」的那张图裁出特写（可选连整张原图），在后台批量上传到开发者自己的私有收件箱（默认是 HuggingFace 数据集仓库）。目的只有一个：把真实饲养箱里的照片攒起来，用于域适应与后续蒙白样本。

要点：

- **不开开关不采集**：连数据库行都不写，也不发任何网络请求。
- **每次蜕皮最多 3 张**（`SHEDGUARD_CONTRIBUTION_PER_EVENT_LIMIT`），同一天同一设备计数到上限就停。
- **重新编码**：上传前一律用 `cv2.imencode` 重编码，顺带丢掉 EXIF/GPS。
- **不含身份信息**：远端路径是 `sha256(设备号)[:12]/日期/sha256(图)[:12].jpg`，元数据只允许 7 个白名单字段（`sha12 / state / confidence / local_date / has_full / width / height`），不含宠物名、用户 id、设备号原值、原文件名。
- **撤回**：删本地文件 + 尽力删远端（HF 提交历史里可能仍留有旧版本，见规格第 10 节）。
- **没配收件箱不假装成功**：收件箱未配置时上传器是 `NoopUploader`，样本留在本地标 `pending`，`upload-now` 返回 `skipped`。

接口（`prefix="/api/v1"`，全部走鉴权）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/contribution-settings` | 读开关（无记录时返回 `enabled=false, include_full=false`） |
| PUT | `/contribution-settings` | 改 `enabled` / `include_full` |
| GET | `/contributions?limit=` | 已分享列表 + `stats`（total / pending / uploaded / failed / withdrawn） |
| GET | `/contributions/{sample_id}/image?full=&token=` | 本地缩略图或整图（`?token=` 供 RN `<Image>`） |
| POST | `/contributions/{sample_id}/withdraw` | 撤回这一张（删本地 + 尽力删远端） |
| POST | `/contributions/export` | 打包 zip 留档，201 |
| GET | `/contributions/exports/{export_id}` | 下载 zip |
| POST | `/contributions/upload-now` | 手动催一次上传，返回 `{uploaded, failed, skipped}` |

流程与接线：

1. `services/processing.py` 在判定为 `shedding` 之后、提醒去重之前调用 `_enqueue_contribution`（整段 `try/except` 只记日志，**贡献功能绝不影响蜕皮检测**）；
2. 入队时按检测框裁剪（外扩 `SHEDGUARD_CONTRIBUTION_CROP_PADDING`）、重编码、写 `data/contributions/<owner>/crop/<sha12>.jpg`；
3. 后台循环每 `SHEDGUARD_CONTRIBUTION_UPLOAD_MINUTES`（默认 30）分钟跑一次 `upload_once`，把 `pending`（及未超次数的 `failed`）样本按 `SHEDGUARD_CONTRIBUTION_UPLOAD_BATCH` 分批提交；
4. 上传失败 `upload_attempts += 1`，达到 5 次标 `failed` 不再重试。

配置收件箱的完整步骤见 `docs/contribution-setup.md`。

### 摄像头接入（P30）

用户可以用家里已有的摄像头作为抓拍来源，不必买专用硬件。适配器只负责交出一张 JPEG，之后的落盘、去重、判皮判定与提醒完全复用设备上传那条链路。

支持两类来源：

| `provider` | 需要的配置 | 说明 |
|---|---|---|
| `rtsp` | `url`，可选 `user` / `credential` | 通用 RTSP/HTTP 流；服务端必须能路由到摄像头（自托管场景） |
| `ezviz` | `device_serial`、`app_key`、`app_secret`，可选 `channel` | 萤石开放平台；接口路径按公开文档实现，账号开通后需再核一次 |

接口：

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/v1/cameras` | 注册摄像头，`201` |
| `GET` | `/api/v1/cameras` | 列表，**配置已脱敏**，只给 `has_secret` |
| `PATCH` | `/api/v1/cameras/{id}` | 改名、换宠物、启停、改配置 |
| `DELETE` | `/api/v1/cameras/{id}` | 删除，`204` |
| `POST` | `/api/v1/cameras/{id}/test` | 试连一次，**不落库**，永远 `200` + `{ok, kind, detail, took_ms}` |
| `POST` | `/api/v1/cameras/{id}/snapshot` | 抓一张入库并走完整流水线，`202`；取不到画面返回 `502 CAMERA_UNAVAILABLE` |

要点：

- 抓到的帧以 `device_id = camera-<camera_id>` 写入 `images`，与 ESP32 上传同构（`validate_device_id` 只允许 `[A-Za-z0-9_-]`，所以用短横线而不是冒号）；
- 密码等敏感字段用 Fernet 加密存 `cameras.secret_enc`；**没配 `SHEDGUARD_SECRET_KEY` 时拒绝保存密码**（返回 `400`），不会退化成明文；
- 响应里的 `config` 会脱敏（RTSP 地址变成 `rtsp://u:***@host/path`），日志与截图都不该出现明文；
- 连续失败达到 `SHEDGUARD_CAMERA_MAX_FAILURES` 时建一条 `camera_offline` 提醒（同一设备同一天同类只建一条）；
- 抓帧有硬超时：OpenCV 的 open/read 超时属性在 FFMPEG 后端不生效，所以抓帧放线程池、用 `future.result(timeout=...)` 切断（实测 15 秒返回 `unreachable`，不会把后台循环拖死）。

**已知限制**：萤石开放平台需要企业资质与应用审核；托管部署下服务端路由不到用户家里的摄像头；真实画面分布（广角、夜视、玻璃反光）未经训练集覆盖。

### App 接口错误码补充

| 码 | 状态 | 触发场景 |
|---|---|---|
| `CONFLICT` | 409 | 同宠物同日已有蜕皮记录 |


### 错误码

| 码 | 状态 | 触发场景 |
|---|---|---|
| `INVALID_REQUEST` | 400 | 参数或请求头非法 |
| `EMPTY_PAYLOAD` | 400 | 请求体为空 |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | 魔数既非 JPEG 也非 PNG |
| `PAYLOAD_TOO_LARGE` | 413 | 超过 `SHEDGUARD_MAX_UPLOAD_BYTES` |
| `NOT_FOUND` | 404 | 图片或宠物不存在 |
| `CONFLICT` | 409 | 同宠物同开始日已有蜕皮记录 |
| `STORAGE_UNAVAILABLE` | 503 | 数据目录、数据库或模型文件不可用 |
| `MODEL_UNAVAILABLE` | 503 | 状态分类模型未配置或加载失败 |
| `UNAUTHORIZED` | 401 | 缺少、格式错误或无效的访问令牌 / 设备令牌 |
| `CAMERA_UNAVAILABLE` | 502 | 摄像头暂时取不到画面：网络不通或设备正在重启 |
| `RATE_LIMITED` | 429 | 超过 `SHEDGUARD_RATE_LIMIT_PER_MINUTE` 配置的请求速率 |
| `INTERNAL_ERROR` | 500 | 未预期异常 |

### 请求限流

`SHEDGUARD_RATE_LIMIT_PER_MINUTE`（默认 `0`，即关闭）大于 0 时，服务端按「客户端 IP + `Authorization` 头哈希前 12 位」维护进程内令牌桶：每分钟匀速补充 N 个令牌，最多积压 `SHEDGUARD_RATE_LIMIT_BURST`（默认 60）个。超过速率返回 429 与 `RATE_LIMITED`；`/healthz`、`/readyz`、`/docs`、`/openapi.json` 始终放行。限流状态在进程内存中，多进程部署时各进程独立计数；长期未出现的 key 会被定期清理。

## 账号与鉴权

本项目用**匿名账号**隔离数据，不需要注册登录。

| 接口 | 说明 |
|---|---|
| `POST /api/v1/users/anonymous` | 领取匿名账号，返回 `{"user_id", "token", "recovery_code"}`；`token` 与 `recovery_code` 只返回这一次 |
| `POST /api/v1/users/recover` | 用恢复码换回账号：返回**新** `token` 与**新** `recovery_code`，旧令牌与旧码同时失效；恢复码大小写、分隔符不敏感 |
| `POST /api/v1/users/me/recovery-code` | 已登录状态下生成新的恢复码（旧码作废，令牌不变） |
| `GET /api/v1/users/me` | 校验令牌并返回当前账号 |
| `DELETE /api/v1/users/me` | **删除当前账号及其名下全部数据**：宠物、蜕皮记录、提醒、推送设备、摄像头（含加密凭据）、萌照与反馈、贡献样本，以及关联的图片文件与衍生指标/状态；返回 204，之后同一 token 一律 401 |
| `GET /api/v1/weekly-summary` | 本周小结：`?week_offset=0` 本周、`-1` 上周。返回 `start/end`（周一→周日，服务端时区）+ `photo_days/photos/analysed/sheds_completed/sheds_in_progress/alerts`，只统计本人设备 |
| `GET /api/v1/cameras/today` | 每台摄像头今天的状态：`frames_today`、`last_frame_at_utc`、`gecko_seen`、`status`、`last_error`。**`frames_today=0` 不等于一切正常** |
| `PUT /api/v1/pets/{pet_id}/shed-records/{record_id}/check` | **蜕完检查**：`{"clean", "toes", "stuck"}` 三个布尔答案，存在这条蜕皮记录上；只允许对已完成的蜕皮检查（否则 400） |
| `POST /api/v1/shedding/{image_id}/correction` | **判错纠错**：`corrected_state` 只能是 `normal` / `opaque` / `shedding`（`unknown` 拒绝）；同一用户同一图覆盖写，返回 `predicted_state` 与 `model_was_wrong` |
| `GET /api/v1/shedding/{image_id}/correction` | 读当前用户对这张图的纠错；没有则 `correction` 为 `null` |
| `GET /api/v1/corrections` | 列出本账号全部纠错（新的在前，最多 500），用于统计准确率与挑训练样本 |
| `GET /api/v1/users/me/export` | **导出当前账号的全部数据**（zip）：`README.txt`、`pets.json`、`shed_records.json`、`alerts.json`、`corrections.json`、`images.json`（照片清单）与 `images/<日期>/<id>.jpg` 原图；原图不重新编码，临时包在响应结束后自动删除 |
| `POST /api/v1/users/me/media-token` | 签发 **5 分钟短时媒体令牌**（`user_id.exp.sig`，HMAC-SHA256），供 `<img>` / `<Image>` 用 `?media_token=` 读图；未配置 `SHEDGUARD_SECRET_KEY` 时返回 503 `SIGNING_UNAVAILABLE` |

- 服务端只保存令牌的 `sha256`，明文令牌仅存于客户端。
- 除 `knowledge` / `risk` / `healthz` 外，业务接口都要求 `Authorization: Bearer <token>`。
- 访问别人的宠物/日志/提醒统一返回 **404**（不返回 403，避免暴露资源是否存在）。
- 图片内容接口额外接受 `?token=` 查询参数，供 React Native `<Image>` 使用（它无法附加请求头）。
- 固件上传走共享设备令牌：请求头 `X-Device-Token`，与 `SHEDGUARD_DEVICE_TOKEN` 比对；该项为空时不校验，仅记 WARNING。
- 迁移前的历史宠物（`owner_id="legacy"`）不会被任何匿名账号看到。

## 配置

全部通过环境变量或 `server/.env` 提供，启动时校验，非法值直接失败。

| 变量 | 缺省值 | 说明 |
|---|---|---|
| `SHEDGUARD_DATA_DIR` | `./data` | 图片与数据库所在目录 |
| `SHEDGUARD_DB_URL` | 由 `data_dir` 派生 | 显式指定时覆盖派生值 |
| `SHEDGUARD_HOST` | `127.0.0.1` | 监听地址 |
| `SHEDGUARD_PORT` | `8000` | 监听端口 |
| `SHEDGUARD_MAX_UPLOAD_BYTES` | `10485760` | 单张图片上限 |
| `SHEDGUARD_TIMEZONE` | `Asia/Shanghai` | 计算 `local_date` 与代表帧目标时刻用 |
| `SHEDGUARD_CAPTURE_HOUR` | `20` | 每日代表帧的目标整点（0–23） |
| `SHEDGUARD_CAPTURE_WINDOW_MINUTES` | `180` | 目标时刻两侧的容差窗口（0–720） |
| `SHEDGUARD_DETECTOR_MODEL` | 空 | ONNX 检测模型路径；为空则用空检测器 |
| `SHEDGUARD_DETECT_MIN_CONFIDENCE` | `0.35` | 检测框置信度下限（0–1） |
| `SHEDGUARD_BACKGROUND_DAYS` | `7` | 计算曝光参考值回看的有效天数（1–60） |
| `SHEDGUARD_BASELINE_DAYS` | `14` | 判定时回看的历史天数（3–90） |
| `SHEDGUARD_MIN_BASELINE_SAMPLES` | `7` | 判定所需的最少基线样本数（3–90） |
| `SHEDGUARD_ROBUST_Z_THRESHOLD` | `2.0` | 单指标越界的稳健 Z 阈值（1.0–6.0） |
| `SHEDGUARD_ALERT_MIN_SIGNALS` | `2` | 触发所需的最少命中指标数（1–6） |
| `SHEDGUARD_ALERT_CONSECUTIVE_DAYS` | `2` | 触发所需的连续天数（1–7） |
| `SHEDGUARD_STATE_MODEL` | 空 | ONNX 状态分类模型路径；为空则识别接口返回 503 |
| `SHEDGUARD_STATE_MIN_CONFIDENCE` | `0.6` | 低于此置信度降级为 `unknown`（0–1） |
| `SHEDGUARD_STATE_CROP_PADDING` | `0.08` | 按检测框裁剪时的外扩比例（0–0.3） |
| `SHEDGUARD_QUALITY_GATE_ENABLED` | `false` | 是否启用输入质量门；**默认关**，演示与生产要显式打开 |
| `SHEDGUARD_QUALITY_MIN_SHARPNESS` | `25.0` | 灰度拉普拉斯方差下限，低于则判 `too_blurry`（≥0） |
| `SHEDGUARD_QUALITY_MIN_LIGHTNESS` | `18.0` | CIE L\* 均值下限，低于则判 `too_dark`（0–100） |
| `SHEDGUARD_QUALITY_MAX_SATURATED` | `0.20` | 近白像素（任一通道 ≥250）占比上限，超过判 `overexposed`（0–1） |
| `SHEDGUARD_QUALITY_MEASURE_SIZE` | `224` | 量质量前把裁剪图缩放到多少边长（64–1024） |
| `SHEDGUARD_AUTO_PROCESS` | `true` | 上传成功后自动跑指标与状态判定 |
| `SHEDGUARD_PUSH_ENABLED` | `true` | 是否启用 Expo 推送；关时提醒仍入库但标记 skipped |
| `SHEDGUARD_EXPO_PUSH_URL` | `https://exp.host/--/api/v2/push/send` | Expo Push 接口地址 |
| `SHEDGUARD_PUSH_TIMEOUT_SECONDS` | `5.0` | 单次推送请求超时（秒） |
| `SHEDGUARD_ALERT_COOLDOWN_HOURS` | `24` | 同设备同类提醒的推送冷却（小时，0–168） |
| `SHEDGUARD_AUTH_ENABLED` | `true` | 是否要求匿名账号令牌；关闭时所有请求以内置 `dev` 用户身份运行 |
| `SHEDGUARD_DEVICE_TOKEN` | 空 | 固件上传用的共享设备令牌；为空则不校验（记 WARNING） |
| `SHEDGUARD_CORS_ORIGINS` | 空 | 允许跨域的来源，逗号分隔；`*` 表示全部。为空不加 CORS 头（生产默认）。仅网页版调试时设 `*` |
| `SHEDGUARD_HEALTH_MONITOR_ENABLED` | `true` | 是否启动设备健康后台扫描 |
| `SHEDGUARD_HEALTH_SCAN_MINUTES` | `10` | 扫描周期（分钟，1–1440） |
| `SHEDGUARD_DEVICE_SILENCE_HOURS` | `6` | 活跃时段内多久没上传算静默（1–48） |
| `SHEDGUARD_NO_DETECTION_STREAK` | `5` | 连续多少次未检出守宫算异常（2–20） |
| `SHEDGUARD_CAPTURE_START_HOUR` | `8` | 活跃时段起始整点（0–23） |
| `SHEDGUARD_CAPTURE_END_HOUR` | `20` | 活跃时段结束整点（0–23） |
| `SHEDGUARD_IMAGE_RETENTION_DAYS` | `0` | 照片保留天数；`0` 永久保留，大于 0 时后台清理（0–3650） |
| `SHEDGUARD_RATE_LIMIT_PER_MINUTE` | `0` | 每客户端每分钟请求上限；`0` 关闭（0–6000） |
| `SHEDGUARD_RATE_LIMIT_BURST` | `60` | 令牌桶容量（突发上限，1–6000） |
| `SHEDGUARD_PORTRAIT_ENABLED` | `true` | 是否生成每日萌照 |
| `SHEDGUARD_PORTRAIT_SCAN_MINUTES` | `10` | 萌照扫描间隔（分钟，1–1440） |
| `SHEDGUARD_PORTRAIT_MIN_SUBJECT_RATIO` | `0.10` | 主体最小占比（0–1） |
| `SHEDGUARD_PORTRAIT_MIN_DETECTOR_CONFIDENCE` | `0.45` | 检测置信度下限（0–1） |
| `SHEDGUARD_PORTRAIT_MAX_OUTPUT_PX` | `640` | 成品图最长边（128–2048） |
| `SHEDGUARD_PORTRAIT_JPEG_QUALITY` | `88` | 成品图 JPEG 质量（40–100） |
| `SHEDGUARD_CONTRIBUTION_ENABLED` | `true` | 数据贡献功能是否可用（用户侧开关默认仍是关） |
| `SHEDGUARD_CONTRIBUTION_PER_EVENT_LIMIT` | `3` | 每次蜕皮最多留几张（1–10） |
| `SHEDGUARD_CONTRIBUTION_MAX_PENDING` | `200` | 待上传样本上限（10–5000） |
| `SHEDGUARD_CONTRIBUTION_CROP_PADDING` | `0.08` | 贡献图裁剪外扩比例（0–0.3） |
| `SHEDGUARD_CONTRIBUTION_UPLOAD_ENABLED` | `false` | 是否真的把样本传到收件箱 |
| `SHEDGUARD_CONTRIBUTION_UPLOAD_REPO` | 空 | 收件箱仓库（私有 HuggingFace 数据集） |
| `SHEDGUARD_CONTRIBUTION_UPLOAD_TOKEN` | 空 | 只对该仓库有写权限的 token（密钥） |
| `SHEDGUARD_CONTRIBUTION_UPLOAD_MINUTES` | `30` | 上传循环间隔（分钟，1–1440） |
| `SHEDGUARD_CONTRIBUTION_UPLOAD_BATCH` | `20` | 单批提交文件数（1–200） |
| `SHEDGUARD_CAMERA_ENABLED` | `true` | 是否启用摄像头定时抓拍循环 |
| `SHEDGUARD_CAMERA_POLL_MINUTES` | `30` | 抓拍间隔（分钟，1–1440） |
| `SHEDGUARD_CAMERA_TIMEOUT_SECONDS` | `15.0` | 单次抓帧超时（秒，≤120） |
| `SHEDGUARD_CAMERA_MAX_FAILURES` | `3` | 连续失败多少次后建离线提醒（1–20） |
| `SHEDGUARD_SECRET_KEY` | 空 | 摄像头密码的 Fernet 密钥；空值 = 拒绝保存密码 |
| `SHEDGUARD_LOG_LEVEL` | `INFO` | DEBUG / INFO / WARNING / ERROR / CRITICAL |
| `SHEDGUARD_LOG_FORMAT` | `json` | `json` 或 `console` |

## 存储布局

```
<DATA_DIR>/
  shedguard.db
  images/YYYY-MM-DD/<device_id>/HHMMSS_<sha8>.<jpg|png>
  contributions/<owner_id>/crop/<sha12>.jpg
  contributions/<owner_id>/full/<sha12>.jpg
  exports/contribution-<时间戳>-<6hex>.zip
```

文件先写同目录临时文件再原子重命名；路径完全由服务端生成，不接受客户端指定。

### 照片保留

`SHEDGUARD_IMAGE_RETENTION_DAYS`（默认 `0`，范围 0–3650）：`0` 表示永久保留（保持原行为）；大于 `0` 时，后台每 6 小时清理一次 `captured_at_utc` 严格早于 `now - N 天` 的图片。清理顺序是先删磁盘文件（文件已缺失视为已删，不报错），再删数据库行；对应的 `frame_metrics`、`shedding_states` 一并删除，`alerts` 保留但解除 `image_id` 引用（提醒历史不随照片消失）。正好等于截止时刻的图片不会被删。

## 迁移

```powershell
cd server
..\.venv\Scripts\alembic.exe -c alembic.ini revision -m "说明"
..\.venv\Scripts\alembic.exe -c alembic.ini upgrade head
```

服务启动时也会自动升级到最新版本；迁移失败不会阻断进程启动，`/readyz` 会持续返回 503 提示。

## 开发

```powershell
cd server
..\.venv\Scripts\python.exe -m pytest --cov --cov-report=term-missing
..\.venv\Scripts\ruff.exe check .
..\.venv\Scripts\mypy.exe
```

覆盖率门槛见 `pyproject.toml`（总体 85%）；业务层 `domain`、`services` 实测 90% 以上。

## 目录结构

```
server/
  pyproject.toml        项目配置与工具链
  alembic.ini           迁移配置
  requirements.lock     运行期依赖锁定
  .env.example          配置样例
  src/shedguard_server/
    app.py              应用装配
    config.py           配置模型
    errors.py           错误契约
    logging_setup.py    结构化日志
    ids.py              请求 ID 生成
    api/
      dependencies.py   依赖装配
      params.py         查询参数解析
      ratelimit.py      进程内令牌桶限流
      routes/           HTTP 路由（health / images / series / shed-events / analysis / shedding / pets / knowledge / risk）
    domain/             领域规则（校验、命名、时间、序列、事件、成像、检测、指标、判定、蜕皮状态、宠物、知识、风险）
    services/           用例编排
    infra/              数据库、存储、迁移执行、图像解码、ONNX 检测器与分类器
    migrations/         Alembic 版本
  tests/
    unit/               领域与工具层
    integration/        HTTP 端到端
```

## 已知欠账

无鉴权、无 HTTPS、无磁盘配额、无备份、存储未加密。详见设计规格第 16 节。