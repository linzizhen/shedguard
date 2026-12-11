# shedguard 服务端镜像
#
# 两段构建：
#   1. builder 装依赖到 /opt/venv（只带运行期依赖，不带 pytest / mypy / ruff）；
#   2. runtime 只拷 venv 与源码，用非 root 用户跑。
#
# 前端产物不进镜像：部署时把 `app/dist` 挂到 /app/web，服务端按 SHEDGUARD_WEB_DIR 托管，
# 这样改界面不用重打镜像，也避免在这台 Windows 机器上依赖 Linux 的 npm 构建。
#
# 数据目录约定（compose 里挂卷）：
#   /data  → 数据库、照片、备份（对应 SHEDGUARD_DATA_DIR）
#   /app/web → 前端构建产物（对应 SHEDGUARD_WEB_DIR）

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# opencv-python-headless 的 manylinux 包仍会链接这几个系统库；onnxruntime 需要 libgomp。
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY server/pyproject.toml server/README.md ./
COPY server/src ./src

RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --upgrade pip \
    && /opt/venv/bin/python -m pip install .


FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 shedguard \
    && useradd --uid 10001 --gid shedguard --no-create-home --shell /usr/sbin/nologin shedguard \
    && mkdir -p /data /app/web \
    && chown -R shedguard:shedguard /data

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
USER shedguard

ENV SHEDGUARD_HOST=0.0.0.0 \
    SHEDGUARD_PORT=8000 \
    SHEDGUARD_DATA_DIR=/data \
    SHEDGUARD_WEB_DIR=/app/web

EXPOSE 8000

# /healthz 只表示进程活着，不检查依赖，适合当容器存活性探针。
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["python", "-m", "shedguard_server"]
