"""V12: paired forward evaluation. Team history is separate from V11 picks."""
from datetime import datetime, timedelta, timezone
from math import exp
from statistics import mean
from collections import defaultdict
import json
from urllib.request import urlopen
from v8 import observe
from v9.track import minute

SIDES = ('home', 'away')


def archive(cache, feed, game, day, now):
    if game['state'] != 'post' or game.get('missing_score'):
        return
    key = feed + '/' + str(game['id'])
    if key in cache or not now.date()-timedelta(days=120) <= day <= now.date():
        return
    names = [game[s]['name'] for s in SIDES]
    if not all(names) or names[0] == names[1]:
        return
    row = dict(day=day.isoformat(), teams=names, seen=now.isoformat())
    if feed.startswith('soccer/'):
        if game.get('period') not in (2, '2'):
            return
        row['score'] = [game[s]['score'] for s in SIDES]
        if None in row['score']:
            return
        if game.get('verified_count'):
            times = [minute(t) for t in game['goals']]
            if None not in times and all(0 < t <= 91 for t in times):
                row['times'] = times
    else:
        q = [[dict(game[s]['periods']).get(i) for i in range(1,5)] for s in SIDES]
        if not all(isinstance(x,(int,float)) and 0 < x < 100 for team in q for x in team):
            return
        row['quarters'] = [sum(pair) for pair in zip(*q)]
        row['score'] = [sum(team[2:]) for team in q]
    if game.get('final'):
        row['final15'] = [game[s]['score'] for s in SIDES]
    cache[key] = row


def pending(today, checked):
    feeds = ['basketball/nba','soccer/eng.1','soccer/tur.1','live']
    feeds.extend(f for f in observe.FEEDS if f not in feeds)
    for i in range(1,111):
        day = today-timedelta(days=i)
        for feed in feeds:
            if (feed=='basketball/nba' and i>32) or (feed=='live' and i>90):
                continue
            job = feed+' '+str(day)
            if job not in checked:
                yield feed, day, job


def refresh(state, now):
    """Two recent slots, NBA, LiveScore and weekend football. No parallel bursts."""
    from time import monotonic
    today = now.date()
    checked = state.setdefault('checked', {})
    deadline = monotonic()+14
    messages = []
    for lane in ('recent','recent','basketball/nba','live','weekend'):
        if monotonic() >= deadline:
            break
        for feed,day,job in pending(today,checked):
            if lane == 'recent' or feed == lane or (
                    lane == 'weekend' and feed.startswith('soccer/') and day.weekday() >= 5):
                break
        else:
            continue
        message, stop = fetch_day(state, now, feed, day, job)
        messages.append(message)
        if stop:
            break
    return ' | '.join(messages) or 'Arşiv taraması tamamlandı'


def fetch_day(state, now, feed, day, job):
    cache = state['games']
    checked = state['checked']
    today = now.date()
    if feed=='live':
        feed = None
        url = observe.LIVE.replace('/live/basketball/',f'/date/basketball/{day:%Y%m%d}/')
    else:
        url = observe.BASE + feed + f'/scoreboard?dates={day:%Y%m%d}'
    before = len(cache)
    try:
        with urlopen(url, timeout=4) as response:
            obj = json.loads(response.read(12000000))
        if feed:
            events = [(feed, e) for e in obj['events'] if e.get('status',{}).get('type',{}).get('completed')]
        else:
            events = [('livescore/'+league,e) for stage in obj['Stages']
                      if (league := observe.ball_league(stage)) for e in stage['Events']]
        for league,e in events:
            try:
                g = observe.parse(e,league) if feed else observe.ball_game(e)
                date = datetime.fromisoformat(g['start'].replace('Z','+00:00')).date() if feed else day
                archive(cache, league, observe.validate(g), date, now)
            except (ValueError,KeyError,TypeError,IndexError,AttributeError):
                continue
        checked[job] = str(today)
        return f'{job} · yeni kayıt {len(cache)-before}', False
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        checked[job] = 'retry:'+str(today)
        code = getattr(exc,'code','')
        return f"{job} · erişim/veri sorunu {type(exc).__name__} {code}", code in (403,429,503)


def forecast(cache, key, game, row, now):
    feed = key.rsplit('/',1)[0]
    soccer = row['sport']=='Futbol'
    stamp = row['at'] if soccer else row['trial']['at']
    # Do not infer timezone of a LiveScore start. Exclude recent games conservatively.
    cutoff = datetime.fromisoformat(game['start'].replace('Z','+00:00')) if game.get('start') else now-timedelta(hours=6)
    history = [v for k,v in cache.items() if k!=key and k.rsplit('/',1)[0]==feed
               and v['day'] < cutoff.date().isoformat() and datetime.fromisoformat(v['seen']) < cutoff]
    history.sort(key=lambda v:v['day'], reverse=True)
    profiles = []
    for side,team in enumerate(row['teams']):
        games = [v for v in history if team in v['teams']][:10]
        if len(games)<3:
            return
        def avg(idx):
            scores = [v['score'][v['teams'].index(team)^idx] for v in games]
            venue = [s for s,v in zip(scores,games) if v['teams'][side]==team]
            return (sum(venue)+4*mean(scores))/(4+len(venue))
        profile = dict(n=len(games), attack=avg(0), conceded=avg(1))
        if soccer:
            m = row['minute']
            slots = [int(any(m<t<=m+15 for t in v['times'])) for v in games if 'times' in v]
            profile.update(slots=len(slots), hits=sum(slots))
        else:
            profile['quarters'] = list(map(mean,zip(*(v['quarters'] for v in games))))
        profiles.append(profile)
    expected = sum(p['attack']+p['conceded'] for p in profiles)/2
    if soccer:
        ref = row['model']
        prior = 1-exp(-expected/6)
        rate = (12*prior+sum(p['hits'] for p in profiles))/(12+sum(p['slots'] for p in profiles))
        prediction = .6*ref+.4*rate
    else:
        ref = row['trial']['pred']
        q = [mean(pair) for pair in zip(*(p['quarters'] for p in profiles))]
        pace = row['trial']['first']-sum(q[:2])
        prediction = .5*ref+.5*(expected+.2*pace)
    return dict(at=stamp, reference=ref, prediction=round(prediction,6), profiles=profiles)


def advance(previous, book, snap, now):
    cache = {k:v for k,v in previous.get('games',{}).items()
             if v['day'] >= str(now.date()-timedelta(days=120))}
    state = dict(games=cache, checked={k:v for k,v in previous.get('checked',{}).items()
                                       if (v=='retry:'+str(now.date()) or (not v.startswith('retry:') and v>=str(now.date()-timedelta(days=120))))})
    for feed,data in snap['feeds'].items():
        for g in data.get('games',[]):
            if g.get('state')=='post':
                try:
                    day = datetime.fromisoformat(g['start'].replace('Z','+00:00')).date() if g.get('start') else now.date()
                    archive(cache, feed, g, day, now)
                except (TypeError, KeyError, ValueError, AttributeError):
                    pass
                continue
            key = feed+'/'+str(g['id'])
            row = book.get(key)
            if not row or 'form12' in row or 'result' in row or g['state']!='in':
                continue
            stamp = row['at'] if row['sport']=='Futbol' else row.get('trial',{}).get('at')
            if stamp and stamp==data['received_utc']:
                row['form12'] = forecast(cache,key,g,row,now)
    status = refresh(state, now)
    lines = ['### V12 · Takım geçmişi · son 30 gün', f'Arşiv {len(cache)} maç · {status}']
    groups = defaultdict(list)
    for row in book.values():
        if 'form12' in row:
            groups[row['sport']].append(row)
    for sport, rows in sorted(groups.items()):
        soccer = sport=='Futbol'
        errors = []
        for row in rows:
            f = row['form12']
            if f and 'result' in row and (soccer or row['trial'].get('verified')):
                errors.append([abs(f[k]-row['result'])**(2 if soccer else 1)
                               for k in ('prediction','reference')])
        pair = ' / '.join(f'{mean(col):.4f}' for col in zip(*errors)) or '—'
        metric = 'Brier V12 / V11' if soccer else 'MAE V12 / devre modeli'
        lines.append(f"- {sport} · tahmin {sum(bool(r['form12']) for r in rows)}/{len(rows)} · sonuç {len(errors)} · {metric} {pair}")
    return state, '\n'.join(lines)

