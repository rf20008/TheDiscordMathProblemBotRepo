"""
You can distribute any version of the Software created and distributed *before* 23:17:55.00 July 28, 2024 GMT-4
under the GNU General Public License version 3 or at your option, any  later option.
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

import disnake
from disnake import Guild, GuildCommandInteraction, Member, Permissions, Role, User, Option, OptionType
from disnake.ext import commands

from helpful_modules import problems_module
from helpful_modules.custom_bot import TheDiscordMathProblemBot
from helpful_modules.custom_embeds import SuccessEmbed, ErrorEmbed
from helpful_modules.file_log import SecrecyLevel
from helpful_modules.problems_module import GuildData, AbstractCache

from .helper_cog import HelperCog

TAB_NEWLINE = "\t\n"  # This is because f-strings cannot contain backslashes...
CHECKS = ("mod_check", "can_create_problems_check", "can_create_quizzes_check")
# TODO: migrate to permissions v2 when https://github.com/DisnakeDev/disnake/pull/405 is merged
VALID_PERMISSIONS = list(Permissions.VALID_FLAGS.keys())

class GuildConfigCog(HelperCog):
    def __init__(self, bot: TheDiscordMathProblemBot):
        super().__init__(bot)
        self.bot = bot
        self.cache: AbstractCache = bot.cache # type: ignore

    async def sync_check(
        self, inter: GuildCommandInteraction, check_name: str, role: Role
    ):
        if check_name not in CHECKS:
            await inter.send(embed=ErrorEmbed("This is not a valid check!"), ephemeral=True)
            return

            # TODO: Refactor - don't use setattr
        data = await self.cache.get_guild_data(
            guild_id=inter.guild_id, default=GuildData.default(inter.guild_id)
        )
        try:
            check = getattr(data, check_name)  # Get the check
            role_permissions = role.permissions  # Cache the permissions
            check.permissions = [
                name
                for name in Permissions.VALID_FLAGS
                if getattr(role_permissions, name, False)
            ]
            # For each permission, add it to the list if the given role has that permission

            setattr(data, check_name, check)  # Set it to the data
            await self.cache.add_guild_data(data)  # And update it so it's not lost
            await inter.send(embed=SuccessEmbed("The check has been successfully updated!!"), ephemeral=True)
            return
        except AttributeError:
            await inter.send(embed=ErrorEmbed("Uh oh! An error occurred."), ephemeral=True)
            raise

    async def user_passes_guild_mod_check(
        self, guild: Guild, author: User | Member
    ) -> bool:
        data: problems_module.GuildData = await self.cache.get_guild_data(
            guild.id, default=problems_module.GuildData.default(guild.id)
        )
        return data.mods_check.check_for_user_passage(author)

    async def cog_slash_command_check(
        self, inter: disnake.GuildCommandInteraction
    ) -> bool:
        """Make sure that only trusted users or guild owners or guild mods can run this command only in guilds!"""
        return (
            inter.guild_id is not None
            and inter.guild is not None  # This is a guild!
            and (
                await self.bot.is_trusted(inter.author)
                or inter.guild.owner_id == inter.author.id
                or await self.user_passes_guild_mod_check(
                    guild=inter.guild, author=inter.author
                )
            )
        )

    @commands.slash_command(
        description="Change your guild config!",
        default_member_permissions=Permissions(administrator=True),
    )
    async def guild_config(self, inter: disnake.GuildCommandInteraction):
        """/guild_config
        Modify your guild's config -- there are subcommands"""
        pass

    @guild_config.sub_command_group(
        description="Modify your guild's mod check!",
    )
    async def modify_mod_check(self, inter: GuildCommandInteraction):
        """/guild_config modify_mod_check
        Usage:
            /guild_config_modify_mod_check add_permission [permission: str]
            -- Add a permission. This permission must be a valid permission and match up exactly with Disnake's permission names.
            /guild_config modify_mod-check remove_permission [permission: str]
            Remove a permission needed from the list of permissions needed. WARNING: If you remove all the permissions needed (for moderatorship), then ANYONE in your server can run commands as a mod in the bot!


        """
        pass

    @modify_mod_check.sub_command(
        description="Add a permission to the list of required permissions to be a mod - more info in the description",
        options=[
            disnake.Option(
                name="permission",
                description="The permission to add to the list of required permissions",
                type=disnake.OptionType.string,
                required=True,
                autocomplete=True
            )
        ]
    )
    async def add_permission(self, inter: GuildCommandInteraction, permission: str):
        f"""/guild_config modify_mod_check add_permission [permission: str]
        Add a permission!
        The list of allowed permissions is added below.
        You must type each permission exactly, or the bot will not recognize the permission.
        Someday, I could add a dropdown menu, but there are too many permissions!
        Permission list: {TAB_NEWLINE.join([permission for permission in Permissions.VALID_FLAGS.keys()])}"""
        if permission not in Permissions.VALID_FLAGS:
            await inter.send(embed=ErrorEmbed("Invalid permission!"), ephemeral=True)
            return

        data: GuildData = await self.cache.get_guild_data(
            inter.guild.id, default=GuildData.default(inter.guild.id)
        )
        await self.bot.audit_log.add_log_entry(
            log_entry="config:guild:permission:add",
            secrecy=SecrecyLevel.MODERATOR,
            extra_info={
                "permission": permission,
                "created_at": disnake.utils.utcnow().isoformat(),
                "guild_id": inter.guild.id,
                "created_by": inter.author.id,
            }
        )
        data.mods_check.permissions_needed.append(permission)
        await self.cache.add_guild_data(data) # set the data
        await inter.send(embed=SuccessEmbed("This has been updated!"), ephemeral=True)
        return

    # TODO: Finish everything else!
    @modify_mod_check.sub_command(
        description="Remove a required permission from the mod check",
        options=[
            Option(
                name="permission",
                description="Permission to remove",
                type=disnake.OptionType.string,
                required=True
            )
        ]
    )
    async def remove_a_required_permission(
        self, inter: GuildCommandInteraction, permission: str
    ):
        """/guild_config remove_a_required_permission [permission: str]
        Remove a required permission from the list of required permissions to meet the mod check!
        Warning: If you remove all required permissions, then ANYBODY can act as a moderator in your server regarding this bot!
        """
        data = await self.cache.get_guild_data(
            inter.guild_id, default=problems_module.GuildData.default(inter.guild_id)
        )
        if permission in data.mods_check.permissions_needed:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:permission:remove",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "permission": permission,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "created_by": inter.author.id,
                }
            )
            data.mods_check.permissions_needed.remove(permission)
        else:
            await inter.send(embed=ErrorEmbed("Permission is not currently required."), ephemeral=True)
            return

        await inter.send(embed=SuccessEmbed("Successfully completed!"), ephemeral=True)
        return

    @modify_mod_check.sub_command(
        description="Add an allowlisted user to the mod check",
        options=[
            Option(
                name="user",
                description="allowlisted user to add",
                type=disnake.OptionType.user,
                required=True
            )
        ]
    )
    async def add_allowlisted_user(self, inter: GuildCommandInteraction, user: Member):
        """/guild_config modify_mod_check add_whitelisted_user [user: User]
        Add a user to the whitelisted users part of the mod check - this will fail if the user is already whitelisted
        """
        data = await self.cache.get_guild_data(
            inter.guild_id,
            default=problems_module.GuildData.default(guild_id=inter.guild_id),
        )
        if user.id in data.mods_check.allowlisted_users:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:users:allowlist:add:rejected:already_allowlisted",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "target_user_id": user.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            await inter.send(embed=ErrorEmbed("This user is already allowlisted!"), ephemeral=True)
            return
        await self.bot.audit_log.add_log_entry(
            log_entry="config:guild:users:allowlist:add:approved",
            secrecy=SecrecyLevel.MODERATOR,
            extra_info={
                "target_user_id": user.id,
                "created_at": disnake.utils.utcnow().isoformat(),
                "guild_id": inter.guild.id,
                "guild_name": inter.guild.name,
                "actor_user_id": inter.author.id,
            }
        )
        data.mods_check.allowlisted_users.append(user.id)
        await self.cache.add_guild_data(data)
        await inter.send(embed=SuccessEmbed("You have successfully added a whitelisted user!"), ephemeral=True)
        return

    @modify_mod_check.sub_command(
        description="Remove a whitelisted user from the mod check",
        options = [
            Option(
                name="user",
                description="allowlisted user to remove",
                type=disnake.OptionType.user,
                required=True
            )
        ]
    )
    async def remove_whitelisted_user(self, inter: GuildCommandInteraction, user: User):
        """/guild_config modify_mod_check remove_whitelisted_user [user: User]
        Remove a whitelisted user from the list of whitelisted users for the mod check. This will work even if the user is not whitelisted
        """
        # I have no way of telling whether the user is in the server - because I don't have the members intent
        # This doesn't seem like a valid reason that Discord would give me this intent,
        # so I have to work around it
        data = await self.cache.get_guild_data(
            inter.guild_id,
            default=problems_module.GuildData.default(guild_id=inter.guild_id),
        )
        try:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:users:allowlist:remove:approved",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "target_user_id": user.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            data.mods_check.allowlisted_users.remove(
                user.id
            )  # potentially O(N) operation
            await self.cache.add_guild_data(data)
            await inter.send(embed=SuccessEmbed("You have successfully removed a whitelisted user!"), ephemeral=True)
            return
        except ValueError:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:users:allowlist:remove:rejected:already_not_allowlisted",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "target_user_id": user.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            await inter.send(embed=ErrorEmbed("This user is not whitelisted"), ephemeral=True)
            return

    @modify_mod_check.sub_command(
        description="add_denylisted_user",
        options = [
            Option(
                name="user",
                description="denylisted user to add",
                type=disnake.OptionType.user,
                required=True
            )
        ]
    )
    async def add_denylisted_user(self, inter: GuildCommandInteraction, user: User):
        """/guild_config modify_mod_check add_blacklisted_user [user: User]
        Add a denylisted user to the mod check, which prevents this user from interacting as a mod with this bot, even if they meet all other requirements
        """  # noqa: E401

        data = await self.cache.get_guild_data(
            inter.guild_id,
            default=problems_module.GuildData.default(guild_id=inter.guild_id),
        )
        data.mods_check.denylisted_users.append(user.id)
        await self.cache.add_guild_data(data)
        await self.bot.audit_log.add_log_entry(
            log_entry="config:guild:users:denylist:add",
            secrecy=SecrecyLevel.MODERATOR,
            extra_info={
                "target_user_id": user.id,
                "created_at": disnake.utils.utcnow().isoformat(),
                "guild_id": inter.guild.id,
                "actor_user_id": inter.author.id,
            }
        )
        await inter.send(
            embed=SuccessEmbed("Successfully added a denylisted user to the list of denylisted users."),
            ephemeral=True,
        )

    @commands.slash_command(
        description="Remove a denylisted user from the list of denylisted users in the mod check",
        options=[
            Option(
                name="user",
                description="denylisted user to remove",
                type=disnake.OptionType.user,
                required=True
            )
        ]
    )
    async def remove_denylisted_user(self, inter: GuildCommandInteraction, user: User):
        """/guild_config modify_mod_check remove_denylisted_user [user: User]
        Attempt to remove a denylisted user from the list of denylisted users, and don't do anything if the user is not denyisted
        """
        data = await self.cache.get_guild_data(
            inter.guild_id, default=problems_module.GuildData.default(inter.guild.id)
        )
        if user.id in data.mods_check.denylisted_users:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:users:denylist:approved",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "target_user_id": user.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            data.mods_check.denylisted_users.remove(user.id)
            await self.cache.add_guild_data(data)
            await inter.send(embed=SuccessEmbed("Successfully removed the user's denylistness"), ephemeral=True)
            return
        else:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:users:denylist:rejected_user_not_on_denylist",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "target_user_id": user.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            await inter.send(
                embed=ErrorEmbed("The user is not denylisted, so I cannot undenylist the user from the mod check."),
                ephemeral=True,
            )
            return
    @guild_config.sub_command(
        description="Sync a check's permissions with a role",
        options = [
            disnake.Option(
                name="check_name",
                description="The name of the check to sync.",
                required=True,
                type=disnake.OptionType.string,
                choices=CHECKS
            ),
            disnake.Option(
                name="role",
                description="The role to sync.",
                required=True,
                type=disnake.OptionType.role,
            )
        ]
    )
    async def sync_required_permission(
        self, inter: GuildCommandInteraction, check_name: str, role: Role
    ):
        """/guild_config modify_mod_check sync_required_permission (check_name: str|mod_check|can_create_problems_check|can_create_quizzes_check) [role: Role]
        Sync the permissions needed of the given check with the role. This will be deprecated when Disnake supports permissions v2!

        """
        if check_name not in CHECKS:
            await self.bot.audit_log.add_log_entry(
                log_entry="config:guild:sync:rejected_unknown_check",
                secrecy=SecrecyLevel.MODERATOR,
                extra_info={
                    "check_name": check_name,
                    "role_id": role.id,
                    "created_at": disnake.utils.utcnow().isoformat(),
                    "guild_id": inter.guild.id,
                    "actor_user_id": inter.author.id,
                }
            )
            await inter.send(embed=ErrorEmbed(f"Unknown check name: {check_name}"), ephemeral=True)
            return
        await self.bot.audit_log.add_log_entry(
            log_entry="config:guild:sync:role",
            secrecy=SecrecyLevel.MODERATOR,
            extra_info={
                "check_name": check_name,
                "role_id": role.id,
                "created_at": disnake.utils.utcnow().isoformat(),
                "guild_id": inter.guild.id,
                "actor_user_id": inter.author.id,
            }
        )
        await self.sync_check(inter, check_name, role)
    @add_permission.autocomplete("permission")
    async def autocomplete_permission(self, _: disnake.ApplicationCommandInteraction, permission_str) -> list[str]:
        permission_str = permission_str.lower()

        prefix_matches = [
            permission
            for permission in VALID_PERMISSIONS
            if permission.startswith(permission_str)
        ]
        substring_matches = [
            permission
            for permission in VALID_PERMISSIONS
            if permission_str in permission and permission not in prefix_matches
        ]

        return (prefix_matches + substring_matches)[:25]

def setup(bot: TheDiscordMathProblemBot):
    bot.add_cog(GuildConfigCog(bot))
