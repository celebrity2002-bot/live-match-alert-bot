"""Check the time of the last successful LiveScore fetch, not the cron trigger."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def age_minutes(state, now):
    raw = state.get('v6', {}).get('last_scan_utc')
    if not raw:
        return None
    age = (now - datetime.fromisoformat(raw)).total_seconds() / 60
    if age < -1:
        raise ValueError('Gelecek tarihli tarama kaydı')
    return max(age, 0)


def due(age):
    return age is None or age >= 10


if __name__ == '__main__':
    state = json.loads(Path('state.json').read_text(encoding='utf8'))
    age = age_minutes(state, datetime.now(timezone.utc))
    label = 'henüz yok' if age is None else f'{age:.1f} dakika önce'
    message = f'V6 son doğrulanmış veri alımı: {label}. Yedek gerekli: {due(age)}'
    print(message)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
        print(message, file=f)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        print('due='+str(due(age)).lower(), file=f)
