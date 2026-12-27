"""Offline chronological replay and prospective unit-stake scenarios. No market feed."""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import mean
from v11.trials import observations, label


def replay(matches, minimum, football):
    # Delay training by a full calendar day to protect midnight fixtures.
    matches = sorted(matches, key=lambda x:x[0])
    total = count = cursor = 0
    buckets = defaultdict(lambda: [0, 0])
    errors = []
    for day, group, reference, actual in matches:
        while cursor < len(matches) and matches[cursor][0] < day-1:
            _, k, _, y = matches[cursor]
            total += y
            count += 1
            buckets[k][0] += y
            buckets[k][1] += 1
            cursor += 1
        if count < minimum:
            continue
        prior = total/count
        if football:
            hits, size = buckets[group]
            prediction = (hits+20*prior)/(size+20)
            errors.append(((prediction-actual)**2, (prior-actual)**2))
        else:
            prediction = .8*prior+.2*reference
            errors.append((abs(prediction-actual), abs(reference-actual)))
    return errors


def ordinal(day):
    return datetime.strptime(day[:10], '%Y-%m-%d').toordinal()


def history(rows, archive):
    games = []
    for _, samples in observations(rows):
        m,p,s,n,_,_,_,r = samples[0]
        y = label(m,r)
        if y is not None:
            group = (m//20, 30<=p<50 and s>=3 and 5*s>=2*n)
            games.append((ordinal(r['date']), group, None, y))
    results = {'Futbol Brier': replay(games,30,True)}
    leagues = defaultdict(list)
    for key, v in archive.items():
        if 'quarters' in v:
            q = v['quarters']
            leagues[key.rsplit('/',1)[0]].append((ordinal(v['day']),None,sum(q[:2]),sum(q[2:])))
    for league, values in sorted(leagues.items()):
        results[league+' MAE'] = replay(values,10,False)
    lines = ['### V13 · geçmiş simülasyonu · model / referans (düşük daha iyi)',
             'Futbol ilk gözlem, önceki gol oranı. Basketbol ikinci yarı, ilk yarı toplamı.']
    for name, pairs in results.items():
        scores = ' / '.join(f'{mean(col):.4f}' for col in zip(*pairs)) or 'yeterli geçmiş yok'
        lines.append(f'- {name} · test {len(pairs)} · {scores}')
    return lines


def open_ticket(row):
    soccer = row['sport']=='Futbol'
    source = row if soccer else row.get('trial')
    if not source:
        return
    form = row.get('form12')
    value = form['prediction'] if form else (source['model'] if soccer else source['pred'])
    ticket = dict(at=source['at'], sport=row['sport'], forecast=value,
                  teams=row.get('teams'), model='V12' if form else ('V11' if soccer else 'HT'),
                  stake=1, price_kind='hypothetical')
    if soccer:
        if not .50 <= value <= 1:
            return
        ticket.update(market='goal_in_15', side='yes', odds=2.0, minute=row['minute'])
    else:
        line = source['first']+.5
        if abs(value-line)<3:
            return
        ticket.update(market='second_half_regulation', side='over' if value>line else 'under',
                      odds=1.90, line=line)
    return ticket


def advance(old, book, snap, now):
    tickets = {k:dict(t) for k,t in old.items()
               if now-datetime.fromisoformat(t['at'])<timedelta(days=120)}
    # Open only on the originating snapshot, before settlement. Never backfill.
    for key,row in book.items():
        if key not in tickets and 'result' not in row:
            feed=key.rsplit('/',1)[0]
            data=snap['feeds'].get(feed,{})
            if not any(feed+'/'+str(g['id'])==key and g['state']=='in' for g in data.get('games',[])):
                continue
            ticket=open_ticket(row)
            if ticket and ticket['at']==data.get('received_utc'):
                tickets[key]=ticket
        t=tickets.get(key)
        if not t or 'profit' in t or 'result' not in row or not row.get('settled'):
            continue
        if datetime.fromisoformat(row['settled'])<=datetime.fromisoformat(t['at']):
            continue
        y=row['result']
        if t['market']=='goal_in_15':
            if y not in (0,1):
                continue
            won=bool(y)
        else:
            if not row.get('trial',{}).get('verified'):
                continue
            won=(y>t['line']) if t['side']=='over' else (y<t['line'])
        t.update(actual=y, settled=row['settled'], profit=round(t['odds']-1,2) if won else -1)
    return tickets


def summary(tickets):
    lines=['### V14 · sadece varsayımsal · 120 gün · maç başına 1 birim',
           'Bilyoner oranı yok. Gol 2.00 (p ≥ %50). Basketbol 1.90, çizgi ilk yarı + 0.5, fark ≥3.']
    groups=defaultdict(list)
    for t in tickets.values():
        groups[(t['sport'],t['model'])].append(t)
    if not groups:
        lines.append('Henüz uygun yeni tahmin yok.')
    for (sport,model), rows in sorted(groups.items()):
        profits=[t['profit'] for t in rows if 'profit' in t]
        roi=f'{mean(profits):.1%}' if profits else '—'
        lines.append(f'- {sport} {model} · kazanan/sonuç {sum(p>0 for p in profits)}/{len(profits)} · sonuçsuz {len(rows)-len(profits)} · net {sum(profits):+.2f} · ROI {roi}')
    return lines


def run(state,book,snap,now,archive):
    tickets=advance(state.get('paper14',{}),book,snap,now)
    with open('signal_history_v2.csv',encoding='utf-8-sig',newline='') as f:
        lines=history(list(csv.DictReader(f)),archive)
    return tickets,'\n'.join(lines+['']+summary(tickets))
