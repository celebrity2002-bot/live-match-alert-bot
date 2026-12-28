"""python3 -m v11.replay15 FILE.csv ... (Football-Data, one season, B365 H/D/A).
Same date prices may not have been simultaneously available: grouped ROI is illustrative.
"""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import csv
import sys
from v11.prematch import audit,estimate,choose,report,lock_groups,settle


def load(files):
    days=defaultdict(dict)
    for path in files:
        with open(path, encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                if not r.get('Date') or not r['FTHG'] or not r['FTAG']:
                    continue
                day=datetime.strptime(r['Date'],'%d/%m/%Y').replace(tzinfo=timezone.utc)
                teams=[r['HomeTeam'],r['AwayTeam']]
                key='/'.join([r['Div'],day.date().isoformat(),*teams])
                try:
                    odds=[float(r['B365'+x]) for x in 'HDA']
                except (ValueError,KeyError):
                    odds=None
                days[day][key]=dict(teams=teams,score=[int(r['FTHG']),int(r['FTAG'])],odds=odds)
    return days


def replay(days):
    history=defaultdict(list)
    result={}
    for day, games in sorted(days.items()):
        batch={}
        for key,g in sorted(games.items()):
            prior=history[key.split('/')[0]]
            pred=estimate(g['teams'],prior,True)
            if not pred:
                continue
            probs,counts=pred
            info=choose(probs,g['odds'])
            if info:
                batch[key]=dict(at=day.isoformat(),start=(day+timedelta(hours=12)).isoformat(),
                                soccer=True,groups={},counts=counts,probs=probs,odds=g['odds'],**info)
        lock_groups(batch,day)
        for key,t in batch.items():
            settle(t,games[key]['score'])
        result.update(batch)
        for key,g in sorted(games.items()):
            history[key.split('/')[0]].insert(0,g)
    return result


if __name__=='__main__':
    days=load(sys.argv[1:])
    rows=replay(days)
    print('Football-Data Bet365, retrospektif, aynı gün varsayımı',sum(map(len,days.values())))
    print(report(rows).split('\n',1)[1])
    print(audit(rows))
