import unittest
from datetime import datetime, timedelta, timezone

from app.auction_rules import (
    MAX_SNIPING_EXTENSIONS,
    SNIPING_EXTENSION,
    SNIPING_WINDOW,
    extend_auction_if_needed,
)


class AntiSnipingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)

    def test_extends_when_bid_arrives_inside_final_two_minutes(self):
        ends_at = self.now + timedelta(seconds=90)
        updated, used, extended = extend_auction_if_needed(ends_at, self.now, 0)
        self.assertTrue(extended)
        self.assertEqual(updated, ends_at + SNIPING_EXTENSION)
        self.assertEqual(used, 1)

    def test_does_not_extend_outside_sniping_window(self):
        ends_at = self.now + SNIPING_WINDOW + timedelta(seconds=1)
        updated, used, extended = extend_auction_if_needed(ends_at, self.now, 0)
        self.assertFalse(extended)
        self.assertEqual(updated, ends_at)
        self.assertEqual(used, 0)

    def test_extends_at_exact_window_boundary(self):
        ends_at = self.now + SNIPING_WINDOW
        updated, used, extended = extend_auction_if_needed(ends_at, self.now, 0)
        self.assertTrue(extended)
        self.assertEqual(updated, ends_at + SNIPING_EXTENSION)
        self.assertEqual(used, 1)

    def test_caps_extensions_to_five_per_auction(self):
        ends_at = self.now + timedelta(seconds=30)
        updated, used, extended = extend_auction_if_needed(
            ends_at, self.now, MAX_SNIPING_EXTENSIONS
        )
        self.assertFalse(extended)
        self.assertEqual(updated, ends_at)
        self.assertEqual(used, MAX_SNIPING_EXTENSIONS)

    def test_supports_sqlite_naive_timestamps(self):
        ends_at = (self.now + timedelta(seconds=90)).replace(tzinfo=None)
        updated, used, extended = extend_auction_if_needed(ends_at, self.now, 0)
        self.assertTrue(extended)
        self.assertEqual(updated, ends_at.replace(tzinfo=timezone.utc) + SNIPING_EXTENSION)
        self.assertEqual(used, 1)

    def test_rejects_negative_extension_counter(self):
        with self.assertRaises(ValueError):
            extend_auction_if_needed(self.now, self.now, -1)


if __name__ == "__main__":
    unittest.main()
