"""V15. Forward-only paper research, no order placement. Outcomes H,D,A or H,A."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import exp, prod, isfinite
from statistics import mean

BANDS = ('1.60–1.69','1.70–1.99','2.00+')
NBA = 'basketball/nba'


def prices(comp, soccer):
    """Only a complete, single-provider moneyline observed before kickoff."""
    sides = ('home','draw','away') if soccer else ('home','away')
    for offer in comp.get('odds') or []:
        try:
            if offer['provider']['name'] != 'DraftKings':
                continue
            values = [int(str(offer['moneyline'][k]['close']['odds']).replace('−','-')) for k in sides]
            if all(100 <= abs(v) <= 100000 for v in values):
                return [1+(v/100 if v>0 else 100/abs(v)) for v in values]
        except (KeyError,TypeError,ValueError):
            continue


def poisson(rate):
    out=[exp(-rate)]
    for i in range(1,22):
        out.append(out[-1]*rate/i)
    return out


def estimate(teams, prior, soccer):
    # prior must be newest first, from the same league and strictly earlier days.
    profiles=[]
    for side,team in enumerate(teams):
        history=[r for r in prior if team in r['teams']][:10]
        if len(history)<3:
            return
        def avg(i):
            values=[r['score'][r['teams'].index(team)^i] for r in history]
            venue=[v for v,r in zip(values,history) if r['teams'][side]==team]
            return (4*mean(values)+sum(venue))/(4+len(venue))
        profiles.append((avg(0),avg(1),len(history)))
    h,a=profiles
    if soccer:
        home=poisson((h[0]+a[1]+2*1.50)/4)
        away=poisson((a[0]+h[1]+2*1.20)/4)
        draw=sum(x*y for x,y in zip(home,away))
        win=sum(x*sum(away[:i]) for i,x in enumerate(home))
        probs=[win,draw,max(0,1-win-draw)]
    else:
        # V12 stores regulation second-half scores. Strength proxy, not full-game margin.
        margin=2.0+.65*((h[0]-h[1])-(a[0]-a[1]))
        win=1/(1+exp(-margin/9))
        probs=[win,1-win]
    return probs,[p[2] for p in profiles]


def choose(probs, odds):
    if not odds or len(odds)!=len(probs) or not all(isfinite(o) and o>1 for o in odds):
        return {}
    total=sum(1/o for o in odds)
    if not .99<=total<=1.20:
        return {}
    market=[1/o/total for o in odds]
    # Conservative shrinkage towards margin-free market; fixed before replay.
    blend=[.5*(p+m) for p,m in zip(probs,market)]
    data=dict(market=market, blend=blend)
    candidates=[(p*o-1,i) for i,(p,o) in enumerate(zip(blend,odds))
                if o>=1.60 and p*o>=1.05 and p-market[i]>=.03]
    if candidates:
        edge,i=max(candidates)
        data.update(pick=i,price=odds[i],edge=edge,underdog=market[i]<max(market))
    return data


def outcome(scores,soccer):
    h,a=scores
    if h==a:
        return 1 if soccer else None
    return 0 if h>a else (2 if soccer else 1)


def settle(ticket, scores):
    i=outcome(scores,ticket['soccer'])
    if i is not None:
        ticket['result']=i


def lock_groups(state, now):
    # Form each size separately at observation time, never add a leg after kickoff.
    for size in (1,2,3):
        pools=defaultdict(list)
        for k,t in sorted(state.items(),key=lambda x:(x[1]['at'],x[0])):
            if ('pick' not in t or 'result' in t or t.get('void') or str(size) in t['groups']
                    or datetime.fromisoformat(t['start'])<=now+timedelta(minutes=5)
                    or now-datetime.fromisoformat(t['at'])>timedelta(minutes=30)):
                continue
            pool=pools[(t['start'][:10],t['soccer'])]
            pool.append(k)
            if len(pool)==size:
                for member in pool:
                    state[member]['groups'][str(size)]=list(pool)
                pool.clear()


def advance(previous, feeds, archive, now):
    state={k:t for k,t in previous.items() if (now.date()-datetime.fromisoformat(t['start']).date()).days<=120}
    for feed,data in feeds.items():
        soccer=feed.startswith('soccer/')
        if feed!=NBA and not soccer:
            continue
        for g in data.get('games',[]):
            key=feed+'/'+str(g['id'])
            try:
                start=datetime.fromisoformat(g['start'].replace('Z','+00:00')).astimezone(timezone.utc)
                at=datetime.fromisoformat(data['received_utc'])
                teams=[g[s]['name'] for s in ('home','away')]
                if key in state:
                    t=state[key]
                    if 'result' in t or t.get('void'):
                        continue
                    if start.isoformat()!=t['start'] or teams!=t['teams'] or g.get('cancelled'):
                        t['void']=True
                    elif g.get('final') and not g.get('missing_score') and at>start:
                        settle(t,[g[s]['score'] for s in ('home','away')])
                    continue
                if (not g.get('scheduled') or g['state']!='pre' or key in archive
                        or not timedelta(minutes=10)<start-at<=timedelta(hours=24)):
                    continue
                prior=[v for k,v in archive.items() if k.rsplit('/',1)[0]==feed
                       and v['day']<start.date().isoformat() and datetime.fromisoformat(v['seen'])<at]
                prediction=estimate(teams,sorted(prior,key=lambda v:v['day'],reverse=True),soccer)
                # Keep coverage counts, retry incomplete inputs until the cutoff.
                if not prediction or not g.get('prices15'):
                    continue
                probs,counts=prediction
                info=choose(probs,g['prices15'])
                if info:
                    state[key]=dict(at=at.isoformat(),start=start.isoformat(),teams=teams,
                                    soccer=soccer,provider='ESPN/DraftKings',odds=g['prices15'],
                                    probs=probs,counts=counts,groups={},**info)
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                continue
    for key,t in state.items():
        if 'result' in t or t.get('void'):
            continue
        final=archive.get(key,{})
        if (final.get('teams')==t['teams'] and final.get('day')==t['start'][:10]
                and final.get('final15') and now>datetime.fromisoformat(t['start'])):
            settle(t,final['final15'])
    lock_groups(state,now)
    return state


def returns(groups):
    closed=[g for g in groups if all('result' in t for t in g)]
    gross=[prod(t['price'] for t in g) if all(t['pick']==t['result'] for t in g) else 0 for g in closed]
    return len(groups),len(gross),sum(v>0 for v in gross),sum(gross)-len(gross)


def stats(state):
    picks=[t for t in state.values() if 'pick' in t and not t.get('void')]
    rows={}
    for i,band in enumerate(BANDS):
        rows[band]=returns([[t] for t in picks if int(t['price']>=1.70)+int(t['price']>=2)==i])
    rows['Sürpriz (favori dışı)']=returns([[t] for t in picks if t['underdog']])
    for size in ('1','2','3'):
        groups=[]
        for k,t in state.items():
            keys=t['groups'].get(size)
            if keys and keys[0]==k and all(x in state and not state[x].get('void') for x in keys):
                groups.append([state[x] for x in keys])
        rows[size+' maç']=returns(groups)
    return rows


def report(state):
    lines=['V15 · maç öncesi · 120 gün · ESPN/DraftKings · sanal',
           f"Fiyatlı tahmin {len(state)} · iptal {sum(bool(t.get('void')) for t in state.values())}"]
    for name,(n,done,wins,net) in stats(state).items():
        roi=f'{net/done:+.1%}' if done else '—'
        lines.append(f'{name} · {wins}/{done} · açık {n-done} · net {net:+.2f} · ROI {roi}')
    for soccer,label in [(True,'Futbol'),(False,'NBA')]:
        done=[t for t in state.values() if t['soccer']==soccer and 'result' in t]
        if done:
            def brier(field):
                return mean(sum((p-(i==t['result']))**2 for i,p in enumerate(t[field])) for t in done)
            lines.append(f"{label} n={len(done)} · Brier karma / piyasa {brier('blend'):.4f} / {brier('market'):.4f}")
    return '\n'.join(lines)


def audit(state):
    """All quoted outcomes, not tickets. Correlated sides are descriptive only."""
    lines=['Oran kapsamı · tüm sonuç seçenekleri (kupon dışı)']
    for low,high in [(1.60,1.70),(1.70,2),(2,2.5),(2.5,4),(4,float('inf'))]:
        items=[(t,i) for t in state.values() if 'result' in t
               for i,o in enumerate(t['odds']) if low<=o<high]
        if items:
            lines.append(f"- {low:.2f} alt sınır · {len(items)} fiyat · isabet {mean(t['result']==i for t,i in items):.1%} · seçilen {sum(t.get('pick')==i for t,i in items)}")
    return '\n'.join(lines)
