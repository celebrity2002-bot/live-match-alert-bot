from unittest import TestCase
from datetime import datetime,timezone,timedelta
from v11 import markets as m
from v11.replay16 import replay


class Markets(TestCase):
    def setUp(self):
        self.now=datetime(2026,12,29,12,tzinfo=timezone.utc)
        self.g=dict(id='x',start='2026-12-29T15:00Z',state='pre',scheduled=True,
                    markets16={'G2.5':[2.5,[1.9,1.9]]},home=dict(name='A'),away=dict(name='B'))
        self.feeds={'soccer/eng.1':dict(games=[self.g],received_utc=self.now.isoformat())}
        self.past={'soccer/eng.1/'+str(i):dict(teams=['A','B'],score=[3,3],
                 day=f'2026-12-{i:02}',seen=self.now.isoformat()) for i in range(1,6)}

    def step(self,old=None):
        self.feeds['soccer/eng.1']['received_utc']=self.now.isoformat()
        return m.advance(old or {},self.feeds,self.past,self.now)

    def test_freeze_and_result(self):
        self.assertFalse(self.step())
        self.now+=timedelta(minutes=10)
        book=self.step()
        t=book['soccer/eng.1/x']
        self.assertEqual(t['kind'],'G2.5')
        self.g['markets16']={}
        self.g.update(state='post',final=True,home=dict(name='A',score=3),away=dict(name='B',score=0))
        self.now+=timedelta(hours=6)
        self.assertFalse(self.step())
        self.step(book)
        self.assertEqual(t['outcomes']['BTTS'],1)
        self.assertEqual(t['result'],t['pick'])
        self.assertEqual(t['price'],1.9)
        self.assertEqual(t['outcomes']['X2'],1)

    def test_unpriced(self):
        self.g['markets16']={}
        self.now+=timedelta(minutes=5)
        t=self.step()['soccer/eng.1/x']
        self.assertNotIn('pick',t)
        self.assertIn('1X',t['probs'])

    def test_dates(self):
        g=dict(teams=['A','B'],score=[1,0],quotes={})
        day={f'L/{i}':g for i in range(8)}
        self.assertFalse(replay({self.now:day}))

    def test_bounds(self):
        for odds,group in [(1.59,None),(1.60,'main'),(2.49,'main'),(2.50,'side'),(3,'side'),(3.01,None)]:
            quotes={'G2.5':[2.5,[odds,1/(1.04-1/odds)]]}
            t=m.ticket(['A','B'],list(self.past.values()),True,quotes,'','')
            self.assertEqual('pick' in t,group=='main')
            self.assertEqual(bool(t['experiment']),group=='side')

    def test_nba(self):
        comp={'odds':[dict(provider={'name':'DraftKings'},pointSpread={
              'home':{'close':dict(line='-4.5',odds='-110')},
              'away':{'close':dict(line='+4.5',odds='-110')}})]}
        q=m.extra_prices(comp,False)
        self.assertEqual(q['NBA spread'][0],-4.5)
        q['NBA total']=[220.5,[1.9,1.9]]
        t=m.ticket(['A','B'],[dict(teams=['A','B'],score=[110,100])]*5,False,q,'','')
        m.settle(t,[112,109])
        self.assertEqual(t['outcomes'],{'NBA total':0,'NBA spread':1,'NBA ML':0})
        comp['odds'][0]['pointSpread']['home']['close']['line']='-4'
        self.assertFalse(m.extra_prices(comp,False))
