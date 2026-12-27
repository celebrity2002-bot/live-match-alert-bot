from unittest import TestCase
from unittest.mock import patch
from v11 import form
from datetime import datetime,timezone
import json

class Form(TestCase):
    def setUp(self):
        self.now=datetime(2026,12,29,18,tzinfo=timezone.utc)
        self.game=dict(start='2026-12-29T17:00:00Z',state='in',id='1')
        self.row=dict(at=self.now.isoformat(),teams=['A','B'],sport='Futbol',minute=15,model=.4)
        self.cache={'soccer/tur.1/'+str(i):dict(teams=['A','B'],score=[1,2],times=[20,55,75],
                    day=f'2026-12-{i:02d}',seen='2026-12-28T00:00:00+00:00') for i in range(1,15)}

    def predict(self):
        return form.forecast(self.cache,'soccer/tur.1/1',self.game,self.row,self.now)

    def test_cap(self):
        f=self.predict()
        self.assertEqual(f['profiles'][0]['n'],10)
        self.assertEqual(f['profiles'][1]['hits'],10)
        self.assertTrue(0<f['prediction']<1)

    def test_no_future(self):
        for v in self.cache.values():
            v['seen']=self.now.isoformat()
        self.assertIsNone(self.predict())
        for v in self.cache.values():
            v.update(seen='2026-12-28T01:00:00+00:00',day='2026-12-29')
        self.assertIsNone(self.predict())

    def test_no_self(self):
        self.cache=dict(list(self.cache.items())[:3])
        self.assertIsNone(self.predict())

    def test_regulation(self):
        team=dict(name='A',periods=[(1,20),(2,22),(3,21),(4,19),(5,15)])
        g=dict(id=2,state='post',home=team,away=dict(team,name='B'))
        cache={}
        form.archive(cache,'basketball/nba',g,self.now.date(),self.now)
        self.assertEqual(cache['basketball/nba/2']['score'],[40,40])
        self.assertEqual(cache['basketball/nba/2']['quarters'],[40,44,42,38])

    @patch('v11.form.refresh',return_value='ok')
    def test_freeze_and_pair(self,_):
        book={'soccer/tur.1/1':self.row}
        snap=dict(feeds={'soccer/tur.1':dict(games=[self.game],received_utc=self.row['at'])})
        state,_=form.advance({'games':self.cache},book,snap,self.now)
        f=json.dumps(self.row['form12'])
        self.row.update(model=.9,result=1)
        _,report=form.advance({},book,snap,self.now)
        self.assertEqual(f,json.dumps(self.row['form12']))
        self.assertIn('sonuç 1',report)
        self.assertIn('0.3600',report)
