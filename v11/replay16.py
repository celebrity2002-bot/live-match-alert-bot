"""Usage: python3 -m v11.replay16 DIR (DIR contains 2324-E0.csv etc.)."""
from collections import defaultdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
import csv
import sys
from v11 import markets as m
from v11 import replay15


def load(files):
    days=defaultdict(dict)
    for f in files:
        with open(f,encoding='utf-8-sig',newline='') as stream:
            for r in csv.DictReader(stream):
                if not r.get('Date') or not r.get('FTHG') or not r.get('FTAG'):
                    continue
                day=datetime.strptime(r['Date'],'%d/%m/%Y').replace(tzinfo=timezone.utc)
                teams=[r['HomeTeam'],r['AwayTeam']]
                key='/'.join([r['Div'],str(day.date()),*teams])
                quotes={}
                for name,cols,line in [('1X2','HDA',None),('G2.5',('>2.5','<2.5'),2.5)]:
                    try:
                        quotes[name]=[line,[float(r['B365'+k]) for k in cols]]
                    except (KeyError,ValueError,TypeError):
                        continue
                days[day][key]=dict(teams=teams,quotes=quotes,score=[int(r['FTHG']),int(r['FTAG'])])
    return days


def replay(days):
    past=defaultdict(list)
    rows={}
    for day,games in sorted(days.items()):
        batch={}
        for k,g in sorted(games.items()):
            prior=[p for p in past[k.split('/')[0]] if day-p['date']<=timedelta(days=120)]
            t=m.ticket(g['teams'],prior,True,g['quotes'],day.isoformat(),(day+timedelta(hours=12)).isoformat())
            if t:
                batch[k]=t
        m.pm.lock_groups(batch,day)
        for k,t in batch.items():
            m.settle(t,games[k]['score'])
        rows.update(batch)
        for k,g in sorted(games.items()):
            past[k.split('/')[0]].insert(0,dict(g,date=day))
    return rows


if __name__=='__main__':
    for season in ('2324','2425','2526'):
        files=sorted(Path(sys.argv[1]).glob(season+'-*.csv'))
        if len(files)!=6:
            raise ValueError('Expected six leagues for '+season)
        data=load(files)
        rows=replay(data)
        print(season,sum(map(len,data.values())),m.report(rows))
        v15=replay15.replay(replay15.load(files))
        for league in ['E0','T1','I1','SP1','F1','D1']:
            def league_stats(s):
                return m.pm.returns([[t] for k,t in s.items() if k.startswith(league+'/') and 'pick' in t])
            a,b=league_stats(v15),league_stats(rows)
            print(f"{league} V15 {a[2]}/{a[1]} {a[3]:+.2f} V16 {b[2]}/{b[1]} {b[3]:+.2f}")
