"""Offline shadow evaluation. No bets or notifications."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean, median
from urllib.request import urlopen

URL = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard'


def label(row):
    if row['result'] == 'lost':
        return 0
    if row['result'] == 'won' and row['goal_obs_min']:
        if 0 < int(row['goal_obs_min']) - int(row['minute0']) <= 15:
            return 1
    return None


def football(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    print('FUTBOL | 15 dakika |', len(rows), 'gözlem')
    for flag, name in [('1','Sinyal'), ('0','Diğer')]:
        group = [r for r in rows if r['is_signal'] == flag]
        wins = sum(r['result']=='won' for r in group)
        n = wins + sum(r['result']=='lost' for r in group)
        known = [label(r) for r in group if label(r) is not None]
        print(f'{name} | V6 {wins}/{n} | 15 dk içinde gözlenen {sum(known)}/{len(known)} | belirsiz {len(group)-len(known)}')
    # Hold out later settlement days. Remove matches spanning the boundary.
    days = sorted({r['date'][:10] for r in rows})
    if len(days) < 2:
        return
    cut = days[len(days)//2]
    key = lambda r: (r['league'], r['match'])
    later = {key(r) for r in rows if r['date'][:10] >= cut}
    valid = [r for r in rows if label(r) is not None and r['no_data'] != '1']
    train = [r for r in valid if r['date'][:10] < cut and key(r) not in later]
    test = [r for r in valid if r['date'][:10] >= cut]
    if not test or len(set(map(label, train))) < 2:
        print('Model için yeterli veri yok.')
        return
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import brier_score_loss
    def features(r):
        home, away = map(int, r['score0'].split('-'))
        return [home, away, int(bool(r['xg'])), float(r['xg'] or 0)] + [
            int(r[k] or 0) for k in ('minute0','pressure','sot','shots','corners','yc','rc','has_delta')]
    y = list(map(label, train))
    target = list(map(label, test))
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
    model.fit(list(map(features, train)), y)
    prob = model.predict_proba(list(map(features, test)))[:, 1]
    print(f'Test başlangıcı {cut} | eğitim {len(y)} | test {len(test)} | maç adı {len(later)}')
    print(f'Brier (düşük daha iyi) | sabit {brier_score_loss(target,[mean(y)]*len(test)):.4f} | lojistik {brier_score_loss(target,prob):.4f}')
    print('Tüm uygun gözlemler üzerinden geriye dönük karşılaştırma. Tarihler sonuç kaydıdır.')


def halves(event):
    if not event['status']['type']['completed']:
        return
    teams = event['competitions'][0]['competitors']
    if len(teams) != 2:
        return
    totals = [0]*4
    for team in teams:
        points = {q['period']:q.get('value') for q in team.get('linescores', [])}
        for i in range(4):
            p = points.get(i+1)
            if not isinstance(p,(int,float)) or p < 0 or not float(p).is_integer():
                return
            totals[i] += int(p)
    return sum(totals[:2]), sum(totals[2:])


def nba(files):
    games = {}
    for path in files:
        for event in json.loads(Path(path).read_text(encoding='utf8'))['events']:
            pair = halves(event)
            if pair is not None:
                games[event['id']] = pair
    print('NBA | tamamlanmış, dört çeyreği kayıtlı maç', len(games))
    if games:
        errors = [abs(a-b) for a,b in games.values()]
        print(f'İkinci yarı tahmini = ilk yarı toplamı | ortalama mutlak hata {mean(errors):.2f} sayı | medyan {median(errors):.1f}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--football', type=Path)
    parser.add_argument('--nba', nargs='+', default=[])
    parser.add_argument('--download', type=Path, help='ESPN günlük NBA JSON kaydı')
    args = parser.parse_args()
    if args.football:
        football(args.football)
    if args.download:
        with urlopen(URL, timeout=15) as response:
            data = json.load(response)
        if not isinstance(data.get('events'),list):
            raise ValueError('ESPN veri biçimi değişti')
        with args.download.open('x', encoding='utf8') as out:
            json.dump(data,out)
        args.nba.append(args.download)
    if args.nba:
        nba(args.nba)
