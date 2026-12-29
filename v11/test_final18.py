import unittest
from v11.final18 import advance, START, END, timedelta

class FinalTest(unittest.TestCase):
    def test_trial(self):
        now=START+timedelta(minutes=2)
        t=dict(soccer=True,at=now.isoformat(),start=(now+timedelta(hours=1)).isoformat(),pick=0,price=1.6,teams=['A','B'])
        state={'v16':{'soccer/x/1':t,'soccer/x/2':dict(t,price=2.01)},'prematch15':{'soccer/y/1':t}}
        s=advance({},state,now)
        self.assertEqual(len(s['rows']),1)
        self.assertNotIn('win',s['rows']['F1'])
        t['result']=0
        s=advance(s,state,now+timedelta(minutes=90))
        self.assertTrue(s['rows']['F1']['win'])
        s=advance(s,state,END)
        self.assertTrue(s['closed'] and s['gap'])
        self.assertIs(advance(s,{},END+timedelta(days=1)),s)
        self.assertEqual(advance({},state,now)['rows'],{})
