"""Read-only research. V6 rows are timestamped at settlement, not at tip time."""
import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

START = '2026-12-27 00:00'  # UTC; 03:00 Türkiye
RULES = ('V6', 'A', 'B', 'C', 'D', 'E')


def observations(rows):
    games = defaultdict(list)
    for r in sorted(rows, key=lambda x: x.get('date') or ''):
        try:
            date = datetime.strptime(r['date'], '%Y-%m-%d %H:%M')
            key = r['league'].strip(), r['match'].strip()
            if not key[1]:
                continue
        except (ValueError, AttributeError, KeyError, TypeError):
            continue
        groups = games[key]
        if not groups or date - groups[-1][0] > timedelta(hours=6):
            groups.append((date, []))
        groups[-1][1].append(r)
    for groups in games.values():
        for date, game in groups:
            # Exclude fixtures crossing the train/test boundary.
            if game[0]['date'] < START <= game[-1]['date']:
                continue
            samples = []
            for r in game:
                try:
                    m, p, s, n, c = (int(r[k]) for k in ('minute0','pressure','sot','shots','corners'))
                    h, a = map(int, r['score0'].split('-'))
                    if r.get('no_data') == '1' or min(m,p,s,n,c,h,a)<0 or s>n:
                        continue
                    samples.append((m,p,s,n,c,h,a,r))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
            if samples:
                yield game[0]['date'] >= START, sorted(samples, key=lambda x:x[0])


def label(m, r):
    if r.get('result') == 'lost':
        return 0
    try:
        if r.get('result') == 'won' and 0 < int(r['goal_obs_min'])-m <= 15:
            return 1
    except (TypeError, ValueError, KeyError):
        pass
    return None


def football(rows):
    picks = {k: [] for k in RULES}
    train, test = [], []
    for forward, game in observations(rows):
        prev = None
        seen = set()
        for i, sample in enumerate(game):
            m,p,s,n,c,h,a,r = sample
            y = label(m,r)
            quality = 30 <= p < 50 and s >= 3 and 5*s >= 2*n
            if i == 0:
                # F: one observation per match, fixed pre-test frequency table.
                (test if forward else train).append(((m//20, h==a, quality), y))
            if not forward:
                break
            valid = (prev is not None and 5 <= m-prev[0] <= 15 and
                     (h,a)==prev[5:7] and s>=prev[2] and n>=prev[3] and c>=prev[4])
            rising = valid and p>prev[1] and n>prev[3]
            behind = (h<a and r.get('pressure_side')=='H') or (a<h and r.get('pressure_side')=='A')
            flags = dict(V6=r.get('is_signal')=='1', A=quality,
                         B=quality and valid and s>prev[2],
                         C=h==a and rising, D=behind and rising,
                         E=rising and c>prev[4])
            for key, hit in flags.items():
                # B filters the first A only, as in the discovery analysis.
                if hit and key not in seen:
                    picks[key].append(y)
            seen.update(k for k,v in flags.items() if v)
            if quality:
                seen.add('B')
            prev = sample
    lines = ['### Futbol · '+START+' UTC sonrası · ilk uygun dakika',
             'A orta baskı ve isabet · B ilk A ve artan isabet · C eşit skor · D gerideki taraf baskın · E artan korner. C–E şut ve baskı artışı gerektirir.']
    for key, values in picks.items():
        known = [y for y in values if y is not None]
        rate = f'{mean(known):.1%}' if known else '—'
        lines.append(f'- {key} · {sum(known)}/{len(known)} ({rate}) · belirsiz {len(values)-len(known)}')
    known = [(x,y) for x,y in train if y is not None]
    if known:
        base = mean(y for _,y in known)
        errors = []
        for x,y in test:
            if y is None:
                continue
            cell = [v for k,v in known if x==k]
            pred = (sum(cell)+20*base)/(len(cell)+20)
            errors.append(((pred-y)**2,(base-y)**2))
        scores = ' / '.join(f'{mean(col):.4f}' for col in zip(*errors)) or '—'
        lines.append(f'- F · ilk gözlem · eğitim {len(known)} · test {len(errors)} · Brier model / geçmiş ortalama {scores}')
    return lines


def capture(game, row, stamp):
    """Add halftime features even if the original V11 pick was made in Q2."""
    if row['sport']=='Futbol' or 'trial' in row or 'result' in row or game.get('state')!='in':
        return
    if datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M') < START:
        return
    phase = str(game.get('period')).upper()
    if phase not in ('HT','HALFTIME','END OF 2ND') and not (
            phase in ('2','Q2','2Q','2ND QUARTER') and game.get('clock') in ('0.0','0:00','00:00','0:00.0','HT')):
        return
    try:
        halves = []
        for side in ('home','away'):
            q = dict(game[side]['periods'])
            if any(t>2 and v not in (None,0) for t,v in q.items()):
                return
            if not all(isinstance(q[t],(int,float)) and q[t]>=0 and int(q[t])==q[t] for t in (1,2)):
                return
            if q[1]+q[2]!=game[side]['score']:
                return
            halves.append((q[1],q[2]))
        q1,q2 = map(sum,zip(*halves))
        first = q1+q2
        gap = abs(sum(halves[0])-sum(halves[1]))
        row['trial'] = dict(at=stamp, first=first, gap=gap, delta=q2-q1,
                            pred=first+0.20*(q2-q1)-0.10*gap, quarters=halves)
    except (KeyError, TypeError, ValueError):
        return


def validate_half(game,row):
    t = row.get('trial')
    if t:
        t['verified'] = all([dict(game[side]['periods']).get(i) for i in (1,2)] == list(saved)
                            for side,saved in zip(('home','away'), t['quarters']))


def panel(book):
    with open('signal_history_v2.csv',encoding='utf-8-sig',newline='') as f:
        lines = football(list(csv.DictReader(f)))
    lines.append('### Basketbol · son 30 gün · devre arası · uzatmasız ikinci yarı')
    groups = defaultdict(list)
    for row in book.values():
        if 'trial' in row:
            groups[row['sport']].append(row)
    if not groups:
        lines.append('Devre arası kaydı bekleniyor.')
    for sport, games in sorted(groups.items()):
        errors = [(abs(v['trial']['pred']-v['result']), abs(v['trial']['first']-v['result']))
                  for v in games if 'result' in v and v['trial'].get('verified')]
        scores = ' / '.join(f'{mean(col):.2f}' for col in zip(*errors)) or '—'
        lines.append(f'- {sport} · doğrulanan {len(errors)}/{len(games)} · MAE model / ilk yarı {scores}')
    return '\n'.join(lines)
