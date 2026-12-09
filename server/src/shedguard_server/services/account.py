"""账号级数据操作：导出与删除。

两条链路共用同一个「以 owner 为起点」的仓储（`infra/account.py`），保证
「导出到什么」与「删掉什么」是同一份口径——否则用户会发现导出的包和删除的
范围对不上，而这种不一致在合规审查里是硬伤。

删除顺序是刻意的：仓储会在删行之前把磁盘路径捞出来，所以文件删除放在后面；
即便删文件中途失败，数据库里也不会留下「指向已删文件」的行。
"""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shedguard_server.infra.account import AccountPurge, AccountRepository, ExportSnapshot
from shedguard_server.infra.storage import LocalStorage

#: 导出包放在数据目录下的隐藏子目录；响应结束后由路由层删掉。
EXPORTS_DIRNAME = ".exports"


class AccountService:
    def __init__(self, repository: AccountRepository, storage: LocalStorage) -> None:
        self._repository = repository
        self._storage = storage

    # ---- 删除 -------------------------------------------------------------

    def delete_account(self, owner_id: str) -> AccountPurge:
        """删除该账号的全部数据；返回删了多少行、清了多少文件。"""
        purge = self._repository.purge(owner_id)
        for rel_path in purge.file_paths:
            # `LocalStorage.remove` 对不存在的文件静默返回，这里不需要额外判断。
            self._storage.remove(rel_path)
        return purge

    # ---- 导出 -------------------------------------------------------------

    def export_account(self, owner_id: str) -> tuple[Path, str]:
        """把账号数据打成一个 zip；返回（磁盘路径，下载文件名）。"""
        snapshot = self._repository.snapshot(owner_id)
        exports_dir = self._storage.root / EXPORTS_DIRNAME
        exports_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        filename = f"shedguard-export-{stamp}.zip"
        target = exports_dir / f"{owner_id[:8]}-{filename}"

        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("README.txt", _readme(snapshot))
            archive.writestr("pets.json", _json(snapshot.pets))
            archive.writestr("shed_records.json", _json(snapshot.shed_records))
            archive.writestr("alerts.json", _json(snapshot.alerts))
            archive.writestr("corrections.json", _json(snapshot.corrections))
            archive.writestr("images.json", _json(self._image_manifest(snapshot)))
            for item in snapshot.images:
                rel_path = str(item["rel_path"])
                if not self._storage.exists(rel_path):
                    # 文件早先被留存策略清掉了：清单里保留记录，但不放空文件。
                    continue
                suffix = Path(rel_path).suffix or ".jpg"
                archive.write(
                    self._storage.resolve(rel_path),
                    arcname=f"images/{item['local_date']}/{item['id']}{suffix}",
                    # 照片已是压缩格式，再 deflate 只是白烧 CPU。
                    compress_type=zipfile.ZIP_STORED,
                )
        return target, filename

    def _image_manifest(self, snapshot: ExportSnapshot) -> tuple[dict[str, Any], ...]:
        entries: list[dict[str, Any]] = []
        for item in snapshot.images:
            rel_path = str(item["rel_path"])
            archived = self._storage.exists(rel_path)
            entries.append(
                {
                    "id": item["id"],
                    "device_id": item["device_id"],
                    "local_date": item["local_date"],
                    "captured_at_utc": item["captured_at_utc"],
                    "sha256": item["sha256"],
                    "byte_size": item["byte_size"],
                    "archived_as": (
                        f"images/{item['local_date']}/{item['id']}"
                        f"{Path(rel_path).suffix or '.jpg'}"
                        if archived
                        else None
                    ),
                }
            )
        return tuple(entries)


def _json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _readme(snapshot: ExportSnapshot) -> str:
    return (
        "ShedGuard 数据导出\n"
        "==================\n\n"
        f"生成时间（UTC）：{datetime.now(UTC).isoformat()}\n\n"
        "这个压缩包里是你的全部数据，解压后用任何文本编辑器都能看：\n\n"
        f"- pets.json          宠物档案（{len(snapshot.pets)} 条）\n"
        f"- shed_records.json  蜕皮记录（{len(snapshot.shed_records)} 条）\n"
        f"- alerts.json        提醒（{len(snapshot.alerts)} 条）\n"
        f"- corrections.json   你对判定的纠错（{len(snapshot.corrections)} 条）\n"
        f"- images.json        照片清单（{len(snapshot.images)} 条），"
        "archived_as 指向本包内路径，为 null 表示原图已被清理\n"
        "- images/            原图，按拍摄日期分目录\n\n"
        "说明：\n"
        "1. 照片是原始文件，未做压缩或重新编码。\n"
        "2. 本包不包含摄像头密码等凭据——它们加密存储，导出没有意义。\n"
        "3. 如果只想删掉这些数据，可以在 App 的「我的 → 高级设置 → 删除我的全部数据」里操作。\n"
    )
