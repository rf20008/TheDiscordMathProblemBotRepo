"""
Copyright (c) Samuel Guo 2024-present
You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 UTC-4
under the GNU General Public License version 3 or at your option, any  later option.
But versions of the code created and/or distributed *on or after* that date must be distributed
under the GNU *Affero* General Public License, version 3, or, at your option, any later version.

(Since this specific file was created after 23:17:55.00 July 28, 2024 GMT-4,
all versions of the Software containing this file must be licensed under the GNU *Affero* General Public License,
version 3, or at your option, any later version.)

The Discord Math Problem Bot Repo - JsonL Audit Log

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License
as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License along with this program.
If not, see <https://www.gnu.org/licenses/>.

Author: Samuel Guo (64931063+rf20008@users.noreply.github.com)"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
from typing import Any

import aiofiles
import orjson

from .file_log import AuditLog, AuditScope, SecrecyLevel  # adjust to your module name
from .audit_entry import AuditEntry
from .Merkler import DynamicLengthMerkler
from .threads_or_useful_funcs import read_last_n_lines




class InstantJsonlAuditLog(AuditLog):
    """Hash-chained JSONL AuditLog backend that appends and fsyncs AuditEntry records."""

    def __init__(
        self,
        filename: str | Path,
        *,
        merkler: DynamicLengthMerkler | None = None,
        overwrite: bool = False,
        fsync_on_write: bool = True,
    ) -> None:
        self.filename = str(filename)
        self.path = Path(filename)
        self.path.parent.mkdir(parents=True, exist_ok=True)

        self.merkler = merkler  # type: ignore[assignment]
        self.buffer: list[AuditEntry] = []
        self.max_buffer_size = 1
        self.fsync_on_write = fsync_on_write
        self._lock = asyncio.Lock()

        if overwrite:
            with open(self.path, "wb"):
                pass

        self._seq = 0
        self._last_hash = "GENESIS"
        self._load_chain_tail()

    def _load_chain_tail(self) -> None:
        if not self.path.exists():
            return

        last_valid_line: bytes | None = None
        seq_count = 0
        with self.path.open("rb") as fh:
            for raw in fh:
                stripped = raw.strip()
                if not stripped:
                    continue
                seq_count += 1
                last_valid_line = stripped

        if last_valid_line is None:
            return

        data = orjson.loads(last_valid_line)
        entry = AuditEntry.from_dict(
            {
                "seq": data.get("seq", seq_count),
                "timestamp": data.get("timestamp", ""),
                "log_entry": data.get("log_entry", ""),
                "priority": data.get("priority", 3),
                "secrecy": data.get("secrecy", int(SecrecyLevel.OWNER)),
                "scope": data.get("scope"),
                "extra_info": data.get("extra_info") or {},
                "prev_hash": data.get("prev_hash") or "GENESIS",
                "entry_hash": data.get("entry_hash") or "GENESIS",
            }
        )
        self._seq = entry.seq
        self._last_hash = entry.entry_hash or "GENESIS"

    @staticmethod
    def _compute_entry_hash(unsigned_record: dict[str, Any]) -> str:
        canonical = orjson.dumps(unsigned_record, option=orjson.OPT_SORT_KEYS)
        return hashlib.sha256(canonical).hexdigest()

    async def add_log_entry(
        self,
        log_entry: str,
        *,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
        scope: AuditScope | None = None,
    ) -> AuditEntry:
        log_entry, priority, secrecy, normalized_extra = self.validate_log_entry(
            log_entry,
            priority=priority,
            secrecy=secrecy,
            extra_info=extra_info,
            scope=scope,
        )

        async with self._lock:
            next_seq = self._seq + 1
            timestamp = datetime.now(timezone.utc).isoformat()
            scope_dict = (
                {"kind": scope.kind, "guild_id": scope.guild_id}
                if scope is not None
                else None
            )

            draft = AuditEntry(
                seq=next_seq,
                timestamp=timestamp,
                log_entry=log_entry,
                priority=priority,
                secrecy=int(secrecy),
                scope=scope_dict,
                extra_info=normalized_extra,
                prev_hash=self._last_hash,
                entry_hash="",
            )
            entry_hash = self._compute_entry_hash(draft.unsigned_dict())
            entry = AuditEntry(
                seq=draft.seq,
                timestamp=draft.timestamp,
                log_entry=draft.log_entry,
                priority=draft.priority,
                secrecy=draft.secrecy,
                scope=draft.scope,
                extra_info=draft.extra_info,
                prev_hash=draft.prev_hash,
                entry_hash=entry_hash,
            )

            line_bytes = (
                orjson.dumps(entry.to_dict(), option=orjson.OPT_SORT_KEYS) + b"\n"
            )
            await asyncio.to_thread(self._write_append_sync, line_bytes)

            if self.merkler is not None:
                self.merkler.append(line_bytes.decode("utf-8").rstrip("\n"))

            self._seq = next_seq
            self._last_hash = entry_hash
            return entry

    async def clear_buffer(self) -> int:
        """No-op: writes are unbuffered and already fsynced on add_log_entry."""
        self.buffer.clear()
        return 0

    async def read_from_log(self, n: int = -1) -> list[AuditEntry]:
        async with self._lock:
            if n == -1:
                lines: list[str] = []
                async with aiofiles.open(self.path, "r", encoding="utf-8") as fh:
                    async for line in fh:
                        stripped = line.strip()
                        if stripped:
                            lines.append(stripped)
            else:
                raw_lines = await read_last_n_lines(self.filename, n)
                lines = [line.strip() for line in raw_lines if line.strip()]

        return [AuditEntry.from_dict(orjson.loads(line)) for line in lines]

    def _write_append_sync(self, payload: bytes) -> None:
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY

        fd = os.open(self.path, flags, 0o600)
        try:
            view = memoryview(payload)
            total = 0
            while total < len(payload):
                written = os.write(fd, view[total:])
                if written <= 0:
                    raise OSError("Short write while appending to JSONL audit log")
                total += written
            if self.fsync_on_write:
                os.fsync(fd)
        finally:
            os.close(fd)