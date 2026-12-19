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
from helpful_modules.custom_embeds import SuccessEmbed, ErrorEmbed

from helpful_modules.problems_module import UserData, ChallengeNotFound, ThingNotFound
from helpful_modules.problems_module import Challenge, ChallengeStatus



CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE = (
    "This challenge cannot be completed. It may not exist, "
    "may not belong to you, or may already be completed or expired. "
    "Ask whoever created it to check its status."
)
class ChallengeCog(HelperCog):
    """Cog for challenges"""

    def _add_challenge_fields(self, embed: disnake.Embed, challenge: Challenge) -> disnake.Embed:
        embed.add_field(name="Challenge ID", value=challenge.challenge_id)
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

    async def _challenge_id_in_use(self, challenge_id: str) -> bool:
        return await self.cache.has_thing(Challenge.key_of(challenge_id))
    async def _get_new_challenge_id(self, num_attempts: int = 10):
        if num_attempts < 1:
            raise ValueError("Number of attempts must be at least 1")
        for attempt_num in range(num_attempts):
            new_id: str = secrets.token_urlsafe(12)
            if not await self._challenge_id_in_use(new_id):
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
            await inter.send(embed=ErrorEmbed("You are not the owner of this bot."))
            return

        # create challenge
        challenge_id = await self._get_new_challenge_id()
        now = disnake.utils.utcnow()
        new_challenge = Challenge(
            challenge_id = challenge_id,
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
                f"ID: {challenge_id}\n"
                f"Created by user: {inter.author.display_name} with ID {inter.author.id}\n"
                f"For user: {user_id}. Expires at {new_challenge.expires_at.ctime()}"
            ),
            ephemeral = True
        )

    @commands.is_owner()
    @challenge.sub_command(
        name="check_status",
        description="Check the status of the challenge",
        options = [
            Option(
                name="challenge_id",
                description="The ID of the challenge to check",
                required=True,
                type=disnake.OptionType.string,
            )
        ]
    )
    async def check_challenge(self, inter: ApplicationCommandInteraction, challenge_id: str) -> None:
        """/challenge check status [challenge_id: str]
        Check the status of the challenge given by [challenge_id].
        """

        # Owner check
        if not await self.bot.is_owner(inter.author):
            await inter.send(embed=ErrorEmbed("You are not the owner of this bot."))
            return

        # get the challenge
        try:
            challenge: Challenge = await self.bot.cache.get_challenge(challenge_id)
        except ThingNotFound:
            await inter.send(embed=ErrorEmbed("Challenge not found!"))
            return
        embed = SuccessEmbed("Challenge check is complete.")
        embed = self._add_challenge_fields(embed, challenge)

        await inter.send(
            embed=embed, ephemeral = True
        )

    @challenge.sub_command(
        name="complete",
        description="Complete the challenge",
        options = [
            Option(
                name="challenge_id",
                description="The ID of the challenge to complete",
                required=True,
                type=disnake.OptionType.string,
            )
        ]
    )
    async def complete_challenge(self, inter: ApplicationCommandInteraction, challenge_id: str) -> None:
        """/challenge complete [challenge_id: str]
        Complete the challenge given by [challenge_id]."""

        # get the challenge
        try:
            challenge: Challenge = await self.bot.cache.get_challenge(challenge_id)
        except (ThingNotFound, ChallengeNotFound):
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return

        if not challenge.belongs_to_user(inter.author.id):
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return

        if challenge.completed:
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return

        now = disnake.utils.utcnow()
        if challenge.is_expired(now=now):
            await inter.send(embed=ErrorEmbed(CANNOT_COMPLETE_CHALLENGE_ERROR_MESSAGE), ephemeral = True)
            return

        # challenge complete!
        challenge.completed = True
        challenge.completed_at = now
        challenge.completed_by = inter.author.id

        await self.bot.cache.upsert_challenge(challenge)
        self.bot.dispatch("challenge_completed", challenge)
        await inter.send(embed=SuccessEmbed("Challenge completed successfully!"))

        return

    @commands.Cog.listener()
    async def on_challenge_completed(self, challenge: Challenge) -> None:
        self.bot.audit_log.add_log_entry(
            f"Challenge {challenge.challenge_id} completed by {challenge.completed_by}"
        )
        # try to message creator
        creator_id = challenge.created_by
        try:
            creator = await self.bot.fetch_user(creator_id)
        except disnake.NotFound:
            self.bot.audit_log.add_log_entry(f"Warning: Challenge Creator {creator_id} not found. Discarding.")
            return
        embed = SuccessEmbed(
            description=f"Challenge {challenge.challenge_id} completed successfully!",
        )
        embed = self._add_challenge_fields(embed, challenge)

        try:
            await creator.send(embed=embed)
        except disnake.NotFound:
            self.bot.audit_log.add_log_entry(f"Warning: Challenge creator (ID {creator.id}) does not exist")
            return
        except disnake.Forbidden:
            self.bot.audit_log.add_log_entry(f"Warning: Challenge creator (ID {creator.id}) could not be contacted")
            return


