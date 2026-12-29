"""Fixed prospective singles only. No outbound calls or betting."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

START = datetime(2026,12,30,tzinfo=timezone.utc)
END = START + timedelta(days=30)
parse = datetime.fromisoformat

def advance(previous, state, now):
    if now < START or previous.get('closed'):
        return previous
    rows = {k:dict(v) for k,v in previous.get('rows', {}).items()}
    gap = previous.get('gap', False) or (not previous and now > START + timedelta(hours=2))
    if previous and now - parse(previous['seen']) > timedelta(hours=2):
        gap = True
    picks = []
    for src in ('v16','prematch15'):
        for key,t in state.get(src,{}).items():
            if 'pick' not in t or not 1.60 <= t['price'] <= 2.00:
                continue
            at, start = parse(t['at']),parse(t['start'])
            if not START <= at <= now or not at+timedelta(minutes=10)<start<END-timedelta(hours=6):
                continue
            picks.append((at,src!='v16',key,src,t))
    for at,_,key,src,t in sorted(picks):
        uid=('F' if t['soccer'] else 'B')+key.rsplit('/',1)[-1]
        if uid not in rows:
            if now>=END or now>=parse(t['start']) or 'result' in t or t.get('void'):
                continue
            quote=t.get('quotes',{}).get(t.get('kind'))
            rows[uid]=dict(recorded=now.isoformat(),line=quote[0] if quote else None,key=key,src=src,at=t['at'],start=t['start'],teams=t['teams'],
                price=t['price'],pick=t['pick'],kind=t.get('kind','ML'))
        r=rows[uid]
        if (src,key)!=(r['src'],r['key']) or 'win' in r or r.get('void'):
            continue
        if any(t[k]!=r[k] for k in ('price','pick','start','teams','at')) or t.get('kind','ML')!=r['kind']:
            gap=True
        elif t.get('void'):
            r['void']=True
        elif now<END and now>parse(r['start']) and t.get('result') is not None:
            r.update(win=t['pick']==t['result'],result=t['result'],settled=now.isoformat())
    return dict(rows=rows,seen=now.isoformat(),gap=gap,closed=now>=END)

def report(now):
    if now<START or now>=END+timedelta(days=1):
        return ''
    data=json.loads(Path('previous/ledger.json').read_text())
    s=data['final18']
    final=now>=END
    seen=parse(s['seen'])
    if (final!=s['closed'] or seen>now or (final and seen<END)
            or (not final and now-seen>timedelta(hours=2))):
        raise ValueError('stale')
    lines=['V18 · SANAL · '+('SONUÇ' if final else f"Gün {(now-START).days+1}/30"),
           'ESPN/DraftKings · 1,60–2,00 · tek maç']
    for label,prefix in [('⚽ Futbol','F'),('🏀 NBA','B'),('Toplam','')]:
        a=[r for k,r in s['rows'].items() if k.startswith(prefix)]
        done=[r for r in a if 'win' in r]
        n=len(done)
        w=sum(r['win'] for r in done)
        net=sum(r['price'] for r in done if r['win'])-n
        void=sum(bool(r.get('void')) for r in a)
        pending=len(a)-n-void
        lines.append(label+' · '+(f'{w}/{n} (%{100*w/n:.1f}) · ROI %{100*net/n:+.2f}' if n else 'sonuç yok'))
    lines.append(f'Net {net:+.2f} birim · açık {pending} · iptal {void}')
    if s['gap']:
        lines.append('Kayıt aralığında boşluk var.')
    if final:
        result='Yetersiz veri' if n<100 or pending or s['gap'] else ('Hedef gözlendi' if w>=.8*n and net>0 else 'Hedef karşılanmadı')
        lines.append(result+' · Test bitti. Otomatik uzatma yok.')
    else:
        lines.append('Hedef ≥100 maç, ≥%80 isabet, pozitif net. Bitiş 29 Ocak 03.00 TSİ.')
    return '\n'.join(lines)+'\n'
