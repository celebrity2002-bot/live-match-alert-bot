"""Dated 1X2 comparison. Fit only on 2324. No prices imputed."""
from datetime import datetime
from statistics import mean
from pathlib import Path
from math import isfinite, exp
import csv
import sys


def fair(odds):
    if not all(isfinite(o) and o>1 for o in odds):
        raise ValueError('odds')
    s=sum(1/o for o in odds)
    if not .99<=s<=1.2:
        raise ValueError('incomplete market')
    return [1/o/s for o in odds]


def adjust(first,last,gaps,r,m):
    # Tilt by capped league rest disparity and by the margin-free price change.
    difference=min(gaps[0],7)-min(gaps[1],7)
    weights=[p*exp(r*difference*sign + m*(p-q)) for p,q,sign in zip(last,first,(1,0,-1))]
    return [w/sum(weights) for w in weights]


def brier(p,y):
    return sum((v-(i==y))**2 for i,v in enumerate(p))


def sample(folder,season):
    files=sorted(Path(folder).glob(season+'-*.csv'))
    if len(files)!=6:
        raise ValueError(season)
    for f in files:
        with open(f,encoding='utf-8-sig',newline='') as stream:
            rows=[(datetime.strptime(x['Date'],'%d/%m/%Y').date(),x) for x in csv.DictReader(stream)
                  if x.get('Date') and x.get('FTR') in ('H','D','A')]
        prior={}
        for day,x in sorted(rows,key=lambda pair:pair[0]):
            teams=x['HomeTeam'],x['AwayTeam']
            gaps=[(day-prior.get(team,day)).days for team in teams]
            prior.update(dict.fromkeys(teams,day))
            if min(gaps)<=0:
                continue
            try:
                early=fair([float(x['B365'+s]) for s in 'HDA'])
                odds=[float(x['B365C'+s]) for s in 'HDA']
                late=fair(odds)
            except (ValueError,KeyError,TypeError):
                continue
            yield early,late,gaps,'HDA'.index(x['FTR']),odds


def loss(rows,r,m):
    return mean(brier(adjust(a,b,g,r,m),y) for a,b,g,y,_ in rows)


def evaluate(folder):
    train=list(sample(folder,'2324'))
    for name,rs,ms in [('rest',[0,.01,-.01,.02,-.02],[0]),
                       ('movement',[0],[0,.5,-.5,1,-1]),
                       ('both',[0,.01,-.01,.02,-.02],[0,.5,-.5,1,-1])]:
        r,m=min(((r,m) for r in rs for m in ms),key=lambda pair:loss(train,*pair))
        print(name,r,m)
        for season in ('2324','2425','2526'):
            rows=list(sample(folder,season))
            print(season,len(rows),*(round(x,6) for x in [mean(brier(a,y) for a,_,_,y,_ in rows),
                  loss(rows,0,0),loss(rows,r,m)]))


if __name__=='__main__':
    evaluate(sys.argv[1])
