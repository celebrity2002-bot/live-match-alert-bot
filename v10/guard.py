import time
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

class Reader:
    """Only read public score feeds. At most three extra requests per run."""
    def __init__(self):
        self.left=3

    def __call__(self,url,timeout):
        try:
            return urlopen(url,timeout=timeout)
        except (URLError, TimeoutError, ConnectionError) as exc:
            if isinstance(exc, HTTPError):
                exc.close()
                if exc.code not in (408,429,500,502,503,504):
                    raise
                delay=(exc.headers or {}).get('Retry-After','2')
                if not delay.isdigit() or int(delay)>4:
                    raise
            else:
                delay='2'
            if not self.left:
                raise
            self.left-=1
            print('V10 geçici hata, sınırlı tekrar',type(exc).__name__)
            time.sleep(max(1,int(delay)))
            return urlopen(url,timeout=min(timeout,5))

def validate(game):
    if game['state'] not in ('pre','in','post') or game['id'] in ('','None',None):
        raise ValueError('invalid state or ID')
    for side in ('home','away'):
        team=game[side]
        points=team['periods']
        if len({q for q,p in points})!=len(points):
            raise ValueError('duplicate period')
        for q,p in points:
            if p is not None and (not isinstance(p,(float,int)) or p<0 or not float(p).is_integer()):
                raise ValueError('invalid points')
        if game['state']=='post' and team['score'] is not None and points and all(p is not None for q,p in points):
            if sum(p for q,p in points)>team['score']:
                raise ValueError('period totals exceed score')
    return game
