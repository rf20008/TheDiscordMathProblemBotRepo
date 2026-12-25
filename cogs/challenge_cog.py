"""
You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 GMT-4
under the GNU General Public License version 3 or at your option, any  later version.
But versions of the code created and/or distributed *on or after* that date must be distributed
under the GNU *Affero* General Public License, version 3, or, at your option, any later version.

This file is part of TheDiscordMathProblemBotRepo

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

import datetime
import secrets

import disnake
from disnake.ext import commands

from disnake import ApplicationCommandInteraction, Option

from helpful_modules.checks import DenylistedException
from .helper_cog import HelperCog
from helpful_modules.file_log import SecrecyLevel
from helpful_modules.custom_embeds import SuccessEmbed, ErrorEmbed

from helpful_modules.problems_module import UserData, ChallengeNotFound, ThingNotFound
from helpful_modules.problems_module import Challenge

from helpful_modules.threads_or_useful_funcs import sha256_str


CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE = (
    "This challenge cannot be completed. It may not exist, "
    "may not belong to you, or may already be completed or expired. "
    "Ask whoever created it to check its status."
)
class ChallengeCog(HelperCog):
    """Cog for challenges"""

    def _add_challenge_fields(self, embed: disnake.Embed, challenge: Challenge) -> disnake.Embed:
        embed.add_field(name="Secret hash", value=challenge.secret_hash, inline=False)
        embed.add_field(name="Created by", value=challenge.created_by)
        embed.add_field(name="Created for", value=challenge.user_id)
        embed.add_field(name="Created at", value=challenge.created_at.ctime())
        embed.add_field(name="Expires at",
                        value=challenge.expires_at.ctime() if challenge.expires_at else "Never expires")
        embed.add_field(name="Completed", value=challenge.completed)
        embed.add_field(name="Completed at",
                        value=challenge.completed_at.ctime() if challenge.completed else "Challenge not completed")
        embed.add_field(name="Completed by",
                        value=challenge.completed_by if challenge.completed else "Challenge not completed")
        return embed

    async def cog_slash_command_check(self, inter: ApplicationCommandInteraction) -> bool:
        # must not be denylisted from challenge system
        if await self.bot.is_owner(inter.author):
            return True
        user_data: UserData = await self.bot.cache.get_user_data(inter.author.id)
        if user_data.verification_code_denylist.is_denylisted():
            raise DenylistedException("You are denylisted from the verification code system (and thus the challenge system)")
        return True
    @commands.slash_command(name="challenge")
    async def challenge(self, inter: ApplicationCommandInteraction) -> None:
        """Challenge subcommand"""
        pass

    async def _secret_in_use(self, secret: str) -> bool:
        return await self.cache.has_thing(Challenge.key_of(sha256_str(secret)))
    async def _get_new_secret(self, num_attempts: int = 10):
        if num_attempts < 1:
            raise ValueError("Number of attempts must be at least 1")
        for attempt_num in range(num_attempts):
            new_id: str = secrets.token_urlsafe(12)
            if not await self._secret_in_use(new_id):
                return new_id
        raise RuntimeError("Could not generate a new challenge id within the given number of attempts.")
    @commands.is_owner()
    @challenge.sub_command(
        name="create",
        description="Create a new challenge",
        options = [
            Option(
                name="user_id",
                description="The ID of the user to create the challenge for",
                required=True,
                type=disnake.OptionType.integer
            ),
            Option(
                name="duration_seconds",
                description="The duration of the challenge in seconds",
                required=False,
                type=disnake.OptionType.number,
                min_value=0,
                max_value=datetime.timedelta(days=365, hours=6).total_seconds(),
            )
        ]
    )
    async def create_challenge(self, inter: ApplicationCommandInteraction, user_id: int, duration_seconds: float = 60*60*24*7) -> None:
        """/challenge create [user_id: int] (duration_seconds: float)
        Create a new challenge for the given user. It will last duration_seconds before it expires"""
        if not await self.bot.is_owner(inter.author):
            await inter.send(embed=ErrorEmbed("You are not the owner of this bot."), ephemeral=True)
            return

        # create challenge
        secret = await self._get_new_secret()
        now = disnake.utils.utcnow()
        secret_hash = sha256_str(secret)
        new_challenge = Challenge(
            secret_hash = secret_hash,
            user_id = user_id,
            created_by = inter.author.id,
            created_at = now,
            expires_at = now + datetime.timedelta(seconds=duration_seconds),
            completed=False,
            completed_at = None,
            completed_by = None
        )
        await self.bot.cache.upsert_challenge(new_challenge)

        await inter.send(
            embed=SuccessEmbed(
                f"Challenge created successfully!\n"
                f"Secret: {secret} (Hash: {secret_hash})\n"
                f"Created by user: {inter.author.display_name} with ID {inter.author.id}\n"
                f"For user: {user_id}. Expires at {new_challenge.expires_at.ctime()}"
            ),
            ephemeral = True
        )
        await self.bot.audit_log.add_log_entry(
            log_entry="Challenge created",
            secrecy = SecrecyLevel.DEVELOPER,
            extra_info = {
                "secret": secret,
                "secret_len": len(secret),
                "challenge": new_challenge.to_dict(),
            }
        )
    @commands.is_owner()
    @challenge.sub_command(
        name="check_status",
        description="Check the status of the challenge",
        options = [
            Option(
                name="secret_hash",
                description="The ID of the challenge to check",
                required=True,
                type=disnake.OptionType.string,
            )
        ]
    )
    async def check_challenge(self, inter: ApplicationCommandInteraction, secret_hash: str) -> None:
        """/challenge check status [secret_hash: str]
        Check the status of the challenge with the hash [secret_hash].
        """

        # Owner check
        if not await self.bot.is_owner(inter.author):
            await inter.send(embed=ErrorEmbed("You are not the owner of this bot."), ephemeral = True)
            return

        # get the challenge
        try:
            challenge: Challenge = await self.bot.cache.get_challenge(secret_hash)
        except ThingNotFound:
            await inter.send(embed=ErrorEmbed("Challenge not found!"), ephemeral = True)
            return
        embed = SuccessEmbed("Challenge check is complete.")
        embed = self._add_challenge_fields(embed, challenge)

        await inter.send(
            embed=embed, ephemeral = True
        )
        await self.bot.audit_log.add_log_entry(
            log_entry="Challenge checked",
            secrecy=SecrecyLevel.DEVELOPER,
            extra_info={
                "challenge": challenge.to_dict(),
                "checker": inter.author.id,
                "checker_name": inter.author.name,
                "checked_at": disnake.utils.utcnow().isoformat(),

            }
        )

    @challenge.sub_command(
        name="complete",
        description="Complete the challenge",
        options = [
            Option(
                name="secret",
                description="The ID of the challenge to complete",
                required=True,
                type=disnake.OptionType.string,
            )
        ]
    )
    async def complete_challenge(self, inter: ApplicationCommandInteraction, secret: str) -> None:
        """/challenge complete [secret: str]
        Complete the challenge given by [secret]."""

        # get the challenge
        try:
            challenge: Challenge = await self.bot.cache.get_challenge(sha256_str(secret))
        except (ThingNotFound, ChallengeNotFound):
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return


        # attempt to complete challenge
        if not challenge.mark_completed(actor_user_id=inter.author.id, now=disnake.utils.utcnow()):
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return

        # challenge complete!
        await self.bot.cache.upsert_challenge(challenge)
        self.bot.dispatch("challenge_completed", challenge)
        await inter.send(embed=SuccessEmbed("Challenge completed successfully!"), ephemeral = True)

        return

    @commands.Cog.listener()
    async def on_challenge_completed(self, challenge: Challenge) -> None:
        await self.bot.audit_log.add_log_entry(
            log_entry=f"Challenge {challenge.secret_hash} completed by {challenge.completed_by}",
            secrecy=SecrecyLevel.DEVELOPER,
        )
        # try to message creator
        creator_id = challenge.created_by
        try:
            creator = await self.bot.fetch_user(creator_id)
        except disnake.NotFound:
            await self.bot.audit_log.add_log_entry(f"Warning: Challenge Creator {creator_id} not found. Discarding.", secrecy=SecrecyLevel.DEVELOPER)
            return
        embed = SuccessEmbed(
            description=f"Challenge {challenge.secret_hash} completed successfully!",
        )
        embed = self._add_challenge_fields(embed, challenge)

        try:
            await creator.send(embed=embed)
        except disnake.NotFound:
            await self.bot.audit_log.add_log_entry(
                f"Warning: Challenge creator (ID {creator.id}) does not exist",
                secrecy=SecrecyLevel.DEVELOPER
            )
            return
        except disnake.Forbidden:
            await self.bot.audit_log.add_log_entry(
                f"Warning: Challenge creator (ID {creator.id}) could not be contacted",
                secrecy=SecrecyLevel.DEVELOPER
            )
            return


