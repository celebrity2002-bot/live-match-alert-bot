import unittest
from track import update

class Trial(unittest.TestCase):
    def setUp(self):
        self.g=dict(id='x',state='in',clock="20'",verified_count=True,goals=[],missing_score=False)
        self.book={}
    def tick(self,t,feed='soccer/tur.1'):
        update(self.book,dict(feeds={feed:dict(received_utc=str(t),games=[self.g])}))
        return next(iter(self.book.values()),{})
    def test_lock(self):
        self.tick(1)
        self.g['clock']="25'"
        self.assertEqual(self.tick(2)['minute'],20)
        self.g.update(state='post',goals=["35'"])
        self.assertEqual(self.tick(3)['result'],1)
    def test_late(self):
        self.tick(1)
        self.g.update(state='post',goals=["36'"])
        self.assertEqual(self.tick(2)['result'],0)
    def test_correction(self):
        self.tick(1)
        self.g.update(state='post',goals=["15'"])
        self.assertNotIn('result',self.tick(2))
    def test_no_backfill(self):
        self.g.update(state='post')
        self.assertFalse(self.tick(1))
    def test_nba(self):
        team=dict(score=50,periods=[[1,25],[2,25]])
        self.g.update(home=team,away=team,period=2,clock='0:00')
        self.tick(1,'basketball/nba')
        self.g.update(state='post')
        team['periods'] += [[3,24],[4,23],[5,10]]
        self.assertEqual(self.tick(2,'basketball/nba')['result'],94)
