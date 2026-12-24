from unittest import TestCase
from unittest.mock import patch
from datetime import datetime
from monitor import update, recover, SPORTS, result
import json,io

def snap(feed,g,t):
    date='2026-12-20T1%d:00:00+00:00'%t
    return dict(created=date,feeds={feed:dict(received_utc=date,games=[g])})

def basketball():
    team=dict(score=35,periods=[[1,20],[2,15]])
    return dict(id='1',state='in',period='2Q',clock=None,missing_score=False,home=team,away=team)

class Trial(TestCase):
    def test_all(self):
        for name in SPORTS[1:]:
            b={}
            g=basketball()
            feed='livescore/'+name if name!='NBA' else 'basketball/nba'
            g['period']='2Q' if name!='NBA' else 2
            update(b,snap(feed,g,0))
            row=next(iter(b.values()))
            self.assertEqual(row['sport'],name)
            p=row['model']
            g.update(state='post')
            g['home']['periods']+=[[3,22],[4,24],[5,8]]
            g['home']['score']=89
            update(b,snap(feed,g,2))
            self.assertEqual(row['result'],92)
            self.assertEqual(row['model'],p)
    def test_no_future(self):
        g=basketball()
        g['home']['periods'].append([3,1])
        b={}
        update(b,snap('livescore/BSL',g,0))
        self.assertFalse(b)
    def test_no_prediction_after_end(self):
        g=basketball()
        g['state']='post'
        b={}
        update(b,snap('livescore/BSL',g,0))
        self.assertFalse(b)
    def test_prior_only(self):
        b={'a':dict(sport='BSL',model=70,result=80,settled='2026-12-20T09:00:00+00:00'),
           'b':dict(sport='BSL',model=70,result=90,settled='2026-12-20T12:00:00+00:00')}
        update(b,snap('livescore/BSL',basketball(),0))
        self.assertEqual(b['livescore/BSL/1']['trained'],1)
    def test_recover(self):
        b={}
        update(b,snap('livescore/BSL',basketball(),0))
        e={'Eid':'1','Eps':'FT'}
        for side in '12':
            e['T'+side]=[dict(Nm='Team')]
            e['Tr'+side]=80
            for i in '1234':
                e['Tr'+side+'Q'+i]=20
        data=dict(Stages=[dict(Cnm='Turkiye',Scd='bsl',Events=[e])])
        with patch('monitor.observe.urlopen',return_value=io.StringIO(json.dumps(data))):
            recover(b,datetime.fromisoformat('2026-12-20T12:00:00+00:00'))
        self.assertEqual(b['livescore/BSL/1']['result'],80)
    def test_goal_boundary(self):
        old=dict(sport='Futbol',minute=20,score=0)
        for goals,y in [(["35'"],1),(["36'"],0),(["19'"],None)]:
            self.assertEqual(result(dict(state='post',verified_count=True,goals=goals),old),y)
