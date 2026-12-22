"""Build the static site into docs/ (GitHub Pages):
  index.html          today's board (MLB + NFL tabs)
  days/<date>.html    a past MLB slate with results graded in
  nfl/<week>.html     an NFL week with results graded in
  track.html          paper-bet ledger (bets live in your browser) + model strategies scored at fair odds
"""
import json, os, glob, datetime, math
HERE = os.path.dirname(os.path.abspath(__file__)); BT = os.path.join(HERE, 'backtest'); SITE = os.path.join(HERE, 'docs')
for d in ('', 'days', 'nfl'): os.makedirs(os.path.join(SITE, d), exist_ok=True)
J = lambda p: json.load(open(p, encoding='utf-8'))
jd = lambda o: json.dumps(o).replace('</', '<' + chr(92) + '/')
board = J(os.path.join(HERE, 'output', 'board.json'))
today = (board['mlb'][0].get('date') or board['mlb'][0]['time'][:10]) if board['mlb'] else datetime.date.today().isoformat()

# ---------- assemble history ----------
days = {}
for lock in sorted(glob.glob(os.path.join(BT, 'pred_*.json'))):
    date = os.path.basename(lock)[5:15]; rows = J(lock)
    rp = os.path.join(BT, f'res_{date}.json'); res = J(rp) if os.path.exists(rp) else {}
    graded_games = set(res.get('_games', []))
    for r in rows:
        r['date'] = date
        g = res.get(str(r['id']))
        if r.get('gamePk') in graded_games or (g is not None and not r.get('gamePk')):
            if g and g['pa'] > 0: r['hit'] = 1 if g['hr'] > 0 else 0; r['actual'] = g['hr']; r['actualPA'] = g['pa']
            else: r['hit'] = None; r['dnp'] = True
        else: r['hit'] = None
    days[date] = rows
weeks = {}
for lock in sorted(glob.glob(os.path.join(BT, 'nfl_*.json'))):
    wk = os.path.basename(lock)[4:-5]; rows = J(lock)
    rp = os.path.join(BT, f'nflres_{wk}.json'); res = J(rp) if os.path.exists(rp) else {}
    graded_games = set(res.get('_games', []))
    for r in rows:
        r['date'] = wk
        if r['eventId'] in graded_games:
            g = res.get(str(r['id']))
            if g: r['hit'] = 1 if g['td'] > 0 else 0; r['actual'] = g['td']
            else: r['hit'] = 0; r['actual'] = 0; r['dnp'] = True   # on roster, no touches
        else: r['hit'] = None
    weeks[wk] = rows
import unicodedata, re as _re
_norm = lambda x: _re.sub(r'[^a-z ]', '', unicodedata.normalize('NFD', x or '').encode('ascii', 'ignore').decode().lower()).strip()
def _implied(o): return (-o) / (-o + 100) if o < 0 else 100 / (o + 100)
PUBLIC_BOOKS = ('draftkings', 'fanduel', 'betmgm', 'espnbet', 'fanatics', 'williamhill_us', 'betrivers')
SHARP_BOOKS = ('bovada', 'betonlineag', 'pinnacle', 'lowvig', 'betus', 'mybookieag')
def book_skew(books):
    """retail implied % minus offshore implied %: positive = public books are shorter = the crowd is on him."""
    pub = [_implied(o) for b, o in books.items() if b in PUBLIC_BOOKS]; shp = [_implied(o) for b, o in books.items() if b in SHARP_BOOKS]
    if not pub or not shp: return None
    return round(max(-5.0, min(5.0, (sum(pub) / len(pub) - sum(shp) / len(shp)) * 100)), 1)   # capped: a stale book is not the crowd
_LOCALTZ = datetime.datetime.now().astimezone().tzinfo
def _snap_utc(at): return datetime.datetime.fromisoformat(at).replace(tzinfo=_LOCALTZ).astimezone(datetime.timezone.utc)
def _start_utc(r):
    t = r.get('time') or ''
    try: return datetime.datetime.fromisoformat(t.replace('Z', '+00:00'))
    except ValueError: return None
def _pregame(snaps, r):
    """only snapshots taken before this player's game started (in-game prices are contaminated by the outcome)"""
    st = _start_utc(r)
    return [sn for sn in snaps if st is None or _snap_utc(sn['at']) <= st]   # nothing pre-game = no crowd number (never leak an in-game price)
def attach_odds(rows, date, sport):
    """Book odds from the latest snapshot of that date (closing line), movement vs the first snapshot -> heat bump."""
    if sport == 'NFL':
        # Touchdown props are pulled only three times a week (odds.py NFL_WINDOWS), so read the whole week's snapshots, oldest first, instead of today's file.
        snaps = []
        for back in range(8, -1, -1):
            fp = os.path.join(BT, f"odds_{(datetime.date.today() - datetime.timedelta(days=back)).isoformat()}.json")
            if os.path.exists(fp): snaps += [sn for sn in J(fp) if sn.get('NFL')]
        if not snaps: return
    else:
        sp = os.path.join(BT, f'odds_{date}.json')
        if not os.path.exists(sp): return
        snaps = J(sp)
    def usable(r):
        pre = _pregame(snaps, r)
        if sport != 'NFL': return pre
        # a snapshot prices a player's NEXT game, so only count ones taken after his previous game: within 3.5 days of a Thursday kickoff, 5.5 days otherwise
        st = _start_utc(r)
        if st is None: return pre
        lim = (3.5 if st.weekday() in (3, 4) else 5.5) * 86400
        return [sn for sn in pre if (st - _snap_utc(sn['at'])).total_seconds() <= lim]
    for r in rows:
        nm = _norm(r['name']); first, last, lastbooks = {}, {}, {}; use = usable(r)
        for sn in use:                                 # latest PRE-GAME sighting wins; first sighting = the opener
            for k2, o in sn.get(sport, {}).items():
                first.setdefault(k2, o); last[k2] = o; lastbooks[k2] = sn.get('books', {}).get(sport, {}).get(k2, lastbooks.get(k2, {}))
        o = last.get(nm)
        if o is None: continue
        r['book'] = o
        bks = lastbooks.get(nm, {})
        r['onFliff'] = 'fliff' in bks
        r['bookUsed'] = 'fliff' if 'fliff' in bks else 'underdog' if 'underdog' in bks else 'best'
        if bks: r['bestBook'] = max(bks.values()); r['bestAt'] = max(bks, key=bks.get)
        sk = book_skew(bks)
        if sk is not None:
            r['skew'] = sk
            r['heat'] = round(min(100, max(0, r['heat'] + (12 if sk >= 2.5 else 6 if sk >= 1.2 else -6 if sk <= -1.2 else 0))))
            r.setdefault('notes', []).append(f"book skew {sk:+.1f} pts (retail books vs offshore; + = public money on him)")
        if nm in first and len(use) > 1:
            mv = (_implied(o) - _implied(first[nm])) * 100   # + = price shortened = money came in
            r['move'] = round(mv, 1)
            r['heat'] = round(min(100, max(0, r['heat'] + (15 if mv >= 3 else 8 if mv >= 1.5 else -8 if mv <= -1.5 else 0))))
            r.setdefault('notes', []).append(f"line moved {first[nm]:+d} -> {o:+d} ({mv:+.1f} pts implied)")
def attach_kalshi(rows, date, sport):
    """Kalshi = the public's own price with money behind it. yes price -> crowd %; volume -> how many are on him."""
    kp = os.path.join(BT, f'kalshi_{sport.lower()}_{date}.json')
    if not os.path.exists(kp): return
    snaps = J(kp)
    allv = sorted(v['vol'] for sn in snaps for v in sn['markets'].values()); top = allv[int(len(allv) * 0.75)] if allv else 0
    for r in rows:
        ms, first = {}, {}
        for sn in _pregame(snaps, r):                  # last PRE-GAME price and volume; in-game prices know the outcome
            for nm, m in sn['markets'].items(): first.setdefault(nm, m); ms[nm] = m
        k = ms.get(_norm(r['name']))
        if not k: continue
        r['kalshi'] = k['yes']; r['kvol'] = k['vol']; r['koi'] = k['oi']
        # Point-in-time 'big name' line: top third of everyone's Kalshi dollars as they stood at HIS last pre-game snapshot. Until 2026-09-19 the cutoff was
        # recomputed at every build from end-of-day money, so a finished game's tier could change after the fact and the record looked better than anything you could bet.
        _pv = sorted(m['vol'] for m in ms.values() if m.get('vol'))
        r['bigCut'] = _pv[2 * len(_pv) // 3] if len(_pv) >= 9 else None
        ask = k.get('ask') or (k['yes'] + 0.01)
        if 0 < ask < 1:
            r['sportsbook'] = r.get('book'); r['book'] = round(-100 * ask / (1 - ask)) if ask >= .5 else round(100 * (1 - ask) / ask); r['bookUsed'] = 'robinhood'; r['onFliff'] = False
        gap = (k['yes'] - r['prob']) * 100                      # crowd above the model = they love him more than the numbers do
        bump = (12 if gap >= 6 else 6 if gap >= 3 else -6 if gap <= -3 else 0) + (10 if k['vol'] >= top and k['vol'] > 0 else 0)
        if _norm(r['name']) in first and len(snaps) > 1:
            km = (k['yes'] - first[_norm(r['name'])]['yes']) * 100; r['kmove'] = round(km, 1); bump += 8 if km >= 3 else -5 if km <= -3 else 0
        r['heat'] = round(min(100, max(0, r['heat'] + bump)))
        r.setdefault('notes', []).append(f"Kalshi: crowd says {k['yes'] * 100:.0f}% (model {r['prob'] * 100:.0f}%), ${k['vol']:,} traded" + (f", moved {r['kmove']:+.1f} pts" if 'kmove' in r else ''))
def attach_team_money_nfl(rows):
    """Touchdown verdict inputs: teamPub = share of the crowd's MONEYLINE dollars on this player's team, from the trade tape (frozen at kickoff);
    teamFav = his team is the model's favorite. Weeks 1-3, 264 priced players: on a team with 65%+ of the public's money 31% scored vs a 28% price (+22% ROI);
    on the underdog 15% vs 21% (-29%); public under 50% on his team 18% vs 22% (-20%). Same shape as the home-run finding."""
    games = {}
    for f in glob.glob(os.path.join(BT, 'ml_2026_wk*.json')):
        for g in J(f): games[str(g.get('eventId'))] = g
    for r in rows:
        g = games.get(str(r.get('eventId')))
        if not g or r.get('team') not in (g.get('home'), g.get('away')): continue
        home = r['team'] == g['home']; tp = g.get('takerPubHome')
        if tp is None and g.get('pubHome') is not None: tp = g['pubHome']
        if tp is not None: r['teamPub'] = round(tp if home else 1 - tp, 3)
        r['teamFav'] = (g['model'] >= .5) == home
    # From 2026-10-16 the touchdown verdict keys off two more inputs (see the NFL verdict in BOARD_JS):
    #   spTeam = share of the crowd's SPREAD tape $ on his team (Robinhood's main line, frozen at kickoff), spTape = that market's total tape $
    #   gp26 / td26 / lastTD = his 2026 games played, games with a TD, and whether he scored in his last game, from graded weeks before this one only
    lines, form = {}, {}
    for r in rows:
        tag = r.get('week') or r.get('date') or ''
        if '_wk' not in tag: continue
        if tag not in lines:
            lf = os.path.join(BT, f'lines_{tag}.json'); lines[tag] = {str(x.get('eventId')): x for x in J(lf)} if os.path.exists(lf) else {}
            pre, n = tag[:tag.index('_wk') + 3], int(tag[tag.index('_wk') + 3:]); fm = {}
            for w in range(1, n):
                rp = os.path.join(BT, f'nflres_{pre}{w}.json')
                if not os.path.exists(rp): continue
                for pid, g in J(rp).items():
                    if pid.startswith('_') or not isinstance(g, dict) or g.get('played') is False: continue
                    f = fm.setdefault(pid, {'gp': 0, 'td': 0, 'last': None}); f['gp'] += 1; f['td'] += 1 if g.get('td', 0) > 0 else 0; f['last'] = 1 if g.get('td', 0) > 0 else 0
            form[tag] = fm
        sp = (lines[tag].get(str(r.get('eventId'))) or {}).get('spread') or {}
        fv, dg = sp.get('tapeFav$') or 0, sp.get('tapeDog$') or 0
        if sp.get('fav') and fv + dg and r.get('team') in (sp.get('fav'), sp.get('dog')):
            r['spTeam'] = round((fv if r['team'] == sp['fav'] else dg) / (fv + dg), 3); r['spTape'] = round(fv + dg)
        f = form[tag].get(str(r.get('id')))
        r['gp26'], r['td26'], r['lastTD'] = (f['gp'], f['td'], f['last']) if f else (0, 0, None)

def attach_team_money(rows, date):
    """Inputs for the home-run verdict. The moneyline lock is frozen at first pitch, so nothing in-game leaks in.
    teamPub = share of the Kalshi/Robinhood MONEYLINE dollars on this hitter's team; teamFav = his team is the priced favorite;
    big = top third of all hitters' Kalshi home-run dollars as of HIS last pre-game snapshot (live for unstarted games, frozen once his game starts)."""
    mp = os.path.join(BT, f'ml_{date}.json')
    games = {str(g.get('gamePk')): g for g in J(mp)} if os.path.exists(mp) else {}
    for r in rows:
        cut = r.get('bigCut')                                          # set in attach_kalshi from his own last pre-game snapshot, so it never moves once his game starts
        r['big'] = bool(cut and r.get('kvol') and r.get('kalshi') and r['kvol'] >= cut)
        g = games.get(str(r.get('gamePk')))
        if not g or r.get('team') not in (g.get('home'), g.get('away')): continue
        home = r['team'] == g['home']
        if g.get('pubHome') is not None: r['teamPub'] = round(g['pubHome'] if home else 1 - g['pubHome'], 3)
        kh, ka = g.get('kalshi'), g.get('kalshiAway')
        if kh is not None:
            pr = kh if home else (ka if ka is not None else 1 - kh); r['teamPrice'] = round(pr, 3); r['teamFav'] = pr >= 0.5

def attach_kalshi_nfl(rows):
    """NFL rows span several dates in a week; merge every kalshi_nfl_<date>.json whose date falls in the week, per-player pre-game price."""
    import glob as _g
    files = sorted(_g.glob(os.path.join(BT, 'kalshi_nfl_*.json')))
    if not files or not rows: return
    times = [r['time'][:10] for r in rows if r.get('time')]
    lo, hi = min(times), max(times)
    snaps = []
    for fp in files:
        d = os.path.basename(fp)[11:21]
        if lo[:10] <= d <= hi[:10] or (datetime.date.fromisoformat(lo) - datetime.timedelta(days=1)).isoformat() <= d <= (datetime.date.fromisoformat(hi) + datetime.timedelta(days=1)).isoformat():
            snaps += J(fp)
    if not snaps: return
    snaps.sort(key=lambda sn: sn['at'])
    allv = sorted(v['vol'] for sn in snaps for v in sn['markets'].values()); top = allv[int(len(allv) * 0.75)] if allv else 0
    for r in rows:
        ms, first = {}, {}
        for sn in _pregame(snaps, r):
            for nm, m in sn['markets'].items(): first.setdefault(nm, m); ms[nm] = m
        k = ms.get(_norm(r['name']))
        if not k: continue
        r['kalshi'] = k['yes']; r['kvol'] = k['vol']; r['koi'] = k['oi']
        ask = k.get('ask') or (k['yes'] + 0.01)
        if 0 < ask < 1:
            r['sportsbook'] = r.get('book'); r['book'] = round(-100 * ask / (1 - ask)) if ask >= .5 else round(100 * (1 - ask) / ask); r['bookUsed'] = 'robinhood'; r['onFliff'] = False
        gap = (k['yes'] - r['prob']) * 100
        bump = (12 if gap >= 6 else 6 if gap >= 3 else -6 if gap <= -3 else 0) + (10 if k['vol'] >= top and k['vol'] > 0 else 0)
        if _norm(r['name']) in first and len(snaps) > 1:
            km = (k['yes'] - first[_norm(r['name'])]['yes']) * 100; r['kmove'] = round(km, 1); bump += 8 if km >= 3 else -5 if km <= -3 else 0
        r['heat'] = round(min(100, max(0, r['heat'] + bump)))
        r.setdefault('notes', []).append(f"Kalshi/Robinhood: crowd says {k['yes'] * 100:.0f}% (model {r['prob'] * 100:.0f}%), ${k['vol']:,} traded" + (f", moved {r['kmove']:+.1f} pts" if 'kmove' in r else ''))
for _d, _rows in days.items(): attach_odds(_rows, _d, 'MLB'); attach_kalshi(_rows, _d, 'MLB'); attach_team_money(_rows, _d)
for _w, _rows in weeks.items(): attach_odds(_rows, today, 'NFL'); attach_kalshi_nfl(_rows); attach_team_money_nfl(_rows)
attach_odds(board['nfl'], today, 'NFL'); attach_kalshi_nfl(board['nfl']); attach_team_money_nfl(board['nfl']); attach_odds(board['mlb'], today, 'MLB'); attach_kalshi(board['mlb'], today, 'MLB'); attach_team_money(board['mlb'], today)
slim = lambda r: {k: r.get(k) for k in ('sport', 'id', 'name', 'team', 'game', 'time', 'prob', 'fair', 'heat', 'hit', 'actual', 'dnp', 'date', 'pos', 'slot', 'lineupPosted', 'lateLock', 'book', 'move', 'skew', 'onFliff', 'bookUsed', 'bestBook', 'bestAt', 'kalshi', 'kvol', 'kmove', 'sportsbook', 'big', 'teamPub', 'teamFav', 'probRaw', 'spTeam', 'spTape', 'gp26', 'td26', 'lastTD')}
HISTORY = [slim(r) for rows in days.values() for r in rows] + [slim(r) for rows in weeks.values() for r in rows]
_mlb = os.path.join(BT, 'mlboard.json'); MLH = json.load(open(_mlb, encoding='utf-8')) if os.path.exists(_mlb) else []   # written by build_ml.py

# ---------- templates ----------
FONTS = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;800&family=IBM+Plex+Sans:wght@400;600;700&family=IBM+Plex+Mono:wght@400;600&display=swap">'
CSS = r"""<style>:root{--bg:#0b0d10;--panel:#14181e;--line:#232a33;--ink:#e6e9ee;--mute:#8a94a3;--acc:#ffb020;--good:#2fd47a;--bad:#ff4d5e;--warn:#ffb020;--blue:#4aa3ff;--font:"IBM Plex Sans",ui-sans-serif,system-ui,"Segoe UI",sans-serif;--mono:"IBM Plex Mono",ui-monospace,Menlo,Consolas,monospace;--disp:"Barlow Condensed","Arial Narrow",Impact,sans-serif;color-scheme:dark}
*{box-sizing:border-box}body{background:var(--bg);color:var(--ink);font-family:var(--font);margin:0;padding:0 0 60px;font-size:14px}
header{padding:18px 26px 12px;border-bottom:1px solid var(--line);display:flex;flex-wrap:wrap;gap:8px 18px;align-items:baseline}
h1{margin:0;font-family:var(--disp);font-size:34px;font-weight:800;letter-spacing:1.5px;line-height:1}h1 span{color:var(--acc)}h1 a{color:inherit;text-decoration:none}
.sub{color:var(--mute);font-size:13px}

.tabs{display:flex;gap:6px;padding:14px 26px 0}
.tab{font-family:var(--disp);font-size:17px;letter-spacing:.6px;text-transform:uppercase;padding:8px 16px;border:1px solid var(--line);border-bottom:none;border-radius:8px 8px 0 0;background:var(--panel);color:var(--mute);cursor:pointer;font-weight:600}
.tab.on{color:var(--ink);background:#1b2129;border-color:#2f3944}
.panel{margin:0 26px;border:1px solid var(--line);background:var(--panel);border-radius:0 10px 10px 10px;padding:14px}
.panel.top{border-radius:10px;margin-top:14px}
.ctl{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px;font-size:13px}
.ctl input[type=text],.ctl input[type=number],.ctl select{background:#0e1115;border:1px solid var(--line);color:var(--ink);padding:6px 8px;border-radius:6px;font:inherit}
.ctl label{color:var(--mute)}.ctl select{background:#0e1115;color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:4px 6px;font:inherit;max-width:320px}
textarea{width:100%;background:#0e1115;color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:8px;font:12px var(--mono);min-height:64px}
details.top5{margin-bottom:14px}.top5 h2{margin:0 0 8px;font-size:15px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px}.card{background:#0e1115;border:1px solid var(--line);border-radius:8px;padding:10px 12px;position:relative}.card .rk{position:absolute;top:8px;right:10px;color:var(--mute);font:600 11px var(--mono)}.card .nm{font-weight:700;font-size:14px}.card .tm{display:block;margin-top:2px}.card .st{display:flex;gap:10px;margin-top:8px;font:12px var(--mono);font-variant-numeric:tabular-nums}.card .st b{display:block;font-size:14px;color:var(--ink)}.card .st span{color:var(--mute)}.card .why{margin-top:8px;font-size:12px;color:var(--mute)}.card.hit{border-color:#2fd47a}.card.miss{border-color:#3a2a2e}.paste{margin-bottom:12px;font-size:13px;color:var(--mute)}details.paste summary{cursor:pointer;color:var(--ink);font-weight:600}
.top3 .card.pick1{box-shadow:inset 3px 0 0 var(--acc)}.top3 .rk{color:var(--ink)}.top3 .card.pick1 .rk{color:var(--acc)}
button{background:#1b2129;border:1px solid #2f3944;color:var(--ink);padding:6px 12px;border-radius:6px;cursor:pointer;font:inherit}button:hover{border-color:var(--acc)}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;min-width:1000px}
th{font-size:11px;text-transform:uppercase;letter-spacing:.6px;position:sticky;top:0;background:#1b2129;text-align:left;padding:8px 8px;border-bottom:1px solid var(--line);color:var(--mute);font-weight:600;cursor:pointer;white-space:nowrap}
th.on{color:var(--acc)}th.r{text-align:right}
td{padding:7px 8px;border-bottom:1px solid #1a2028;vertical-align:middle;white-space:nowrap}
tr.row:hover td{background:#181e26}
td.num{font-family:var(--mono);font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}th.num{text-align:right}td.num .bar{margin-right:6px}th{vertical-align:bottom}
.nm{font-weight:700}.tm{color:var(--mute);font-size:12px}
input.odds,input.pub,input.stk{width:60px;background:#0e1115;border:1px solid var(--line);color:var(--ink);padding:4px 6px;border-radius:5px;font:12px var(--mono);text-align:right}input.stk{width:44px}
span.crowd{font-family:var(--mono);font-size:12px;color:var(--ink);margin-right:6px;white-space:nowrap}span.crowd b{color:var(--acc);font-weight:600}input.pub{width:42px}
input.bet{accent-color:var(--acc);width:16px;height:16px;vertical-align:middle}
.bar{display:inline-block;height:8px;border-radius:4px;background:#2b3440;width:60px;vertical-align:middle;position:relative;overflow:hidden}.bar i{position:absolute;left:0;top:0;bottom:0;background:linear-gradient(90deg,#4aa3ff,#ff4d5e)}
.v{display:inline-block;padding:3px 8px;border-radius:999px;font-size:11px;font-weight:800;letter-spacing:.4px}
.v.FADEdog{background:#3a2a10;color:var(--warn)}.v.BETchalk{background:#123d26;color:var(--good)}.v.BET{background:#123d26;color:var(--good)}.v.LEAN{background:#12304a;color:var(--blue)}.v.AVOID{background:#4a1218;color:var(--bad)}.v.SLEEPER{background:#123d26;color:var(--good)}.v.VALUE{background:#12304a;color:var(--blue)}.v.TRAP,.v.FADE{background:#4a1218;color:var(--bad)}.v.CHALK{background:#463610;color:var(--warn)}.v.PASS,.v.DONE{background:#20262e;color:var(--mute)}.v.STRONGBET{background:#123d26;color:var(--good)}.v.STRONGFADEdog{background:#123d26;color:var(--good)}.v.PASSwait{background:#20262e;color:var(--mute)}.v.BET{background:#12304a;color:var(--blue)}.v.PASSpricedin,.v.PASStooexpensive,.v.PASSnoPinnacle{background:#20262e;color:var(--mute)}
.res{font-family:var(--mono);font-weight:600}.res.y{color:var(--good)}.res.n{color:var(--mute)}.res.d{color:#5b6472}
.pos{color:var(--good)}.neg{color:var(--bad)}
tr.det td{background:#0e1115;color:var(--mute);white-space:normal;font-size:12px;padding:8px 14px 10px}
tr.det .f{display:inline-block;margin:2px 10px 2px 0;font-family:var(--mono)}
.legend{font-size:12px;color:var(--mute);margin:10px 0 0;line-height:1.7;max-width:110ch}.legend b{color:var(--ink)}
.kpi{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px}.kpi div{background:#0e1115;border:1px solid var(--line);border-radius:8px;padding:8px 12px;font-size:12px;color:var(--mute);min-width:96px}.kpi b{display:block;font-size:22px;color:var(--ink);font-family:var(--disp);font-weight:800;letter-spacing:.5px}.kpi b.pos{color:var(--good)}.kpi b.neg{color:var(--bad)}
h2{font-family:var(--disp);font-size:22px;letter-spacing:.8px;text-transform:uppercase;margin:22px 0 10px;color:var(--ink)}h2 small{font-family:var(--font);font-size:12px;color:var(--mute);text-transform:none;letter-spacing:0;margin-left:10px;font-weight:400}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:14px}
.mini table{min-width:0}
svg.chart{width:100%;height:220px;display:block;background:#0e1115;border:1px solid var(--line);border-radius:8px}
.note{font-size:12px;color:var(--mute);line-height:1.6;max-width:90ch}
.empty{padding:22px;color:var(--mute);text-align:center;border:1px dashed var(--line);border-radius:8px}
@media(max-width:700px){header,nav,.tabs,.panel{padding-left:10px;padding-right:10px}.panel{margin-left:6px;margin-right:6px}}
</style>"""

def nav(active, root, sport=None):
    """one bar for every page (navbar.py): sport switch, page, slate picker, then Track / Archive"""
    from navbar import navbar, day_label, week_label
    idx_day = INDEX_DAY if 'INDEX_DAY' in globals() else None; idx_wk = max(weeks, key=lambda t: int(t.split('wk')[1])) if weeks else None
    dl = sorted(days, reverse=True); wl = sorted(weeks, key=lambda t: int(t.split('wk')[1]), reverse=True)   # numeric: as text wk10 < wk9
    slates = {'mlb': [(d, day_label(d) + (' (today)' if d == idx_day else ''), f'{root}index.html#mlb' if d == idx_day else f'{root}days/{d}.html') for d in dl],
              'nfl': [(w, week_label(w) + (' (this week)' if w == idx_wk else ''), f'{root}index.html#nfl' if w == idx_wk else f'{root}nfl/{w}.html') for w in wl]}
    if active in ('track.html', 'archive.html'): return navbar(active[:-5], root)
    fixed = 'mlb' if active.startswith('days/') else 'nfl' if active.startswith('nfl/') else None
    cur = {'mlb': active[5:] if active.startswith('days/') else idx_day, 'nfl': active[4:] if active.startswith('nfl/') else idx_wk}
    return navbar('props', root, slates, cur, fixed)

def head(title, sub, active, root):
    return f'<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>{FONTS}{CSS}<header><h1><a href="{root}index.html">FADE THE <span>CHALK</span></a></h1><div class="sub">{sub}</div></header>{nav(active, root)}'

BOARD_JS = r"""
const $ = s => document.querySelector(s);
let tab = PAGE.tab, sortKey = 'prob', sortDir = -1;
if (window.NAV_SPORT === 'nfl' && (PAGE.rows.nfl || []).length) tab = 'nfl'; else if (window.NAV_SPORT === 'mlb' && (PAGE.rows.mlb || []).length) tab = 'mlb';
// arriving on the today board asking for a sport it has no rows for (e.g. index.html#mlb on an MLB off day): open that sport's latest slate instead
if ((location.hash === '#mlb' || location.hash === '#nfl') && !(PAGE.rows[location.hash.slice(1)] || []).length && window.navFallback && navFallback(location.hash.slice(1))) location.replace(navFallback(location.hash.slice(1)));
window.onNavSport = s => { if (!(PAGE.rows[s] || []).length || !((PAGE.rows.mlb || []).length && (PAGE.rows.nfl || []).length)) return false; tab = s; history.replaceState(null, '', '#' + s); markNav(); render(); };
document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x.dataset.t === tab));
function markNav(){ if (window.navSport) navSport(tab); }
let store = {};
try { store = JSON.parse(localStorage.getItem('ftc_bets') || '{}'); } catch (e) { store = {}; }
function save(){ try { localStorage.setItem('ftc_bets', JSON.stringify(store)); } catch (e) {} }
const norm = s => (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z ]/g, '').replace(/\s+/g, ' ').trim();
const implied = o => { o = +o; if (!o || isNaN(o)) return null; return o < 0 ? (-o) / (-o + 100) : 100 / (o + 100); };
const fmtOdds = o => o > 0 ? '+' + o : '' + o;
const key = r => r.date + '|' + r.sport + ':' + r.id;
// A projected lineup assumes he plays. Part-timers (catchers, platoon bats, rested veterans) often don't: Hunter Goodman topped the list on days he sat.
// playAdj = model % x how often he has really started in his team's last ~10 games. Only applies while the lineup is unposted; a posted lineup means he IS playing.
// r.prob itself is never changed: it stays 'if he plays', which is how results are graded (a scratch is a void, not a miss).
const restRisk = r => r.sport === 'MLB' && !r.lineupPosted && r.startRate != null && r.startRate < 0.9;      // worth calling out on the row
const playAdj = r => (r.sport === 'MLB' && !r.lineupPosted && r.startRate != null) ? r.prob * r.startRate : r.prob;   // applied to every projected hitter: even everyday players sit ~7%
const isPrime = t => { if (!t) return false; const d = new Date(t), tz = { timeZone: 'America/Los_Angeles' }; const day = d.toLocaleString('en-US', { ...tz, weekday: 'short' }), hr = +d.toLocaleString('en-US', { ...tz, hour: 'numeric', hourCycle: 'h23' }); return ['Thu', 'Mon', 'Fri', 'Sat'].includes(day) || (day === 'Sun' && hr >= 17); };
function verdict(r){
  const e = store[key(r)] || {}; const oddsIn = e.odds || r.book; const imp = implied(oddsIn); const edge = imp == null ? null : r.prob - imp;
  const heat = e.pub != null && e.pub !== '' ? +e.pub : r.heat;
  const live = r.hit != null || r.dnp || !/Scheduled|Pre-Game|Warmup|STATUS_SCHEDULED/i.test(r.state || 'Scheduled') || (r.time && new Date(r.time).getTime() <= Date.now());   // locked rows keep their lock-time state, so the clock decides
  let v = 'PASS', why = '';
  if (r.sport === 'MLB') {
    // Home runs, from 2026-09-28 (3,160 hitters with a Robinhood price, 17 slates, checked on both halves of the data):
    //   his team is the priced favorite: 13.5% homered vs 11.7% price (+13%); the underdog: 9.5% vs 10.5% (-14%, -19% in the 2nd half).
    //   lineup slots 3-4 +20%, slots 5-6 -18%; hitters priced under 8c hit 4.7% vs 6.1% (-26%).
    //   BET  = favorite, slot 1-4, 8c+, team has 65%+ of the moneyline money: 19.3% vs 15.1% (+30%; +55% / +12% by half)
    //   LEAN = other favorites at 8c+ outside slots 5-6: about +21%.   AVOID = underdog, under 8c, or slot 5-6: 9.0% vs 9.9% (-11%).
    const tp = r.teamPub, px = r.kalshi != null ? r.kalshi : implied(r.book), sl = r.slot || 0;
    const fav = r.teamFav === true, dog = r.teamFav === false, cheap = px != null && px < .08, mid = sl >= 5 && sl <= 6;
    if (dog || cheap || mid) v = 'AVOID';
    else if (fav && px != null && sl >= 1 && sl <= 4 && tp != null && tp >= .65) v = 'BET';
    else if (fav && px != null) v = 'LEAN';
    why = [dog ? 'his team is the priced underdog' : fav ? 'his team is the favorite' : 'no moneyline for his game yet', tp == null ? '' : Math.round(tp * 100) + '% of the moneyline money on ' + r.team,
           sl ? 'bats ' + sl + (r.lineupPosted ? '' : ' (projected)') + (mid ? ': slots 5-6 have run cold' : '') : '', cheap ? 'priced under 8¢: longshots have hit well under their price' : ''].filter(Boolean).join(' · ');
  } else if (r.sport === 'NFL') {
    // Touchdowns, from 2026-10-05 (729 priced players, weeks 1-4). Week 4 was the first out-of-sample test of the 09-28 rules, and several 'findings'
    // flipped (running backs overall, heavy/light player money, tight ends overall). Only what held in weeks 2, 3 AND 4 is kept:
    //   BET   = WR or TE on the favorite with 50%+ of the moneyline money: 26.3% vs 22.8% price (+26%; wk2 +9%, wk3 +69%, wk4 +14%)
    //   AVOID = quarterbacks, and running backs on the favorite: 24.4% vs 27.2% (-16%; wk2 -9%, wk3 -34%, wk4 -14%)
    //   LEAN  = other WRs/TEs priced under 15c: cheap players have beaten their price overall (+33%) but swing hard week to week (wk2 0 for 29): small stakes.
    // Rebuilt 2026-10-16 on 958 priced player-games (weeks 2-6), every rule scored at Robinhood's price + 1.5c (spread + fee). Nothing beat the price as a
    // forecast out of sample (position, primetime, implied points, player $, moneyline $ all made it worse), so the verdict only flags where the price has been
    // wrong in the same direction every week. The market chases recent touchdowns:
    //   BET   = no TD yet this season in 2+ games, his team has LESS of the crowd's spread $, under 35c: 23.7% scored vs 17.6% cost, +37% on 152 (wk3 +64, wk4 +26, wk5 +25)
    //   AVOID = scored earlier this season but blanked his last game: 23.0% vs 30.4%, -34% on 165 (red every week: -29, -53, -14)
    //   LEAN  = no TD yet in 2+ games, spread money not in yet: +13% on 40. Small.   (Form = games played and TD games from the graded weeks before this one.)
    // Re-checked 2026-12-22 on weeks 3-15 (2,931 priced player-games): BET 75-292, +35.5% (weeks 3-7 +31%, 8-15 +41%; up in 9 of 13 weeks). Added LEANs:
    //   no TD yet, under 35c, on the team with MORE of the spread $: +12% (both halves);  the site's model 5-10 pts above the price: positive in both halves
    //   (10+ above lost: -24%). AVOID stays a 'don't bet YES' (they score a little under their price); betting NO on them was -2%.
    //   Retired: WR/TE on a crowd-backed favorite (-0.1% overall, -31% when the spread crowd was against his team) and every primetime TE (+13% on 38, 2 of 4 weeks).
    const pos = (r.pos || '').slice(0, 2), px = r.kalshi != null ? r.kalshi : implied(r.book), sp = r.spTeam;
    const noTD = r.gp26 >= 2 && r.td26 === 0, cold = r.td26 >= 1 && r.lastTD === 0;
    const medge = r.prob != null && px != null ? r.prob - px : null;   // the site's TD model minus the price
    if (noTD && sp != null && sp < .5 && px != null && px < .35) v = 'BET';
    else if (cold) v = 'AVOID';
    else if (noTD && px != null && px < .35 && (sp == null || sp >= .5)) v = 'LEAN';         // Dec 22: no TD yet on the crowd's team still +12% (both halves)
    else if (medge != null && medge >= .05 && medge < .10) v = 'LEAN';                       // Dec 22: model 5-10 pts above the price; 10+ above lost (-24%)
    why = [noTD ? 'no TD yet in ' + r.gp26 + ' games: the market has been underpricing these' : cold ? 'scored earlier this year, blanked last game: the market has been overpricing these' : r.gp26 ? r.td26 + ' TD games in ' + r.gp26 : 'no 2026 games graded yet',
           sp == null ? 'no spread money yet' : Math.round(sp * 100) + '% of the spread money on ' + r.team + (sp < .5 ? ' (the side the crowd is fading)' : ''),
           noTD && px != null && px >= .35 ? 'priced 35c+: too short for this rule' : '',
           medge != null && medge >= .05 ? 'our model ' + Math.round(r.prob * 100) + '% vs ' + Math.round(px * 100) + 'c' + (medge >= .10 ? ' (10+ above: the model overshoots there, not a lean)' : '') : ''].filter(Boolean).join(' · ');
  } else if (edge != null) {
    if (edge >= .04 && heat < 45) v = 'SLEEPER'; else if (edge >= .03) v = 'VALUE';
    else if (e.pub !== undefined && e.pub !== '' && +e.pub >= 60 && edge < 0) v = 'FADE';
    else if (heat >= 60 && edge <= 0.01) v = 'TRAP';
  } else if (heat >= 65) v = 'CHALK'; else if (r.prob >= .3 && heat < 40) v = 'SLEEPER';
  const nasty = r.prob * 100 + (edge == null ? 0 : edge * 150) - heat * 0.2;
  return { edge, heat, v, why, nasty, imp, live };
}
const COLS = {
  mlb: [['Player','name'],['Slot','slot'],['Game','game'],['vs SP','pitcher'],['Season','hr'],['L15','l15hr'],['Model %','prob'],['Fair','fair'],['Robinhood','odds'],['Edge','edge'],['Heat','heat'],['Crowd $ (Kalshi)','kvol'],['Verdict','v'],['Nasty','nasty'],['Bet','bet'],['Result','hit']],
  nfl: [['Player','name'],['Depth','pos'],['Game','game'],['Line','spread'],['Team imp.','implied'],['2025 TD','prevTD'],['2026 use','use26'],['Share','share'],['Model %','prob'],['Fair','fair'],['Robinhood','odds'],['Edge','edge'],['Heat','heat'],['Crowd $ (Kalshi)','kvol'],['Verdict','v'],['Nasty','nasty'],['Bet','bet'],['Result','hit']]
};
function resultCell(r){
  if (r.dnp) return '<span class="res d">DNP</span>';
  if (r.hit == null) return '<span class="res n">—</span>';
  const line = r.sport === 'MLB' && r.actualPA ? ` <span class="tm">${r.actual} HR / ${r.actualPA} PA</span>` : r.sport === 'NFL' && r.hit != null ? ` <span class="tm">${r.actual} TD</span>` : '';
  return r.hit ? `<span class="res y">✓ ${r.sport === 'MLB' ? 'HR' : 'TD'}${r.actual > 1 ? ' x' + r.actual : ''}</span>${line}` : `<span class="res n">✗</span>${line}`;
}
function render(){ top5(); top3();
  const rows = (PAGE.rows[tab] || []).map(r => ({ r, ...verdict(r) }));
  const q = norm($('#q').value), minp = +$('#minp').value / 100, maxh = +$('#maxh').value, hide = $('#hidedone').checked, only = $('#onlyplays').checked, hidefinal = $('#hidefinal').checked;
  // finished = graded, a final state, or 4+ hours past first pitch / kickoff (the site only rebuilds every few hours, so the clock catches games that ended since)
  const finished = r => r.hit != null || /Final|Game Over|Completed/i.test(r.state || '') || (r.time && Date.now() - new Date(r.time).getTime() > 4 * 3600e3);
  const onlyhits = $('#onlyhits').checked;
  const gameSel = $('#game').value;
  let list = rows.filter(x => (!gameSel || x.r.game === gameSel) && (!hide || !x.live) && (!onlyhits || x.r.hit === 1) && x.r.prob >= minp && x.heat <= maxh && (!only || ['SLEEPER','VALUE','TRAP','FADE','BET','LEAN','AVOID'].includes(x.v)) && (!hidefinal || !finished(x.r)) &&
      (!q || norm(x.r.name).includes(q) || norm(x.r.team).includes(q) || norm(x.r.game).includes(q) || norm(x.r.teamName || '').includes(q)));
  const get = x => ({ nasty: x.nasty, prob: playAdj(x.r), edge: x.edge == null ? -9 : x.edge, heat: x.heat, time: x.r.time, name: x.r.name, slot: x.r.slot, hr: x.r.hr, l15hr: x.r.l15hr, fair: x.r.fair, prevTD: x.r.prevTD, use26: x.r.usage26 ? (x.r.usage26.tgt + x.r.usage26.att) : -1, share: x.r.share, implied: x.r.implied, v: x.v, game: x.r.game, pitcher: x.r.pitcher, pos: x.r.pos, spread: x.r.spread, odds: +(store[key(x.r)]||{}).odds || 0, pub: +(store[key(x.r)]||{}).pub || 0, kvol: x.r.kvol || 0, skew: x.r.skew == null ? -99 : x.r.skew, bet: (store[key(x.r)]||{}).on ? 1 : 0, hit: x.r.hit == null ? -1 : x.r.hit })[sortKey];
  list.sort((a, b) => { const A = get(a), B = get(b); return (A > B ? 1 : A < B ? -1 : 0) * sortDir; });
  const R = new Set(['slot', 'hr', 'l15hr', 'prob', 'fair', 'edge', 'nasty', 'implied', 'prevTD', 'use26', 'share']);
  $('#tbl thead').innerHTML = '<tr>' + COLS[tab].map(([l, k]) => `<th data-k="${k}" class="${k === sortKey ? 'on' : ''} ${R.has(k) ? 'r' : ''}">${l}${k === sortKey ? (sortDir < 0 ? ' ▼' : ' ▲') : ''}</th>`).join('') + '</tr>';
  const tb = $('#tbl tbody'); tb.innerHTML = '';
  const n = { s: 0, v: 0, t: 0, bets: 0, hits: 0, graded: 0, exp: 0, act: 0 };
  for (const x of list) {
    const r = x.r, e = store[key(r)] || {}; if (x.v === 'SLEEPER' || x.v === 'BET') n.s++; if (x.v === 'VALUE' || x.v === 'LEAN') n.v++; if (x.v === 'TRAP' || x.v === 'FADE' || x.v === 'AVOID') n.t++;
    if (e.on) n.bets++; if (r.hit != null) { n.graded++; n.exp += r.prob; n.act += r.hit; }
    const when = new Date(r.time).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
    const tr = document.createElement('tr'); tr.className = 'row';
    const common = `<td>${r.hit === 1 ? '<span class="res y">✓</span> ' : ''}<span class="nm">${r.name}</span> <span class="tm">${r.team}${r.inj ? ' · ' + r.inj : ''}${r.lateLock ? ' · late lock' : ''}</span></td>`;
    const tail = `<td class="num" title="${restRisk(r) ? 'Lineup not posted. He has started ' + r.starts + ' of ' + r.team + "'s last " + r.teamGames + ' games, so ' + (r.prob * 100).toFixed(1) + '% if he plays becomes ' + (playAdj(r) * 100).toFixed(1) + '% once the chance he sits is counted. Sorted by the lower number.' : ''}">${(r.prob * 100).toFixed(1)}%${restRisk(r) ? '<br><span class="tm" style="color:var(--warn)">' + (playAdj(r) * 100).toFixed(1) + '% · starts ' + r.starts + '/' + r.teamGames + '</span>' : ''}</td><td class="num">${fmtOdds(r.fair)}</td>
      <td><input class="odds" data-k="${key(r)}" data-f="odds" value="${e.odds || ''}" placeholder="${r.book ? fmtOdds(r.book) : '+000'}" title="${r.book ? (r.bookUsed === 'robinhood' ? 'Robinhood / Kalshi ask, as American odds' + (r.sportsbook ? '; Fliff ' + fmtOdds(r.sportsbook) : '') : r.bookUsed === 'fliff' ? 'Fliff price (no Robinhood market)' : r.bookUsed === 'underdog' ? 'Underdog price (not on Fliff)' : 'best sportsbook price') + (r.bestBook && r.bestBook > r.book ? ', best ' + fmtOdds(r.bestBook) + ' at ' + r.bestAt : '') + (r.move ? ', moved ' + (r.move > 0 ? '+' : '') + r.move + ' pts' : '') : 'type the book odds'}">${r.book && r.bookUsed === 'robinhood' ? '' : r.book && r.bookUsed === 'fliff' ? '<span class="tm">FL</span>' : r.book && r.bookUsed === 'underdog' ? '<span class="tm">UD</span>' : r.book && r.bookUsed === 'best' ? '<span class="tm">*</span>' : ''}${r.move ? `<span class="tm ${r.move > 0 ? 'neg' : 'pos'}">${r.move > 0 ? '▲' : '▼'}</span>` : ''}</td>
      <td class="num ${x.edge == null ? '' : x.edge >= 0 ? 'pos' : 'neg'}">${x.edge == null ? '—' : (x.edge >= 0 ? '+' : '') + (x.edge * 100).toFixed(1)}</td>
      <td><span class="bar"><i style="width:${x.heat}%"></i></span> <span class="tm">${Math.round(x.heat)}</span></td>
      <td>${r.kalshi != null ? `<span class="crowd" title="Kalshi: the crowd prices him at ${Math.round(r.kalshi * 100)}% with $${r.kvol.toLocaleString()} traded${r.kmove ? ', moved ' + (r.kmove > 0 ? '+' : '') + r.kmove + ' pts' : ''}">${Math.round(r.kalshi * 100)}% <b>$${r.kvol >= 1000 ? Math.round(r.kvol / 1000) + 'k' : r.kvol}</b>${r.kmove ? `<span class="${r.kmove > 0 ? 'neg' : 'pos'}"> ${r.kmove > 0 ? '▲' : '▼'}</span>` : ''}</span>` : r.skew != null ? `<span class="crowd" title="retail books minus offshore, in implied %: positive = crowd on him">skew ${r.skew > 0 ? '+' : ''}${r.skew}</span>` : ''}<input class="pub" data-k="${key(r)}" data-f="pub" value="${e.pub || ''}" placeholder="%" title="type a real public bet % to override"></td>
      <td><span class="v ${x.v}" title="${x.why || ''}">${x.v}</span></td><td class="num">${x.nasty.toFixed(1)}</td>
      <td><input type="checkbox" class="bet" data-k="${key(r)}" data-f="on" ${e.on ? 'checked' : ''} title="paper bet"> <input class="stk" data-k="${key(r)}" data-f="stake" value="${e.stake || ''}" placeholder="1u"></td>
      <td>${resultCell(r)}</td>`;
    if (tab === 'mlb') tr.innerHTML = common + `<td class="num">${r.slot}${r.lineupPosted ? '' : '*'}</td><td class="tm">${r.game.replace(/ at /, ' @ ')}<br>${when}</td><td class="tm">${r.pitcher} (${r.pHand})</td><td class="num">${r.hr} HR / ${r.pa} PA</td><td class="num">${r.l15hr}</td>` + tail;
    else tr.innerHTML = common + `<td>${r.depth || r.pos}</td><td class="tm">${r.game}<br>${when}</td><td class="tm">${r.spread || '—'} / ${r.total || '—'}</td><td class="num">${r.implied}</td><td class="num">${r.prevTD} in ${r.prevGP}g${r.prevTeam && r.prevTeam !== r.team ? ' (' + r.prevTeam + ')' : ''}</td><td class="num" title="${r.usage26 ? 'this season: ' + r.usage26.tgt + ' targets, ' + r.usage26.att + ' carries, ' + r.usage26.td + ' TD in ' + r.usage26.gp + ' g. Usage-based TD share ' + Math.round(r.usage26.share * 100) + '%, weighted ' + Math.round(r.usage26.w * 100) + '% against the 2025 share' : 'not blended yet'}">${r.usage26 ? (r.usage26.tgt ? r.usage26.tgt + ' tgt' : '') + (r.usage26.tgt && r.usage26.att ? ' · ' : '') + (r.usage26.att ? r.usage26.att + ' car' : '') + (!r.usage26.tgt && !r.usage26.att ? '0' : '') + (r.usage26.td ? ' · ' + r.usage26.td + ' TD' : '') : '—'}</td><td class="num">${(r.share * 100).toFixed(0)}%</td>` + tail;
    const det = document.createElement('tr'); det.className = 'det'; det.hidden = true;
    const facts = r.factors ? Object.entries(r.factors).map(([k, v]) => `<span class="f">${k} ${v}</span>`).join('') : '';
    det.innerHTML = `<td colspan="${COLS[tab].length}">${(r.notes || []).filter(Boolean).join(' &nbsp;|&nbsp; ')}<br>${facts}</td>`;
    tr.addEventListener('click', ev => { if (ev.target.tagName !== 'INPUT') det.hidden = !det.hidden; });
    tb.appendChild(tr); tb.appendChild(det);
  }
  let k = `<div>rows<b>${list.length}</b></div><div>bet<b>${n.s}</b></div><div>lean<b>${n.v}</b></div><div>avoid<b>${n.t}</b></div><div>with a price<b>${list.filter(x => x.edge != null).length}</b></div><div>paper bets<b>${n.bets}</b></div>`;
  if (n.graded) k += `<div>graded<b>${n.graded}</b></div><div>model said<b>${n.exp.toFixed(1)}</b></div><div>actually hit<b>${n.act}</b></div>`;
  $('#kpi').innerHTML = k;
  tb.querySelectorAll('input').forEach(i => i.addEventListener('change', () => { const k = i.dataset.k; store[k] = store[k] || {}; store[k][i.dataset.f] = i.type === 'checkbox' ? i.checked : i.value.trim(); if (i.type === 'checkbox' && i.checked) { store[k].sport = tab; } save(); render(); }));
  $('#tbl thead').querySelectorAll('th').forEach(th => th.addEventListener('click', () => { const k = th.dataset.k; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = -1; } render(); }));
}
// ---- top 5 to take: model % first, then what the graded history says (see track page) ----
// Signals kept: hitters priced shorter at retail than at
// Pinnacle (skew > 1) hit 9.6% vs 15%; heavy Kalshi money OVER-delivered (22% vs 15%), so the crowd is never faded here. NFL: RBs beat their number.
let gamesFor = null;
function fillGames(){
  if (gamesFor === tab) return; gamesFor = tab;
  const rows = tab === 'mlb' ? (PAGE.rows.mlb || []) : (PAGE.rows.nfl || []); const seen = new Map();
  for (const r of rows) if (r.game && !seen.has(r.game)) seen.set(r.game, r.time || '');
  const games = [...seen.entries()].sort((a, b) => a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0);
  $('#game').innerHTML = '<option value="">all games (' + games.length + ')</option>' + games.map(([g, t]) => `<option value="${g.replace(/"/g, '&quot;')}">${g}${t ? ' · ' + new Date(t).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' }) : ''}</option>`).join('');
}
// ---- Top 3 plays: ranked by what beat the PRICE, not by model % ----
// Measured on 3,773 graded hitters who had a Robinhood/Kalshi price, 18 slates, flat 1u at that price:
//   verdict BET 18.2% homered vs a 15.8% price (+16.8% ROI, n=391) · LEAN with the model at or above the price
//   16.5% vs 12.7% (+33.0%, n=243) · LEAN overall 14.4% vs 13.6% (+10.8%, n=616) · AVOID 9.2% vs 11.0% (-18.5%, n=2473).
// Inside BET the profit is all in the cheap half: model under 15% +37.0% ROI (n=223) but model 15%+ -10.0% (n=168);
// priced 10-15c +21.8% (n=151); bats 1-2 +21.8% (n=192); lineup already posted +19.6% (n=315) vs projected +5.3% (n=76).
// So this list will deliberately rank a 12% hitter at 13c ABOVE an 18% hitter at 20c. The Top 5 below still ranks by
// model %, which is the opposite read: keep both, they disagree on purpose. AVOID is never ranked here at any price.
// Small samples once sliced (n=46-391 per split, one month of slates), so treat the order as a shortlist, not a lock.
function playScore(r, v, edge){
  let s = 0; const why = [];
  if (tab === 'mlb') {
    if (v === 'BET') { s += 100; why.push('BET: his team is the favourite, bats ' + r.slot + ', 65%+ of the moneyline money (18.2% vs a 15.8% price)'); }
    else if (v === 'LEAN' && edge != null && edge >= 0) { s += 85; why.push('LEAN and the model is at or above the price (16.5% vs 12.7%)'); }
    else if (v === 'LEAN') { s += 40; why.push('LEAN: on the favourite at 8c+, outside slots 5-6 (14.4% vs 13.6%)'); }
    else return null;                                                    // AVOID and PASS never make this list
    if (r.prob < .15) { s += 25; why.push('model under 15%: the cheap half is where this rule made its money (+37% ROI, against -10% for 15%+)'); }
    const px = r.kalshi != null ? r.kalshi : implied(r.book);
    if (px != null && px >= .10 && px < .15) { s += 15; why.push('priced 10-15c, the best-returning bracket (+21.8%)'); }
    if (r.slot >= 1 && r.slot <= 2) { s += 10; why.push('bats 1-2 (+21.8%)'); }
    if (r.lineupPosted) { s += 15; why.push('lineup posted, he is confirmed in'); }
    else { s -= 10; why.push('lineup not posted, slot is projected (projected rows returned +5.3% against +19.6% once posted)'); }
    if (restRisk(r)) { s -= 20; why.push('has started only ' + r.starts + ' of ' + r.team + "'s last " + r.teamGames + ': ' + (r.prob * 100).toFixed(1) + '% if he plays, ' + (playAdj(r) * 100).toFixed(1) + '% counting days off'); }
    if (r.skew != null && r.skew > 1) { s -= 10; why.push('retail books priced shorter than Pinnacle: public money on him'); }
  } else {
    if (v === 'BET') { s += 100; why.push('BET: WR/TE on a crowd-backed favourite (27.9% scored vs a 22.9% price)'); }
    else if (v === 'LEAN') { s += 85; why.push('LEAN: a cheap receiver under 15c; cheap players have beaten their price overall but swing week to week'); }
    else return null;
    if (edge != null && edge >= 0) { s += 15; why.push('model at or above the price'); }
  }
  if (edge != null) s += Math.max(-15, Math.min(15, edge * 200));        // mild tilt on the model's own edge, capped so it can never outvote the rules above
  return { s, why };
}
function top3(){
  const gsel = $('#game').value;
  const rows = (PAGE.rows[tab] || []).filter(r => !gsel || r.game === gsel);
  const now = Date.now();                                                // same 'still takeable' test as top5: the clock decides, locked rows keep their lock-time state
  const pre = r => r.hit == null && !r.dnp && (!r.time || new Date(r.time).getTime() > now) && /Scheduled|Pre-Game|Warmup|STATUS_SCHEDULED/i.test(r.state || 'Scheduled') && (tab === 'nfl' || r.slot);
  const upcoming = PAGE.graded ? [] : rows.filter(pre); const live = upcoming.length > 0;
  const cand = live ? upcoming : rows.filter(r => !r.dnp && (tab === 'nfl' || r.slot));
  const ranked = cand.map(r => { const vd = verdict(r); const sc = playScore(r, vd.v, vd.edge); return sc ? { r, vd, s: sc.s, why: sc.why } : null; })
                     .filter(Boolean).sort((a, b) => b.s - a.s).slice(0, 3);
  const noun = tab === 'mlb' ? 'homers' : 'touchdowns';
  $('#top3h').textContent = live ? 'Top 3 plays to take' : 'Top 3 plays, how they did';
  $('#top3').innerHTML = ranked.length ? ranked.map((x, i) => { const r = x.r, done = r.hit != null, e = x.vd.edge;
    return `<div class="card ${i === 0 ? 'pick1' : ''} ${done ? (r.hit ? 'hit' : 'miss') : ''}"><span class="rk">#${i + 1}</span><span class="nm">${r.name}</span> <span class="v ${x.vd.v}" title="${x.vd.why}">${x.vd.v}</span><span class="tm">${r.team}${tab === 'mlb' && r.slot ? ' · bats ' + r.slot : r.pos ? ' · ' + r.pos : ''} · ${r.game}${r.pitcher ? ' · vs ' + r.pitcher : ''}</span>
      <div class="st"><div><span>model</span><b>${(r.prob * 100).toFixed(1)}%</b></div><div><span>price</span><b>${r.kalshi != null ? Math.round(r.kalshi * 100) + '¢' : r.book ? fmtOdds(r.book) : '—'}</b></div><div><span>edge</span><b class="${e == null ? '' : e >= 0 ? 'pos' : 'neg'}">${e == null ? '—' : (e >= 0 ? '+' : '') + (e * 100).toFixed(1)}</b></div>${done ? `<div><span>result</span><b class="${r.hit ? 'pos' : 'neg'}">${r.hit ? '✓ ' + (tab === 'mlb' ? 'HR' : 'TD') : '✗'}</b></div>` : ''}</div>
      <div class="why">${x.why.join(' · ')}</div></div>`; }).join('')
    : `<div class="empty">${live || !PAGE.graded ? 'No ' + noun + ' clear the price rules on what is left of this slate.' : 'Nothing on this slate cleared the price rules.'}</div>`;
  $('#top3n').textContent = ranked.length ? (tab === 'mlb'
      ? 'Ranked by what beat the PRICE across 18 graded slates (3,773 priced hitters), not by model % — so a cheap hitter the book has too long outranks a bigger name at a short price, and a 15%+ model number counts against a BET rather than for it. AVOID never appears here at any price, and an unposted lineup is marked down.'
      : 'Ranked by what beat the PRICE across weeks 1-4 (729 priced players), not by model %: WR and TE on crowd-backed favourites first (+26%, positive in weeks 2, 3 and 4), then cheap receivers under 15c. Quarterbacks and running backs on the favourite never appear here: they scored 24.4% against a 27.2% price.')
    + ' Each card lists the rule that put it there. The slices behind this are small (one month, 46-391 bets each), so read it as a shortlist, not a lock. The Top 5 below ranks by model % instead and will often disagree.'
    + (live ? ' Started games drop off.' : '') : '';
}
function top5(){
  fillGames();
  const gsel = $('#game').value; const rows = (tab === 'mlb' ? (PAGE.rows.mlb || []) : (PAGE.rows.nfl || [])).filter(r => !gsel || r.game === gsel);
  const now = Date.now();                                                              // locked rows keep the state they had at lock time, so judge 'started' by the clock
  const pre = r => r.hit == null && !r.dnp && (!r.time || new Date(r.time).getTime() > now) && /Scheduled|Pre-Game|Warmup|STATUS_SCHEDULED/i.test(r.state || 'Scheduled') && (tab === 'nfl' || r.slot);
  const upcoming = PAGE.graded ? [] : rows.filter(pre); const live = upcoming.length > 0;   // Today page mid-slate: only games still to come. Graded day page: the whole slate, with results
  const cand = live ? upcoming : rows.filter(r => !r.dnp && (tab === 'nfl' || r.slot));
  const score = r => { let m = 1, why = [];
    // Lineup slot, corrected 2026-09-18. The earlier 1.15x boost for slots 1-2 came from rows locked before lineups posted, where 'slot' was really
    // plate-appearance rank. On 741 hitters with REAL posted lineups: slots 1-2 16.0% vs 14.5% model, 3-4 16.6% vs 14.1%, 7-9 10.5% vs 8.7% (no clean top-of-order edge);
    // slots 5-6 9.7% vs 11.3%, and that one also held in the other half of the data. So: no boost up top, a mild penalty for 5-6. The model already gives leadoff men more plate appearances.
    if (tab === 'mlb') { if (r.slot >= 5 && r.slot <= 6) { m *= 0.9; why.push('slots 5-6 have run a little cold (9.7% vs 11.3% expected)'); } if (r.slot && !r.lineupPosted) why.push('lineup not posted: slot is projected'); }
    else if ((r.pos || '').startsWith('RB')) { m *= 1.1; why.push('RB (beat their number wk 1)'); }
    if (r.skew != null && r.skew > 1) { m *= 0.8; why.push('retail shorter than Pinnacle: public trap'); }
    if (r.kvol != null && r.kvol >= 3500) why.push('heavy Kalshi money, crowd has been right on these');
    if (r.book && implied(r.book) != null && r.prob - implied(r.book) >= .03) why.push('+' + Math.round((r.prob - implied(r.book)) * 100) + ' pts vs the price');
    if (restRisk(r)) why.unshift('has started only ' + r.starts + ' of ' + r.team + "'s last " + r.teamGames + ': ' + (r.prob * 100).toFixed(1) + '% if he plays, ' + (playAdj(r) * 100).toFixed(1) + '% counting days off');
    return { s: playAdj(r) * m, why }; };
  const ranked = cand.map(r => ({ r, ...score(r) })).sort((a, b) => b.s - a.s).slice(0, 5);
  $('#top5h').textContent = tab === 'mlb' ? (live ? 'Top 5 homers to take' : 'Top 5 homers, how they did') : (live ? 'Top 5 touchdowns to take' : 'Top 5 touchdowns, how they did');
  $('#top5').innerHTML = ranked.length ? ranked.map((x, i) => { const r = x.r; const done = r.hit != null;
    const vd = tab === 'mlb' ? verdict(r) : null;
    return `<div class="card ${done ? (r.hit ? 'hit' : 'miss') : ''}"><span class="rk">#${i + 1}</span><span class="nm">${r.name}</span>${vd && vd.v !== 'PASS' ? ` <span class="v ${vd.v}" title="${vd.why}">${vd.v}</span>` : ''}<span class="tm">${r.team}${tab === 'mlb' && r.slot ? ' · bats ' + r.slot : r.pos ? ' · ' + r.pos : ''} · ${r.game}${r.pitcher ? ' · vs ' + r.pitcher : ''}</span>
      <div class="st"><div><span>model</span><b>${(playAdj(r) * 100).toFixed(1)}%</b></div><div><span>Robinhood</span><b>${r.kalshi != null ? Math.round(r.kalshi * 100) + '¢' : r.book ? fmtOdds(r.book) : '—'}</b></div><div><span>crowd $</span><b>${r.kvol != null ? '$' + (r.kvol >= 1000 ? Math.round(r.kvol / 1000) + 'k' : r.kvol) : '—'}</b></div>${done ? `<div><span>result</span><b class="${r.hit ? 'pos' : 'neg'}">${r.hit ? '✓ ' + (tab === 'mlb' ? 'HR' : 'TD') : '✗'}</b></div>` : ''}</div>
      <div class="why">${x.why.length ? x.why.join(' · ') : 'model % alone'}</div></div>`; }).join('') : '<div class="empty">Nothing left to take: every game on this slate has started.</div>';
  $('#top5n').textContent = ranked.length ? (tab === 'mlb' ? 'Ranked by model %, cut for part-time players while lineups are unposted (model % x how often he has actually started lately), nudged down a little for lineup slots 5-6 and for hitters the public has pushed shorter than Pinnacle. Heavy crowd money is a plus, not a fade. The verdict tag on each card is the separate crowd-agreement read.' : 'Ranked by model %, nudged up for running backs and down for players the public has pushed shorter than Pinnacle.') + (live ? ' Started games drop off.' : '') : '';
}
document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => { document.querySelectorAll('.tab').forEach(x => x.classList.remove('on')); t.classList.add('on'); tab = t.dataset.t; history.replaceState(null, '', '#' + tab); markNav(); render(); }));
markNav();
['#q', '#game', '#minp', '#maxh', '#hidedone', '#hidefinal', '#onlyplays', '#onlyhits'].forEach(s => $(s).addEventListener('input', render));
$('#sort').addEventListener('change', () => { sortKey = $('#sort').value; sortDir = sortKey === 'time' ? 1 : -1; render(); });
render();
"""

def board_page(title, sub, active, root, rows_mlb, rows_nfl, graded, tabs=True):
    tab = 'mlb' if rows_mlb else 'nfl'
    tabhtml = ''
    if tabs and rows_mlb and rows_nfl: tabhtml = '<div class="tabs"><div class="tab on" data-t="mlb">MLB Home Runs</div><div class="tab" data-t="nfl">NFL Anytime TD</div></div>'
    date_prefix = (rows_mlb or rows_nfl)[0]['date'] if (rows_mlb or rows_nfl) else ''
    page = {'tab': tab, 'graded': graded, 'rows': {'mlb': rows_mlb, 'nfl': rows_nfl}, 'datePrefix': date_prefix}
    return f"""{head(title, sub, active, root)}{tabhtml}
<div class="panel {'' if tabhtml else 'top'}">
<div class="kpi" id="kpi"></div>
<div class="top5 top3"><h2 id="top3h">Top 3 plays</h2><div class="cards" id="top3"></div><div class="note" id="top3n"></div></div>
<div class="top5"><h2 id="top5h">Top 5 to take</h2><div class="cards" id="top5"></div><div class="note" id="top5n"></div></div>
<div class="ctl">
<label>search <input type="text" id="q" placeholder="player / team / game"></label>
<label>game <select id="game"><option value="">all games</option></select></label>
<label>min model % <input type="number" id="minp" value="0" min="0" max="100" style="width:56px"></label>
<label>max heat <input type="number" id="maxh" value="100" min="0" max="100" style="width:56px"></label>
<label><input type="checkbox" id="hidedone"> hide started games</label>
<label><input type="checkbox" id="hidefinal"> hide finished games</label>
<label><input type="checkbox" id="onlyplays"> only flagged (hide PASS)</label>
<label><input type="checkbox" id="onlyhits"> ✓ only homered / scored</label>
<label>sort <select id="sort"><option value="prob" selected>model %</option><option value="nasty">nasty score</option><option value="edge">edge</option><option value="heat">public heat</option><option value="hit">result</option><option value="time">game time</option></select></label>
</div>
<div class="wrap"><table id="tbl"><thead></thead><tbody></tbody></table></div>
<div class="legend">
<b>Model %</b> = what the numbers say. <b>Fair</b> = the odds that % deserves. <b>Robinhood</b> = the Kalshi/Robinhood ask for his home run market, shown as American odds (a 22¢ contract = +355); hover for Fliff's price. FL = no Robinhood market, Fliff's price shown; UD = Underdog; * = best sportsbook price; hover for the best price and any line move; ▲ = shortened since the morning pull). Type over it if Fliff shows you something different. <b>Edge</b> = model % minus the book's implied %.
<b>Heat</b> = how crowded the bet is: name recognition + hot streak + narrative, then adjusted by two live signals once odds are flowing: <b>line movement</b> (price shortened since the morning pull = money came in) and <b>book skew</b> (DraftKings / FanDuel / MGM pricing him shorter than Bovada / BetOnline = retail crowd is on him). For MLB the Public column shows <b>Kalshi</b>: the prediction-market crowd's own price for him and how many dollars they've put on it; crowd above the model, heavy volume, or a rising price all raise Heat. Typing a real public-bet % overrides all of it.<br>
<b>Model %</b> for home runs is recalibrated from 2026-09-19 (open a row to see the raw number it came from). <b>Home run verdicts</b> (from Sept 28, 3,160 priced hitters): <b>BET</b> = his team is the favorite, he bats 1-4, he costs 8¢ or more, and his team has 65%+ of the moneyline money (19.3% homered against a 15.1% price). <b>LEAN</b> = other hitters on the favorite at 8¢+ outside slots 5-6 (about +21%). <b>AVOID</b> = his team is the underdog, he costs under 8¢, or he bats 5th or 6th (9.0% against 9.9%). <b>PASS</b> = no moneyline for his game yet. <b>Touchdown verdicts</b> (rebuilt Oct 16 on 958 priced player-games, weeks 2-6, scored at Robinhood's price plus 1.5¢ for spread and fee). The price itself is the best forecast: nothing else (position, primetime, team total, money on the player or the moneyline) predicted better out of sample. Where the price has been wrong, it has been wrong the same way every week: <b>the market chases recent touchdowns</b>. <b>BET</b> = he has not scored yet this season in 2+ games, his team has <i>less</i> of the crowd's spread money, and he costs under 35¢ (23.7% scored against a 17.6% cost, +37% on 152 bets; green in weeks 3, 4 and 5). <b>AVOID</b> = he scored earlier this season but blanked his last game (23.0% against 30.4%, -34%, red every week). <b>LEAN</b> = no touchdown yet in 2+ games, but no spread money to read yet. Retired: WR/TE on a crowd-backed favorite (break-even) and every primetime tight end (2 of 4 weeks). Hover a verdict for the reason; the Track page scores the new and old rules side by side. The old heat-based labels are retired: <b>SLEEPER</b> = edge with low heat. <b>VALUE</b> = edge, some heat. <b>TRAP</b> = crowd on him, no edge. <b>FADE</b> = public 60%+ and negative edge. <b>CHALK</b> = hot name, no price entered.
<b>Result</b> fills in as games go final and stays on the page with the crowd money, so hits can be checked against where the public was. <b>Bet</b> = tick to paper-bet him (stake in units, blank = 1u). It's scored on the Track page once the game is final, at the Book odds you typed, or at Fair if you typed none.
</div>
</div>
<script>const PAGE = {jd(page)};{BOARD_JS}</script>"""

TRACK_CSS = '<style>button.rm{background:#1c2430;border:1px solid #2b3440;color:#8a94a3;border-radius:6px;padding:2px 8px;cursor:pointer;font:inherit}button.rm:hover{color:#ff4d5e;border-color:#ff4d5e}</style>'
TRACK_JS = r"""
const isPrime = t => { if (!t) return false; const d = new Date(t), tz = { timeZone: 'America/Los_Angeles' }; const day = d.toLocaleString('en-US', { ...tz, weekday: 'short' }), hr = +d.toLocaleString('en-US', { ...tz, hour: 'numeric', hourCycle: 'h23' }); return ['Thu', 'Mon', 'Fri', 'Sat'].includes(day) || (day === 'Sun' && hr >= 17); };
// same verdict rules as the board pages (build_site.py BOARD_JS verdict), kept in step, so the scorecard grades exactly what the boards show
function verdict(r){
  const imp = o => { o = +o; if (!o || isNaN(o)) return null; return o < 0 ? (-o) / (-o + 100) : 100 / (o + 100); };
  let v = 'PASS'; const tp = r.teamPub;
  if (r.sport === 'MLB') { const px = r.kalshi != null ? r.kalshi : imp(r.book), sl = r.slot || 0;
    if (r.teamFav === false || (px != null && px < .08) || (sl >= 5 && sl <= 6)) v = 'AVOID';
    else if (r.teamFav === true && px != null && sl >= 1 && sl <= 4 && tp != null && tp >= .65) v = 'BET';
    else if (r.teamFav === true && px != null) v = 'LEAN'; }
  else { const px = r.kalshi != null ? r.kalshi : imp(r.book), sp = r.spTeam, noTD = r.gp26 >= 2 && r.td26 === 0, cold = r.td26 >= 1 && r.lastTD === 0;
    const medge = r.prob != null && px != null ? r.prob - px : null;
    if (noTD && sp != null && sp < .5 && px != null && px < .35) v = 'BET';
    else if (cold) v = 'AVOID'; else if (noTD && px != null && px < .35 && (sp == null || sp >= .5)) v = 'LEAN';
    else if (medge != null && medge >= .05 && medge < .10) v = 'LEAN'; }
  return { v };
}
// the touchdown verdict used Oct 5-15, kept so the scorecard keeps comparing it with the new one
function oldTdVerdict(r){ const pos = (r.pos || '').slice(0, 2), tp = r.teamPub; let v = 'PASS';
  if ((r.teamFav === true && tp != null && tp >= .5 && (pos === 'WR' || pos === 'TE')) || (pos === 'TE' && isPrime(r.time))) v = 'BET';
  else if (pos === 'QB' || (pos === 'RB' && r.teamFav === true)) v = 'AVOID'; else if ((pos === 'WR' || pos === 'TE') && r.kalshi != null && r.kalshi < .15) v = 'LEAN';
  return v; }

const H = HISTORY; let store = {};
try { store = JSON.parse(localStorage.getItem('ftc_bets') || '{}'); } catch (e) {}
const byKey = {}; for (const r of H) byKey[r.date + '|' + r.sport + ':' + r.id] = r;
const pay = (odds, stake, hit) => hit ? stake * (odds > 0 ? odds / 100 : 100 / -odds) : -stake;
const fmt = o => o > 0 ? '+' + o : '' + o;
// ---- your paper bets (props from the day pages + moneylines from ml.html) ----
let mlStore = {}; try { mlStore = JSON.parse(localStorage.getItem('ftc_ml_bets') || '{}'); } catch (e) {}
const mlByKey = {}; for (const r of MLH) mlByKey[r.date + '|' + (r.gamePk || r.eventId)] = r;
const ledgerRows = () => {
  const bets = [];
  for (const [k, e] of Object.entries(store)) { if (!e.on) continue; const r = byKey[k]; if (!r) continue;
    const odds = +e.odds || r.book || r.fair, stake = +e.stake || 1; const settled = r.hit != null && !r.dnp;
    bets.push({ kind: 'prop', k, date: r.date, name: r.name, sub: r.team, game: r.game, prob: r.prob, heat: r.heat, odds, stake, atFair: !e.odds && !r.book, settled, hit: r.hit, pnl: settled ? pay(odds, stake, r.hit) : 0, void: !!r.dnp }); }
  for (const [k, e] of Object.entries(mlStore)) { if (!e.on) continue; const r = mlByKey[k]; if (!r) continue;
    const team = r.pick === 'home' ? r.home : r.away, odds = r.pickOdds, stake = +e.stake || 1; const settled = r.pickHit != null && odds != null;
    bets.push({ kind: 'ml', k, date: r.date, name: team + ' ML', sub: r.sport, game: r.away + ' @ ' + r.home + (r.score ? ' · ' + r.score : ''), prob: r.pickProb, heat: r.pubHome == null ? null : Math.round((r.pick === 'home' ? r.pubHome : 1 - r.pubHome) * 100), odds: odds == null ? 0 : odds, stake, atFair: false, settled, hit: r.pickHit, pnl: settled ? pay(odds, stake, r.pickHit) : 0, void: false, noPrice: odds == null }); }
  bets.sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0); return bets; };
let bets = [], settled = [];
function renderLedger(){
  bets = ledgerRows(); settled = bets.filter(b => b.settled); const units = settled.reduce((s, b) => s + b.pnl, 0); const staked = settled.reduce((s, b) => s + b.stake, 0);
  document.querySelector('#mykpi').innerHTML = `<div>paper bets<b>${bets.length}</b></div><div>settled<b>${settled.length}</b></div><div>record<b>${settled.filter(b => b.hit).length}-${settled.filter(b => !b.hit).length}</b></div><div>units<b class="${units >= 0 ? 'pos' : 'neg'}">${units >= 0 ? '+' : ''}${units.toFixed(2)}</b></div><div>ROI<b class="${units >= 0 ? 'pos' : 'neg'}">${staked ? (units / staked * 100).toFixed(1) : '0.0'}%</b></div><div>pending<b>${bets.filter(b => !b.settled && !b.void).length}</b></div>`;
  const led = document.querySelector('#ledger');
  if (!bets.length) { led.innerHTML = '<div class="empty">No paper bets yet. Tick the Bet box next to a player on a day page, or next to a game on the Moneyline page, and it shows up here.</div>'; return; }
  let run = 0;
  led.innerHTML = '<div class="wrap"><table><thead><tr><th>Date</th><th>Bet</th><th>Game</th><th class="num">Model %</th><th class="num">Public</th><th class="num">Odds</th><th class="num">Stake</th><th>Result</th><th class="num">P/L</th><th class="num">Running</th><th></th></tr></thead><tbody>' +
    bets.map(b => { if (b.settled) run += b.pnl; return `<tr><td class="tm">${b.date.replace('_', ' ')}</td><td><span class="nm">${b.name}</span> <span class="tm">${b.sub}</span></td><td class="tm">${b.game}</td><td class="num">${(b.prob * 100).toFixed(1)}%</td><td class="num">${b.heat == null ? '—' : Math.round(b.heat) + (b.kind === 'ml' ? '%' : '')}</td><td class="num">${b.noPrice ? '—' : fmt(b.odds)}${b.atFair ? ' <span class="tm">fair</span>' : ''}</td><td class="num">${b.stake}u</td><td>${b.void ? '<span class="res d">void</span>' : !b.settled ? '<span class="res n">pending</span>' : b.hit ? '<span class="res y">✓ ' + (b.kind === 'ml' ? 'won' : 'hit') + '</span>' : '<span class="res n">✗ ' + (b.kind === 'ml' ? 'lost' : 'miss') + '</span>'}</td><td class="num ${b.pnl >= 0 ? 'pos' : 'neg'}">${b.settled ? (b.pnl >= 0 ? '+' : '') + b.pnl.toFixed(2) : '—'}</td><td class="num ${run >= 0 ? 'pos' : 'neg'}">${b.settled ? (run >= 0 ? '+' : '') + run.toFixed(2) : ''}</td><td><button class="rm" data-kind="${b.kind}" data-k="${b.k}" title="remove this paper bet">✕</button></td></tr>`; }).join('') +
    '</tbody></table></div><div class="note" style="margin-top:6px"><button class="rm" id="clearall">clear all paper bets</button> &nbsp; bets live in this browser only (localStorage), so tick and track on the same site, not one on the live site and one on a local file</div>';
  led.querySelectorAll('button.rm[data-k]').forEach(btn => btn.addEventListener('click', () => { const st = btn.dataset.kind === 'ml' ? mlStore : store; if (st[btn.dataset.k]) st[btn.dataset.k].on = false; try { localStorage.setItem(btn.dataset.kind === 'ml' ? 'ftc_ml_bets' : 'ftc_bets', JSON.stringify(st)); } catch (e) {} renderLedger(); drawChart(); }));
  const ca = led.querySelector('#clearall'); if (ca) ca.addEventListener('click', () => { if (!confirm('Remove every paper bet from this browser?')) return; for (const e of Object.values(store)) e.on = false; for (const e of Object.values(mlStore)) e.on = false; try { localStorage.setItem('ftc_bets', JSON.stringify(store)); localStorage.setItem('ftc_ml_bets', JSON.stringify(mlStore)); } catch (e) {} renderLedger(); drawChart(); });
}
renderLedger();
// ---- model strategies at fair odds ----
const G = H.filter(r => r.hit != null && !r.dnp && r.sport === 'MLB');
const dates = [...new Set(G.map(r => r.date))].sort();
const strat = {
  'Top 5 by model %': d => G.filter(r => r.date === d).sort((a, b) => b.prob - a.prob).slice(0, 5),
  'Top 10 by model %': d => G.filter(r => r.date === d).sort((a, b) => b.prob - a.prob).slice(0, 10),
  'Sleepers (20%+, heat < 35)': d => G.filter(r => r.date === d && r.prob >= .2 && r.heat < 35),
  'Chalk (20%+, heat 60+)': d => G.filter(r => r.date === d && r.prob >= .2 && r.heat >= 60),
  'Everyone 20%+': d => G.filter(r => r.date === d && r.prob >= .2),
  'HR VERDICT BET: favorite, slot 1-4, 8c+, team 65%+ of the money': d => G.filter(r => r.date === d && verdict(r).v === 'BET'),
  'HR VERDICT LEAN: other favorites at 8c+, not slots 5-6': d => G.filter(r => r.date === d && verdict(r).v === 'LEAN'),
  'HR VERDICT AVOID: underdog, under 8c, or slot 5-6': d => G.filter(r => r.date === d && verdict(r).v === 'AVOID'),
  'TD VERDICT BET: no TD yet (2+ g), spread crowd fading his team, under 35c': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && verdict(r).v === 'BET'),
  'TD VERDICT LEAN: no TD yet (2+ g), no spread money yet': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && verdict(r).v === 'LEAN'),
  'TD VERDICT AVOID: scored this year, blanked last game': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && verdict(r).v === 'AVOID'),
  'OLD TD BET (Oct 5-15): WR/TE on a crowd-backed favorite, primetime TEs': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && oldTdVerdict(r) === 'BET'),
  'OLD TD AVOID (Oct 5-15): QBs, and RBs on the favorite': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && oldTdVerdict(r) === 'AVOID'),
  'OLD HR BET: big name, public 65%+ on his team': d => G.filter(r => r.date === d && r.big && r.teamPub != null && r.teamPub >= .65),
  'OLD HR LEAN: smaller name, public 65%+ on his team': d => G.filter(r => r.date === d && !r.big && r.teamPub != null && r.teamPub >= .65),
  'OLD TD BET: public 65%+ on his team': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && r.teamPub != null && r.teamPub >= .65),
  'OLD TD AVOID: underdog or public against his team': d => d !== dates[0] ? [] : H.filter(r => r.hit != null && !r.dnp && r.sport === 'NFL' && !(r.teamPub != null && r.teamPub >= .65) && (r.teamFav === false || (r.teamPub != null && r.teamPub < .5))),
  'OLD HR AVOID: big name, underdog or public against his team': d => G.filter(r => r.date === d && r.big && !(r.teamPub != null && r.teamPub >= .65) && ((r.teamPub != null && r.teamPub < .5) || r.teamFav === false)),
};
const curves = {}; const SROWS = [];
for (const [name, fn] of Object.entries(strat)) { let bets = 0, hits = 0, pnl = 0, exp = 0; const curve = [0];
  for (const d of dates) { for (const r of fn(d)) { bets++; hits += r.hit; exp += r.prob; pnl += pay(r.fair, 1, r.hit); } curve.push(pnl); }
  curves[name] = curve; SROWS.push({ name, bets, hits, l: bets - hits, pct: bets ? hits / bets : -1, exp: bets ? exp / bets : -1, pnl, roi: bets ? pnl / bets : -99 }); }
let sSort = null, sDir = -1;
function stratRows(){ const rows = sSort ? [...SROWS].sort((a, b) => ((a[sSort] > b[sSort] ? 1 : a[sSort] < b[sSort] ? -1 : 0) * sDir)) : SROWS;
  return rows.map(x => `<tr><td class="nm">${x.name}</td><td class="num">${x.bets}</td><td class="num">${x.hits}-${x.l}</td><td class="num">${x.bets ? (x.pct * 100).toFixed(1) : 0}%</td><td class="num">${x.bets ? (x.exp * 100).toFixed(1) : 0}%</td><td class="num ${x.pnl >= 0 ? 'pos' : 'neg'}">${x.pnl >= 0 ? '+' : ''}${x.pnl.toFixed(1)}u</td><td class="num ${x.pnl >= 0 ? 'pos' : 'neg'}">${x.bets ? (x.roi * 100).toFixed(1) : 0}%</td></tr>`).join(''); }
document.querySelector('#strat tbody').innerHTML = stratRows();
document.querySelectorAll('#strat thead th').forEach(th => th.addEventListener('click', () => { const k = th.dataset.s; if (!k) return; if (sSort === k) sDir = -sDir; else { sSort = k; sDir = k === 'name' ? 1 : -1; } document.querySelector('#strat tbody').innerHTML = stratRows(); }));
// ---- calibration + heat ----
const bk = [[0, .08], [.08, .12], [.12, .16], [.16, .20], [.20, .25], [.25, 1]];
// two eras, scored apart: rows carrying probRaw were made by the recalibrated model (v3, from 2026-09-19); everything older is the raw number as it was shown then
const calRows = rows => bk.map(([lo, hi]) => { const b = rows.filter(r => r.prob >= lo && r.prob < hi); if (!b.length) return ''; const p = b.reduce((s, r) => s + r.prob, 0) / b.length, a = b.reduce((s, r) => s + r.hit, 0) / b.length; const rw = b.filter(r => r.probRaw != null); const rawp = rw.length ? rw.reduce((s, r) => s + r.probRaw, 0) / rw.length : null;
  return `<tr><td>${(lo * 100).toFixed(0)}–${hi === 1 ? '100' : (hi * 100).toFixed(0)}%</td><td class="num">${b.length}</td><td class="num">${(p * 100).toFixed(1)}%</td><td class="num">${(a * 100).toFixed(1)}%</td><td class="num ${Math.abs(a - p) <= .02 ? 'pos' : 'neg'}">${((a - p) * 100 >= 0 ? '+' : '')}${((a - p) * 100).toFixed(1)}</td><td class="num tm">${rawp == null ? '—' : (rawp * 100).toFixed(1) + '%'}</td></tr>`; }).join('');
const eraOld = G.filter(r => r.probRaw == null), eraNew = G.filter(r => r.probRaw != null);
document.querySelector('#calib tbody').innerHTML = `<tr><td colspan="6" class="tm"><b>Recalibrated model, from 2026-09-19</b> · ${eraNew.length} graded hitters</td></tr>` + (calRows(eraNew) || '<tr><td colspan="6" class="tm">no graded days yet</td></tr>') + `<tr><td colspan="6" class="tm" style="padding-top:12px"><b>Before recalibration</b> · ${eraOld.length} graded hitters</td></tr>` + calRows(eraOld);
const hb = [[0, 35, 'Cold (< 35)'], [35, 60, 'Warm (35–60)'], [60, 101, 'Hot (60+)']];
document.querySelector('#heat tbody').innerHTML = hb.map(([lo, hi, lab]) => { const b = G.filter(r => r.heat >= lo && r.heat < hi); if (!b.length) return ''; const p = b.reduce((s, r) => s + r.prob, 0), a = b.reduce((s, r) => s + r.hit, 0); return `<tr><td>${lab}</td><td class="num">${b.length}</td><td class="num">${(p / b.length * 100).toFixed(1)}%</td><td class="num">${(a / b.length * 100).toFixed(1)}%</td><td class="num ${a / p >= 1 ? 'pos' : 'neg'}">${(a / p).toFixed(2)}</td></tr>`; }).join('');
// ---- kalshi volume terciles ----
const K = G.filter(r => r.kalshi != null && r.kvol != null);
if (K.length) { const vs = K.map(r => r.kvol).sort((a, b) => a - b); const t1 = vs[Math.floor(vs.length / 3)], t2 = vs[Math.floor(vs.length * 2 / 3)];
  const kb = [[0, t1, 'Light money'], [t1, t2, 'Medium'], [t2, 1e12, 'Heavy money']];
  document.querySelector('#kvol tbody').innerHTML = kb.map(([lo, hi, lab]) => { const b = K.filter(r => r.kvol >= lo && r.kvol < hi); if (!b.length) return ''; const p = b.reduce((s, r) => s + r.prob, 0), c = b.reduce((s, r) => s + r.kalshi, 0), a = b.reduce((s, r) => s + r.hit, 0); return `<tr><td>${lab}</td><td class="num">${b.length}</td><td class="num">${(p / b.length * 100).toFixed(1)}%</td><td class="num">${(c / b.length * 100).toFixed(1)}%</td><td class="num">${(a / b.length * 100).toFixed(1)}%</td><td class="num ${a / c >= 1 ? 'pos' : 'neg'}">${(a / c).toFixed(2)}</td></tr>`; }).join(''); }
else document.querySelector('#kvol tbody').innerHTML = '<tr><td colspan="6" class="tm">No graded days with Kalshi data yet. Fills in from tomorrow.</td></tr>';
function drawChart(){
// ---- chart ----
const svg = document.querySelector('#chart'); const W = 800, Hh = 220, pad = 34;
const series = [['Top 5 by model %', '#ffb020'], ['Sleepers (20%+, heat < 35)', '#2fd47a'], ['Chalk (20%+, heat 60+)', '#ff4d5e']];
let myCurve = [0]; { let run = 0; for (const d of dates) { for (const b of settled) if (b.date === d) run += b.pnl; myCurve.push(run); } }
const all = [...series.map(s => curves[s[0]]), myCurve].flat(); const mn = Math.min(0, ...all), mx = Math.max(1, ...all);
const X = i => pad + i * (W - pad * 2) / Math.max(1, dates.length), Y = v => Hh - pad + (v - mn) * -(Hh - pad * 2) / (mx - mn || 1);
let g = `<line x1="${pad}" x2="${W - pad}" y1="${Y(0)}" y2="${Y(0)}" stroke="#2b3440"/>`;
for (const [name, col] of series) g += `<polyline fill="none" stroke="${col}" stroke-width="2" points="${curves[name].map((v, i) => X(i) + ',' + Y(v)).join(' ')}"/>`;
if (settled.length) g += `<polyline fill="none" stroke="#e6e9ee" stroke-width="2.5" stroke-dasharray="5 4" points="${myCurve.map((v, i) => X(i) + ',' + Y(v)).join(' ')}"/>`;
dates.forEach((d, i) => { if (i % Math.ceil(dates.length / 8) === 0) g += `<text x="${X(i + 1)}" y="${Hh - 10}" fill="#8a94a3" font-size="10" text-anchor="middle">${d.slice(5)}</text>`; });
g += `<text x="${pad}" y="${Y(mx) + 4}" fill="#8a94a3" font-size="10">${mx >= 0 ? '+' : ''}${mx.toFixed(0)}u</text><text x="${pad}" y="${Y(mn) - 2}" fill="#8a94a3" font-size="10">${mn.toFixed(0)}u</text>`;
svg.innerHTML = g;
document.querySelector('#chartlegend').innerHTML = series.map(([n, c]) => `<span style="color:${c}">■</span> ${n}`).join(' &nbsp; ') + (settled.length ? ' &nbsp; <span style="color:#e6e9ee">┅</span> your paper bets' : '');
}
drawChart();
"""

def track_page():
    n_days = len([d for d, rows in days.items() if any(r['hit'] is not None for r in rows)])
    return f"""{head('Fade The Chalk', 'paper-bet ledger + how the model is doing at fair odds', 'track.html', '')}
{TRACK_CSS}<div class="panel top">
<h2>Your paper bets <small>ticked on the day pages, kept in this browser, scored when games go final</small></h2>
<div class="kpi" id="mykpi"></div>
<div id="ledger"></div>
<h2>Model strategies at fair odds <small>{n_days} graded MLB days · flat 1u · fair = the odds the model's own % implies, so a real book pays less than this</small></h2>
<svg class="chart" id="chart" viewBox="0 0 800 220" preserveAspectRatio="none"></svg>
<div class="note" id="chartlegend" style="margin:6px 0 12px"></div>
<div class="wrap"><table id="strat"><thead><tr><th data-s="name">Strategy</th><th class="num" data-s="bets">Bets</th><th class="num" data-s="pct">Record</th><th class="num" data-s="pct">Hit %</th><th class="num" data-s="exp">Model said</th><th class="num" data-s="pnl">Units</th><th class="num" data-s="roi">ROI</th></tr></thead><tbody></tbody></table></div>
<div class="grid2" style="margin-top:18px">
<div class="mini"><h2>Calibration <small>does 25% mean 25%?</small></h2><div class="wrap"><table id="calib"><thead><tr><th>Model %</th><th class="num">n</th><th class="num">Predicted</th><th class="num">Actual</th><th class="num">Diff</th><th class="num">Raw said</th></tr></thead><tbody></tbody></table></div></div>
<div class="mini"><h2>The rigged test, Kalshi money <small>hitters with the most public dollars on them: do they underperform?</small></h2><div class="wrap"><table id="kvol"><thead><tr><th>Kalshi volume</th><th>n</th><th>Model said</th><th>Crowd said</th><th>Actual</th><th>Actual ÷ crowd</th></tr></thead><tbody></tbody></table></div></div>
<div class="mini"><h2>The rigged test, heat <small>do the crowd's names underperform their own numbers?</small></h2><div class="wrap"><table id="heat"><thead><tr><th>Heat</th><th>n</th><th>Predicted</th><th>Actual</th><th>Actual ÷ predicted</th></tr></thead><tbody></tbody></table></div></div>
</div>
<p class="note" style="margin-top:14px">Picks are locked before first pitch and graded from box scores afterward; results never change a lock. Days before {min(days) if days else ''} were reconstructed from posted lineups with season stats as of the build, which leaks a little. Model v3 (from 2026-09-19): home-run percentages are recalibrated because v2 was too spread out (hitters shown at 30% homered 22%, hitters shown at 4% homered 7%); tested on held-out days, and the table above scores the two eras separately, with Diff in green when predicted and actual are within 2 points. Model v2 (from 2026-09-12): base rate regressed less toward league, weak hitters dampened, level scaled 0.92 - fitted on those same days, so judge it on days after that.</p>
</div>
<script>const HISTORY = {jd(HISTORY)}; const MLH = {jd(MLH)};{TRACK_JS}</script>"""

W = lambda path, html: open(os.path.join(SITE, path), 'w', encoding='utf-8', newline='\n').write(html)
gen = board['generated']
for r in board['mlb']: r.setdefault('date', today)
for r in board['nfl']: r.setdefault('date', 'now')
# today's page: use the locked rows for today if present (so results show once graded), else the live board
_cal = datetime.date.today().isoformat()
INDEX_DAY = _cal if _cal in days else today   # output/board.json is local and gitignored, so it can be a day behind the locks pulled from git: the calendar day's lock wins
today_rows = days.get(_cal) or days.get(today, board['mlb'])
cur_week = max(weeks, key=lambda t: int(t.split('wk')[1])) if weeks else None   # numeric: as text max() picks wk9 over wk10
nfl_today = weeks[cur_week] if cur_week else board['nfl']   # locked + graded rows, same as the week page
W('index.html', board_page('Fade The Chalk', f'MLB HR + NFL anytime TD · model prob vs. the price vs. the crowd · built {gen}', 'index.html', '', today_rows, nfl_today, False))
for d, rows in days.items():
    graded = any(r['hit'] is not None for r in rows)
    W(f'days/{d}.html', board_page('Fade The Chalk', f'MLB home runs · {d} · {"results graded" if graded else "waiting on results"} · picks locked pre-game', 'days/' + d, '../', rows, [], graded, tabs=False))
for w, rows in weeks.items():
    graded = any(r['hit'] is not None for r in rows)
    W(f'nfl/{w}.html', board_page('Fade The Chalk', f'NFL anytime TD · {w.replace("_", " ")} · {"results graded" if graded else "waiting on results"}', 'nfl/' + w, '../', [], rows, graded, tabs=False))
W('track.html', track_page())
open(os.path.join(SITE, '.nojekyll'), 'w').close()
print(f"site: index + {len(days)} day pages + {len(weeks)} nfl pages + track -> {SITE}")
# NFL fantasy start/sit + yardage projections (its own page, built from the same backtest files); never allowed to break the main site build
try:
    import build_fantasy  # noqa: F401  (builds docs/fantasy.html on import)
except Exception as e: print(f"fantasy.html failed: {type(e).__name__} {e}")
try:
    import build_nba  # noqa: F401  (builds docs/nba.html on import)
except Exception as e: print(f"nba.html failed: {type(e).__name__} {e}")
try:
    import build_ev  # noqa: F401  (builds docs/ev.html on import)
except Exception as e: print(f"ev.html failed: {type(e).__name__} {e}")
try:
    import build_book  # noqa: F401  (builds docs/book.html on import)
except Exception as e: print(f"book.html failed: {type(e).__name__} {e}")
try:
    import build_td  # noqa: F401  (builds docs/firsttd.html on import)
except Exception as e: print(f"firsttd.html failed: {type(e).__name__} {e}")
