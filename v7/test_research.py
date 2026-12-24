import unittest
from research import halves, label


class Tests(unittest.TestCase):
    def test_window(self):
        for minute,expected in [(25,1),(26,None),(10,None)]:
            self.assertEqual(label(dict(result='won',minute0='10',goal_obs_min=str(minute))),expected)

    def test_unresolved(self):
        self.assertIsNone(label(dict(result='unknown')))
        self.assertEqual(label(dict(result='lost')),0)

    def test_regulation(self):
        team = dict(linescores=[dict(period=i,value=i) for i in range(1,6)])
        event = dict(status=dict(type=dict(completed=True)),competitions=[dict(competitors=[team,team])])
        self.assertEqual(halves(event),(6,14))
        team['linescores'].pop(2)
        self.assertIsNone(halves(event))

    def test_live(self):
        self.assertIsNone(halves(dict(status=dict(type=dict(completed=False)))))
