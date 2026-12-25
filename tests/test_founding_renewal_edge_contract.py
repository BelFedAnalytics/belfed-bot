"""Static regression contract for the Founding renewal reminder."""

from __future__ import annotations

import unittest
from pathlib import Path


SOURCE = (
    Path(__file__).resolve().parent.parent
    / "supabase"
    / "functions"
    / "telegram-founding-renewal-reminder"
    / "index.ts"
).read_text(encoding="utf-8")

MIGRATION = (
    Path(__file__).resolve().parent.parent
    / "supabase"
    / "migrations"
    / "20260825_founding_renewal_include_cancel_state.sql"
).read_text(encoding="utf-8")


class FoundingTributeAutoRenewContract(unittest.TestCase):
    def test_tribute_autorenew_requires_not_cancelled(self):
        self.assertIn('row.provider === "tribute"', SOURCE)
        self.assertIn("!row.cancel_at_period_end", SOURCE)

    def test_all_provider_rules_are_explicit(self):
        self.assertIn('row.provider === "yookassa"', SOURCE)
        self.assertIn('row.provider === "telegram_stars"', SOURCE)
        self.assertIn(
            "yookassaAuto || starsAuto || tributeAuto",
            SOURCE,
        )

    def test_active_tribute_copy_does_not_claim_saved_local_method(self):
        self.assertIn(
            "Подписка продлится автоматически в эту дату.",
            SOURCE,
        )
        self.assertNotIn(
            "Платёжный метод сохранён — списание 1050 ₽",
            SOURCE,
        )

    def test_version_is_v9(self):
        self.assertIn('version: "v9"', SOURCE)

    def test_autorenew_notice_states_actual_charge_and_period(self):
        # Tribute sells 1, 3, 6 and 12-month periods: the notice must not
        # promise a fixed monthly charge to a member who paid for a year.
        self.assertIn('.from("payments")', SOURCE)
        self.assertIn("period_months", SOURCE)
        self.assertNotIn("Founding-цена 1050 ₽/мес зафиксирована", SOURCE)
        self.assertNotIn("Один платёж 1050 ₽", SOURCE)
        self.assertNotIn("669⭐", SOURCE)

    def test_manual_notice_carries_period_note(self):
        self.assertIn("PERIOD_NOTE_RU +", SOURCE)
        self.assertIn("PERIOD_NOTE_EN +", SOURCE)

    def test_manual_notice_carries_discount_ladder(self):
        self.assertIn('DISCOUNT_NOTE_RU + "\\n" +', SOURCE)
        self.assertIn('DISCOUNT_NOTE_EN + "\\n" +', SOURCE)

    def test_no_long_dashes_in_source(self):
        self.assertNotIn("\u2014", SOURCE)
        self.assertNotIn("\u2013", SOURCE)

    def test_reminder_view_exposes_cancellation_state(self):
        self.assertIn("s.cancel_at_period_end", MIGRATION)


class FoundingReminderCallerCheckContract(unittest.TestCase):
    """The function must reject untrusted callers before it does any work."""

    def setUp(self):
        _, marker, self.handler = SOURCE.partition("Deno.serve(")
        self.assertTrue(marker, "request handler not found")

    def test_handler_returns_the_rejection_before_any_work(self):
        call = self.handler.find(
            "const callerRejection = await rejectUntrustedCaller(req);\n"
            "  if (callerRejection) return callerRejection;"
        )
        self.assertNotEqual(call, -1, "caller check is missing in the handler")
        first_await = self.handler.find("await ")
        self.assertEqual(
            first_await,
            self.handler.find("await rejectUntrustedCaller(req)"),
            "the caller check must be the first awaited call",
        )
        self.assertLess(call, self.handler.index("admin"))

    def test_untrusted_and_unverified_callers_are_refused(self):
        self.assertIn("status: unavailable ? 503 : 401", SOURCE)
        # An empty configured secret must never match an empty header.
        self.assertIn("if (!given || !expected ||", SOURCE)
        # The role claim alone is not proof: the project has to accept the token.
        self.assertIn("/auth/v1/admin/users?page=1&per_page=1", SOURCE)
        self.assertIn('if (verdict === "allowed") return null;', SOURCE)


if __name__ == "__main__":
    unittest.main()
