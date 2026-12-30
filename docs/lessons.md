# 踩坑与防复发清单（lessons.md）

> 这份文件只记**已经真实犯过的错**，不写假设性的注意事项。
> 用法：每次动手前扫一眼对应小节；犯错后**立刻**把新条目补进来（现象 → 根因 → 正确做法 → 自查），否则下次还会踩。
> 新条目追加到对应分类末尾，不要重排已有编号。

---

## 0. 开工前 30 秒自查（最高频的五条）

1. 要改的文件里有中文吗？→ **只用 `edit` / `write` 工具**，禁止 `Get-Content -Raw` + `Set-Content` 管道。
2. 要新建测试文件吗？→ 文件名在 `tests/` 全树**唯一**（`unit/` 与 `integration/` 也算同一命名空间）。
3. 跑 `pytest` 要看统计吗？→ 加 `--junitxml`，不要读 `-q` 的尾行。
4. 跑 `mypy` 吗？→ 只跑 `mypy src tests`，不要 `mypy .`。
5. 调 `npx` / `npm` / Chrome / git push / pip 吗？→ 先想清楚是否需要 `danger-full-access`，以及是否必须用 `.cmd` 后缀。

---

## 1. 文件与文本编码（踩过 2 次，代价最高）

### 1.1 PowerShell 管道改写 UTF-8 中文文件 → 全文乱码

- **现象**：`classifier.py` 全部中文变 `锛?`；`docs/handoff.md` 与 `docs/plan.md` 出现「椤圭洰鎬昏鍒掞紙鍞竴鏉冨▉锛?」，diff 一片红。
- **根因**：`Get-Content -Raw` 在中文 Windows 上按 GBK 解码 UTF-8 字节，`Set-Content -Encoding utf8` 再把错误字符写回，不可逆。
- **正确做法**：改含中文的文件，一律 `edit`（定点替换）或 `write`（整文件重写）。
- **批量改名**：用 Python 脚本读 `encoding="utf-8"` + `re.sub` + 写回，不要用 PowerShell 管道。
- **自查**：`git diff` 里若出现成片非中文乱码，立即 `git checkout -- <file>` 回滚，换工具重做。

### 1.2 控制台中文乱码 ≠ 文件坏了

- **现象**：`read` 正常但 PowerShell 输出是乱码，误判文件损坏。
- **正确做法**：显示层问题用 `$env:PYTHONIOENCODING="utf-8"` + `[Console]::OutputEncoding=[System.Text.Encoding]::UTF8`；判断文件是否损坏只看 `git diff` 与 `read` 工具。

---

## 2. 测试（踩过 4 次）

### 2.1 同名测试文件 → pytest `import file mismatch`

- **现象**：`imported module 'test_shedding' has this __file__ attribute: ...`。
- **根因**：`tests/unit/test_x.py` 与 `tests/integration/test_x.py` 在 pytest 的模块命名空间里冲突。
- **已发生的四次**：`test_shedding.py` → `test_shedding_domain.py`；`test_alerts.py` → `test_alerts_api.py`；`test_health.py` → `test_health_domain.py`；`test_health_api.py` → `test_health_alerts_api.py`。
- **正确做法**：新建测试文件前先 `glob tests/**/test_*.py` 查重；命名带层次后缀（`_domain` / `_api` / `_service`）。

### 2.2 `pytest -q` 统计行在 PowerShell 管道里丢失

- **正确做法**：`pytest --junitxml=D:\shedguard\.tmp\junit.xml`，再读 XML 的 `testsuite` 属性拿 tests/failures/errors。

### 2.3 沙箱下 `tmp_path` 触发 `PermissionError`

- **现象**：集成测试用 `tmp_path` 建目录失败。
- **正确做法**：统一用 `tests/integration/conftest.py` 的 `workdir` fixture。

### 2.4 改完代码没重跑全量就下结论

- **正确做法**：任何服务端改动，收尾必须跑一次 `pytest --junitxml` + `ruff check .` + `mypy src tests` 三件套，缺一不算完成。

---

## 3. 类型检查与 Lint（踩过 3 次）

### 3.1 `mypy .` 撞 pytest 缓存目录

- **现象**：`PermissionError` 或扫到 `.pytest_cache`。
- **正确做法**：`mypy src tests`（`pyproject.toml` 的 `files=["src","tests"]` 已固定）。

### 3.2 `client.app.state.x = ...` 报 attr-defined

- **正确做法**：行尾加 `# type: ignore[attr-defined]`。**不要**用 PowerShell 管道批量插注释——曾把注释插到赋值语句中间，改成 Python 正则重做。

### 3.3 `Settings(_env_file=None, **base)` 的 ignore 码写错

- **正确做法**：`# type: ignore[call-arg]`（不是 `arg-type`）。mypy 报 `Unused "type: ignore"` 就是码写错了。

---

## 4. `edit` 工具本身（踩过 2 次）

### 4.1 替换范围过大，误删函数体

- **现象**：`_parse_utc`、`InternalError` 整段被删，`NameError` 连锁报错。
- **正确做法**：`old_string` 只取**足够唯一的短片段**（3–8 行），不要整段函数；改完立刻 `read` 确认上下文完整。
- **自查**：编辑后跑一次 `ruff check` + 导入测试，能第一时间抓到语法/引用错误。

### 4.2 `file changed since it was read`

- **正确做法**：先 `read` 再 `edit`，不要复用旧读取结果。

---

## 5. 环境与权限（踩过 6 次）

### 5.1 `npx` / `npm.ps1` 被执行策略挡

- **正确做法**：一律 `npx.cmd` / `npm.cmd`。

### 5.2 `pip install` 报 `[Errno 13] Permission denied ... pip-unpack-...`

- **正确做法**：同一命令加 `sandbox_permissions=danger-full-access` 重试；并把 `TEMP`/`TMP`/`--cache-dir` 指到 `D:\shedguard\.tmp\`。

### 5.3 `ensurepip` 建 venv 失败（`WinError 5` 删临时目录）

- **正确做法**：把 Anaconda 的 `Lib\site-packages\pip` 与 `pip-*.dist-info` 复制进 `.venv\Lib\site-packages`。

### 5.4 Expo / Chrome / git push 写系统目录被拒

- **正确做法**：`npx expo install`、`expo start`（写 `C:\Users\user\.expo`）、headless Chrome（IPC 命名管道）、`git push`（ssh-agent 管道）都需要 `danger-full-access`。
- **注意**：PowerShell 会把 git 的 stderr 进度当错误显示，**exit code 才是判据**。

### 5.5 npm 缓存目录不可写

- **正确做法**：`$env:npm_config_cache="D:\shedguard\.tmp\npm-cache"`。

### 5.6 `cd` 到含括号的目录（如 `(tabs)`）

- **现象**：`找不到接受实际参数"$null"`。
- **正确做法**：整体加引号 `cd "app\src\app\(tabs)"` 或改用 `-LiteralPath`。

### 5.8 训练脚本缓存与 stderr 重定向触雷（torch / PowerShell，高频）

- **第 2 次缓存写入失败（2026-12-30）**：加载 `torchvision` 时出现 `WinError 5`。权重已缓存，但 TorchInductor 在导入时仍会创建目录，当前进程无法在公共缓存目录中新建子目录。保留已缓存的权重路径，本次实验的 `TORCHINDUCTOR_CACHE_DIR`、`TEMP` 和 `TMP` 改到仓库内可写的 `.work/` 子目录。开训前先自动检查导入、GPU 张量运算和权重文件可读性。

### 5.10 ONNX 导出请求的算子集与成品版本不同（2026-12-30，首次记录）

- **现象**　v10 请求算子集 17，导出日志显示版本转换失败，但进程成功，文件可加载。
- **根因**　当前 PyTorch 导出器先生成算子集 18，降级时无法转换某个轴参数，保留了 18。回读 v9 候选也是 18。
- **正确做法**　以成品的 `opset_import` 为准，检查目标运行时能否加载并比较 PyTorch 与 ONNX 的实际输出。
- **自查**　运行 `onnx.checker.check_model`，核对输入形状、类别顺序和同一批图的预测差异。

### 5.11 Ruff 0.17.3 输出格式差异时崩溃（2026-12-30，首次）

- **现象**　检查后端格式时，详细差异渲染报 `Annotation range` 越界。
- **根因**　错误栈位于 Ruff 的诊断片段渲染器，具体触发字符 [待核实]。
- **正确做法**　用 `ruff format --check --output-format concise` 取得完整清单，单独检查本轮文件，避免改动无关代码。
- **自查**　同时核对退出码、变更范围与基线文件，区分工具崩溃和实际格式差异。

---

## 6. 后端与数据模型（踩过 4 次，都是真 bug）

### 6.1 按 owner 过滤时丢掉 `pet_id IS NULL` 的设备级提醒

- **现象**：`test_alerts_api.py::TestUploadPipeline` 断言 1 条实得 0 条。
- **根因**：`AlertRepository.list` 用 `pet_id.in_(owned)`，把 `pet_id IS NULL` 的设备级提醒排除。
- **正确做法**：`or_(AlertRow.pet_id.is_(None), AlertRow.pet_id.in_(owned))`。

### 6.2 按 pet 过滤时同样丢掉设备级提醒（同类 bug 第二次）

- **现象**：`device_sim --pet-name` 上传后 App 日志页看不到提醒。
- **正确做法**：`or_(AlertRow.pet_id == pet_id, AlertRow.pet_id.is_(None))`，并加回归测试 `test_device_level_alert_visible_when_filtering_by_pet`。
- **教训**：**凡是「按某个外键过滤」的仓储方法，都要先问一句「为空的行该不该看见」**，并为两种情况各写一条测试。

### 6.3 推送被禁用时被误记成 `failed`

- **正确做法**：`deliver` 里对 `PushStatus.SKIPPED` 直接 `continue`；无 token 的目标也跳过（不记失败）。

### 6.4 缓存键没覆盖「影响结果的参数」，改配置后旧结论被原样返回

- **现象**（P35 审查抓到）：开着输入质量门把一张糊图判成 `unknown/too_blurry`，关掉质量门、再拍**同一张照片**，接口仍返回「这张有点糊」「先重拍」。
- **根因**：`SheddingService.analyze` 命中缓存只比 `state_version` 与 `classifier_name`，而质量门的开关与三条阈值同样改变结论；`ingest` 又按 SHA-256 去重，同一张图永远复用同一个 `image_id`。
- **正确做法**：把「版本 + 门开关 + 三条阈值 + 测量边长 + 置信度门 + 裁剪外扩」拼成指纹存进 `pipeline_signature`，命中要求指纹完全一致；列为 NULL（加指纹前的旧行）一律当失效重算。回归测试写两条：切换开关、抬高阈值，都必须重算。
- **通用教训**：**凡是缓存/幂等命中判断，都要能回答「哪些输入变了结论就该变」**；把答案做成一个指纹列，而不是逐个 `if` 追加条件 —— 加参数时忘记同步，正是这类 bug 的温床。

### 6.5 领域对象的属性名不一定是表的列名（P38）

- **现象**：写账号级删除时按 `CameraRow.device_id` 查摄像头设备号，运行时 `AttributeError: type object 'CameraRow' has no attribute 'device_id'`。
- **根因**：`camera.device_id` 是 `domain/camera.py` 里 `Camera` 的**派生属性**（`camera_device_id(id)` → `"camera-<id>"`），表里只有 `id`。业务层看到 `camera.device_id` 用得很顺，就误以为它是一列。
- **正确做法**：写跨表 `select` / `delete` 之前先看 `infra/tables.py` 的真实列；派生值一律调 domain 里的函数（`camera_device_id`）算，不要在仓储里手拼字符串。同类还有 `pet-<id>`（拍照查验的虚拟设备号），也应抽成常量而不是散落字面量。
- **自查**：新增任何 `select(X.y)` 时，先在 `tables.py` 里 grep 一遍 `y` 是否真是列。

---

## 7. 模型与训练（踩过 3 次）

### 7.1 `torch.onnx.export` 缺 `onnxscript`

- **正确做法**：`onnxscript>=0.2` 写进 `ml/requirements.txt`。

### 7.2 导出产生 `.onnx.data` 外部权重，沙箱 `rmdir` 失败

- **正确做法**：脚本里 `inline_external_data(target)`（`onnx.load` + `onnx.save` 并回单文件），命令加 `danger-full-access`。

### 7.3 评估与推理的预处理不一致

- **正确做法**：训练评估只用 `Resize((224,224))`、不做 `CenterCrop`，与服务端 `cv2.resize` 整图缩放保持一致。

---

## 8. 前端（React Native / Expo，踩过 4 次）

### 8.1 `Link asChild` 包 `Pressable` 会丢掉 style

- **现象**：卡片边框、横向排列、内边距全部失效，元素竖排。
- **正确做法**：不用 `Link`，改 `import { router } from 'expo-router'` + `onPress={() => router.push(...)}`。

### 8.2 `react-hooks/set-state-in-effect`

- **现象**：`useEffect(() => setX(...), [dep])` 被 lint 拒。
- **正确做法**：改成派生值（`const value = draft === '' ? source : draft;`），或用 `useQuery` 取代 effect 里 setState。

### 8.3 `Notifications.AndroidImportance` 在 eslint 下 `not found`

- **正确做法**：直接写字面量 `3` 并加注释说明。

### 8.4 样式数组漏了基础样式

- **现象**：`SecondaryButton` 只有 `styles.buttonSecondary`，渲染成贴边纯文字。
- **正确做法**：`[styles.button, styles.buttonSecondary, ...]`，基础样式永远在最前。

### 8.5 提交前忘回滚调试用临时改动

- **已发生**：`serverUrl.ts` 里把 `?? ''` 临时改成 `http://127.0.0.1:8130` 便于截图。
- **正确做法**：调试改动集中在一处并留 `// TODO(临时)` 标记；提交前 `git diff` 逐行过一遍。

### 8.6 新增路由后 `tsc` 报路径不存在

- **正确做法**：起一次 `$env:CI=1; npx expo start --web` 让它生成 `.expo/types/router.d.ts` 再 typecheck。

### 8.7 react-native-web 的 `Switch` 开启态滑块不听 `thumbColor`

- **现象**：纸感配色里开关打开后，轨道是近黑没错，但**滑块是青色 `#009688`**，在一片黑白里非常刺眼。
- **根因**（`app/node_modules/react-native-web/dist/exports/Switch/index.js`）：
  ```js
  var thumbCurrentColor = value
    ? activeThumbColor ?? defaultActiveThumbColor   // #009688
    : thumbColor ?? defaultThumbColor;
  ```
  `thumbColor` **只在关闭态生效**；开启态只认 `activeThumbColor`，而 `activeThumbColor` 不在 RN 的类型定义里，所以 ts 也拦不住。
- **正确做法**：收进 `components/ui.tsx` 的 `Toggle`，在 web 上补 `activeThumbColor`（用 `as unknown as SwitchProps` 绕过类型），**页面里不要直接用 RN 的 `Switch`**——各页各写一遍必漏一处。

### 8.8 组件自带的间距会和容器的 `gap` 叠加（P37）

- **现象**：想让「两件不同的事」之间隔 40，于是给 `Group` 写 `marginTop: 40`；结果实际是 **64**——因为 `Screen` 的 `contentContainerStyle` 已经有 `gap: 24`，两者叠在一起。
- **根因**：RN 的 `gap` 与子元素的 `margin` 是两套机制，同时生效。设计时只算了一边。
- **正确做法**：定间距时先确认「这个组件在哪些容器里出现」；`Group` 现在只加 `marginTop: 16`，与 `Screen` 的 24 叠成 40。**如果需要组件在任何容器里都精确 40，就得让容器不再加 gap（例如自建 `stack` 容器并统一用它）**。
- **自查**：改完量一下截图里两个组的实际像素距离，不要只信代码里的数字。

### 8.9 并行改「组件层 + 页面」时，中途 `tsc` 变红是预期的

- **现象**：三个子代理分别改首页 / 记录 / 我的，同时主 agent 在改 `ui.tsx` 新增 `Note`/`Hint`/`Group`。子代理跑 `tsc` 时看到一堆「`Note` 不存在」「`styles.pageHead` 不存在」的报错，一度以为是自己的问题。
- **根因**：并行编辑的中间态——页面引用了还没落盘的组件，或同一文件正被另一路写。
- **正确做法**：①先把共享层（令牌 / 组件）**落盘并自查通过**，再并行放页面；②并行期间报错只认「自己负责的那个文件」的行，别去动别人的文件；③**最终以主 agent 在全量工作区上跑的一次 `tsc` / `eslint` 为准**，子代理的单次红不算失败。
- **自查**：子代理汇报里如果出现「TSC=2，报错全在另一个文件」，先核对是不是并行中间态，不要急着回滚或「顺手修」。

---

## 8.5 测试图的构造：连续两次条件赋值会把刚改过的值再吃掉

- **现象**：写质量门的「暗图」用例时，想把亮暗棋盘格（230 / 40）整体压暗，写成两行：
  ```python
  pixels[pixels > 100] = 60     # 230 -> 60
  pixels[pixels <= 100] = 0     # 40 -> 0，但刚设的 60 也满足 <=100，一起归零
  ```
  结果得到一张**全黑图**（拉普拉斯方差 0），断言 `too_dark` 一直拿到 `too_blurry`，排查了半天还怀疑是坐标/裁剪问题。
- **根因**：numpy 的布尔索引是**原地顺序执行**，第二条的判断基于第一条改完的结果。
- **正确做法**：用 `np.where` 一次算出目标值，或先取原始数组做掩码：
  ```python
  pixels = np.where(checker() > 100, 60, 0).astype(np.uint8)
  ```
- **附带经验**：测某一项判据时，要确保其他判据都明显通过。压暗会同时砍对比度（清晰度），所以「暗图用例」必须保留强边缘（如 0/60 棋盘），否则先被清晰度门拦下，测的就不是想测的那条门了。同理，测「过曝」时亮格不能占掉一半以上，否则清晰度也会掉。

---

## 9. 依赖与 CI（踩过 1 次，影响最大）

### 9.1 `requirements.lock` 是从本地环境 freeze 的，含公开 PyPI 不存在的版本

- **现象**：CI 永远装不上；`numpy==2.5.4` 在 cp312/cp313/cp314 都找不到。
- **正确做法**：CI 与安装一律 `pip install -e ".[dev]"`（按 `pyproject.toml` 区间解析），lock 仅作本地复现记录；`AGENTS.md` §六.8 已固定此规则。
- **教训**：**任何「锁文件」都要在目标环境实测能装**，不要假设 freeze 出来的东西可分发。

### 9.2 Python 3.13 最新 NumPy 类型存根让既有 mypy 失败（2026-12-17）

- **现象**：App 块上传后的 CI 中，Python 3.13 的 `mypy` 报 `domain/metrics.py` 传给 `_hue_entropy` 的 OpenCV 色相通道类型不匹配；Python 3.12 和本地旧环境未复现。
- **根因**：CI 按 `pyproject.toml` 区间解析到了更新的 NumPy 类型存根，`hsv[..., 0]` 的推导类型比函数接受的 `uint8` 更宽。
- **正确做法**：在边界处用 `cast(NDArray[np.uint8], hsv[..., 0])` 明确 OpenCV `HSV` 输出通道的契约，不改变运行时数据或算法。
- **自查**：上传后同时读取 Python 3.12 / 3.13 的真实日志；遇到依赖类型存根差异先做局部类型收窄，不要为了 CI 对全仓做格式化或降级依赖。

---

## 10. 仓库卫生与脚本（踩过 5 次）

### 10.7 SSH 到 GitHub 时通时断，改用 HTTPS 推送

- **现象**：`git push` 报 `Connection closed by 198.18.0.16 port 22` / `Could not read from remote repository`，但同一时刻 `ssh -T git@github.com` 又能认证成功，`https://github.com` 也返回 200。
- **根因**：这台机器上到 GitHub 的 SSH 连接不稳定（22 端口被中途关闭），不是密钥或权限问题——认证是成功的，断在传输阶段。反复重试四次全部失败。
- **正确做法**：直接用 HTTPS 推送，本机 `credential.helper=manager` 已有凭据，无需再输密码：
  ```powershell
  git push https://github.com/linzizhen/shedguard.git develop
  ```
  仍然需要网络访问权限（沙箱默认拦外部连接）。**先判断是「认证失败」还是「连接被断」**：前者 `ssh -T` 也会失败，后者 `ssh -T` 成功但 push 失败。
- **自查**：push 失败时先跑一次 `ssh -T git@github.com` 与一个 HTTPS 请求，两者结果不同就换通道，不要在 SSH 上重试。


### 10.1 `.gitignore` 的 `*.png` 把 App 图标挡在仓库外

- **现象**：克隆后 App 缺图标，`git status` 却显示干净。
- **正确做法**：加例外 `!app/assets/` + `!app/assets/**`，并用 `git check-ignore -v <path>` 逐项确认。
- **教训**：**宽泛的通配规则必须配例外并实测**，否则「本地看着正常、克隆后坏掉」。

### 10.2 `.cmd` / `.ps1` 里的中文会让脚本直接跑不起来

- **现象**：`scripts\gitflow.cmd` 第一行注释带中文，执行时报 `'…' is not recognized as an internal or external command`；`gitflow.ps1` 被 Windows PowerShell 5.1 按 GBK 读取，中文串变乱码后触发语法错误（`Unexpected token`）。
- **根因**：`cmd.exe` 按系统 ANSI 代码页解析批处理；Windows PowerShell 5.1 读取无 BOM 的 UTF-8 脚本时也按 ANSI 解码。
- **正确做法**：`.cmd` 只写 ASCII；`.ps1` 保存为 **UTF-8 带 BOM**；对外再套一个 ASCII 的 `.cmd` 包装（`powershell -NoProfile -ExecutionPolicy Bypass -File ...`），这样没有 `pwsh` 的机器也能用。
- **自查**：新建脚本后立刻实跑一次最小命令（如 `status`），不要只做语法检查。

### 10.3 PowerShell 会吞掉传给函数的单字母选项

- **现象**：`Invoke-Git branch -d $branch` 执行时 `-d` 消失，git 收到 `git branch feature/x`，报 `fatal: a branch named 'feature/x' already exists`；同一脚本里 `switch -c`、`merge -m`、`tag -a`、`push -u`、`branch -vv` 都有同样风险。
- **根因**：PowerShell 用自己的参数解析规则处理 `名字 函数 -x` 形式，单字母被当成函数参数名，未透传给 `$Args`。
- **正确做法**：调用 native 程序时**一律写长选项**：`--delete`、`--create`、`--message`、`--annotate`、`--set-upstream`、`--verbose`。
- **顺带**：`& git rev-parse --verify --quiet ref | Out-Null; if ($LASTEXITCODE -eq 0)` 在管道里不可靠，判断远端分支改用 `git show-ref --verify --quiet refs/remotes/origin/<branch>`，并把 `$LASTEXITCODE` 立刻存进变量。
- **自查**：脚本改完必须跑一遍完整动作（如 `feature-start` + `feature-finish` 全流程），不要只看 `status`。

### 10.4 合并后删不掉 feature 分支：远端还留着旧提交

- **现象**：`feature-finish` 里 `git branch --delete feature/x` 报 `error: the branch 'feature/x' is not fully merged`（并提示 not yet merged to `refs/remotes/origin/feature/x`），脚本中途退出失败——此时**合并已经完成**，只是推送和清理没做完。
- **根因**：feature 分支推过远端，之后又加了本地提交；`git branch -d` 会拿「分支的上游」当安全基准，而远端上游停在旧提交，故拒绝删除。我们真正的安全基准是「已合并进 develop」。
- **正确做法**：`feature-finish` / `release-finish` / `hotfix-finish` 里删分支一律用 `git branch --delete --force`（合并到 develop 这一步已经保证了安全性），并在失败后手工补 `git push --set-upstream origin develop`。
- **顺带**：远端 feature 分支要显式删（`git push origin --delete feature/x`），脚本不会自动清理。
- **自查**：`git branch -vv` 里 develop 应显示 `[origin/develop]` 且不落后；本地不应残留已合并的 feature 分支。

### 10.5 `Start-Process` 在本机起不来任何子进程（环境变量大小写重名）

- **现象**：`Start-Process cloudflared.exe -ArgumentList '--version'` 抛 `已添加项。字典中的关键字:“https_proxy”所添加的关键字:“HTTPS_PROXY”`，连 `--version` 都跑不出来；同一条命令在别人的机器上正常。
- **根因**：本机环境里同时存在 `HTTPS_PROXY` 与 `https_proxy`、`NO_PROXY` 与 `no_proxy`。`Start-Process` 把 `$env:` 复制进新进程时用大小写敏感的比较，撞名即抛异常。
- **正确做法**：后台起进程一律走 `scripts/spawn_bg.py`（`subprocess.Popen` + `creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`，参数 `--cwd/--out/--err/--env K=V/-- <command…>`，stdout 末行打印 PID），`scripts/tunnel-lib.ps1` 的 `Start-Detached` 就是它的封装。**不要**用 `Start-Process` 起长驻进程。
- **顺带**：`Invoke-WebRequest` / `Invoke-RestMethod` 对本机 HTTP 端口会报「无法连接到远程服务器」而 Python `urllib` 同时刻正常——验 HTTP 一律用 venv 的 python 写探针，探针里设 `$env:PYTHONIOENCODING='utf-8'`。
- **自查**：新脚本先实跑一次最小动作（`-SkipTunnel` 起服务、`tunnel.ps1 -Port` 拿网址），确认进程真的起来了（`Get-Process`）再往下写。

### 10.6 新增兜底路由后，老测试可能被「本地构建过前端」影响

- **现象**：给服务端加静态托管后，`tests/integration/test_health.py::test_unknown_path_uses_error_envelope` 突然失败：期望 JSON 404，实际 200 返回了 `index.html`。CI 上是绿的，只有本地构建过 `app/dist` 才红。
- **根因**：托管目录默认「留空则探测仓库内 `app/dist`」，测试没显式指定 `web_dir`，于是读到了工作区里的真实构建产物。
- **正确做法**：涉及「默认探测」的测试必须显式钉住配置（`web_dir=str(workdir / "no-web")`），让测试结果与工作区状态无关。
- **教训**：**任何「留空则去猜」的默认值，测试里都要显式覆盖**；否则「本地能过」与「干净克隆能过」是两件事。

---

## 11. 流程（踩过 7 次）

### 11.1 在旧计划上直接开发

- **已发生**：产品切口从「预测」改为「检测」后，仍按旧 roadmap 推进了一小段。
- **正确做法**：`docs/plan.md` 是唯一权威；新方案第一步改它（§6 变更记录 + §3 里程碑 + §4 当前主线），再写规格等批准，最后才动代码。

### 11.2 文档数字与代码不同步

- **正确做法**：每次阶段收尾，同步 `docs/handoff.md`（状态快照）与 `docs/plan.md`（§3/§4）；数字以当场实测为准，改完 grep 一遍旧数字。

### 11.3 `secret_key` 用了普通随机串 → 摄像头接口 500
- **现象**：App 的摄像头页显示「没加载出来 / 服务内部错误」，`GET /api/v1/cameras` 返回 500，而 `/api/v1/cameras/today`、`/weekly-summary` 都正常。
- **根因**：`server/.env` 里的 `SHEDGUARD_SECRET_KEY` 是用 `secrets.token_urlsafe(32)` 生成的 43 位普通串，而 `build_secret_box()` 要求 44 位 base64 的 Fernet 密钥 → `SecretBoxError` → 未处理异常 → 500。只有用到加密的接口（摄像头）才会触发，所以平时看不出来。
- **正确做法**：配置层（`config.py` 的 `_validate_secret_key`）在启动时校验，非法值直接 `ValidationError` 并给出生成命令；`.env.example` 里的生成命令改为 `Fernet.generate_key()`。换密钥前先确认库里没有依赖旧密钥的密文（`select count(*) from cameras where secret_enc is not null`）。
- **自查**：凡是「某个接口莫名 500、其他接口正常」，先看它的依赖里有没有解密 / 签名 / 外部调用，再用 `raise_server_exceptions=True` 的 TestClient 拿真实异常栈。

### 11.4 「篡改」测试其实没篡改 → 随机失败

- **现象**：媒体令牌的篡改测试偶尔失败，`assert signer.verify(tampered) is None` 报 `'user-1' is None`。实测约 1/3 概率红，其余时候绿。
- **根因**：测试写的是 `tampered = signature[:-1] + "A"`。当签名末位本来就是 `A` 时，拼出来的是**同一个字符串**，令牌当然有效。它不是「偶发的系统 bug」，而是测试构造有缺陷。
- **正确做法**：篡改必须**断言真的变了**，例如 `flipped = ("B" if sig[0] != "B" else "C") + sig[1:]; assert flipped != sig`。同一写法在 `test_media_token.py` 里也有，一并改了。
- **通用教训**：凡是「改一个字符再断言失败」的测试，都要先断言「改出来的确实不同」；否则它测的是运气。

---

### 11.5 把软件先行误读为最终只做软件（2026-12-16）

- **现象**：需求建议把「成品摄像头 + 软件层」当成最终产品，偏离用户明确的软硬结合硬件产品目标。
- **根因**：把阶段性实现路线与旧计划边界，当成最新产品意图；没有区分「现在没有实物」与「不做硬件」。
- **正确做法**：用户纠正方向后先更新权威计划，再同步规格、产品定义和交接；现有软件是正式硬件的配套系统，不擅自重定商业形态。
- **自查**：建议、首页主任务、设备能力说明是否都围绕同一个最新目标？软件验收与实物验收是否分开？

### 11.6 PowerShell 5.1 经批处理传递多行补丁失败（高频，2026-12-16）

- **现象**：两次调用 `apply_patch.bat` 都报补丁末行无效，文件未被修改；补换行不能解决。
- **根因**：本机仅 PowerShell 5.1，批处理包装器的参数转发破坏了多行补丁边界。
- **正确做法**：仍使用 `apply_patch` 引擎，通过同名 PowerShell 函数直接调用包装器指向的原生入口，避免经过批处理多行参数转发；不改用文本管道覆写中文文件。
- **自查**：先确认当前 shell 与包装器；首次失败后检查转发方式，不重复盲试换行。后续可在本机工具层固定原生入口，不改仓库构建依赖。

### 11.7 PR 正文与交付记录脱节、合并后远端分支已删除（2026-12-17）

- **现象**：PR #1 在分块推进后正文仍停留在「设备页监测首页重构正在进行」且只列 `07079e9`；用户看到 PR 后质疑其状态，合并后本地又出现上游 `origin/feature/hardware-first-app-refactor` 已不存在（`[gone]`）、记录不完整。
- **根因**：分块提交后只更新了仓库文档，没有同步 PR 标题 / 正文 / 评论；合并时远端分支被自动删除，本地未 `fetch --prune` 前无法察觉；把「提交进仓库」误当成「GitHub 记录完整」。
- **正确做法**：每完成一块或合并前，用 `gh pr view/edit` 同步 PR 正文（提交、测试、CI 运行号、未验收项）；合并后 `git fetch origin --prune` 并切回同步后的 `develop`；最终记录同时落到仓库文档（`plan.md` / 规格 / `handoff.md`）与 PR 正文 / 评论，两处保持一致。
- **自查**：`gh pr view <n> --json body,comments` 是否与最新提交、CI 运行号一致？`git status -sb` 是否显示 `[gone]`？合并后是否已快进本地 `develop`？

## 12. 维护约定

- 新增条目格式：**现象 → 根因 → 正确做法 → 自查**，四段齐全，写清「已发生几次」。
- 同一条错误第二次发生时，必须在本文件里升级为「高频」并考虑加自动化检查（测试、脚本、CI 步骤）。
- 本文件与 `AGENTS.md` §十二「遇到不确定时」互相引用，两边都要指向对方。
