from unittest import TestCase
from datetime import datetime
from v11.simulation import advance, replay, summary

class TestSimulation(TestCase):
    def setUp(self):
        self.at='2026-12-28T12:00:00+00:00'
        self.end='2026-12-28T14:00:00+00:00'
        self.row=dict(at=self.at,model=.52,sport='Futbol',minute=22)
        self.snap=dict(feeds={'feed':dict(received_utc=self.at,games=[dict(id='1',state='in')])})

    def step(self,old=None):
        return advance(old or {},{'feed/1':self.row},self.snap,datetime.fromisoformat(self.end))

    def test_chronology(self):
        rows=[(1,None,100,90),(2,None,100,200),(3,None,100,100)]
        self.assertEqual(replay(rows[::-1],1,False),[(8,0)])
        self.assertEqual(replay([(1,0,None,0),(3,0,None,1)],1,True),[(1,1)])

    def test_freeze(self):
        opened=self.step()
        self.assertIn('ROI —',str(summary(opened)))
        self.row.update(result=1,settled=self.end,model=.1)
        settled=self.step(opened)
        self.assertEqual(settled['feed/1']['profit'],1)
        self.assertEqual(settled['feed/1']['forecast'],.52)
        self.row['result']=0
        self.assertEqual(self.step(settled),settled)
        self.assertEqual(self.step(),{})

    def test_time_and_threshold(self):
        self.row['at']=self.end
        self.assertEqual(self.step(),{})
        self.row.update(at=self.at,form12={'prediction':.49})
        self.assertEqual(self.step(),{})

    def test_verified_only(self):
        self.row.update(sport='NBA',trial=dict(at=self.at,first=110,pred=105))
        opened=self.step()
        self.row.update(result=109,settled=self.end)
        self.assertNotIn('profit',self.step(opened)['feed/1'])
        self.row['trial']['verified']=True
        self.assertEqual(self.step(opened)['feed/1']['profit'],.9)
        self.row['result']=112
        self.assertEqual(self.step(opened)['feed/1']['profit'],-1)
