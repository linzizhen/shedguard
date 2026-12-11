# 部署手册（Debian 13 · 局域网）

> 目标：在一台局域网内的 Debian 13 服务器上跑起 shedguard，手机用 HTTPS 打开。
> 目录约定：代码 `/opt/shedguard`，数据 `/var/lib/shedguard`，前端产物 `/srv/shedguard/web`。
> 不需要公网、不需要域名：先用 Caddy 的自签证书，以后有域名只改一行。

## 0. 先决条件
| 项 | 要求 | 检查命令 |
|---|---|---|
| 系统 | Debian 13（自带 Docker 25+ / Compose v2） | `cat /etc/os-release` |
| Docker | 已安装并可用 | `docker --version && docker compose version` |
| 端口 | 80 / 443 空闲 | `sudo ss -lntp \| grep -E ':(80|443) '` |
| 磁盘 | 至少 5 GB（镜像约 1.5 GB，数据另算） | `df -h /var/lib` |
| 内存 | 1 GB 起（ONNX 模型加载后约 400 MB） | `free -h` |

如果 Docker 还没装（Debian 13 官方仓库就是新版，不需要加第三方源）：

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"     # 重新登录后生效，之后不用 sudo
```

## 1. 准备目录

```bash
sudo mkdir -p /opt/shedguard /var/lib/shedguard /srv/shedguard/web
sudo chown -R "$USER": /opt/shedguard /srv/shedguard
# 数据目录由容器内的 shedguard 用户（uid 10001）写入
sudo chown -R 10001:10001 /var/lib/shedguard
```

## 2. 取代码

服务器能访问 GitHub（SSH 或 HTTPS 均可）：

```bash
git clone https://github.com/linzizhen/shedguard.git /opt/shedguard
cd /opt/shedguard
git checkout develop        # 部署线；正式发版后用标签，如 git checkout v0.2.0
```

## 3. 配环境变量

```bash
cd /opt/shedguard/deploy
cp deploy.env.example .env
# 生成密钥并填进 SHEDGUARD_SECRET_KEY=
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null \
  || docker run --rm python:3.12-slim python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
nano .env
```

`.env` 里**至少要填 `SHEDGUARD_SECRET_KEY`**，否则摄像头凭据加密与媒体令牌都不可用。
`deploy/.env` 已被 git 忽略，不要提交。

## 4. 构建前端产物

服务端只托管静态文件，界面在宿主机上构建：

```bash
cd /opt/shedguard/app
# 需要 Node 22.6+ 与 npm
node --version
npm ci
npx expo export --platform web
sudo cp -r dist/* /srv/shedguard/web/
```

## 5. 改 Caddyfile 里的地址

把 `deploy/Caddyfile` 里的地址换成这台服务器的局域网 IP（`ip -4 addr show | grep inet` 可查）。
**IP 在文件里出现两处**：全局 `default_sni` 与站点块 `https://...`，两处都要换：

```bash
sed -i 's/10.1.41.112/<服务器局域网IP>/g' /opt/shedguard/deploy/Caddyfile
```

以后有域名就换成 `https://你的域名`，并删掉 `tls internal` 与 `default_sni`（域名会正常发 SNI）。

> 为什么需要 `default_sni`：用 IP 访问时浏览器通常不发 SNI，Caddy 选不出证书，TLS 握手会失败（`tlsv1 alert internal error`）。

## 6. 启动

```bash
cd /opt/shedguard/deploy
docker compose up -d --build
docker compose ps          # 两个服务都应是 running（shedguard 为 healthy 更佳）
docker compose logs -f shedguard | head -40
```

> 在 Windows / macOS 上用 Docker Desktop 验证时，要用 `deploy/compose.local.yml` 覆盖卷路径：
> `docker compose -f compose.yml -f compose.local.yml up -d --build`（原因见该文件的注释）。
> 服务器上只用 `compose.yml`。

启动日志里确认这几行：

- `服务启动 data_dir=/data`
- `迁移` 相关无误（首次会把 `0001…0015` 全部跑完）
- 照片保留与限流：默认「90 天」「每分钟 60 次」

## 7. 验证
在服务器上：

```bash
curl -k https://127.0.0.1/healthz          # 自签证书，所以 -k
curl -k https://127.0.0.1/metrics | head   # 指标
docker compose exec shedguard python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').status)"
```

在手机上（同一 Wi-Fi）：

1. 浏览器打开 `https://<服务器 IP>`，会提示证书不受信任；
2. 导出 Caddy 根证书装到手机上，之后不再警告：

   ```bash
   docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt > /tmp/caddy-root.crt
   # 再用 scp 拷到手机安装（Android：设置 → 安全 → 加密与凭据 → 安装证书）
   ```

3. 打开 App，能拍照、能看到结论即成功。

## 8. 日常运维

| 目的 | 命令 |
|---|---|
| 看日志 | `docker compose logs -f --tail=200 shedguard` |
| 备份数据库 | `docker compose exec shedguard python /usr/local/bin/backup_database.py --db /data/shedguard.db` |
| 备份照片 | `sudo rsync -a /var/lib/shedguard/images/ /外部硬盘/shedguard-images/` |
| 恢复演练 | `python server/scripts/restore_backup.py --backup <文件>`（默认只校验） |
| 重启 | `docker compose restart shedguard` |
| 更新 | `cd /opt/shedguard && git pull && cd deploy && docker compose up -d --build` |
| 改密钥 | 见 `server/scripts/rotate_secret.py` 顶部说明 |
| 指标 | `curl -k https://127.0.0.1/metrics`（或接 Prometheus） |

## 9. 回滚

- 代码回滚：`git checkout <上一个提交>` 后重新 `docker compose up -d --build`。
- 数据库回滚：先停服务，再用 `restore_backup.py --target <库> --yes` 恢复；服务重启会自动跑迁移。
- 整个部署下线：`docker compose down`（数据仍在 `/var/lib/shedguard`，不删卷）。

## 10. 已知限制

- 局域网内 HTTP/HTTPS 都是明文之外的信任问题：自签证书需要每台手机装一次根证书。
- 单进程假设：后台任务随进程启动，不要用多 worker 部署（见 `docs/plan.md` P41）。
- 没有外网访问：手机不在同一 Wi-Fi 时打不开（需要时才做隧道或 VPS）。
