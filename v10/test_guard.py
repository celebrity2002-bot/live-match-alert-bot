from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from datetime import datetime,timezone
from guard import Reader,validate
from health import metrics

class Checks(TestCase):
    def test_gap(self):
        row=dict(id=3,created_at='2026-12-23T12:00:00Z',conclusion='failure')
        self.assertEqual(metrics([row,row],datetime(2026,12,24,tzinfo=timezone.utc)),(1,1,0,720))
    def test_budget(self):
        with patch('guard.time.sleep'),patch('guard.urlopen',side_effect=TimeoutError) as get:
            read=Reader()
            for _ in range(5):
                with self.assertRaises(TimeoutError):
                    read('url',8)
            self.assertEqual(get.call_count,8)
    def test_no_retry(self):
        for code in (403,429):
            with patch('guard.urlopen',side_effect=HTTPError('url',code,'',{'Retry-After':'90'},None)) as get:
                with self.assertRaises(HTTPError):
                    Reader()('url',8)
                self.assertEqual(get.call_count,1)
    def test_score(self):
        team=dict(periods=[(1,12)],score=10)
        with self.assertRaises(ValueError):
            validate(dict(id='x',state='post',home=team,away=team))
