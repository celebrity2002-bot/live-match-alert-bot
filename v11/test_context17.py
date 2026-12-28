from unittest import TestCase
from unittest.mock import patch
from v11.context17 import capture,stamp,extract,enrich,report
from v11.replay17 import fair,adjust


class Context(TestCase):
    def setUp(self):
        self.g=dict(start='2026-12-29T16:00:00Z',state='pre',scheduled=True,prices15=[2,3,4],
                    home={'name':'A'},away={'name':'B'})
        self.rows={}
        self.key='soccer/eng.1/12'
        self.prior={'soccer/eng.1/10':dict(day='2026-12-26',teams=['A','B'],seen='2026-12-27T13:00Z')}

    def record(self,time):
        capture(self.rows,self.key,self.g,stamp('2026-12-29T'+time+'Z'),self.prior)

    def test_freeze(self):
        self.record('12:00')
        self.g['prices15']=[2.1,3,3.6]
        self.record('15:01')
        self.g['prices15']=[2,3,4]
        self.record('15:30')
        r=self.rows[self.key]
        self.assertEqual(r['locked_price'][0],2.1)
        self.assertEqual(r['days'],[3,3])
        self.assertAlmostEqual(sum(r['adjusted']),1)
        self.g.update(state='post',final=True,home=dict(name='A',score=0),away=dict(name='B',score=1))
        self.record('18:00')
        self.assertIn('Brier',report(self.rows))

    def test_short_interval(self):
        self.record('15:25')
        self.record('15:48')
        self.record('15:56')
        self.assertNotIn('locked',self.rows[self.key])

    def test_reject_post(self):
        c=dict(date=self.g['start'],status=dict(type=dict(name='STATUS_FINAL')))
        with self.assertRaises(ValueError):
            extract(dict(header=dict(id=12,competitions=[c])),self.key,stamp(c['date']),stamp('2026-12-29T13:00Z'))

    def test_late_history(self):
        self.prior['soccer/eng.1/10']['seen']='2026-12-29T15:59Z'
        self.record('12:00')
        self.record('15:15')
        self.assertNotIn('adjusted',self.rows[self.key])

    def test_absent_not_zero(self):
        c=dict(date=self.g['start'],status=dict(type=dict(name='STATUS_SCHEDULED')),
               competitors=[dict(homeAway=s,team={'id':s}) for s in ('home','away')])
        data=dict(header=dict(id=12,competitions=[c]), injuries=[dict(team={'id':'home'},injuries=[])])
        f=extract(data,self.key,stamp(c['date']),stamp('2026-12-29T13:00Z'))['features']
        self.assertEqual(f[0]['out'],0)
        self.assertNotIn('out',f[1])

    @patch('v11.context17.urlopen',side_effect=TimeoutError())
    def test_budget(self,request):
        self.record('12:00')
        for _ in range(2):
            enrich(self.rows,[self.key],stamp('2026-12-29T12:00Z'))
        self.assertEqual(request.call_count,1)
