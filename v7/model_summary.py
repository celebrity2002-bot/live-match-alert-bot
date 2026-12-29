"""Append the research comparison to the existing daily message, offline."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path


def summary(now, ledger=Path('previous/ledger.json')):
    from v11.trials import panel
    book = {}
    note = 'Basketbol kaydı alınamadı.'
    try:
        data = json.loads(ledger.read_text(encoding='utf8'))
        saved = datetime.fromisoformat(data['last']).astimezone(timezone.utc)
        if not timedelta(0) <= now - saved <= timedelta(hours=2):
            note = 'Basketbol kaydı güncel değil.'
        elif isinstance(data['book'], dict):
            book = data['book']
            note = ''
    except (OSError, KeyError, ValueError, TypeError):
        pass
    try:
        lines = panel(book).splitlines()
    except (TypeError, KeyError, ValueError, AttributeError):
        lines = panel({}).splitlines()
        note = 'Basketbol verisi doğrulanamadı.'
    out = [f'🧪 Birikimli test · {now:%d.%m %H:%M} UTC',
           '⚽ 27.12.2026’dan itibaren · maç başına ilk uygun gözlem',
           'A orta baskı ve isabet · B ilk A’da artan isabet',
           'C beraberlik · D gerideki taraf baskın · E artan korner',
           'C–E için şut ve baskı da artmalı.']
    for line in lines:
        if line.startswith('### Basketbol'):
            out.append('🏀 Son 30 gün · 2. yarı sayı hatası (uzatmasız)')
            if note:
                out.append(note)
                break
            out.append(f'Kayıt {saved:%d.%m %H:%M} UTC')
        elif line.startswith('- ') or line.startswith('Devre arası'):
            out.append(line.replace('MAE model / ilk yarı', 'model / ilk yarı'))
    if not note and 'prematch15' in data:
        try:
            from v11.prematch import report
            out.extend(['',report(data['prematch15'])])
        except (ImportError,KeyError,TypeError,ValueError):
            out.append('V15 özeti eksik.')
    if not note and 'v16' in data:
        try:
            from v11 import markets
            out.extend(['',markets.report(data['v16'],compact=True)])
        except (ImportError,KeyError,TypeError,ValueError):
            out.append('V16 özeti eksik.')
    if not note and 'v17' in data:
        try:
            from v11.context17 import report as pregame
            out.extend(['',pregame(data['v17'])])
        except (ImportError,KeyError,TypeError,ValueError):
            out.append('V17 özeti eksik.')
    out.append('Brier ve sayı hatasında düşük değer daha iyi. Az maçla karar verilmez.')
    return '\n'.join(out)


def append_report(path):
    original = path.read_text(encoding='utf8').rstrip()
    try:
        extra = summary(datetime.now(timezone.utc))
        if len((original + '\n\n' + extra).encode('utf-16-le')) > 8000:
            raise ValueError('length')
    except Exception as exc:
        print('::warning::Model özeti eksik', type(exc).__name__)
        extra = 'Model özeti hazırlanamadı.'
    path.write_text(original+'\n\n'+extra+'\n', encoding='utf8')
    print(extra)


if __name__ == '__main__':
    from v11.final18 import report
    try:
        message = report(datetime.now(timezone.utc))
    except Exception as exc:
        print('::warning::V18',type(exc).__name__)
        message = 'V18 · Güncel kayıt doğrulanamadı. Sonuç çıkarılamaz.'
    archive=message
    if message and Path('previous/ledger.json').exists():
        try:
            trial=json.loads(Path('previous/ledger.json').read_text())['final18']
            archive += '\n--- V18 JSON ---\n'+json.dumps(trial,ensure_ascii=False,indent=2)
        except (ValueError, KeyError, OSError, TypeError):
            print('::warning::V18 arşivi eksik')
    Path('report.txt').write_text(archive,encoding='utf8')
    print(message or 'V18 dönem dışında')



