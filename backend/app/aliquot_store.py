"""分样领用凭据的独立台账。

凭据不属于 18 个通用业务模块，单独存放，避免污染 `store.module_names()` 的模块清单。
台账只依赖标准库，和 `app.store` 一样是内存实现；以后换数据库时替换本文件即可。
"""
from __future__ import annotations

from typing import Any


class AliquotStore:
    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._next_id = 1

    def rows(self) -> list[dict[str, Any]]:
        return self._rows

    def find(self, entry_id: int) -> dict[str, Any] | None:
        for row in self._rows:
            if int(row.get("id", 0)) == int(entry_id):
                return row
        return None

    def find_by_no(self, certificate_no: str) -> dict[str, Any] | None:
        expected = str(certificate_no).strip()
        for row in self._rows:
            if str(row.get("凭据编号", "")).strip() == expected:
                return row
        return None

    def find_by_submission(self, submission_no: str) -> dict[str, Any] | None:
        expected = str(submission_no).strip()
        for row in self._rows:
            if str(row.get("送检编号", "")).strip() == expected:
                return row
        return None

    def add(self, values: dict[str, Any]) -> dict[str, Any]:
        entry_id = self._next_id
        self._next_id += 1
        entry = {
            "id": entry_id,
            "凭据编号": f"ALQ-{entry_id:04d}",
        }
        entry.update(values)
        self._rows.append(entry)
        return entry

    def reset(self) -> None:
        self._rows.clear()
        self._next_id = 1


aliquot_store = AliquotStore()
