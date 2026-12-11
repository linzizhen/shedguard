# deploy/ 目录说明
#
# 这里是「把服务跑起来」的配置，不是代码：
#   compose.yml              服务 + Caddy 两个容器
#   Caddyfile                反向代理与 HTTPS（局域网用 tls internal）
#   deploy.env.example       环境变量模板（复制成 .env 再填）
#
# 完整步骤见 ../docs/deploy.md。
# 本目录的 .env 含密钥，已被 ../.gitignore 忽略，不要提交。
