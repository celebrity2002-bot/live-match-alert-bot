import unittest
from v11 import trials as t
from v11.monitor import update


def sample(m, **changes):
    r = dict(date='2026-12-27 01:00', match='A-B', league='L', minute0=m, pressure=35,
             score0='0-0', shots=6, sot=3, corners=2, result='won', goal_obs_min=m+15)
    return dict(r, **changes)


class Tests(unittest.TestCase):
    def test_first_only(self):
        lines = t.football([sample(10),sample(20,sot=4,shots=7)])
        self.assertIn('B · 0/0', lines[4])
        self.assertIn('A · 1/1', lines[3])

    def test_change(self):
        rows = [sample(10, pressure=20, sot=1,shots=4,corners=1),sample(20)]
        report = '\n'.join(t.football(rows))
        for k in 'ABCE':
            self.assertIn(k+' · 1/1',report)
        for r in rows:
            r.update(score0='0-1',pressure_side='H')
        self.assertIn('D · 1/1','\n'.join(t.football(rows)))
        rows[1]['score0']='1-1'
        self.assertIn('B · 0/0','\n'.join(t.football(rows)))

    def test_cutoff_and_late(self):
        r = t.football([sample(10,date='2026-12-25 01:00'),sample(20,goal_obs_min=36),
                        sample(30,match='C-D',result='lost')])
        self.assertIn('A · 0/1 (0.0%) · belirsiz 1',r[3])
        self.assertIn('eğitim 1 · test 1',r[-1])

    def test_gap(self):
        for m in (14,26):
            self.assertIn('B · 0/0', t.football([sample(10,sot=1),sample(m)])[4])

    def test_basket(self):
        game=dict(state='in',missing_score=False,id=1,period=2,clock='4:00',
                  home=dict(periods=[(1,25),(2,30)],score=55),
                  away=dict(periods=[(1,25),(2,20)],score=45))
        book={}
        def run(h):
            at=f'2026-12-27T0{h}:00:00+00:00'
            update(book,dict(created=at,feeds={'basketball/nba':dict(received_utc=at,games=[game])}))
            return book['basketball/nba/1']
        self.assertNotIn('trial',run(1))
        game['clock']='0:00'
        self.assertEqual(run(2)['trial']['pred'],99)
        game['state']='post'
        for s in ('home','away'):
            game[s]['periods'] += [(3,20),(4,22),(5,10)]
        row=run(3)
        self.assertEqual(row['result'],84)
        self.assertTrue(row['trial']['verified'])
        game['home']['periods'][0]=(1,20)
        t.validate_half(game,row)
        self.assertFalse(row['trial']['verified'])
