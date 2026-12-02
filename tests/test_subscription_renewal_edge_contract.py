"""Static regression contract for the renewal reminder edge function."""

from __future__ import annotations

import unittest
from pathlib import Path


SOURCE = (
    Path(__file__).resolve().parent.parent
    / "supabase"
    / "functions"
    / "subscription-renewal-reminder"
    / "index.ts"
).read_text(encoding="utf-8")


class TributeAutoRenewContract(unittest.TestCase):
    def test_candidate_query_loads_cancellation_state(self):
        self.assertIn("provider_subscription_id, cancel_at_period_end", SOURCE)

    def test_active_uncancelled_tribute_is_skipped(self):
        self.assertIn(
            's.provider === "tribute" && !s.cancel_at_period_end',
            SOURCE,
        )
        self.assertIn('skipped: "tribute_auto_renew"', SOURCE)

    def test_cancelled_tribute_is_not_blanket_skipped(self):
        self.assertNotIn('s.provider === "tribute")', SOURCE)

    def test_version_is_v15(self):
        self.assertIn('version: "v15"', SOURCE)

    def test_pay_link_messages_carry_period_note(self):
        # Tribute preselects the 12-month period on its checkout page.
        self.assertIn('discountNote(opts.lang) + "\\n" + periodNote(opts.lang)', SOURCE)
        self.assertIn("escapeHtml(periodNote(lang))", SOURCE)

    def test_expiry_messages_carry_discount_ladder(self):
        self.assertIn("escapeHtml(discountNote(lang))", SOURCE)
        for pct in ("10%", "15%", "25%"):
            self.assertIn(pct, SOURCE)


if __name__ == "__main__":
    unittest.main()
