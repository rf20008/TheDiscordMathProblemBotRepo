"""
Copyright (c) Samuel Guo 2024-present
You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 UTC-4
under the GNU General Public License version 3 or at your option, any  later option.
But versions of the code created and/or distributed *on or after* that date must be distributed
under the GNU *Affero* General Public License, version 3, or, at your option, any later version.

(Since this specific file was created after 23:17:55.00 July 28, 2024 GMT-4,
all versions of the Software containing this file must be licensed under the GNU *Affero* General Public License,
version 3, or at your option, any later version.)

The Discord Math Problem Bot Repo - Custom Bot

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License
as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License along with this program.
If not, see <https://www.gnu.org/licenses/>.

Author: Samuel Guo (64931063+rf20008@users.noreply.github.com)"""

from .FileDictionaryReader import AsyncFileDict
from typing import Any
import abc
import time
from collections.abc import Mapping
from .Merkler import DynamicLengthMerkler
import enum
from dataclasses import dataclass, field
import orjson
import aiofiles
import asyncio
import math
import farmhash
from .threads_or_useful_funcs import read_last_n_lines


class SecrecyLevel(enum.IntEnum):
    """Monotonic visibility tiers (higher = narrower audience)."""

    PUBLIC = 0        # Safe to share publicly / in user-facing summaries
    MODERATOR = 100   # Guild mods (within scope) + devs + owner
    DEVELOPER = 200   # Devs + owner (cross-guild/infra)
    OWNER = 300       # Bot owner / break-glass only


@dataclass(frozen=True)
class AuditScope:
    kind: str  # "global" | "guild"
    guild_id: int | None = None


@dataclass(frozen=True)
class AuditPolicy:
    requestable: bool = False        # User/DSAR exportable (policy, not a tier)
    contains_pii: bool = False       # Redact/mask on non-owner exports
    redact_on_export: bool = False   # Strip details rather than full entry
    tags: tuple[str, ...] = field(default_factory=tuple)


def assert_json_safe(value: Any, *, path: str = "extra_info") -> None:
    if value is None or isinstance(value, (bool, str, int)):
        return

    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite float: {value!r}")
        return

    if isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            assert_json_safe(item, path=f"{path}[{i}]")
        return

    if isinstance(value, Mapping):
        for k, v in value.items():
            if not isinstance(k, str):
                raise TypeError(f"{path} has non-string key {k!r} ({type(k).__name__})")
            assert_json_safe(v, path=f"{path}.{k}")
        return

    raise TypeError(f"{path} has unsupported type: {type(value).__name__}")
def frac(x):
    return x - math.floor(x)


# that is from ChatGPT


class AuditLog:
    merkler: DynamicLengthMerkler
    buffer: list
    max_buffer_size: int

    def validate_log_entry(
            self,
            log_entry: str,
            priority: int = 3,
            secrecy: SecrecyLevel = SecrecyLevel.MODERATOR,
            extra_info: dict[str, Any] | None = None,
            *,
            scope: AuditScope | None = None,
    ) -> tuple[str, int, SecrecyLevel, dict[str, Any]]:
        if not isinstance(log_entry, str) or not log_entry.strip():
            raise ValueError("log_entry must be a non-empty string")
        if len(log_entry) > 1024:
            raise ValueError("log_entry exceeds maximum length")

        if isinstance(priority, bool) or not isinstance(priority, int):
            raise TypeError("priority must be an int (not bool)")
        if not (1 <= priority <= 5):
            raise ValueError("priority must be between 1 and 5")

        if not isinstance(secrecy, SecrecyLevel):
            raise TypeError("secrecy must be a SecrecyLevel")

        if extra_info is None:
            normalized_extra: dict[str, Any] = {}
        elif isinstance(extra_info, dict):
            normalized_extra = dict(extra_info)  # shallow copy so caller mutation can't desync hashes
        else:
            raise TypeError("extra_info must be a dict or None")

        if scope is not None and scope.kind == "guild" and scope.guild_id is None:
            raise ValueError("guild-scoped audit entry requires guild_id")

        assert_json_safe(normalized_extra)
        return log_entry, priority, secrecy, normalized_extra




    @abc.abstractmethod
    def add_log_entry(
            self,
            *,
            log_entry: str,
            priority: int = 3,
            secrecy: SecrecyLevel,
            extra_info: dict | None = None,
    ):
        pass
    @abc.abstractmethod
    async def clear_buffer(self):
        pass

    @abc.abstractmethod
    async def read_from_log(self, n: int = -1):
        pass

    async def add_log_entry_with_clear(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        self.add_log_entry(log_entry=log_entry, priority=priority, secrecy=secrecy, extra_info=extra_info)
        if len(self.buffer) >= self.max_buffer_size:
            await self.clear_buffer()


class FileLog(AuditLog):
    merkler: DynamicLengthMerkler
    max_buffer_size: int
    filename: str

    def __init__(
        self, filename: str, max_buffer_size: int = 200, overwrite: bool = False
    ):
        if overwrite:
            with open(filename, "w") as _:
                pass
        self.filename = filename
        self.buffer = []
        self.max_buffer_size = max_buffer_size
        self.lock = asyncio.Lock()

    def add_log_entry(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        if extra_info is None:
            extra_info = dict()
        if not isinstance(extra_info, dict):
            raise TypeError("extra info is not a dict")
        if not isinstance(priority, int):
            raise TypeError("Priority is not an int")
        if not isinstance(log_entry, str):
            raise TypeError("Log entry is not a string")
        if not isinstance(secrecy, SecrecyLevel):
            raise TypeError("secrecy is not a SecrecyLevel")
        if "\n" in log_entry:
            raise ValueError("Log entries must not contain newlines")
        if "|" in log_entry:
            raise ValueError("Log entries must not contain pipe characters")
        cur_time = time.asctime(time.localtime())
        self.buffer.append((cur_time, log_entry, priority, secrecy, extra_info))

    async def clear_buffer(self):
        async with self.lock:
            elements = [
                f"[{cur_time} | {priority} | {secrecy.value}]: {log_entry} | {extra_info}"
                for cur_time, log_entry, priority, secrecy, extra_info in self.buffer
            ]
            things = "\n".join(elements)
            for element in elements:
                self.merkler.append(element)
            async with aiofiles.open(self.filename, "a") as file:
                await file.write(f"{things}\n")

            self.buffer.clear()

    async def read_from_log(self, num_last_lines: int = -1):

        if num_last_lines == -1:
            async with self.lock:
                async with aiofiles.open(self.filename, "r") as file:
                    async for line in file:
                        yield line
            return

        for line in await read_last_n_lines(self.filename, num_last_lines):
            yield line


class FileDictLog(AuditLog):
    log: AsyncFileDict
    merkler: DynamicLengthMerkler
    cur_size: int
    index_initialized_yet: bool

    def __init__(
        self, filename: str, overwrite: bool = False, max_buffer_size: int = 200
    ):
        self.log = AsyncFileDict(filename, overwrite=overwrite)
        self.cur_size = -1
        self.size_initialized_yet = False
        self.buffer = []  # Initialize the buffer
        self.max_buffer_size = max_buffer_size

    @property
    def size(self):
        if not self.size_initialized_yet:
            raise RuntimeError(
                "This tree's index has not been initialized yet! Run `await <reference to tree>.init_index()` to initialize it"
            )
        return self.cur_size

    async def init_index(self):
        try:
            self.cur_size = await self.log.get_key("index", use_cached=False)
        except KeyError:
            self.cur_size = 0
            await self.log.set_key("index", 0)

    async def update_size(self):
        await self.log.set_key("index", self.cur_size)


    def set_size(self, new_size: int):
        raise NotImplementedError(
            "Python prohibits me from having async setters to properties!"
        )

    def add_log_entry(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        if extra_info is None:
            extra_info = {}
        if not isinstance(extra_info, dict):
            raise TypeError("extra_info is not a dict")
        if not isinstance(log_entry, str):
            raise TypeError("Log entry is not a string")

        cur_time = time.asctime(time.localtime())
        cur_time_hashed = hex(
            farmhash.FarmHash128(str(cur_time) + str(frac(time.time())))
        )

        self.buffer.append(
            (
                "entry" + str(cur_time) + str(cur_time_hashed),
                {
                    "index": self.size,
                    "cur_time": cur_time,
                    "log_msg": log_entry,
                    "priority": priority,
                    "secrecy": secrecy.value,
                    "extra_info": extra_info,
                },
            )
        )
        self.cur_size += 1

    async def clear_buffer(self):
        if not self.buffer:  # Check if buffer is empty
            return

        await self.log.read_from_file()
        old_dict = self.log.dict
        old_dict.update(
            dict(self.buffer)
        )  # Update the old dictionary with the new logs
        await self.log.update_my_file()  # Ensure this method is defined in AsyncFileDict
        self.buffer.clear()  # Clear the buffer after updating
        await self.update_size(self.cur_size)

    async def read_from_log(self, n: int = -1):
        # read the entire file
        await self.log.update_my_file()
        await self.log.read_from_file()
        entries = []
        if n == -1:
            n = len(self.log.items()) + 1
        for key, value in self.log.items():
            entries.append(value)
        cur_time = time.time()
        entries.sort(key=lambda entry: cur_time - time.mktime(time.strptime(entry["timestamp"])))  # type: ignore
        return entries[:n]


class AppendingFileLog(AuditLog):
    Merkler: DynamicLengthMerkler
    filename: str
    buffer: list[str]
    max_buffer_size: int
    cur_size: int

    def __init__(self, filename: str, overwrite: bool = False, max_buffer_size=1):
        self.buffer = []
        self.max_buffer_size = max_buffer_size
        self.filename = filename
        if overwrite:
            with open(filename, "w"):
                pass
            self.cur_size = 0
        else:
            with open(filename, "r") as f:
                self.cur_size = sum(1 for _ in f)

    @staticmethod
    def encode_log_entry(log_entry: str) -> str:
        return log_entry.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")

    @staticmethod
    def decode_log_entry(encoded_entry: str) -> str:
        return (
            encoded_entry.replace("\\t", "\t")
            .replace("\\n", "\n")
            .replace("\\\\", "\\")
        )

    async def read_last_n_lines(self, n: int = -1) -> list[str]:
        return await read_last_n_lines(self.filename, n)

    def format_entry(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        timestamp = time.asctime(time.localtime())
        if extra_info is None:
            parsed_extra_info = "{}"
        else:
            parsed_extra_info = orjson.dumps(extra_info).decode("utf-8")
        encoded_extra_info = self.encode_log_entry(parsed_extra_info)
        return f"{timestamp} | {priority} | {secrecy.value}| {self.encode_log_entry(log_entry)} | {encoded_extra_info}"

    def parse_entry(
        self, entry: str
    ) -> tuple[time.struct_time, int, SecrecyLevel, str, dict]:
        # step 1: extract timestamp
        first_pipe = entry.find("|")
        timestamp: time.struct_time = time.strptime(entry[: first_pipe - 1])  # type: ignore # the space!!
        if first_pipe == -1:
            raise ValueError(
                "Malformed log entry -- log entries must have at least 3 pipe characters"
            )
        # step 2: extract priority
        second_pipe = entry.find("|", first_pipe + 1)
        if second_pipe == -1:
            raise ValueError(
                "Malformed log entry. Log entries must have at least 3 pipes"
            )
        priority = int(entry[first_pipe + 1 : second_pipe])
        third_pipe = entry.find("|", second_pipe + 1)
        if third_pipe == -1:
            raise ValueError(
                "Malformed log entry. Log entries must have at least 3 pipes"
            )
        secrecy = SecrecyLevel(int(entry[first_pipe + 1 : second_pipe]))
        # step 3: extract log entry
        # step 3a: find where log_entry ends!
        fourth_pipe = self.find_unescaped_pipe(entry, third_pipe + 1)
        log_entry = self.decode_log_entry(entry[third_pipe + 1 : fourth_pipe - 1])
        extra_info = orjson.loads(self.decode_log_entry(entry[fourth_pipe + 1 :]))
        return timestamp, priority, secrecy, log_entry, extra_info

    @staticmethod
    def find_unescaped_pipe(string: str, start: int = 0):
        if start >= len(string):
            return -1
        if string[start] == "|":
            return start

        i = start
        while i < len(string):
            i += 1
            if string[i] == "|" and string[i - 1] != "\\":
                return i
        return -1

    def add_log_entry(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        self.buffer.append(
            self.format_entry(
                log_entry=log_entry, priority=priority, extra_info=extra_info, secrecy=secrecy
            )
        )

    async def clear_buffer(self):
        for thing in self.buffer:
            self.merkler.append(thing)
        to_add = "\n".join(self.buffer)
        async with open(self.filename, "a") as file:
            file.write(to_add)
        self.buffer.clear()

    async def add_log_entry_with_clear(
        self,
        *,
        log_entry: str,
        priority: int = 3,
        secrecy: SecrecyLevel,
        extra_info: dict | None = None,
    ):
        self.add_log_entry(log_entry=log_entry, priority=priority, secrecy=secrecy, extra_info=extra_info)
        if len(self.buffer) >= self.max_buffer_size:
            await self.clear_buffer()

    async def read_from_log(self, n: int = -1):
        last_n_lines = await read_last_n_lines(self.filename, n)
        return list(map(self.decode_log_entry, last_n_lines))
