"""Daily retrospective report. Input timestamps are UTC in V6."""
import csv
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen
from research import URL, halves, label


def report(day, history, board):
    rows = [r for r in history if r['date'][:10] == day]
    signals = [label(r) for r in rows if r['is_signal'] == '1']
    known = [x for x in signals if x is not None]
    rate = f'{sum(known)}/{len(known)} (%{100*mean(known):.1f})' if known else 'ölçülemedi'
    lines = [f'V7 günlük araştırma | {day}', '⚽ Futbol · UTC sonuç günü',
             f'{len(rows)} gözlem, {len(signals)} sinyal',
             f'15 dk içinde gol gözlemi {rate}',
             f'Belirsiz sinyal {len(signals)-len(known)}']
    if not rows:
        lines.append('V6 kaydı yok. Veri akışını kontrol edin.')
    lines.append('🏀 NBA · ABD maç günü')
    if board is None:
        lines.append('ESPN verisi alınamadı.')
    else:
        games = {e['id']: pair for e in board['events'] if (pair := halves(e)) is not None}
        lines.append(f'{len(games)} tamamlanmış ve eksiksiz maç')
        if games:
            error = mean(abs(a-b) for a,b in games.values())
            lines.append(f'İlk yarı toplamıyla ikinci yarı tahmini, ortalama mutlak hata {error:.2f} sayı (uzatmasız)')
    return '\n'.join(lines)


def send(message):
    token = os.environ.get('TOKEN')
    chat = os.environ.get('CHAT')
    if not token or not chat:
        raise SystemExit('Telegram ayarları eksik')
    try:
        data = urlencode(dict(chat_id=chat, text=message)).encode()
        with urlopen(f'https://api.telegram.org/bot{token}/sendMessage', data, timeout=20) as response:
            ok = json.load(response)['ok']
    except Exception:
        ok = False
    if not ok:
        raise SystemExit('Telegram gönderimi doğrulanamadı')


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--send']:
        message=Path('report.txt').read_text().partition('\n--- V18 JSON ---\n')[0].strip()
        if (datetime.now(timezone.utc).strftime('%Y-%m-%d') == '2027-01-29'
                and message.startswith(('V18 · SANAL · SONUÇ', 'V18 · Güncel kayıt doğrulanamadı'))):
            send(message)
    else:
        day = (datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat()
        try:
            with urlopen(URL+'?dates='+day.replace('-', ''), timeout=25) as response:
                board = json.load(response)
            if not isinstance(board.get('events'), list):
                raise ValueError()
            Path('nba.json').write_text(json.dumps(board))
        except (OSError, ValueError, AttributeError):
            board = None
        with open('signal_history_v2.csv', encoding='utf-8-sig', newline='') as f:
            message = report(day, csv.DictReader(f), board)
        Path('report.txt').write_text(message+'\n')
        print(message)
