"""You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 GMT-4
under the GNU General Public License version 3 or at your option, any  later option.
But versions of the code created and/or distributed *on or after* that date must be distributed
under the GNU *Affero* General Public License, version 3, or, at your option, any later version.

The Discord Math Problem Bot Repo - AuditEntry

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License
as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License along with this program.
If not, see <https://www.gnu.org/licenses/>.

Author: Samuel Guo (64931063+rf20008@users.noreply.github.com)"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any

import orjson

from .file_log import AuditScope


@dataclass(frozen=True)
class AuditEntry:
    """Standalone frozen audit record with DictConvertible-compatible methods."""

    seq: int
    timestamp: str
    log_entry: str
    priority: int
    secrecy: int
    scope: dict[str, Any] | None
    extra_info: dict[str, Any]
    prev_hash: str
    entry_hash: str

    def unsigned_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "log_entry": self.log_entry,
            "priority": self.priority,
            "secrecy": self.secrecy,
            "scope": self.scope,
            "extra_info": self.extra_info,
            "prev_hash": self.prev_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.unsigned_dict(),
            "entry_hash": self.entry_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuditEntry:
        required = (
            "seq",
            "timestamp",
            "log_entry",
            "priority",
            "secrecy",
            "scope",
            "extra_info",
            "prev_hash",
            "entry_hash",
        )
        missing = [key for key in required if key not in data]
        if missing:
            raise KeyError(f"AuditEntry.from_dict missing keys: {', '.join(missing)}")

        scope_raw = data["scope"]
        if scope_raw is None:
            scope: dict[str, Any] | None = None
        elif isinstance(scope_raw, AuditScope):
            scope = {"kind": scope_raw.kind, "guild_id": scope_raw.guild_id}
        elif isinstance(scope_raw, dict):
            scope = dict(scope_raw)
        else:
            raise TypeError(f"Invalid scope type: {type(scope_raw).__name__}")

        extra_raw = data["extra_info"]
        if not isinstance(extra_raw, dict):
            raise TypeError(f"Invalid extra_info type: {type(extra_raw).__name__}")

        return cls(
            seq=int(data["seq"]),
            timestamp=str(data["timestamp"]),
            log_entry=str(data["log_entry"]),
            priority=int(data["priority"]),
            secrecy=int(data["secrecy"]),
            scope=scope,
            extra_info=dict(extra_raw),
            prev_hash=str(data["prev_hash"]),
            entry_hash=str(data["entry_hash"]),
        )

    def compute_hash(self) -> str:
        canonical = orjson.dumps(self.unsigned_dict(), option=orjson.OPT_SORT_KEYS)
        return hashlib.sha256(canonical).hexdigest()