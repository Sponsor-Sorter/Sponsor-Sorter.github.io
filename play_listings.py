"""Watch only the public Google Play product pages for the two announced releases."""
import json
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ARMIES = 'com.fairplaygaming.armiesatwar'
HOLLOW = 'com.sponsorsorter.hollowcrown'
GAMES = {ARMIES: 'Armies at War', HOLLOW: 'Hollow Crown'}
REPO = 'Sponsor-Sorter/Sponsor-Sorter.github.io'
API = 'https://api.github.com/repos/' + REPO + '/contents/availability.json'
BRANCH = 'google-play-availability'


def product(url, package):
    u = urlsplit(url)
    return (u.scheme == 'https' and u.netloc == 'play.google.com'
            and re.fullmatch(r'/store/apps/details(?:/[^/?#]+)?', u.path)
            and parse_qs(u.query).get('id') == [package])


class Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonical = None
        self.payloads = []
        self.collect = False
        self.button = None
        self.install = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical = attrs.get('href')
        if tag == 'script':
            self.collect = attrs.get('type') == 'application/ld+json'
        if tag == 'button':
            self.button = None if 'disabled' in attrs or attrs.get('aria-disabled') == 'true' else []

    def handle_data(self, text):
        if self.collect:
            try:
                value = json.loads(text)
                if isinstance(value, dict):
                    self.payloads.append(value)
            except ValueError:
                pass
        if self.button is not None:
            self.button.append(text)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.collect = False
        if tag == 'button' and self.button is not None:
            if ''.join(self.button).strip() in ('Install', 'Install on more devices'):
                self.install = True
            self.button = None


def matches(html, package, title):
    page = Listing()
    page.feed(html)
    page.close()
    if not (page.install and page.canonical and product(page.canonical, package)):
        return False
    for obj in page.payloads:
        if obj.get('@type') != 'SoftwareApplication' or obj.get('operatingSystem') != 'ANDROID':
            continue
        if not product(obj.get('url', ''), package):
            continue
        if not re.fullmatch(re.escape(title) + r'(?:\s*[:–—-]\s*.+)?', obj.get('name', '').strip(), re.I):
            continue
        if obj.get('author', {}).get('name', '').strip().casefold() != 'fairplay gaming':
            continue
        offers = obj.get('offers', [])
        if isinstance(offers, dict):
            offers = [offers]
        if any(o.get('availability') == 'https://schema.org/InStock' for o in offers):
            return True
    return False


def released(package, title):
    for country in ('AU', 'US'):
        url = 'https://play.google.com/store/apps/details?id=' + package + '&hl=en&gl=' + country
        try:
            req = Request(url, headers={'User-Agent': 'Fairplay-Gaming catalogue listing checker',
                                        'Accept-Language': 'en', 'Accept': 'text/html'})
            with urlopen(req, timeout=18) as resp:
                if resp.status != 200 or not product(resp.url, package):
                    raise ValueError('unexpected destination')
                page = resp.read(6_000_001)
                if len(page) > 6_000_000:
                    raise ValueError('oversized page')
                if matches(page.decode('utf-8'), package, title):
                    print(title, country, 'verified public Install listing')
                    return True
                print(title, country, 'no verified public Install offer')
        except HTTPError as exc:
            print(title, country, 'HTTP', exc.code)
        except Exception as exc:
            print(title, country, 'unverified', type(exc).__name__)
    return False


def validate(state):
    if type(state) != dict or state.get('version') != 1 or type(state.get('available')) != list:
        raise ValueError('invalid state')
    ids = state['available']
    if len(ids) != len(set(ids)) or not set(ids) <= set(GAMES):
        raise ValueError('invalid products')
    return set(ids)


def added(old, check=released):
    return [k for k, title in GAMES.items() if k not in old and check(k, title)]


if __name__ == '__main__':
    from pathlib import Path
    if sys.argv[1:] == ['check']:
        current = validate(json.loads(Path('availability.json').read_text('utf-8')))
        found = added(current)
        print('Previously public:', len(current), 'newly available:', len(found))
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
                for name, pkg in [('armies', ARMIES), ('hollow', HOLLOW)]:
                    print(name + '=' + str(pkg in found).lower(), file=out)
    elif sys.argv[1:] == ['publish']:
        import base64
        # A separate, conditional job can only add known package IDs. Never trust HTML as a URL.
        flags = {ARMIES: os.getenv('ARMIES_READY'), HOLLOW: os.getenv('HOLLOW_READY')}
        found = {key for key, value in flags.items() if value == 'true'}
        if not found:
            raise SystemExit('no positive signal')
        headers = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json',
                   'Content-Type': 'application/json', 'User-Agent': 'Fairplay-Gaming'}
        with urlopen(Request(API + '?ref=' + BRANCH, headers=headers), timeout=20) as response:
            record = json.load(response)
        old = validate(json.loads(base64.b64decode(record['content'])))
        if found - old:
            state = {'version': 1, 'available': sorted(old | found)}
            payload = {'message': 'Record verified public Google Play availability', 'branch': BRANCH,
                       'sha': record['sha'], 'content': base64.b64encode((json.dumps(state)+'\n').encode()).decode()}
            with urlopen(Request(API, headers=headers, method='PUT', data=json.dumps(payload).encode()), timeout=20) as response:
                print('Updated listing record:', json.load(response)['commit']['sha'])
    else:
        raise SystemExit('expected check or publish')
