"""Site half of the daily sim audit (Dec 10; the sim half is audit.py in each sim repo). Read-only.

  python tools/site_audit.py            serves this checkout locally (git pull first; it is what Vercel deploys)
  python tools/site_audit.py --url U    checks a running site instead

Opens the Sim Ledger and Ace pages on a phone and a desktop viewport and reports:
- page errors (JavaScript exceptions) on every view;
- a minus number shown green or a plus number shown red (Nov 19: Ace's live units were green at -1.98u);
- a "until the <date> review" label whose date has passed (Dec 10: "staking paused (Dec 8 review)" read stale);
- a board that hasn't updated: NBA index older than 30 h, NFL older than 8 days;
- the season record on the site disagreeing with the sum of the ledger rows (more than 0.25u apart).
Prints findings; nothing found prints NOTHING FOUND.
"""
import argparse, datetime as dt, json, re, urllib.request

VIEWS = ['sim.html#nba/slate', 'sim.html#nba/ledger', 'sim.html#nba/parlays', 'sim.html#nba/build', 'sim.html#nba/report',
         'sim.html#nfl/slate', 'sim.html#nfl/ledger', 'sim.html#nfl/parlays', 'sim.html#nfl/build', 'sim.html#nfl/report',
         'ace.html']
MON = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}

COLOR_JS = r"""() => {
  const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const probe = document.createElement('i'); document.body.appendChild(probe);
  probe.style.color = css('--green-text'); const G = getComputedStyle(probe).color;
  probe.style.color = css('--red-text'); const R = getComputedStyle(probe).color; probe.remove();
  const out = [];
  for (const e of document.querySelectorAll('body *')) {
    if (e.children.length || !e.offsetParent) continue;
    const t = e.textContent.trim();
    if (!/^[−-]\s?[\d.,]+(u|%)/.test(t) && !/^\+[\d.,]+(u|%)/.test(t)) continue;
    const c = getComputedStyle(e).color, neg = /^[−-]/.test(t);
    if ((neg && c === G) || (!neg && c === R)) out.push(t + ' (in .' + ((e.closest('[class]') || e).className || '?') + ')');
  }
  return out.slice(0, 5);
}"""


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r: return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--url', default='')
    a = ap.parse_args()
    if a.url: base = a.url.rstrip('/')
    else:                       # default: serve this repo's checkout locally (what Vercel deploys; the cloud sessions
        import http.server, threading, os, functools          # can't reach cccenter.vercel.app through their proxy)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *x): pass
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=root))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{srv.server_address[1]}'
    out = []
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(dt.timezone(dt.timedelta(hours=-5))).date()
    # data checks
    for lg, hours in (('nba', 30), ('nfl', 24 * 8)):
        try:
            idx = get(f'{base}/sim/{lg}/index.json')
            up = dt.datetime.fromisoformat(idx['updated'])
            if now - up > dt.timedelta(hours=hours):
                out.append(f"{lg.upper()} board last updated {up.astimezone(dt.timezone(dt.timedelta(hours=-5))):%b %d %I:%M %p} ET (over {hours} h ago)")
            led = get(f'{base}/sim/{lg}/ledger.json')['rows']
            s = sum(r['units'] or 0 for r in led if r['kind'] == 'bet' and r['result'])
            if abs(s - idx['season']['bets']['units']) > 0.25:
                out.append(f"{lg.upper()} season bets on the site {idx['season']['bets']['units']:+.2f}u vs the ledger rows {s:+.2f}u")
            night = sorted(idx['nights'], key=lambda n: n.get('id', n.get('night', '')))[-1] if idx.get('nights') else None
            nid = night.get('id') or night.get('night') if night else None
            if nid:
                txt = json.dumps(get(f'{base}/sim/{lg}/{nid}.json'))
                for mo, dd in set(re.findall(r'until the ([A-Z][a-z]{2}) (\d{1,2}) review', txt)):
                    d_ = dt.date(today.year if MON[mo.lower()] >= today.month - 6 else today.year + 1, MON[mo.lower()], int(dd))
                    if d_ < today: out.append(f"{lg.upper()} {nid}: label says 'until the {mo} {dd} review', a date that has passed")
        except Exception as e:
            out.append(f"{lg.upper()} data check failed: {e.__class__.__name__}: {str(e)[:120]}")
    # pages
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, opt in (('phone', p.devices['iPhone 13']), ('desktop', dict(viewport=dict(width=1440, height=1000)))):
            c = b.new_context(**opt)
            c.add_init_script("try{localStorage.setItem('simi','1')}catch(e){}")   # skip the first-visit intro
            pg = c.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)[:160]))
            for v in VIEWS:
                errs.clear()
                try:
                    pg.goto(f'{base}/{v}', wait_until='networkidle', timeout=60000); pg.wait_for_timeout(1500)
                except Exception as e:
                    out.append(f"{name} {v}: did not load ({e.__class__.__name__})"); continue
                for e in errs: out.append(f"{name} {v}: page error: {e}")
                for t in pg.evaluate(COLOR_JS): out.append(f"{name} {v}: wrong color on {t}")
                if pg.evaluate('document.documentElement.scrollWidth > innerWidth + 1'):
                    out.append(f"{name} {v}: page scrolls sideways")
            c.close()
        b.close()
    print('SITE AUDIT')
    for x in out: print('- ' + x)
    if not out: print('NOTHING FOUND')


if __name__ == '__main__':
    main()
