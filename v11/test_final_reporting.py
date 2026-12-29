import json
import unittest
from unittest.mock import patch
from datetime import timedelta
from v11.final18 import START, END, advance, report


class TrialChecks(unittest.TestCase):
    def test_price_after_scan_start(self):
        at=START+timedelta(seconds=25)
        game=dict(soccer=False,at=at.isoformat(),start=(at+timedelta(minutes=11)).isoformat(),
                  teams=['H','A'],pick=1,price=2.0,kind='NBA total',
                  quotes={'NBA total':[216.5,[1.85,2.0]]})
        data={'v16':{'basketball/nba/9':game}}
        first=advance({},data,at+timedelta(seconds=5))
        self.assertEqual(first['rows']['B9']['line'],216.5)
        game['result']=1
        second=advance(first,data,at+timedelta(hours=1))
        self.assertNotIn('win',first['rows']['B9'])
        self.assertTrue(second['rows']['B9']['win'])
        self.assertEqual(advance({},data,at+timedelta(hours=1))['rows'],{})

    def test_frozen_report_and_gap(self):
        s=dict(closed=True,seen=END.isoformat(),gap=False,
               rows={str(i):dict(price=1.6,win=i<80) for i in range(100)})
        for gap in (False,True):
            s['gap']=gap
            with patch('pathlib.Path.read_text',return_value=json.dumps(dict(final18=s))):
                msg=report(END+timedelta(hours=8,minutes=17))
                self.assertEqual('Hedef gözlendi' in msg,not gap)
                self.assertFalse(report(END+timedelta(days=1)))
