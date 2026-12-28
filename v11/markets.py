"""V16. Paper only, first snapshot, no external writes or simulated odds."""
from datetime import datetime, timedelta, timezone
from math import erf, exp, isfinite, sqrt
from statistics import mean
from v11 import prematch as pm


def extra_prices(comp, soccer):
    result={}
    for o in comp.get('odds') or []:
        if not isinstance(o,dict) or (o.get('provider') or {}).get('name')!='DraftKings':
            continue
        for field, sides in [('total',('over','under')),('pointSpread',('home','away'))]:
            if soccer and field!='total':
                continue
            try:
                pair=[o[field][s]['close'] for s in sides]
                lines=[float(str(p['line']).lower().lstrip('ou').replace('−','-')) for p in pair]
                american=[int(str(p['odds']).replace('−','-')) for p in pair]
                if not all(100<=abs(x)<=100000 for x in american):
                    continue
                a,b=lines
                # Only half points: avoid pushes and split Asian lines.
                if a%1!=.5 or (a!=b if field=='total' else a!=-b):
                    continue
                if field=='total' and not (a in (1.5,2.5) if soccer else 100<a<350):
                    continue
                if field=='pointSpread' and abs(a)>50:
                    continue
                name=('G'+str(a) if soccer else 'NBA total') if field=='total' else 'NBA spread'
                result[name]=[a,[1+(v/100 if v>0 else 100/abs(v)) for v in american]]
            except (ValueError,KeyError,TypeError,OverflowError):
                continue
    return result


def predictions(teams, past, soccer, quotes):
    # Last ten league games, venue-weighted, with five-game minimum per team.
    profiles=[]
    for i,team in enumerate(teams):
        games=[v for v in past if team in v['teams']][:10]
        if len(games)<5:
            return {}
        def average(side):
            vals=[g['score'][g['teams'].index(team)^side] for g in games]
            home=[v for v,g in zip(vals,games) if g['teams'][i]==team]
            return (sum(home)+5*mean(vals))/(5+len(home))
        profiles.append((average(0),average(1)))
    (hf,ha),(af,aa)=profiles
    if soccer:
        h=(hf+aa+1.5)/3
        a=(af+ha+1.2)/3
        x,y=pm.poisson(h),pm.poisson(a)
        win=sum(p*sum(y[:i]) for i,p in enumerate(x))
        draw=sum(p*q for p,q in zip(x,y))
        probs={'1X2':[win,draw,1-win-draw]}
        binary={'G1.5':1-sum(pm.poisson(h+a)[:2]),'G2.5':1-sum(pm.poisson(h+a)[:3]),
                'BTTS':(1-exp(-h))*(1-exp(-a)), '1X':win+draw,'X2':1-win,'12':1-draw}
    else:
        # Full scores including OT. Fixed normal approximations for research.
        margin=2+.35*((hf-ha)-(af-aa))
        total=.5*(hf+ha+af+aa)
        def cdf(x):
            return .5*(1+erf(x/sqrt(2)))
        probs={}
        binary={'NBA ML':cdf(margin/13)}
        if 'NBA total' in quotes:
            binary['NBA total']=cdf((total-quotes['NBA total'][0])/19)
        if 'NBA spread' in quotes:
            binary['NBA spread']=cdf((margin+quotes['NBA spread'][0])/13)
    probs.update({k:[v,1-v] for k,v in binary.items()})
    return probs


def ticket(teams,past,soccer,quotes,at,start):
    probs=predictions(teams,past,soccer,quotes)
    if not probs:
        return
    t=dict(teams=teams,at=at,start=start,soccer=soccer,probs=probs,quotes=quotes,
           groups={},market={},blend={},experiment=None)
    main,extra=[],[]
    for k,p in probs.items():
        if k not in quotes:
            continue
        odds=quotes[k][1]
        info=pm.choose(p,odds)
        if not info:
            continue
        fair=t['market'][k]=info['market']
        blended=t['blend'][k]=[.7*m+.3*q for m,q in zip(fair,p)]
        for i,(q,o) in enumerate(zip(blended,odds)):
            edge=q*o-1
            if 1.60<=o<=3.00 and edge>=.03 and q-fair[i]>=.02:
                (main if o<2.5 else extra).append((edge,k,i,o,fair[i]<max(fair)))
    for candidates,record in [(main,t),(extra,{})]:
        if candidates:
            edge,k,i,o,dog=max(candidates)
            record.update(edge=edge,kind=k,pick=i,price=o,underdog=dog)
            if candidates is extra:
                t['experiment']=record
    return t


def settle(t,score):
    h,a=score
    if not t['soccer'] and h==a:
        return
    if t['soccer']:
        y={'1X2':pm.outcome(score,True),'G1.5':int(h+a<2),'G2.5':int(h+a<3),
           'BTTS':int(min(h,a)==0),'1X':int(h<a),'X2':int(h>a),'12':int(h==a)}
    else:
        y={'NBA ML':int(h<a)}
        if 'NBA total' in t['probs']:
            y['NBA total']=int(h+a<t['quotes']['NBA total'][0])
        if 'NBA spread' in t['probs']:
            y['NBA spread']=int(h+t['quotes']['NBA spread'][0]<a)
    t['outcomes']=y
    for r in (t,t['experiment']):
        if r and 'pick' in r:
            r['result']=y[r['kind']]


def advance(old,feeds,cache,now):
    state={k:v for k,v in old.items() if now-datetime.fromisoformat(v['start'])<timedelta(days=120)}
    for feed,data in feeds.items():
        soccer=feed.startswith('soccer/')
        if not soccer and feed!=pm.NBA:
            continue
        for g in data.get('games',[]):
            try:
                key=feed+'/'+str(g['id'])
                start=datetime.fromisoformat(g['start'].replace('Z','+00:00')).astimezone(timezone.utc)
                at=datetime.fromisoformat(data['received_utc'])
                teams=[g[s]['name'] for s in ('home','away')]
                if key in state:
                    t=state[key]
                    if 'outcomes' not in t and not t.get('void'):
                        if t['start']!=start.isoformat() or teams!=t['teams'] or g.get('cancelled'):
                            t['void']=True
                        elif g.get('final') and at>start and not g.get('missing_score'):
                            settle(t,[g[s]['score'] for s in ('home','away')])
                    continue
                if not (g.get('scheduled') and g['state']=='pre' and key not in cache and
                        timedelta(minutes=10)<start-at<=timedelta(hours=24)):
                    continue
                past=[]
                for k,v in cache.items():
                    if k.rsplit('/',1)[0]!=feed or v['day']>=start.date().isoformat() or datetime.fromisoformat(v['seen'])>=at:
                        continue
                    if soccer or v.get('final15'):
                        past.append(v if soccer else dict(v,score=v['final15']))
                quotes=dict(g.get('markets16') or {})
                if g.get('prices15'):
                    quotes['1X2' if soccer else 'NBA ML']=[None,g['prices15']]
                t=ticket(teams,sorted(past,key=lambda v:v['day'],reverse=True),soccer,quotes,at.isoformat(),start.isoformat())
                if t:
                    state[key]=t
            except (TypeError,ValueError,KeyError,AttributeError,OverflowError):
                continue
    for k,t in state.items():
        g=cache.get(k,{})
        if ('outcomes' not in t and not t.get('void') and g.get('final15') and
                g['teams']==t['teams'] and g['day']==t['start'][:10] and now>datetime.fromisoformat(t['start'])):
            settle(t,g['final15'])
    pm.lock_groups(state,now)
    return state


def report(state,compact=False):
    rows=[t for t in state.values() if not t.get('void')]
    lines=[f'V16 · sanal · 120 gün · {len(rows)} tahmin · {sum(bool(t["market"]) for t in rows)} oranlı']
    def line(name,stats):
        n,d,w,net=stats
        roi=f'{net/d:+.1%}' if d else '—'
        lines.append(f'{name} · {w}/{d} · açık {n-d} · net {net:+.2f} · ROI {roi}')
    for name,stats in pm.stats(state).items():
        if name.endswith(' maç') or (not compact and stats[0]):
            line('2.00–2.49' if name=='2.00+' else name,stats)
    line('2.50–3.00 ayrı',pm.returns([[r['experiment']] for r in rows if r['experiment']]))
    if not compact:
        for k in sorted({k for t in rows for k in t['probs']}):
            done=[t for t in rows if 'outcomes' in t and k in t['probs']]
            priced=[t for t in done if k in t['market']]
            def loss(field,group):
                return mean(sum((p-(j==t['outcomes'][k]))**2 for j,p in enumerate(t[field][k])) for t in group)
            if done:
                msg=f"{k} · n={len(done)} Brier {loss('probs',done):.4f}"
                if priced:
                    msg+=f" · n={len(priced)} karma / piyasa {loss('blend',priced):.4f} / {loss('market',priced):.4f}"
                lines.append(msg)
            selected=[[t] for t in rows if t.get('kind')==k]
            if selected:
                line(k,pm.returns(selected))
    return '\n'.join(lines)
