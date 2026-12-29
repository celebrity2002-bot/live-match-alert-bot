"""Prospective replay and validation on V8 snapshots; keys compatible with V9."""
import json
import sys
from datetime import datetime,timedelta
from pathlib import Path
from statistics import mean
from math import exp
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from v9.track import minute, half
from v8 import observe
from v11 import trials

LEAGUES=('NBA',)+observe.BALL
SPORTS=('Futbol',)+LEAGUES
SIDES=('home','away')


def new_row(game, sport):
    if game['state']!='in' or game['missing_score']:
        return
    total=sum(game[s]['score'] for s in SIDES)
    if sport=='Futbol':
        t=minute(game['clock'])
        if not game['verified_count'] or t is None or t%1 or not (10<=t<30 or 46<=t<=70):
            return
        times=[minute(v) for v in game['goals']]
        if any(v is None or v>t for v in times):
            return
        rate=(len(times)+1.35)/(t+45)
        return dict(minute=t,score=total,model=1-exp(-15*rate),base=.39)
    phase=str(game['period']).upper()
    if phase not in ('HT','HALFTIME','2','2Q','Q2','2ND QUARTER','END OF 2ND'):
        return
    if any(q>2 and p not in (None,0) for s in SIDES for q,p in game[s]['periods']):
        return
    q1=[dict(game[s]['periods']).get(1) for s in SIDES]
    if None in q1 or sum(q1)>total:
        return
    ht=phase in ('HT','HALFTIME','END OF 2ND') or game.get('clock') in ('0.0','0:00','00:00','0:00.0','HT')
    x=half(game,1) if ht else 2*sum(q1)
    if x is None or (ht and x!=total):
        return
    if sport=='NBA':
        base,model=110,104.969665+.05654644*x
    else:
        base,model=x,x
    return dict(first=x if ht else None,q1=sum(q1),stage='HT' if ht else 'Q2',base=base,model=model)


def result(game,old):
    if game['state']!='post' or game.get('missing_score'):
        return
    if old['sport']=='Futbol':
        times=[minute(t) for t in game['goals']]
        start=old['minute']
        if not game['verified_count'] or None in times or sum(t<=start for t in times)!=old['score']:
            return
        return int(any(start<t<=start+15 for t in times))
    if half(game,1) is None or (old['first'] is not None and old['first']!=half(game,1)):
        return
    if 'q1' in old and sum(dict(game[s]['periods'])[1] for s in SIDES)!=old['q1']:
        return
    return half(game,3)


def update(book,snap):
    # Only train on outcomes already known before this round.
    prior=[v for v in book.values() if v.get('settled','~')<snap['created'] and 'result' in v]
    for feed,data in snap['feeds'].items():
        sport='Futbol' if feed.startswith('soccer/') else ('NBA' if feed=='basketball/nba' else feed.split('/')[-1])
        if sport not in SPORTS:
            continue
        train=[v for v in prior if v['sport']==sport]
        for g in data.get('games',[]):
            key=feed+'/'+str(g['id'])
            stamp=data['received_utc']
            old=book.get(key)
            if old:
                trials.capture(g, old, stamp)
                if 'result' not in old and stamp>old['at']:
                    outcome=result(g,old)
                    if outcome is not None:
                        trials.validate_half(g, old)
                        old.update(result=outcome,settled=stamp)
                continue
            row=new_row(g,sport)
            if row is None:
                continue
            # Regularized online bias correction. Never refit saved predictions.
            residual=sum(v['result']-v.get('raw',v['model']) for v in train)
            raw=row['model']
            prediction=raw+residual/(30+len(train))
            if sport=='Futbol':
                prediction=max(.01,min(.99,prediction))
            row.update(at=stamp,sport=sport,raw=raw,model=round(prediction,6),
                       trained=len(train),version=11,teams=[g[s].get('name') for s in SIDES])
            trials.capture(g, row, stamp)
            book[key]=row


def recover(book,now):
    # Missing games may have left the live endpoint. Historical data can settle only.
    queries={}
    for key,v in book.items():
        age=now-datetime.fromisoformat(v['at'])
        if 'result' in v or not timedelta(minutes=50)<age<timedelta(hours=48):
            continue
        feed,eid=key.rsplit('/',1)
        day=datetime.fromisoformat(v['at'])
        if feed=='basketball/nba':
            from zoneinfo import ZoneInfo
            day=day.astimezone(ZoneInfo('America/New_York'))
        source='live' if feed.startswith('livescore/') else feed
        queries.setdefault((source,day.strftime('%Y%m%d')),set()).add(key)
    for (source,date),keys in list(queries.items())[:4]:
        try:
            if source=='live':
                url=observe.LIVE.replace('/live/basketball/',f'/date/basketball/{date}/')
                with observe.urlopen(url,timeout=6) as resp:
                    stages=json.load(resp)['Stages']
                items=[('livescore/'+observe.ball_league(s),observe.ball_game(e)) for s in stages
                       if observe.ball_league(s) for e in s['Events']]
            else:
                with observe.urlopen(observe.BASE+source+'/scoreboard?dates='+date,timeout=6) as resp:
                    items=[(source,observe.parse(e,source)) for e in json.load(resp)['events']]
            for feed,g in items:
                key=feed+'/'+str(g['id'])
                if key not in keys:
                    continue
                y=result(observe.validate(g),book[key])
                if y is not None:
                    trials.validate_half(g, book[key])
                    book[key].update(result=y,settled=observe.now().isoformat(),recovered=True)
        except (ValueError,OSError,AttributeError,IndexError,KeyError,TypeError):
            print('::warning::V11 sonuç doğrulama kaynağı okunamadı',source,date)


def compare(book,snap,now):
    lines=['### Futbol • Sonuç kayıt zamanına göre (UTC)',
           'Dönem | V6 gol / bilinen sinyal | V6 belirsiz | V11 gol / sonuç | V11 ortalama olasılık | V11 Brier | Referans Brier',
           '---|---:|---:|---:|---:|---:|---:']
    for days in (1,7):
        start=now-timedelta(days=days)
        a=snap[str(days)]
        rows=[v for v in book.values() if v['sport']=='Futbol' and 'result' in v and v.get('settled')
              and start<=datetime.fromisoformat(v['settled'])<now]
        def rate(w,n):
            return f'{w}/{n} ({w/n:.1%})' if n else '—'
        values=[f'{days} gün',rate(a['wins'],a['known']),str(a['unknown']),
                rate(sum(v['result'] for v in rows),len(rows))]
        if rows:
            values.append(f"{mean(v['model'] for v in rows):.1%}")
            for k in ('model','base'):
                values.append(f"{mean((v[k]-v['result'])**2 for v in rows):.4f}")
        else:
            values.extend(['—']*3)
        lines.append(' | '.join(values))
    lines+=['','V6 seçilmiş sinyalleri, V11 ayrı maç gözlemlerini ölçer. V11 gol oranı isabet değildir. Brier düşükse olasılık hatası daha küçüktür. Çizgi, sonuç bulunmadığını gösterir. Bu turda tamamlananlar sonraki döneme girer.','']
    return lines


def dashboard(book,snap,now):
    lines=['## V11 • Gözlem ve tahmin denetimi',snap['created'],'',
           'Kaynak | Maç | Canlı | Eksik skor | Eksik istatistik | Hatalı | İstek ms',
           '---|---:|---:|---:|---:|---:|---:']
    for feed,d in snap['feeds'].items():
        games=d.get('games',[])
        if 'error' in d:
            lines.append(f"{feed} | {d['error']} | — | — | — | — | —")
            continue
        cells=[len(games),sum(g['state']=='in' for g in games),sum(bool(g.get('missing_score')) for g in games),
               sum(bool(g.get('missing_stats')) for g in games),d['invalid'],d['request_ms']]
        lines.append(feed+' | '+' | '.join(map(str,cells)))
    lines+=['']+compare(book,snap,now)
    for days in (1,7):
        lines+=['',f'### V11 • Tahmin zamanına göre son {days} gün','Branş | Tahmin | Sonuç | 6 saati aşan açık kayıt | Model | Referans',
                '---|---:|---:|---:|---:|---:']
        for sport in SPORTS:
            rows=[v for v in book.values() if v['sport']==sport and now-datetime.fromisoformat(v['at'])<timedelta(days=days)]
            done=[v for v in rows if 'result' in v]
            stale=sum('result' not in v and now-datetime.fromisoformat(v['at'])>timedelta(hours=6) for v in rows)
            def loss(k):
                power=2 if sport=='Futbol' else 1
                return round(mean(abs(v[k]-v['result'])**power for v in done),4) if done else '—'
            lines.append(f"{sport} | {len(rows)} | {len(done)} | {stale} | {loss('model')} | {loss('base')}")
            if sport=='Futbol':
                football=done
        lines+=['','Futbol olasılık kontrolü (tahmin ortalaması / gerçekleşme / adet)','']
        for i in range(5):
            group=[v for v in football if min(4,int(v['model']*5))==i]
            if group:
                lines.append(f"- %{20*i}–{20*i+20} · {mean(v['model'] for v in group):.1%} / {mean(v['result'] for v in group):.1%} / {len(group)}")
        if not football:
            lines.append('Sonuç bekleniyor.')
    lines+=['','### V6 • 15 dakikalık gözlem','']
    for days in ('1','7'):
        a=snap[days]
        n=a['known']
        rate=f"{a['wins']/n:.1%}" if n else '—'
        lines.append(f"- {days} gün · {a['rows']} gözlem · {a['signals']} sinyal · {a['wins']}/{n} ({rate}) · {a['unknown']} belirsiz · {a['missing_xg']} eksik xG")
    lines+=['','Futbol Brier, basketbol ikinci yarı toplam sayı mutlak hatası. Düşük daha iyi. Açık kayıtlar değerlendirme dışı. İstek süresi kaynağın olay gecikmesini ölçmez.']
    return '\n'.join(lines)


def run():
    snap=json.loads(Path('snapshot.json').read_text())
    now=datetime.fromisoformat(snap['created'])
    prior=Path('previous/ledger.json')
    state=json.loads(prior.read_text()) if prior.exists() else {}
    if not state:
        print('::warning::İlk kayıt veya geçmiş bulunamadı')
    elif now-datetime.fromisoformat(state['last'])>timedelta(minutes=15):
        print('::warning::Gözlem aralığı 15 dakikayı aştı')
    book={k:v for k,v in state.get('book',{}).items() if now-datetime.fromisoformat(v['at'])<timedelta(days=30)}
    update(book,snap)
    recover(book,now)
    history = state.get('history12', {})
    try:
        from v11 import form
        history, comparison = form.advance(history,book,snap,now)
    except Exception as exc:
        comparison = '::warning::V12 geçmiş analizi eksik ' + type(exc).__name__
    tickets = state.get('paper14', {})
    try:
        from v11 import simulation
        tickets, research = simulation.run(state,book,snap,now,history.get('games',{}))
    except Exception as exc:
        research = '::warning::V13/V14 raporu eksik ' + type(exc).__name__
    prem = state.get('prematch15', {})
    try:
        from v11 import prematch
        prem = prematch.advance(prem,snap['feeds'],history.get('games',{}),now)
        scheduled = [g for data in snap['feeds'].values() for g in data.get('games',[]) if g.get('scheduled')]
        coverage = f"Planlı maç {len(scheduled)} · tam oran {sum(bool(g.get('prices15')) for g in scheduled)}"
        research += '\n\n### ' + prematch.report(prem) + '\n' + coverage + '\n' + prematch.audit(prem)
    except Exception as exc:
        research += '\n::warning::V15 eksik ' + type(exc).__name__
    v16 = state.get('v16', {})
    try:
        from v11 import markets
        v16 = markets.advance(v16,snap['feeds'],history.get('games',{}),now)
        research += '\n\n### ' + markets.report(v16)
    except Exception as exc:
        research += '\n::warning::V16 eksik ' + type(exc).__name__
    v17 = state.get('v17', {})
    try:
        from v11 import context17
        v17 = context17.advance(v17,snap['feeds'],history.get('games',{}),now)
        research += '\n\n### ' + context17.report(v17)
    except Exception as exc:
        research += '\n::warning::V17 eksik ' + type(exc).__name__
    ledger = dict(v17=v17,v16=v16,prematch15=prem,last=snap['created'],book=book,history12=history,paper14=tickets)
    try:
        from v11.final18 import advance as final_advance
        # Snapshot creation precedes the individual price receipts.
        from datetime import timezone
        recorded=datetime.now(timezone.utc)
        ledger['final18']=final_advance(state.get('final18',{}),ledger,recorded)
    except Exception as exc:
        ledger['final18']=state.get('final18',{})
        print('::warning::V18 eksik',type(exc).__name__)
    Path('ledger.json').write_text(json.dumps(ledger,ensure_ascii=False))
    report=dashboard(book,snap,now)
    try:
        report += '\n\n' + trials.panel(book)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print('::warning::Deney raporu hazırlanamadı', type(exc).__name__)
    report += '\n\n' + comparison + '\n\n' + research
    Path('panel.md').write_text(report,encoding='utf8')
    print(report)

if __name__=='__main__':
    run()






