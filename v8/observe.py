"""Read-only V8 sports snapshots. No Telegram access."""
import csv
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import monotonic
from urllib.request import urlopen

FEEDS = ('basketball/nba', 'soccer/tur.1', 'soccer/eng.1', 'soccer/esp.1')
BASE = 'https://site.api.espn.com/apis/site/v2/sports/'


def now():
    return datetime.now(timezone.utc)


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
    return result


def snapshot(feed):
    start = monotonic()
    with urlopen(BASE+feed+'/scoreboard', timeout=12) as response:
        data=json.load(response)
    received=now()
    if not isinstance(data['events'], list):
        raise ValueError('events')
    games=[]
    invalid=0
    for event in data['events']:
        try:
            games.append(parse(event,feed))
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
    with open('signal_history_v2.csv',encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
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
