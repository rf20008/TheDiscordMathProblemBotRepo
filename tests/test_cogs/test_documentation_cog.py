# SPDX-License-Identifier: AGPL-3.0-or-later
import unittest
from unittest.mock import AsyncMock, Mock, mock_open, patch

import disnake
from disnake.ext import commands

from cogs.documentation_cog import HelpCog
from helpful_modules.custom_embeds import ErrorEmbed, SuccessEmbed
from helpful_modules.paginator_view import PaginatorView


class TestDocumentationCog(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = Mock()
        self.cog = HelpCog(self.bot)
        self.bot.application_commands = [self.cog.help]
        self.inter = Mock(spec=disnake.ApplicationCommandInteraction)
        self.inter.author = self.inter.user = Mock(id=123, send=AsyncMock())
        self.inter.send = AsyncMock()

    async def documentation(self, kind, name=None):
        await self.cog.documentation.callback(self.cog, self.inter, kind, name)
        self.inter.send.assert_awaited_once()
        return self.inter.send.await_args

    async def test_load_and_refresh_command_cache(self):
        await self.cog.cog_load()
        self.assertIn("help", self.cog.cached_command_dict["slash"])
        self.bot.application_commands = [self.cog.documentation]
        await self.cog.task_update_cached_command_dict()
        self.assertEqual(list(self.cog.cached_command_dict["slash"]), ["documentation"])

    async def test_help_looks_up_all_command_types(self):
        @commands.user_command(name="profile")
        async def profile(inter, user):
            """Show a user profile."""

        @commands.message_command(name="quote")
        async def quote(inter, message):
            """Quote a message."""

        self.bot.application_commands.extend([profile, quote])
        for kind, command in (
            ("slash", self.cog.help),
            ("user", profile),
            ("message", quote),
            ("msg", quote),
        ):
            with self.subTest(kind=kind):
                self.inter.send.reset_mock()
                await self.cog.help.callback(self.cog, self.inter, command.name, kind)
                self.inter.send.assert_awaited_once()
                embed = self.inter.send.await_args.kwargs["embed"]
                self.assertIsInstance(embed, SuccessEmbed)
                self.assertEqual(embed.description, command.callback.__doc__)
        self.inter.user.send.assert_not_awaited()

    async def test_help_rejects_invalid_input_without_sending_a_dm(self):
        for name, kind in (("", "slash"), ("help", "unknown")):
            with self.subTest(name=name, kind=kind):
                self.inter.send.reset_mock()
                await self.cog.help.callback(self.cog, self.inter, name, kind)
                self.inter.send.assert_awaited_once()
                self.assertIsInstance(
                    self.inter.send.await_args.kwargs["embed"], ErrorEmbed
                )
        self.inter.user.send.assert_not_awaited()

    async def test_unknown_command_sends_the_command_list_privately(self):
        await self.cog.help.callback(self.cog, self.inter, "missing", "slash")
        self.inter.user.send.assert_awaited_once()
        listing = self.inter.user.send.await_args.kwargs["embed"].description
        self.assertIn(self.cog.help.description, listing)
        self.inter.send.assert_awaited_once()
        self.assertNotIn(self.cog.help.description, self.inter.send.await_args.args[0])

    async def test_closed_dms_show_the_list_only_to_the_requester(self):
        self.inter.user.send.side_effect = disnake.Forbidden(
            Mock(status=403, reason="Forbidden"), "DM blocked"
        )
        await self.cog.help.callback(self.cog, self.inter, "missing", "slash")
        self.inter.user.send.assert_awaited_once()
        self.inter.send.assert_awaited_once()
        response = self.inter.send.await_args.kwargs
        self.assertTrue(response["ephemeral"])
        self.assertIsInstance(response["embed"], ErrorEmbed)
        self.assertIn(self.cog.help.description, response["embed"].description)

    async def test_documentation_requires_a_lookup_target(self):
        for kind in ("command_help", "function_help"):
            with self.subTest(kind=kind):
                self.inter.send.reset_mock()
                response = await self.documentation(kind)
                self.assertIsInstance(response.kwargs["embed"], ErrorEmbed)
        self.bot.get_slash_command.assert_not_called()

    async def test_command_help_returns_the_docstring(self):
        self.bot.get_slash_command.return_value = self.cog.help
        response = await self.documentation("command_help", "help")
        self.bot.get_slash_command.assert_called_once_with("help")
        self.assertEqual(
            response.kwargs["embed"].description, self.cog.help.callback.__doc__
        )

    async def test_command_help_for_unknown_command(self):
        self.bot.get_slash_command.return_value = None
        response = await self.documentation("command_help", "missing")
        self.assertIsInstance(response.kwargs["embed"], ErrorEmbed)

    async def test_command_help_for_undocumented_command(self):
        self.bot.get_slash_command.return_value.callback.__doc__ = None
        response = await self.documentation("command_help", "undocumented")
        self.assertIn("does not have documentation", response.args[0])

    async def test_function_help_reads_the_matching_section(self):
        docs = """[{"file_name": "docs/misc-non-commands-documentation.md",
                    "contents": [{"title": "first", "contents": "Other text"},
                                 {"title": "enable", "contents": "Enable saving."}]}]"""
        with patch("builtins.open", mock_open(read_data=docs)):
            response = await self.documentation("function_help", "enable")
        self.assertEqual(response.args, ("Enable saving.",))

    async def test_function_help_does_not_send_a_blank_message(self):
        docs = """[{"file_name": "docs/misc-non-commands-documentation.md",
                    "contents": [{"title": "user_error", "contents": "  "}]}]"""
        with patch("builtins.open", mock_open(read_data=docs)):
            response = await self.documentation("function_help", "user_error")
        self.assertIsInstance(response.kwargs["embed"], ErrorEmbed)

    async def test_function_help_for_missing_file_or_section(self):
        for data, message in (
            ("[]", "file was not found"),
            (
                '[{"file_name":"docs/misc-non-commands-documentation.md","contents":[]}]',
                "Documentation not found",
            ),
        ):
            with self.subTest(data=data), patch(
                "builtins.open", mock_open(read_data=data)
            ):
                self.inter.send.reset_mock()
                response = await self.documentation("function_help", "missing")
                self.assertIsInstance(response.kwargs["embed"], ErrorEmbed)
                self.assertIn(message, response.kwargs["embed"].description)

    async def test_documentation_link_is_private(self):
        response = await self.documentation("documentation_link")
        self.assertTrue(response.kwargs["ephemeral"])
        self.assertIn("/tree/beta/docs", response.kwargs["embed"].description)

    async def test_policy_documents_display_the_first_page_and_navigation(self):
        text = "Sample policy text.\n\nNext paragraph.\n" * 100
        for kind, filename in (
            ("privacy_policy", "PRIVACY_POLICY.md"),
            ("terms_of_service", "TERMS_AND_CONDITIONS.md"),
        ):
            with self.subTest(kind=kind), patch(
                "builtins.open", mock_open(read_data=text)
            ) as file:
                self.inter.send.reset_mock()
                response = await self.documentation(kind)
                file.assert_called_once_with(filename)
                view = response.kwargs["view"]
                self.assertIsInstance(view, PaginatorView)
                self.assertEqual(view.user_id, self.inter.author.id)
                self.assertGreater(len(view.pages), 1)
                self.assertEqual("".join(view.pages), text)
                self.assertEqual(response.kwargs["embed"].description, view.pages[0])
