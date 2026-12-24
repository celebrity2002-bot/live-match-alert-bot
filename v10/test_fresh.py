from datetime import datetime, timezone
from unittest import TestCase
from fresh import age_minutes, due

class Fresh(TestCase):
    def test_missing(self):
        self.assertTrue(due(age_minutes({},datetime.now(timezone.utc))))

    def test_utc(self):
        now=datetime.fromisoformat('2026-12-24T13:00:00+03:00')
        age=age_minutes({'v6':{'last_scan_utc':'2026-12-24T09:51:00+00:00'}},now)
        self.assertEqual(age,9)
        self.assertFalse(due(age))
        self.assertTrue(due(10))

    def test_future(self):
        with self.assertRaises(ValueError):
            age_minutes({'v6':{'last_scan_utc':'2099-01-01T00:00:00+00:00'}},datetime.now(timezone.utc))
