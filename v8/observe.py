"""Read-only V8 sports snapshots. No Telegram access."""
import csv
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import monotonic
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from v10.guard import Reader, validate
urlopen = Reader()

FEEDS = ('basketball/nba', 'soccer/tur.1', 'soccer/eng.1', 'soccer/esp.1',
         'soccer/ger.1', 'soccer/ita.1', 'soccer/fra.1', 'soccer/ned.1',
         'soccer/por.1', 'soccer/uefa.champions', 'soccer/uefa.europa',
         'soccer/uefa.europa.conf')
BASE = 'https://site.api.espn.com/apis/site/v2/sports/'


def now():
    return datetime.now(timezone.utc)


BALL = ('EuroLeague', 'EuroCup', 'BSL', 'Liga ACB')
LIVE = 'https://prod-public-api.livescore.com/v1/api/app/live/basketball/1?MD=1'


def ball_league(stage):
    country = stage.get('Cnm')
    if country in ('EuroLeague', 'EuroCup'):
        return country
    if country in ('Turkiye', 'Turkey', 'Türkiye') and stage.get('Scd') == 'bsl':
        return 'BSL'
    if country == 'Spain' and stage.get('Scd') == 'liga-acb':
        return 'Liga ACB'


def ball_game(event):
    phase = event.get('Eps', '')
    game = dict(id=str(event['Eid']), start_raw=event.get('Esd'), state='in',
                period=phase, clock=event.get('EprTime'))
    if phase in ('FT', 'AOT', 'Ended'):
        game['state'] = 'post'
    for i, side in enumerate(('home','away'),1):
        key = f'Tr{i}'
        score = event.get(key)
        periods = [(q,int(event[f'{key}Q{q}'])) for q in range(1,5)
                   if str(event.get(f'{key}Q{q}')).isdigit()]
        game[side] = dict(name=event[f'T{i}'][0]['Nm'],
                          score=int(score) if str(score).isdigit() else None,
                          periods=periods, stats={})
    game['missing_score'] = any(game[s]['score'] is None for s in ('home','away'))
    game['missing_stats'] = True
    return game


def live_ball():
    start = monotonic()
    with urlopen(LIVE, timeout=10) as response:
        data = json.load(response)
    stamp = now().isoformat()
    elapsed = round((monotonic()-start)*1000)
    out = {name:dict(received_utc=stamp, request_ms=elapsed, games=[], invalid=0)
           for name in BALL}
    for stage in data['Stages']:
        league = ball_league(stage)
        if not league:
            continue
        for event in stage['Events']:
            try:
                out[league]['games'].append(validate(ball_game(event)))
            except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                out[league]['invalid'] += 1
    return out


def parse(event, feed):
    comp = event['competitions'][0]
    status = event['status']
    state = status['type']['state']
    teams = {t['homeAway']: t for t in comp['competitors']}
    result = dict(id=event['id'], start=event['date'], state=state,
                  period=status.get('period'), clock=status.get('displayClock'))
    for side in ('home','away'):
        t = teams[side]
        score = t.get('score')
        result[side] = dict(name=t['team']['displayName'],
                            score=int(score) if state!='pre' and str(score).isdigit() else None,
                            stats={s['name']:s.get('displayValue') for s in t.get('statistics',[])},
                            periods=[(p.get('period'),p.get('value')) for p in t.get('linescores',[])])
    scores = [result[k]['score'] for k in ('home','away')]
    if state!='pre':
        result['missing_score'] = None in scores
        result['missing_stats'] = any(not result[k]['stats'] for k in ('home','away'))
    if feed.startswith('soccer') and state!='pre':
        goals = [d.get('clock',{}).get('displayValue') for d in comp.get('details',[])
                 if d.get('scoringPlay') and not d.get('shootout')]
        result['goals'] = goals
        result['verified_count'] = (None not in scores and len(goals)==sum(scores) and all(goals))
    if feed.startswith('soccer/') or feed == 'basketball/nba':
        from v11.prematch import prices
        kind = status['type']
        result['scheduled'] = state=='pre' and kind.get('name')=='STATUS_SCHEDULED'
        result['cancelled'] = kind.get('name') in ('STATUS_POSTPONED','STATUS_CANCELED','STATUS_CANCELLED','STATUS_ABANDONED')
        result['final'] = (state=='post' and kind.get('completed') is True
                           and not result['cancelled'] and
                           (feed=='basketball/nba' or str(result['period'])=='2'))
        if result['scheduled']:
            result['prices15'] = prices(comp, feed.startswith('soccer/'))
            from v11.markets import extra_prices
            result['markets16'] = extra_prices(comp, feed.startswith('soccer/'))
    return result


def snapshot(feed):
    start = monotonic()
    with urlopen(BASE+feed+'/scoreboard', timeout=8) as response:
        data=json.load(response)
    received=now()
    if not isinstance(data['events'], list):
        raise ValueError('events')
    games=[]
    invalid=0
    for event in data['events']:
        try:
            games.append(validate(parse(event,feed)))
        except (KeyError,IndexError,TypeError,ValueError,AttributeError):
            invalid+=1
    print(feed,'maç',len(games),'canlı',sum(g['state']=='in' for g in games),
          'bozuk',invalid,'eksik skor',sum(bool(g.get('missing_score')) for g in games),
          'eksik istatistik',sum(bool(g.get('missing_stats')) for g in games),
          'doğrulanamayan gol dakikaları',sum(g.get('verified_count') is False for g in games))
    return dict(received_utc=received.isoformat(),request_ms=round((monotonic()-start)*1000),
                invalid=invalid,games=games)


def audit(rows, days, end):
    selected=[r for r in rows if end-timedelta(days=days)<=datetime.strptime(r['date'],'%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc)<end]
    signals=[r for r in selected if r['is_signal']=='1']
    known=[]
    for r in signals:
        if r['result']=='lost':
            known.append(0)
        elif r['result']=='won' and r['goal_obs_min'] and 0<int(r['goal_obs_min'])-int(r['minute0'])<=15:
            known.append(1)
    return dict(rows=len(selected), signals=len(signals), wins=sum(known),known=len(known),
                unknown=len(signals)-len(known),missing_xg=sum(not r['xg'] for r in selected))


# Fixed before the forward sample. CSV date is settlement UTC, not prediction time.
SHADOW_START = datetime(2026, 12, 26, 3, tzinfo=timezone.utc)


def shadow_audit(rows, start=SHADOW_START):
    """First eligible minute per fixture and rule, including unresolved first picks."""
    fixtures = {}
    invalid = 0
    for row in sorted(rows, key=lambda r: r.get('date') or ''):
        try:
            stamp = datetime.strptime(row['date'], '%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc)
            key = (row['league'].strip(), row['match'].strip())
            minute = int(row['minute0'])
            if not key[1] or minute < 0:
                raise ValueError
        except (KeyError, AttributeError, TypeError, ValueError):
            invalid += 1
            continue
        # No fixture ID in V6 history. Keep midnight crossings together.
        groups = fixtures.setdefault(key, [])
        if not groups or stamp - groups[-1][0] > timedelta(hours=6):
            groups.append((stamp, []))
        groups[-1][1].append((minute, row))

    counts = {name: dict(wins=0, losses=0, unknown=0) for name in ('candidate', 'v6')}
    for groups in fixtures.values():
        for first, samples in groups:
            if first < start:
                continue
            picked = set()
            for minute, row in sorted(samples, key=lambda x: x[0]):
                if row.get('no_data') == '1':
                    continue
                try:
                    pressure, sot, shots = (int(row[k]) for k in ('pressure', 'sot', 'shots'))
                    candidate = 30 <= pressure < 50 and 3 <= sot <= shots and 5*sot >= 2*shots
                except (KeyError, TypeError, ValueError):
                    invalid += 1
                    candidate = False
                for name, eligible in [('candidate', candidate), ('v6', row.get('is_signal') == '1')]:
                    if not eligible or name in picked:
                        continue
                    picked.add(name)
                    outcome = 'unknown'
                    if row.get('result') == 'lost':
                        outcome = 'losses'
                    elif row.get('result') == 'won':
                        try:
                            if 0 < int(row['goal_obs_min']) - minute <= 15:
                                outcome = 'wins'
                        except (KeyError, ValueError, TypeError):
                            pass
                    counts[name][outcome] += 1
    for stats in counts.values():
        n = stats['wins'] + stats['losses']
        stats['resolved'] = n
        stats['rate_pct'] = round(100 * stats['wins'] / n, 1) if n else None
    return dict(start_utc=start.isoformat(), invalid=invalid, **counts)


def main():
    report={'created':now().isoformat(),'feeds':{}}
    failed=[]
    for feed in FEEDS:
        try:
            data=snapshot(feed)
            report['feeds'][feed]=data
            if data['invalid']:
                failed.append(feed)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            failed.append(feed)
            report['feeds'][feed]={'error':type(exc).__name__}
            print(feed,'erişim veya biçim hatası',type(exc).__name__)
    try:
        for league, data in live_ball().items():
            key = 'livescore/' + league
            report['feeds'][key] = data
            print(key, 'maç', len(data['games']), 'bozuk', data['invalid'])
            if data['invalid']:
                failed.append(key)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        report['feeds']['livescore'] = {'error':type(exc).__name__}
        failed.append('livescore')
    with open('signal_history_v2.csv',encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    shadow = report['football_shadow'] = shadow_audit(rows)
    print('### Futbol sessiz test ·', shadow['start_utc'], '· 15 dk')
    for key, label in [('candidate', 'Baskı 30–49, isabet ≥3 ve ≥%40'), ('v6', 'V6')]:
        s = shadow[key]
        rate = '—' if s['rate_pct'] is None else f"%{s['rate_pct']}"
        print(f"- {label} | {s['wins']}/{s['resolved']} ({rate}) | belirsiz {s['unknown']}")
    print('İlk inceleme hedefi 100 sonuçlanmış aday maç. Geçersiz satır:', shadow['invalid'])
    end=now()
    for days in (1,7):
        report[str(days)]=audit(rows,days,end)
        print('V6 son',days,'gün',report[str(days)])
    if not report['1']['rows']:
        print('::warning::Son 24 saatte sonuç kaydı yok. Maç takvimini ve V6 akışını kontrol edin.')
    Path('snapshot.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
    if failed:
        raise SystemExit('Eksik kaynak: '+', '.join(failed))


if __name__=='__main__':
    main()


