"""账号删除服务：先删库，再删文件。

顺序是刻意的——`AccountRepository.purge` 会在删行之前把磁盘路径捞出来，
所以文件删除放在后面；即便删文件中途失败，数据库里也不会留下「指向已删文件」的行。
"""

from __future__ import annotations

from shedguard_server.infra.account import AccountPurge, AccountRepository
from shedguard_server.infra.storage import LocalStorage


class AccountService:
    def __init__(self, repository: AccountRepository, storage: LocalStorage) -> None:
        self._repository = repository
        self._storage = storage

    def delete_account(self, owner_id: str) -> AccountPurge:
        """删除该账号的全部数据；返回删了多少行、清了多少文件。"""
        purge = self._repository.purge(owner_id)
        for rel_path in purge.file_paths:
            # `LocalStorage.remove` 对不存在的文件静默返回，这里不需要额外判断。
            self._storage.remove(rel_path)
        return purge
