from datetime import datetime,timezone,timedelta
from unittest import TestCase
from v11.prematch import advance, choose, lock_groups, prices, stats, report
from v11.replay15 import replay

class Prematch(TestCase):
    def setUp(self):
        self.now=datetime(2026,12,28,12,tzinfo=timezone.utc)
        self.feed='soccer/eng.1'
        self.g=dict(id='1',home=dict(name='A'),away=dict(name='B'),start='2026-12-28T15:00Z',
                    state='pre',scheduled=True,prices15=[1.8,3.6,4.4])
        self.archive={self.feed+'/'+str(i):dict(teams=['A','B'],day='2026-12-0'+str(i),
                    score=[1,2],seen='2026-12-27T10:00:00Z') for i in range(2,5)}

    def run_step(self,book):
        return advance(book,{self.feed:dict(games=[self.g],received_utc=self.now.isoformat())},
                       self.archive,self.now)

    def test_quote(self):
        o=dict(provider=dict(name='DraftKings'),moneyline=dict(home={'close':{'odds':'-200'}},
            away={'close':{'odds':'+250'}}))
        self.assertEqual(prices({'odds':[o]},False),[1.5,3.5])
        self.assertIsNone(prices({'odds':[o]},True))

    def test_threshold(self):
        self.assertNotIn('pick',choose([.95,.05],[1.59,2.50]))
        self.assertEqual(choose([.95,.05],[1.60,2.50])['pick'],0)
        self.assertNotIn('pick',choose([.5,.5],[1.9,1.9]))

    def test_history_cutoff(self):
        self.archive[self.feed+'/2']['seen']='2026-12-28T12:01:00Z'
        self.assertFalse(self.run_step({}))

    def test_lock(self):
        book=self.run_step({})
        t=book[self.feed+'/1']
        self.g['prices15']=[1.5,4.,7.]
        self.run_step(book)
        self.assertEqual(t['odds'][0],1.8)
        self.g.update(state='post',scheduled=False,final=True,home=dict(name='A',score=2),away=dict(name='B',score=1))
        self.now+=timedelta(hours=6)
        self.assertFalse(self.run_step({}))
        self.assertEqual(self.run_step(book)[self.feed+'/1']['result'],0)

    def test_postponed(self):
        book=self.run_step({})
        self.g['start']='2026-12-30T15:00Z'
        self.assertTrue(self.run_step(book)[self.feed+'/1']['void'])

    def test_grouping(self):
        rows={str(i):dict(at=self.now.isoformat(),start='2026-12-28T14:00:00+00:00',
              pick=0,price=2.,soccer=True,groups={},underdog=True) for i in range(3)}
        lock_groups(rows,self.now)
        for t in rows.values():
            t['result']=0
        self.assertEqual(stats(rows)['3 maç'],(1,1,1,7))
        self.assertEqual(stats(rows)['2 maç'],(1,1,1,3))
        self.assertEqual(stats(rows)['1 maç'],(3,3,3,3))

    def test_same_day(self):
        items={self.now:{'X/'+str(i):dict(teams=['A','B'],score=[1,2],odds=[1.7,4,5]) for i in range(6)}}
        self.assertEqual(replay(items),{})
