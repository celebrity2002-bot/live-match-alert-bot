"""Pregame-only paired diagnostics. No stakes, identities or raw health reports."""
from datetime import datetime, timedelta, timezone
from statistics import mean
import json
from urllib.request import urlopen
from v11.replay17 import fair, adjust, brier
from v11.prematch import outcome, NBA
from v8 import observe


def stamp(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)


def extract(data, key, start, seen):
    h=data['header']
    comp=h['competitions'][0]
    if (str(h['id'])!=key.split('/')[-1] or comp['status']['type']['name']!='STATUS_SCHEDULED'
            or stamp(comp['date'])!=start or seen>=start-timedelta(minutes=10)):
        raise ValueError('stale or started')
    teams={s['homeAway']:str(s['team']['id']) for s in comp['competitors']}
    def index(field):
        return {str(r['team']['id']):r for r in data.get(field) or []}
    injuries,rosters,leaders,recent=map(index,['injuries','rosters','leaders','lastFiveGames'])
    features=[]
    for side in ('home','away'):
        team=teams[side]
        counts={}
        statuses=injuries.get(team,{}).get('injuries')
        if isinstance(statuses,list):
            counts['out']=sum(x.get('status')=='Out' for x in statuses)
            counts['uncertain']=sum(x.get('status') in ('Day-To-Day','Questionable','Doubtful') for x in statuses)
        lineup=rosters.get(team,{}).get('roster') or []
        starters={str(p['athlete']['id']) for p in lineup if p.get('starter') is True}
        if len(starters)==(11 if key.startswith('soccer/') else 5):
            counts['lineup']=True
        for category in leaders.get(team,{}).get('leaders',[]):
            name=category.get('name')
            if name not in ('goalsLeaders','assistsLeaders','pointsPerGame','reboundsPerGame','assistsPerGame'):
                continue
            for item in category.get('leaders',[])[:1]:
                value=item.get('mainStat',{}).get('value',item.get('value'))
                try:
                    v=float(value)
                except (ValueError,TypeError):
                    continue
                if 0<=v<200:
                    counts[name]=v
                    if counts.get('lineup') and item.get('athlete',{}).get('id'):
                        counts[name+'Starts']=str(item['athlete']['id']) in starters
        dates=[stamp(e['gameDate']) for e in recent.get(team,{}).get('events',[])
               if e.get('gameResult') in ('W','D','L','T') and e.get('gameDate') and stamp(e['gameDate'])<seen]
        if dates:
            counts['hoursBetweenStarts']=round((start-max(dates)).total_seconds()/3600,1)
        features.append(counts)
    return dict(at=seen.isoformat(),features=features)


def gaps(teams,feed,archive,start,at):
    out=[]
    for team in teams:
        days=[v['day'] for k,v in archive.items() if k.rsplit('/',1)[0]==feed and
              team in v['teams'] and v['day']<str(start.date()) and stamp(v['seen'])<at]
        if not days:
            return None
        out.append((start.date()-datetime.fromisoformat(max(days)).date()).days)
    return out


def capture(rows,key,g,at,archive):
    start=stamp(g['start'])
    teams=[g[s]['name'] for s in ('home','away')]
    feed=key.rsplit('/',1)[0]
    t=rows.get(key)
    if t and ('result' in t or t.get('void')):
        return
    if t and (start!=stamp(t['start']) or teams!=t['teams'] or g.get('cancelled')):
        t['void']=True
        return
    if t and g.get('final') and at>start and not g.get('missing_score'):
        y=outcome([g[s]['score'] for s in ('home','away')],t['soccer'])
        if y is not None:
            t['result']=y
        return
    if not (g.get('scheduled') and g['state']=='pre' and key not in archive and
            timedelta(minutes=10)<start-at<=timedelta(hours=24)):
        return
    if not t:
        t=rows[key]=dict(start=start.isoformat(),teams=teams,soccer=feed!=NBA)
    if not g.get('prices15') or 'locked' in t:
        return
    p=fair(g['prices15'])
    if 'first' not in t:
        t.update(first=p,first_at=at.isoformat(),first_price=g['prices15'])
    if at-stamp(t['first_at'])<timedelta(minutes=30) or start-at>timedelta(hours=1):
        return
    t.update(locked=p,locked_at=at.isoformat(),locked_price=g['prices15'])
    interval=gaps(teams,feed,archive,start,at)
    if interval:
        t['days']=interval
        if t['soccer']:
            t['adjusted']=adjust(t['first'],p,interval,-.02,0)


def enrich(rows,scheduled,now):
    queue=[]
    for key in scheduled:
        t=rows.get(key)
        if not t or t.get('void') or 'result' in t:
            continue
        left=stamp(t['start'])-now
        if not timedelta(minutes=11)<left<=timedelta(hours=8):
            continue
        stage='near' if left<=timedelta(minutes=65) else 'early'
        if stage not in t:
            queue.append((stage!='near',left,key,stage))
    if not queue:
        return
    _,_,key,stage=min(queue)
    t=rows[key]
    feed,eid=key.rsplit('/',1)
    if feed not in observe.FEEDS or not eid.isdigit():
        return
    url=observe.BASE+feed+'/summary?event='+eid
    try:
        with urlopen(url,timeout=4) as response:
            data=json.loads(response.read(5000000))
        t[stage]=extract(data,key,stamp(t['start']),observe.now())
    except (OSError,TypeError,KeyError,IndexError,ValueError,AttributeError) as exc:
        t[stage]=dict(error=type(exc).__name__)


def advance(old,feeds,archive,now):
    rows={k:dict(v) for k,v in old.items() if now-stamp(v['start'])<timedelta(days=120)}
    scheduled=[]
    for feed,data in feeds.items():
        if not (feed.startswith('soccer/') or feed==NBA):
            continue
        for g in data.get('games',[]):
            try:
                key=feed+'/'+str(g['id'])
                capture(rows,key,g,stamp(data['received_utc']),archive)
                if g.get('scheduled') and g['state']=='pre':
                    scheduled.append(key)
            except (KeyError,ValueError,TypeError,AttributeError):
                continue
    for key,t in rows.items():
        v=archive.get(key,{})
        if ('result' not in t and not t.get('void') and v.get('final15') and
                v['teams']==t['teams'] and v['day']==t['start'][:10] and now>stamp(t['start'])):
            y=outcome(v['final15'],t['soccer'])
            if y is not None:
                t['result']=y
    enrich(rows,scheduled,now)
    return rows


def report(rows):
    lines=['V17 · maç öncesi araştırma · 120 gün']
    for soccer,sport in [(True,'Futbol'),(False,'NBA')]:
        pool=[r for r in rows.values() if r['soccer']==soccer and not r.get('void')]
        def have(r,field):
            return any(field in f for stage in ('near','early') for f in r.get(stage,{}).get('features',[]))
        lines.append(f"{sport} · ilk fiyat {sum('first' in r for r in pool)} · iki ölçüm {sum('locked' in r for r in pool)}"
                     f" · lider verisi {sum(have(r,'goalsLeaders' if soccer else 'pointsPerGame') for r in pool)}"
                     f" · sakatlık verisi {sum(have(r,'out') for r in pool)} · kadro {sum(have(r,'lineup') for r in pool)}")
        for field,title in [('first','ilk'),('adjusted','maç aralığı')]:
            done=[t for t in pool if 'result' in t and 'locked' in t and field in t]
            if done:
                def err(k):
                    return mean(brier(t[k],t['result']) for t in done)
                lines.append(f"{sport} n={len(done)} · Brier {title} / son ölçüm {err(field):.5f} / {err('locked'):.5f}")
    return '\n'.join(lines)
