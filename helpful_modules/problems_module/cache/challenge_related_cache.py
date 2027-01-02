"""
You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 GMT-4
under the GNU General Public License version 3 or at your option, any  later option.
But versions of the code created and/or distributed *on or after* that date must be distributed
under the GNU *Affero* General Public License, version 3, or, at your option, any later version.

The Discord Math Problem Bot Repo - ChallengeRelatedCache

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.

Author: Samuel Guo (64931063+rf20008@users.noreply.github.com)
"""

import aiosqlite
from aiomysql import DictCursor

from ...dict_factory import dict_factory
from ..challenge import Challenge  # adjust this import to your actual path
from ..errors import SQLException
from .verification_codes_related_cache import VerificationCodesRelatedCache

class ChallengeRelatedCache(VerificationCodesRelatedCache):
    async def upsert_challenge(self, challenge: Challenge):
        """Insert or update a challenge. The secret_hash will be inferred."""
        assert isinstance(challenge, Challenge)

        data = challenge.to_dict()

        values = (
            data["secret_hash"],
            data["user_id"],
            data["created_by"],
            data["created_at"],
            data["expires_at"],
            int(data["completed"]),
            data["completed_by"],
            data["completed_at"],
        )

        if self.use_sqlite:
            async with aiosqlite.connect(self.db) as conn:
                cursor = await conn.cursor()
                await cursor.execute(
                    """INSERT INTO challenges (
                        secret_hash, user_id, created_by, created_at,
                        expires_at, completed, completed_by, completed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(secret_hash) DO UPDATE SET
                        user_id = excluded.user_id,
                        created_by = excluded.created_by,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at,
                        completed = excluded.completed,
                        completed_by = excluded.completed_by,
                        completed_at = excluded.completed_at""",
                    values,
                )
                await conn.commit()
        else:
            async with self.get_a_connection() as connection:
                cursor = await connection.cursor(DictCursor)
                await cursor.execute(
                    """INSERT INTO challenges (
                        secret_hash, user_id, created_by, created_at,
                        expires_at, completed, completed_by, completed_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        user_id = VALUES(user_id),
                        created_by = VALUES(created_by),
                        created_at = VALUES(created_at),
                        expires_at = VALUES(expires_at),
                        completed = VALUES(completed),
                        completed_by = VALUES(completed_by),
                        completed_at = VALUES(completed_at)""",
                    values,
                )
                await connection.commit()

        return challenge

    async def add_challenge(self, challenge: Challenge):
        return await self.upsert_challenge(challenge)

    async def set_challenge(self, challenge: Challenge):
        return await self.upsert_challenge(challenge)

    async def get_challenge(
        self,
        secret_hash: str,
        default: Challenge | None = None,
    ) -> Challenge | None:
        assert isinstance(secret_hash, str) and secret_hash
        assert default is None or isinstance(default, Challenge)

        if self.use_sqlite:
            async with aiosqlite.connect(self.db) as conn:
                conn.row_factory = dict_factory
                cursor = await conn.cursor()
                await cursor.execute(
                    "SELECT * FROM challenges WHERE secret_hash = ?",
                    (secret_hash,),
                )
                results = list(await cursor.fetchall())
        else:
            async with self.get_a_connection() as connection:
                cursor = await connection.cursor(DictCursor)
                await cursor.execute(
                    "SELECT * FROM challenges WHERE secret_hash = %s",
                    (secret_hash,),
                )
                results = list(await cursor.fetchall())

        if len(results) == 0:
            return default
        elif len(results) == 1:
            row = dict(results[0])
            row["completed"] = bool(row["completed"])
            return Challenge.from_dict(row)
        else:
            raise SQLException(
                "There were too many rows with the same secret_hash in challenges"
            )

    async def remove_challenge(self, secret_hash: str) -> bool:
        """Delete a challenge. Returns True if a row was deleted."""
        assert isinstance(secret_hash, str) and secret_hash

        if self.use_sqlite:
            async with aiosqlite.connect(self.db) as conn:
                cursor = await conn.cursor()
                await cursor.execute(
                    "DELETE FROM challenges WHERE secret_hash = ?",
                    (secret_hash,),
                )
                await conn.commit()
                return cursor.rowcount > 0
        else:
            async with self.get_a_connection() as connection:
                cursor = await connection.cursor(DictCursor)
                await cursor.execute(
                    "DELETE FROM challenges WHERE secret_hash = %s",
                    (secret_hash,),
                )
                await connection.commit()
                return cursor.rowcount > 0

    async def get_challenges_for_user(self, user_id: int) -> list[Challenge]:
        assert isinstance(user_id, int)

        if self.use_sqlite:
            async with aiosqlite.connect(self.db) as conn:
                conn.row_factory = dict_factory
                cursor = await conn.cursor()
                await cursor.execute(
                    "SELECT * FROM challenges WHERE user_id = ? ORDER BY created_at DESC",
                    (user_id,),
                )
                results = list(await cursor.fetchall())
        else:
            async with self.get_a_connection() as connection:
                cursor = await connection.cursor(DictCursor)
                await cursor.execute(
                    "SELECT * FROM challenges WHERE user_id = %s ORDER BY created_at DESC",
                    (user_id,),
                )
                results = list(await cursor.fetchall())

        challenges = []
        for row in results:
            row = dict(row)
            row["completed"] = bool(row["completed"])
            challenges.append(Challenge.from_dict(row))
        return challenges

    async def initialize_sql_table(self) -> None:
        """Initialize SQL table for challenges."""
        await super().initialize_sql_table()

        if self.use_sqlite:
            async with aiosqlite.connect(self.db) as conn:
                cursor = await conn.cursor()
                await cursor.execute(
                    """CREATE TABLE IF NOT EXISTS challenges (
                        secret_hash TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        created_by INTEGER NOT NULL,
                        created_at TEXT,
                        expires_at TEXT,
                        completed INTEGER NOT NULL DEFAULT 0,
                        completed_by INTEGER,
                        completed_at TEXT
                    )"""
                )
                await cursor.execute(
                    """CREATE INDEX IF NOT EXISTS idx_challenges_user_id
                       ON challenges(user_id)"""
                )
                await conn.commit()
        else:
            async with self.get_a_connection() as connection:
                cursor = await connection.cursor(DictCursor)
                await cursor.execute(
                    """CREATE TABLE IF NOT EXISTS challenges (
                        secret_hash VARCHAR(255) PRIMARY KEY,
                        user_id BIGINT NOT NULL,
                        created_by BIGINT NOT NULL,
                        created_at VARCHAR(64),
                        expires_at VARCHAR(64),
                        completed BOOLEAN NOT NULL DEFAULT FALSE,
                        completed_by BIGINT,
                        completed_at VARCHAR(64),
                        INDEX idx_challenges_user_id (user_id)
                    )"""
                )
                await connection.commit()