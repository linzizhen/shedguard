"""应用装配：配置、日志、中间件、异常处理与路由注册。"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from shedguard_server import __version__
from shedguard_server.api.forwarded import parse_trusted_proxies
from shedguard_server.api.metrics import Metrics
from shedguard_server.api.ratelimit import EXEMPT_PATHS, TokenBucketLimiter, client_key
from shedguard_server.api.routes import (
    alerts,
    analysis,
    camera_today,
    cameras,
    contributions,
    devices,
    events,
    health,
    images,
    knowledge,
    pets,
    portraits,
    risk,
    series,
    shedding,
    users,
    weekly,
)
from shedguard_server.config import Settings
from shedguard_server.domain.detection import Detector, NullDetector
from shedguard_server.domain.push import PushGateway
from shedguard_server.domain.shedding import StateClassifier
from shedguard_server.errors import (
    ApiError,
    InternalError,
    InvalidRequestError,
    NotFoundError,
    RateLimitedError,
    error_payload,
)
from shedguard_server.ids import new_request_id
from shedguard_server.infra.classifier import OnnxStateClassifier
from shedguard_server.infra.contribution_upload import (
    ContributionUploader,
    build_contribution_uploader,
)
from shedguard_server.infra.db import create_db_engine, create_session_factory
from shedguard_server.infra.detector import OnnxDetector
from shedguard_server.infra.migrate import run_migrations
from shedguard_server.infra.push import ExpoPushGateway, SkippedPushGateway
from shedguard_server.infra.storage import LocalStorage
from shedguard_server.logging_setup import configure_logging, request_id_var
from shedguard_server.services import cameras as cameras_service
from shedguard_server.services import portraits as portrait_service
from shedguard_server.services.contributions import upload_once
from shedguard_server.services.health import scan_once
from shedguard_server.services.retention import purge_once

logger = logging.getLogger("shedguard.http")

REQUEST_ID_HEADER = "X-Request-Id"
RETENTION_INTERVAL_SECONDS = 6 * 60 * 60


def _error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content=error_payload(error, request_id_var.get()),
    )


def _build_detector(settings: Settings) -> tuple[Detector, Exception | None]:
    """加载检测模型；失败时回退到整图框，并记下原因供 `/readyz` 报告。"""
    if not settings.detector_model:
        return NullDetector(), None
    try:
        detector = OnnxDetector.from_path(
            Path(settings.detector_model),
            min_confidence=settings.detect_min_confidence,
        )
    except Exception as exc:  # 任何加载失败都应降级而不是崩服务
        logger.exception("检测模型加载失败，回退到 NullDetector")
        return NullDetector(), exc
    logger.info("已加载检测模型 %s", detector.name)
    return detector, None


def _build_classifier(
    settings: Settings,
) -> tuple[StateClassifier | None, Exception | None]:
    """加载蜕皮状态分类模型；未配置时返回 None，接口据此返回 503。"""
    if not settings.state_model:
        return None, None
    try:
        classifier = OnnxStateClassifier.from_path(Path(settings.state_model))
    except Exception as exc:  # 加载失败降级而不是崩服务
        logger.exception("状态分类模型加载失败，蜕皮状态接口将不可用")
        return None, exc
    logger.info("已加载状态分类模型 %s", classifier.name)
    return classifier, None


def _build_push_gateway(settings: Settings) -> PushGateway:
    """推送关闭时用占位网关，避免测试与离线环境发起真实网络请求。"""
    if not settings.push_enabled:
        return SkippedPushGateway()
    return ExpoPushGateway(settings.expo_push_url, timeout=settings.push_timeout_seconds)


def _build_contribution_uploader(settings: Settings) -> ContributionUploader:
    """上传关闭或没配仓库时用占位实现，绝不在这种情况下发网络请求。"""
    return build_contribution_uploader(
        enabled=settings.contribution_upload_enabled,
        repo_id=settings.contribution_upload_repo,
        token=settings.contribution_upload_token,
    )


async def _health_loop(
    session_factory: sessionmaker[Session], settings: Settings, gateway: PushGateway
) -> None:
    """周期扫描设备健康；异常只记日志，不让后台任务退出。"""
    interval = settings.health_scan_minutes * 60
    while True:
        try:
            await asyncio.to_thread(
                scan_once,
                session_factory=session_factory,
                settings=settings,
                gateway=gateway,
            )
        except Exception:  # 后台任务必须自愈
            logger.exception("设备健康扫描失败")
        await asyncio.sleep(interval)


async def _retention_loop(
    session_factory: sessionmaker[Session], settings: Settings, storage: LocalStorage
) -> None:
    """周期清理过期照片；异常只记日志，不让后台任务退出。"""
    while True:
        try:
            await asyncio.to_thread(
                purge_once,
                session_factory=session_factory,
                settings=settings,
                storage=storage,
            )
        except Exception:  # 后台任务必须自愈
            logger.exception("过期照片清理失败")
        await asyncio.sleep(RETENTION_INTERVAL_SECONDS)


async def _portrait_loop(
    session_factory: sessionmaker[Session],
    settings: Settings,
    storage: LocalStorage,
    gateway: PushGateway,
) -> None:
    """周期挑选萌照；异常只记日志，不让后台任务退出。"""
    interval = settings.portrait_scan_minutes * 60
    while True:
        try:
            await asyncio.to_thread(
                portrait_service.scan_once,
                session_factory=session_factory,
                settings=settings,
                storage=storage,
                gateway=gateway,
            )
        except Exception:  # 后台任务必须自愈
            logger.exception("萌照挑选失败")
        await asyncio.sleep(interval)


async def _camera_loop(
    session_factory: sessionmaker[Session],
    settings: Settings,
    storage: LocalStorage,
    gateway: PushGateway,
) -> None:
    """周期从各摄像头取一帧走流水线；异常只记日志，不让后台任务退出。"""
    interval = settings.camera_poll_minutes * 60
    while True:
        try:
            await asyncio.to_thread(
                cameras_service.poll_once,
                session_factory=session_factory,
                settings=settings,
                storage=storage,
                gateway=gateway,
            )
        except Exception:  # 后台任务必须自愈
            logger.exception("摄像头抓拍失败")
        await asyncio.sleep(interval)


async def _contribution_loop(
    session_factory: sessionmaker[Session],
    settings: Settings,
    storage: LocalStorage,
    uploader: ContributionUploader,
) -> None:
    """周期把待上传的样本推给收件箱；异常只记日志，不让后台任务退出。"""
    interval = settings.contribution_upload_minutes * 60
    while True:
        try:
            await asyncio.to_thread(
                upload_once,
                session_factory=session_factory,
                config=settings,
                storage=storage,
                uploader=uploader,
            )
        except Exception:  # 后台任务必须自愈
            logger.exception("数据贡献上传失败")
        await asyncio.sleep(interval)


WEB_ASSET_DIR = "assets"
# expo export 把打包脚本放在 _expo/static/js 下，文件名同样带内容哈希。
WEB_EXPO_DIR = "_expo"
WEB_HASHED_DIRS = (WEB_ASSET_DIR, WEB_EXPO_DIR)
WEB_INDEX = "index.html"
WEB_IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
WEB_NO_CACHE = "no-cache"
# 这些前缀归 API 与文档所有，兜底路由不得接管。
WEB_RESERVED_PREFIXES = ("api/", "docs", "redoc", "openapi.json", "healthz", "readyz")


def resolve_web_dir(settings: Settings) -> Path | None:
    """找到前端构建产物目录；留空时按仓库布局探测 app/dist。"""
    candidate = (
        Path(settings.web_dir)
        if settings.web_dir
        else Path(__file__).resolve().parents[3] / "app" / "dist"
    )
    return candidate if candidate.is_dir() else None


def _is_reserved_path(full_path: str) -> bool:
    return full_path.startswith(WEB_RESERVED_PREFIXES)


def _resolve_within(root: Path, full_path: str) -> Path | None:
    """把请求路径落成 root 下的真实文件；越出 root 一律视为不存在。"""
    if not full_path:
        return None
    try:
        target = (root / full_path).resolve()
    except OSError:  # 非法路径（过长、含非法字符）直接当作不存在
        return None
    return target if target.is_relative_to(root) else None


def _web_cache_header(full_path: str) -> str:
    if full_path.startswith(tuple(f"{prefix}/" for prefix in WEB_HASHED_DIRS)):
        return WEB_IMMUTABLE_CACHE
    return WEB_NO_CACHE


def _mount_web(app: FastAPI, settings: Settings) -> None:
    """把前端构建产物挂到同一个域名下：一个地址既是界面也是接口。"""
    web_dir = resolve_web_dir(settings)
    if web_dir is None:
        if settings.web_dir:
            logger.warning("配置的前端目录不存在，跳过页面托管 dir=%s", settings.web_dir)
        else:
            logger.debug("未找到前端构建产物，跳过页面托管")
        return
    root = web_dir.resolve()
    index = root / WEB_INDEX
    logger.info("已托管前端构建产物 dir=%s", root)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_web(full_path: str) -> Response:
        # 兜底路由在全部 API 路由之后注册，这里只处理「API 没命中」的路径。
        if _is_reserved_path(full_path):
            raise HTTPException(status_code=404)
        target = _resolve_within(root, full_path)
        if target is not None and target.is_file():
            return FileResponse(target, headers={"Cache-Control": _web_cache_header(full_path)})
        if index.is_file():
            # 前端是单页应用，/log、/portrait/xxx 这类客户端路由都靠 index.html 接管。
            return FileResponse(index, headers={"Cache-Control": WEB_NO_CACHE})
        raise HTTPException(status_code=404)


def create_app(settings: Settings | None = None, *, create_data_dir: bool = True) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level, settings.log_format, settings.tzinfo)

    @asynccontextmanager
    async def lifespan(instance: FastAPI) -> AsyncIterator[None]:
        if create_data_dir:
            settings.data_dir.mkdir(parents=True, exist_ok=True)
        instance.state.migration_error = None
        try:
            run_migrations(settings.resolved_db_url)
        except Exception as exc:
            instance.state.migration_error = exc
            logger.exception("数据库迁移失败")
        logger.info("服务启动 data_dir=%s", settings.data_dir)
        if settings.quality_gate_enabled:
            logger.info(
                "输入质量门已启用 sharpness>=%s lightness>=%s saturated<=%s",
                settings.quality_min_sharpness,
                settings.quality_min_lightness,
                settings.quality_max_saturated,
            )
        else:
            logger.info("输入质量门未启用，模糊或过暗的照片仍会交给模型判定")
        health_task: asyncio.Task[None] | None = None
        if settings.health_monitor_enabled:
            health_task = asyncio.create_task(
                _health_loop(instance.state.session_factory, settings, instance.state.push_gateway)
            )
            instance.state.health_task = health_task
        retention_task: asyncio.Task[None] | None = None
        if settings.image_retention_days > 0:
            retention_task = asyncio.create_task(
                _retention_loop(
                    instance.state.session_factory,
                    settings,
                    LocalStorage(settings.data_dir),
                )
            )
        instance.state.retention_task = retention_task
        portrait_task: asyncio.Task[None] | None = None
        if settings.portrait_enabled:
            portrait_task = asyncio.create_task(
                _portrait_loop(
                    instance.state.session_factory,
                    settings,
                    LocalStorage(settings.data_dir),
                    instance.state.push_gateway,
                )
            )
        instance.state.portrait_task = portrait_task
        contribution_task: asyncio.Task[None] | None = None
        if settings.contribution_enabled:
            contribution_task = asyncio.create_task(
                _contribution_loop(
                    instance.state.session_factory,
                    settings,
                    LocalStorage(settings.data_dir),
                    instance.state.contribution_uploader,
                )
            )
        instance.state.contribution_task = contribution_task
        camera_task: asyncio.Task[None] | None = None
        if settings.camera_enabled:
            camera_task = asyncio.create_task(
                _camera_loop(
                    instance.state.session_factory,
                    settings,
                    LocalStorage(settings.data_dir),
                    instance.state.push_gateway,
                )
            )
        instance.state.camera_task = camera_task
        try:
            yield
        finally:
            if health_task is not None:
                health_task.cancel()
                with suppress(asyncio.CancelledError):
                    await health_task
            if retention_task is not None:
                retention_task.cancel()
                with suppress(asyncio.CancelledError):
                    await retention_task
            if portrait_task is not None:
                portrait_task.cancel()
                with suppress(asyncio.CancelledError):
                    await portrait_task
            if contribution_task is not None:
                contribution_task.cancel()
                with suppress(asyncio.CancelledError):
                    await contribution_task
            if camera_task is not None:
                camera_task.cancel()
                with suppress(asyncio.CancelledError):
                    await camera_task
            logger.info("服务停止")

    app = FastAPI(title="shedguard-server", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = create_db_engine(settings.resolved_db_url)
    app.state.session_factory = create_session_factory(app.state.engine)
    app.state.detector, app.state.detector_error = _build_detector(settings)
    app.state.state_classifier, app.state.classifier_error = _build_classifier(settings)
    app.state.push_gateway = _build_push_gateway(settings)
    app.state.contribution_uploader = _build_contribution_uploader(settings)
    rate_limiter = (
        TokenBucketLimiter(
            per_minute=settings.rate_limit_per_minute,
            burst=settings.rate_limit_burst,
        )
        if settings.rate_limit_per_minute > 0
        else None
    )
    app.state.rate_limiter = rate_limiter
    # 可信代理网段：只有直连地址在名单内才采信 X-Forwarded-For（见 api/forwarded.py）。
    trusted_proxies = parse_trusted_proxies(settings.trusted_proxies.split(","))

    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or new_request_id()
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @app.middleware("http")
    async def rate_limit(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if (
            rate_limiter is not None
            and path not in EXEMPT_PATHS
            and not path.startswith("/docs/")
            and not rate_limiter.allow(client_key(request, trusted_proxies))
        ):
            return _error_response(RateLimitedError("请求过于频繁，请稍后再试"))
        return await call_next(request)

    # 指标：只按「方法 + 路由模板」聚合，原始路径（含用户 id）绝不进标签。
    metrics = Metrics()

    async def metrics_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            route = request.scope.get("route")
            template = getattr(route, "path", None) or "unmatched"
            metrics.observe_request(
                request.method, template, 500, time.perf_counter() - started
            )
            raise
        route = request.scope.get("route")
        template = getattr(route, "path", None) or "unmatched"
        metrics.observe_request(
            request.method, template, response.status_code, time.perf_counter() - started
        )
        return response

    app.middleware("http")(metrics_middleware)

    @app.get("/metrics", include_in_schema=False)
    def read_metrics(request: Request) -> Response:
        """Prometheus 文本格式；顺带刷新磁盘与数据库大小这类实时仪表。"""
        data_dir: Path = settings.data_dir

        def _size(path: Path) -> int:
            if not path.exists():
                return 0
            return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())

        metrics.set_gauge("disk_usage", _size(data_dir), unit="bytes")
        db_url = settings.resolved_db_url
        if db_url.startswith("sqlite"):
            db_file = Path(db_url.split("///", 1)[-1])
            if db_file.is_file():
                metrics.set_gauge("database_size", db_file.stat().st_size, unit="bytes")
        return Response(
            content=metrics.render(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    app.state.metrics = metrics

    # Starlette 后注册的中间件在外层：先注册限流、再注册上下文，request_context
    # 才会先执行，429 响应也能带上 request_id 与 X-Request-Id。
    app.middleware("http")(request_context)

    # 网页版（React Native Web）调试时需要跨域访问本服务；默认关闭。
    cors_origins = settings.cors_origin_list
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=[REQUEST_ID_HEADER],
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
        return _error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        detail = "; ".join(str(item.get("msg", "")) for item in exc.errors()) or "请求参数不合法"
        return _error_response(InvalidRequestError(detail))

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _error_response(NotFoundError("资源不存在"))
        return _error_response(InvalidRequestError(str(exc.detail)))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("未捕获异常", exc_info=exc)
        return _error_response(InternalError("服务内部错误"))

    app.include_router(health.router)
    app.include_router(images.router)
    app.include_router(series.router)
    app.include_router(events.router)
    app.include_router(analysis.router)
    app.include_router(shedding.router)
    app.include_router(shedding.series_router)
    app.include_router(shedding.corrections_router)
    app.include_router(pets.router)
    app.include_router(knowledge.router)
    app.include_router(risk.router)
    app.include_router(devices.router)
    app.include_router(alerts.router)
    app.include_router(users.router)
    app.include_router(portraits.router)
    app.include_router(contributions.router)
    app.include_router(cameras.router)
    app.include_router(camera_today.router)
    app.include_router(weekly.router)
    _mount_web(app, settings)
    return app