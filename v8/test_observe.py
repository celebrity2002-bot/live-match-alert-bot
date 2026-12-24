import unittest
from observe import parse,audit,now

class Checks(unittest.TestCase):
    def setUp(self):
        self.comp={'competitors':[dict(team={'displayName':s},homeAway=s,score='0') for s in ('home','away')]}
        self.event=dict(id='1',date='2026-12-01',status={'type':{'state':'in'}},competitions=[self.comp])

    def test_missing(self):
        del self.comp['competitors'][0]['score']
        g=parse(self.event,'soccer/tur.1')
        self.assertTrue(g['missing_score'])
        self.assertFalse(g['verified_count'])

    def test_stoppage(self):
        self.comp['competitors'][0]['score']='1'
        self.comp['details']=[dict(scoringPlay=True,clock={'displayValue':'45+2'}),dict(scoringPlay=True,shootout=True)]
        g=parse(self.event,'soccer/tur.1')
        self.assertTrue(g['verified_count'])
        self.assertEqual(g['goals'],['45+2'])

    def test_pregame(self):
        self.event['status']['type']['state']='pre'
        self.assertIsNone(parse(self.event,'basketball/nba')['home']['score'])

    def test_window(self):
        end=now().replace(second=30)
        rows=[dict(date=end.strftime('%Y-%m-%d %H:%M'),minute0='20',is_signal='1',result='won',goal_obs_min=m,xg='') for m in ('35','36')]
        result=audit(rows,1,end)
        self.assertEqual((result['wins'],result['unknown']),(1,1))
