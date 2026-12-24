"""Forward-only research ledger, independent of Telegram."""
import json
import re
from datetime import datetime,timedelta
from pathlib import Path
from statistics import mean

def minute(value):
    m=re.fullmatch(r"(\d+)(?:['’]?\+(\d+))?['’]?",str(value).strip())
    return int(m[1]) + (0.5 if m[2] else 0) if m else None

def half(g,start):
    scores=[]
    for side in ('home','away'):
        points=dict(g[side]['periods'])
        for q in (start,start+1):
            p=points.get(q)
            if not isinstance(p,(int,float)) or p<0 or int(p)!=p:
                return
            scores.append(p)
    return sum(scores)

def update(book,snap):
    for feed,data in snap['feeds'].items():
        soccer=feed.startswith('soccer/')
        if not soccer and feed!='basketball/nba':
            continue
        for g in data.get('games',[]):
            key=feed+'/'+str(g['id'])
            stamp=data['received_utc']
            old=book.get(key)
            if old:
                if 'result' in old or g['state']!='post' or stamp<=old['at']:
                    continue
                if soccer:
                    times=[minute(t) for t in g['goals']]
                    if not g['verified_count'] or None in times:
                        continue
                    start=old['minute']
                    if sum(t<=start for t in times)!=old['score']:
                        continue
                    y=int(any(start<t<=start+15 for t in times))
                else:
                    if half(g,1)!=old['first']:
                        continue
                    y=half(g,3)
                    if y is None:
                        continue
                old.update(result=y,settled=stamp)
                continue
            if g['state']!='in' or g['missing_score']:
                continue
            if soccer:
                t=minute(g['clock'])
                if not g['verified_count'] or t is None or t%1 or not (10<=t<30 or 46<=t<=70):
                    continue
                times=[minute(v) for v in g['goals']]
                if any(v is None or v>t for v in times):
                    continue
                # Frozen Poisson benchmark with 45 minutes of prior exposure.
                rate=(len(times)+1.35)/(t+45)
                from math import exp
                row=dict(sport='Futbol',minute=t,score=len(times),model=1-exp(-15*rate),base=.39)
            else:
                if g['period']!=2 or g['clock'] not in ('0.0','0:00','00:00','0:00.0','HT'):
                    continue
                first=half(g,1)
                if first is None or first!=g['home']['score']+g['away']['score']:
                    continue
                # November sample, 215 NBA games. Predict Q3+Q4.
                row=dict(sport='NBA',first=first,model=104.969665+.05654644*first,base=110)
            book[key]=dict(at=stamp,**row)

def run():
    snap=json.loads(Path('snapshot.json').read_text())
    now=datetime.fromisoformat(snap['created'])
    prior=Path('previous/ledger.json')
    state=json.loads(prior.read_text()) if prior.exists() else {}
    if not state:
        print('V9 ilk kayıt veya geçmiş bulunamadı')
    elif now-datetime.fromisoformat(state['last'])>timedelta(minutes=45):
        print('::warning::V9 kayıt aralığı 45 dakikayı geçti')
    book={k:v for k,v in state.get('book',{}).items() if now-datetime.fromisoformat(v['at'])<timedelta(days=14)}
    update(book,snap)
    Path('ledger.json').write_text(json.dumps(dict(last=snap['created'],book=book),indent=2))
    for d in (1,7):
        for sport in ('Futbol','NBA'):
            rows=[v for v in book.values() if v['sport']==sport and now-datetime.fromisoformat(v['at'])<timedelta(days=d)]
            done=[v for v in rows if 'result' in v]
            stale=sum('result' not in v and now-datetime.fromisoformat(v['at'])>timedelta(hours=6) for v in rows)
            power=2 if sport=='Futbol' else 1
            def loss(k):
                return round(mean(abs(v[k]-v['result'])**power for v in done),4) if done else '—'
            print('V9',sport,d,'gün | tahmin',len(rows),'sonuç',len(done),'6s+ belirsiz',stale,
                  'Brier' if power==2 else 'MAE',loss('model'),'referans',loss('base'))

if __name__=='__main__':
    run()
