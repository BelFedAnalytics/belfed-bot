"""Free private text outside any flow is filed as a support message.

Network is mocked: we check routing order (existing flows still win), the
feedback_messages row, the admin "New feedback #N" DM and the user ack.
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "0:test")
os.environ.setdefault("SUPABASE_URL", "https://example.invalid")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test")
os.environ.setdefault("TELEGRAM_TRADING_CHANNEL_ID", "-1000000000000")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot  # noqa: E402

USER_ID = 555001
PROFILE = {"id": "p-1", "subscription_status": "expired",
           "subscription_expires_at": "2026-11-01T00:00:00+00:00", "lang": "ru"}


def make_update(text: str, user_id: int = USER_ID, chat_type: str = "private"):
    message = SimpleNamespace(text=text, reply_text=mock.AsyncMock())
    user = SimpleNamespace(id=user_id, username="tester", first_name="Test",
                           language_code="ru")
    return SimpleNamespace(
        message=message,
        effective_message=message,
        effective_user=user,
        effective_chat=SimpleNamespace(type=chat_type),
    )


def make_context(user_data: dict | None = None):
    return SimpleNamespace(user_data=user_data if user_data is not None else {},
                           bot=SimpleNamespace(send_message=mock.AsyncMock()))


class FreeTextBase(unittest.TestCase):
    def setUp(self):
        patches = {
            "positions.maybe_handle_text": mock.AsyncMock(return_value=False),
            "surveys.maybe_handle_text": mock.AsyncMock(return_value=False),
            "get_profile_by_telegram": mock.AsyncMock(return_value=PROFILE),
            "get_user_lang": mock.AsyncMock(return_value="ru"),
            "feedback_used_24h": mock.AsyncMock(return_value=0),
            "insert_feedback": mock.AsyncMock(return_value=42),
        }
        self.mocks = {}
        for target, m in patches.items():
            mod, _, attr = target.rpartition(".")
            obj = getattr(bot, mod) if mod else bot
            p = mock.patch.object(obj, attr, m)
            self.mocks[attr if not mod else target] = p.start()
            self.addCleanup(p.stop)

    def run_text(self, update, context):
        asyncio.run(bot.on_text_message(update, context))


class FreeTextIsFiled(FreeTextBase):
    def test_free_text_creates_feedback_row_and_notifies_admin(self):
        upd, ctx = make_update("Не приходит ссылка в канал"), make_context()
        self.run_text(upd, ctx)

        self.mocks["insert_feedback"].assert_awaited_once_with(
            profile_id="p-1", telegram_id=USER_ID, username="tester",
            first_name="Test", lang="ru", body="Не приходит ссылка в канал",
        )
        ctx.bot.send_message.assert_awaited()
        admin_text = ctx.bot.send_message.await_args.kwargs["text"]
        self.assertTrue(admin_text.startswith("💬 New feedback #42"))
        self.assertIn("Reply with: /reply 42 <text>", admin_text)
        self.assertIn("Не приходит ссылка в канал", admin_text)
        upd.message.reply_text.assert_awaited_once_with(bot.FREE_TEXT_ACK_RU)

    def test_english_ack(self):
        self.mocks["get_user_lang"].return_value = "en"
        upd, ctx = make_update("hello"), make_context()
        self.run_text(upd, ctx)
        upd.message.reply_text.assert_awaited_once_with(bot.FREE_TEXT_ACK_EN)

    def test_daily_limit_blocks_filing(self):
        self.mocks["feedback_used_24h"].return_value = bot.FEEDBACK_DAILY_LIMIT
        upd, ctx = make_update("spam"), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()
        ctx.bot.send_message.assert_not_awaited()

    def test_admin_free_text_keeps_old_hint(self):
        admin_id = next(iter(bot.ADMIN_TELEGRAM_IDS))
        upd, ctx = make_update("note to self", user_id=admin_id), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()
        upd.message.reply_text.assert_awaited_once_with(bot.T("ru", "freetext_fallback"))

    def test_group_messages_ignored(self):
        upd, ctx = make_update("hi all", chat_type="supergroup"), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()
        upd.message.reply_text.assert_not_awaited()

    def test_too_long_message_rejected(self):
        upd, ctx = make_update("x" * (bot.FEEDBACK_MAX_LEN + 1)), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()


class ExistingFlowsStillWin(FreeTextBase):
    def test_support_flow_keeps_quota_ack(self):
        upd = make_update("help please")
        ctx = make_context({"awaiting_feedback": {"lang": "ru"}})
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_awaited_once()
        self.assertNotIn("awaiting_feedback", ctx.user_data)
        ack = upd.message.reply_text.await_args.args[0]
        self.assertIn("Лимит: 1/", ack)

    def test_positions_wizard_consumes_text(self):
        self.mocks["positions.maybe_handle_text"].return_value = True
        upd, ctx = make_update("123.45"), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()

    def test_survey_open_answer_consumes_text(self):
        self.mocks["surveys.maybe_handle_text"].return_value = True
        upd, ctx = make_update("мне нравится"), make_context()
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()

    def test_chart_request_consumes_text(self):
        upd = make_update("AAPL")
        ctx = make_context({"awaiting_chart_request_ticker": {"lang": "ru", "asset_class": "stocks"}})
        with mock.patch.object(bot, "_submit_chart_request", mock.AsyncMock()) as sub:
            self.run_text(upd, ctx)
        sub.assert_awaited_once()
        self.mocks["insert_feedback"].assert_not_awaited()

    def test_payment_email_flow_consumes_text(self):
        upd = make_update("not-an-email")
        ctx = make_context({"awaiting_email_for_payment": {"lang": "ru", "profile_id": "p-1"}})
        self.run_text(upd, ctx)
        upd.message.reply_text.assert_awaited_once_with(bot.T("ru", "email_invalid"))
        self.mocks["insert_feedback"].assert_not_awaited()

    def test_link_email_flow_consumes_text(self):
        upd = make_update("not-an-email")
        ctx = make_context({"awaiting_email_for_link": {"lang": "ru"}})
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()

    def test_founding_email_flow_consumes_text(self):
        upd = make_update("not-an-email")
        ctx = make_context({"awaiting_email_for_founding": {"lang": "ru"}})
        self.run_text(upd, ctx)
        self.mocks["insert_feedback"].assert_not_awaited()


class EndingNoticesCarryDiscount(unittest.TestCase):
    def test_bot_texts(self):
        for lang, note in (("ru", bot.DISCOUNT_NOTE_RU), ("en", bot.DISCOUNT_NOTE_EN)):
            for key in ("trial_claim_used", "status_none"):
                self.assertIn(note, bot.T(lang, key), f"{lang}/{key}")
        self.assertIn("10%", bot.DISCOUNT_NOTE_RU)
        self.assertIn("25%", bot.DISCOUNT_NOTE_EN)
        for s in (bot.DISCOUNT_NOTE_RU, bot.DISCOUNT_NOTE_EN, bot.FREE_TEXT_ACK_RU, bot.FREE_TEXT_ACK_EN):
            self.assertNotIn("\u2014", s)


if __name__ == "__main__":
    unittest.main()
