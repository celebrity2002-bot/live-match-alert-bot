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


class ShadowChecks(unittest.TestCase):
    def sample(self, **changes):
        row = dict(date='2026-12-26 03:30', league='L', match='A - B', minute0='20',
                   pressure='30', sot='4', shots='10', result='won', goal_obs_min='35',
                   is_signal='1')
        return {**row, **changes}

    def test_boundaries(self):
        from observe import shadow_audit
        for changes, wins in [({}, 1), (dict(pressure='49', sot='3', shots='7'), 1),
                              (dict(pressure='50'), 0), (dict(pressure='29'), 0),
                              (dict(shots='11'), 0), (dict(sot='2', shots='4'), 0),
                              (dict(shots=''), 0), (dict(no_data='1'), 0)]:
            self.assertEqual(shadow_audit([self.sample(**changes)])['candidate']['wins'], wins)

    def test_first_unknown_and_cutoff(self):
        from observe import shadow_audit
        rows = [self.sample(), self.sample(minute0='19', date='2026-12-26 03:31')]
        for key in ('candidate', 'v6'):
            s = shadow_audit(rows)[key]
            self.assertEqual((s['unknown'], s['rate_pct']), (1, None))
            self.assertEqual(shadow_audit(rows + [self.sample(date='2026-12-26 02:59')])[key]['unknown'], 0)

    def test_repeat_fixture(self):
        from observe import shadow_audit
        rows = [self.sample(result='lost'), self.sample(date='2026-12-27 03:30', is_signal='0')]
        s = shadow_audit(rows)
        self.assertEqual((s['candidate']['rate_pct'], s['v6']['rate_pct']), (50, 0))
