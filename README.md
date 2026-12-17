# shedguard

> 爬宠蜕皮监测：摄像头定时抓拍 → 服务端自动判定「正在蜕皮」→ App 提醒主人查看与护理。

## 一句话

**它要蜕皮了，你先知道。**

## 要解决的问题

爬宠（豹纹守宫、肥尾守宫等）蜕皮期湿度不够就会**卡皮**，导致趾头、尾巴坏死甚至死亡；而新手常常看不出「它正在蜕皮」。现有产品多在解决「环境稳不稳定」（温湿度监控、自动控温喷雾），却没人回答一个更具体的问题：**它现在是不是在蜕皮？**

## 解决方案

一套「监测硬件 + 服务端 + 配套 App」的闭环，**当前软件先行**：

1. **设备定时采集**：原型沿用 ESP32-S3-EYE；暂用 RTSP/萤石云摄像头与手机完成软件开发和兼容验证，在白天窗口定时取图，不把兼容来源当作最终唯一硬件形态
2. **服务端自动判定**：检测守宫 → 裁剪 → 蜕皮状态分类（正常 / 蜕皮中），判定为「正在蜕皮」且相比前一状态发生跃迁时生成提醒
3. **手机提醒**：通过 Expo 推送通知，App 里能看到抓拍原图与判定结果，并记录蜕皮日志、查阅护理知识、做卡皮风险评估

产品是「外挂」式的软硬结合监测系统，不做整箱。正式硬件产品化方案需另行评审；当前先完善配套软件，不表示放弃硬件。

**当前主线 P46**：校正产品定位，重构设备优先的 App（监测 / 记录 / 设备 / 我的），重点优化字号层级、排版和信息主次。规格已批准，现有 App 功能保持兼容；不伪造配网、OTA、心跳或实物验收。见 [`docs/specs/2026-12-16-hardware-first-app-design.md`](docs/specs/2026-12-16-hardware-first-app-design.md)。

## 项目现状

| 模块 | 状态 | 说明 |
|------|------|------|
| 后端服务（FastAPI + SQLite） | 完成 | 收图去重、体表指标、序列与事件、宠物档案、日志、知识库、风险问卷、提醒流水线、匿名账号鉴权、设备健康兜底、每日萌照选片、摄像头接入（RTSP/萤石云）、数据贡献、照片保留与请求限流（默认关闭）；520 测试 / 覆盖率 93.14% |
| 守宫检测模型 | 完成 | YOLO 导出 ONNX，测试集 mAP50 0.902 |
| 蜕皮状态分类器 | 完成（两态） | 正常 / 蜕皮中，同源测试集准确率 0.9286；退化测试显示组合退化下召回降至约 0.64，见 [`docs/robustness-2026-11-13.md`](docs/robustness-2026-11-13.md) |
| React Native App | 完成 | 三步向导 + 三 Tab（拍照 / 蜕皮记录 / 我的）+ 提醒详情与推送注册；摄像头接入页、萌照相册与设置、数据贡献页；统一设计令牌（8pt 间距 / 8 级字号 / 1px 细边），技术项折叠进「高级设置」 |
| ESP32-S3-EYE 固件 | 原型代码完成，未上板 | WiFi、NTP、定时抓拍、multipart 上传、断网补传队列，历史构建通过；2026-12-16 恢复软硬结合产品方向，正式硬件接入与产品化仍需设计和实物验收 |
| 真实饲养箱数据 | 缺口 | 尚无自采照片；蒙白（opaque）样本为零 |

完整的里程碑计划与决策记录见 [`docs/plan.md`](docs/plan.md)（**唯一权威计划**）与 [`docs/handoff.md`](docs/handoff.md)。

## 目录结构

```
shedguard/
├── docs/        # 产品、算法、规格与交接文档
├── firmware/    # ESP32-S3-EYE 固件（ESP-IDF）
├── server/      # 后端：收图、分析、判定、提醒（FastAPI + SQLite）
├── app/         # 手机 App（Expo + React Native + TypeScript）
├── ml/          # 模型训练脚本（检测器 + 状态分类器）
└── scripts/     # 仓库辅助脚本（git flow 助手）
```

## 分支与发布

项目用 git flow 管理：`main` 只放可发布版本，`develop` 是集成线，功能走 `feature/*`，发版走 `release/*`，线上修复走 `hotfix/*`；合并一律 `--no-ff`，版本用 `v0.2.0` 这样的标签。当前基线是 `v0.2.0`，每个版本做了什么见 [CHANGELOG.md](CHANGELOG.md)。

```powershell
.\scripts\gitflow.cmd feature-start -Name my-change
.\scripts\gitflow.cmd feature-finish -Name my-change
```

完整规则（含发版、热修、远端保护设置）见 [`docs/git-flow.md`](docs/git-flow.md)。

## 快速开始

### 后端

```bash
cd server
python -m venv .venv && . .venv/Scripts/activate   # Windows
pip install -e ".[dev]"          # 按 pyproject 版本区间安装（与 CI 一致）
# 如需复现本地验证过的精确版本（Python 3.14）：pip install -r requirements.lock
python -m shedguard_server        # 默认监听 127.0.0.1:8000，启动时自动跑迁移
```

### App

```bash
cd app
npx expo install
npx expo start          # 手机装 Expo Go 扫码预览
```

没有 Google 服务的安卓机装不了 Expo Go，可用网页版预览：`npx expo start --web`，服务端需设 `SHEDGUARD_CORS_ORIGINS=*`。详细步骤见 [`app/README.md`](app/README.md)。

### 固件

见 [`firmware/README.md`](firmware/README.md)，需要 ESP-IDF v5.4 环境。

## 质量门

- 后端：`ruff check src tests`、`mypy src tests`、`pytest`（覆盖率门槛 85%）全绿
- App：`npx tsc --noEmit`、`npx eslint .` 全绿

## 下一步

1. P46：先计划与规格，再分块完成设备优先 App 重构、安全回归、质量门与 GitHub CI 留档
2. 固件上板与真实机位验证：采集、补传、鉴权与有效画面；真实硬件未验收的项目保持未完成
3. 后续按 `docs/plan.md` 推进工程可靠性、真实用户验证与蒙白数据积累，不承诺提前预警

## 已知限制

- 仍无 HTTPS：假定家庭局域网环境；匿名账号令牌在局域网内明文传输
- 分类器只有「正常 / 蜕皮中」两类，蒙白暂无训练样本；准确性受网图训练数据限制
- 萤石云取图需要企业开发者资质与应用审核，个人账号大概率拿不到；RTSP 是并行退路
- 固件尚未在真实硬件上运行验证
- 推送依赖 Expo Push 服务与外网，且需要 EAS development build（Expo Go 收不到远程推送）

## 免责声明

本项目尚在验证阶段，所有健康相关建议只给行动参考，不做诊断，不替代异宠医生。
