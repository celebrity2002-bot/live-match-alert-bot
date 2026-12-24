"""GitHub schedule coverage over the last 24 hours. No external notifications."""
import json
import os
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path

def stamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))

def metrics(rows,end):
    start=end-timedelta(days=1)
    runs={r['id']:r for r in rows if start<=stamp(r['created_at'])<end}
    timestamps=sorted(stamp(r['created_at']) for r in runs.values())
    starts=[start,*timestamps,end]
    gap=max((b-a).total_seconds() for a,b in zip(starts,starts[1:]))
    failures=sum(r.get('conclusion') not in ('success',None) for r in runs.values())
    waiting=sum(r.get('conclusion') is None for r in runs.values())
    return len(runs),failures,waiting,round(gap/60,1)

def main():
    end=datetime.now(timezone.utc)
    since=(end-timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    lines=['## V10 • Son 24 saat (UTC) '+end.strftime('%Y-%m-%d %H:%M'),
           'İş | Başlangıç | Tam gün planı | Başarısız/iptal | Devam eden | En uzun boşluk (dk)',
           '---|---:|---:|---:|---:|---:']
    for name,plan,limit in [('bot.yml',289,15),('v7-daily.yml',1,1500),('v8-observe.yml',144,20)]:
        url=f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/{name}/runs?branch=main&event=schedule&created=%3E%3D{since}&per_page=100"
        try:
            raw=subprocess.check_output(['gh','api',url,'--paginate','--slurp'],timeout=15)
            rows=[r for page in json.loads(raw) for r in page['workflow_runs']]
            n,bad,pending,gap=metrics(rows,end)
            lines.append(f'{name} | {n} | {plan} | {bad} | {pending} | {gap}')
            if bad or gap>limit or not n:
                print('::warning::V10',name,'zamanlama veya çalışma kontrolü gerekli')
        except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
            lines.append(f'{name} | sorgu hatası | {plan} | — | — | —')
            print('::warning::V10',name,'geçmiş okunamadı')
    lines.append('\nBoşluk hesabına pencere sınırları dahildir. V6 planına günlük özet de dahildir. Yeni kurulumlarda tam gün henüz dolmamış olabilir.')
    path=Path('snapshot.json')
    if path.exists():
        snap=json.loads(path.read_text())
        feeds=snap['feeds']
        games=[g for d in feeds.values() for g in d.get('games',[])]
        lines.append(f"\nKaynaklar {sum('games' in d for d in feeds.values())}/16 · maç {len(games)} · canlı {sum(g['state']=='in' for g in games)} · bozuk {sum(d.get('invalid',0) for d in feeds.values())} · eksik skor {sum(bool(g.get('missing_score')) for g in games)}")
    text='\n'.join(lines)
    Path('health.md').write_text(text+'\n',encoding='utf8')
    print(text)

if __name__=='__main__':
    main()
