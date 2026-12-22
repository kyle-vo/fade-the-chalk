"""Render docs/lines.html: spreads and totals, Pinnacle's fair price vs Robinhood's ask at the same line, the crowd's money on each side (trade tape),
results, and a scorecard that asks the question the board exists for: does the side with more crowd money cover less often than its price says?"""
import json, os, re, glob, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); BT = os.path.join(HERE, 'backtest'); SITE = os.path.join(HERE, 'docs')
J = lambda p: json.load(open(p, encoding='utf-8'))
jd = lambda o: json.dumps(o).replace('</', '<' + chr(92) + '/')
src = open(os.path.join(HERE, 'build_site.py'), encoding='utf-8').read()
CSS = re.search(r'CSS = r"""(.*?)"""', src, re.S).group(1); FONTS = re.search(r"FONTS = '(.*?)'", src).group(1)

boards = {}
for lf in sorted(glob.glob(os.path.join(BT, 'lines_*.json'))):
    tag = os.path.basename(lf)[6:-5]; boards[tag] = J(lf)
    mp = os.path.join(BT, f'ml_{tag}.json')   # the moneyline crowd for the same games, shown next to the spread crowd (it can point at the other team)
    if os.path.exists(mp):
        ml = {m.get('eventId') or m.get('gamePk'): m for m in J(mp)}
        for r in boards[tag]:
            m = ml.get(r.get('eventId') or r.get('gamePk'))
            if m and m.get('takerHome$') is not None: r['mlHome$'], r['mlAway$'] = m['takerHome$'], m.get('takerAway$') or 0
            if m and m.get('kalshiAsk') and m.get('kalshiAwayAsk'): r['mlHomeAsk'], r['mlAwayAsk'] = m['kalshiAsk'], m['kalshiAwayAsk']
mlb_days = sorted([t for t in boards if '_wk' not in t], reverse=True); nfl_weeks = sorted([t for t in boards if '_wk' in t], key=lambda t: int(t.split('wk')[1]), reverse=True)   # numeric: as text wk10 < wk9
today = mlb_days[0] if mlb_days else None; week = nfl_weeks[0] if nfl_weeks else None

def head():
    from navbar import navbar, day_label, week_label
    nav = navbar('lines', '', {'mlb': [(d, day_label(d), '') for d in mlb_days], 'nfl': [(w, week_label(w), '') for w in nfl_weeks]}, {'mlb': today, 'nfl': week})
    return f'<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Fade The Chalk</title>{FONTS}{CSS}<header><h1><a href="index.html">FADE THE <span>CHALK</span></a></h1><div class="sub">spreads &amp; totals · Pinnacle fair vs Robinhood ask at the same line · crowd money by side · built {datetime.datetime.now().isoformat(timespec="minutes")}</div></header>{nav}'

JS = r"""
const $ = s => document.querySelector(s); let tab = window.NAV_SPORT === 'nfl' ? 'nfl' : 'mlb'; let day = TODAY; let week = WEEK;
let sortKey = 'edge', sortDir = -1;
let TOP = [];   // the scorecard's 5 most profitable strategies (15+ bets, ROI above 0), filled once the scorecard is built
const topTag = x => { const t = TOP.filter(s => { try { return s.f(x); } catch (e) { return false; } }); return t.length ? `<br><span class="tg top" title="${t.map(s => '#' + s.rank + ' ' + s.name + ': ' + s.w + '-' + s.l + ', ' + (s.roi * 100).toFixed(0) + '% ROI').join('\n')}">★ top-5 strategy${t.length > 1 ? ' ×' + t.length : ''}: ${t.map(s => '#' + s.rank).join(' ')}</span>` : ''; };
const pct = p => p == null ? '—' : Math.round(p * 100) + '%'; const cents = p => p == null ? '—' : Math.round(p * 100) + '¢';
const money = v => v == null ? '—' : '$' + (v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1000 ? Math.round(v / 1000) + 'k' : v);
const when = t => new Date(t).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
// one "side row" per market side: edge = Pinnacle fair minus Robinhood ask (points); crowd = share of taker $ on this side
const isPrime = t => { if (!t) return false; const d = new Date(t), tz = { timeZone: 'America/Los_Angeles' }; const day = d.toLocaleString('en-US', { ...tz, weekday: 'short' }), hr = +d.toLocaleString('en-US', { ...tz, hour: 'numeric', hourCycle: 'h23' }); return ['Thu', 'Mon', 'Fri', 'Sat'].includes(day) || (day === 'Sun' && hr >= 17); };   // primetime: Thursday, Sunday night (5pm PT+), Monday (and Fri/Sat specials)
function sides(r){
  const out = [];
  if (r.spread && r.spread.ticker) { const s = r.spread, tot = (s['tapeFav$'] || 0) + (s['tapeDog$'] || 0);
    out.push({ r, kind: 'spread', side: s.fav + ' -' + s.line, ask: s.favAsk, fair: s.pinFavFair, crowd: tot ? s['tapeFav$'] / tot : null, own: s['tapeFav$'] || 0, tape: tot, vol: s.ladderVol, hit: s.favCovered, shift: s.shift, pinLine: s.pinLine });
    out.push({ r, kind: 'spread', side: s.dog + ' +' + s.line, ask: s.dogAsk, fair: s.pinDogFair, crowd: tot ? s['tapeDog$'] / tot : null, own: s['tapeDog$'] || 0, tape: tot, vol: s.ladderVol, hit: s.favCovered == null ? null : 1 - s.favCovered, shift: s.shift, pinLine: s.pinLine }); }
  if (r.total && r.total.ticker) { const t = r.total, tot = (t['tapeOver$'] || 0) + (t['tapeUnder$'] || 0);
    out.push({ r, kind: 'total', side: 'Over ' + t.line, ask: t.overAsk, fair: t.pinOverFair, crowd: tot ? t['tapeOver$'] / tot : null, own: t['tapeOver$'] || 0, tape: tot, vol: t.ladderVol, hit: t.over, shift: t.shift, pinLine: t.pinLine });
    out.push({ r, kind: 'total', side: 'Under ' + t.line, ask: t.underAsk, fair: t.pinUnderFair, crowd: tot ? t['tapeUnder$'] / tot : null, own: t['tapeUnder$'] || 0, tape: tot, vol: t.ladderVol, hit: t.over == null ? null : 1 - t.over, shift: t.shift, pinLine: t.pinLine }); }
  // moneyline taker $ on the same team as this spread side. When it points the other way (KC-SEA wk7: spread $ on SEA, ML $ on KC), the verdict still
  // follows the spread money: in those games, weeks 3-7, fading the spread $ covered 17-8, fading the ML $ 8-17, fading both added together 10-15.
  const mlT = (r['mlHome$'] || 0) + (r['mlAway$'] || 0);
  for (const x of out) if (x.kind === 'spread' && mlT) { const team = x.side.split(' ')[0]; x.mlOwn = team === r.home ? r['mlHome$'] : team === r.away ? r['mlAway$'] : null; x.mlCrowd = x.mlOwn == null ? null : x.mlOwn / mlT;
    if (x.mlOwn != null) { x.allOwn = (x.own || 0) + x.mlOwn; x.allShare = x.allOwn / ((x.tape || 0) + mlT); } }   // every dollar on this team: spread + moneyline
  for (const x of out) { x.take = (x.hit === 0 && x.tape) ? x.own : null; x.gave = (x.hit === 1 && x.tape) ? x.own : null; }
  for (const x of out) { x.edge = (x.ask != null && x.fair != null) ? (x.fair - x.ask) * 100 : null; // Verdict, from 2026-09-28. The Pinnacle-edge rule did not work (edge 2+ went 2-5; MLB totals with edge 1+ went 2-8), so it is gone.
    // What has paid so far is a trend, not a price gap, on only 4 MLB days and 1 NFL week, so the most it earns is LEAN (small stakes):
    //   MLB run-line favorite -1.5: 26-26, +8.2u (priced ~40c, so a coin flip pays).  MLB over: 30-22, +6.4u.  NFL: one week, observe only.
    x.v = x.r.sport === 'MLB' && ((x.kind === 'spread' && x.side.includes(' -')) || (x.kind === 'total' && x.side.startsWith('Over'))) ? 'LEAN' : 'PASS';
    // NFL, from 2026-10-04: FADE THE CROWD on spreads. The side with LESS of the crowd's tape $ covered 18 of 22 (wk3 10-4, wk4 8-0, +14u);
    //   when that side is also the underdog 13-2 (+10.6u) -> BET; when it is the favorite 5-2 -> LEAN. Totals: the crowd's side 14-7 (wk3 10-4, wk4 4-3) -> LEAN.
    //   Two weeks, 22 spreads: strong but young.
    if (x.r.sport === 'NFL' && x.crowd != null && x.tape >= 1000) {
      // from 2026-10-05: only the underdog. Less-crowd-$ dogs 14-3 over weeks 3-4 (+62%); less-crowd-$ favorites went 5-5, so they are PASS now.
      if (x.kind === 'spread' && x.crowd < 0.5 && x.side.includes(' +')) x.v = 'BET';
      if (x.kind === 'total' && x.crowd > 0.5) x.v = 'LEAN';
    }
    // PRIMETIME, from 2026-10-06: underdogs covered 8 of 11 (all 6 graded on Robinhood lines covered) and overs hit 8 of 11 (52.3 points against a 46.1 total).
    //   The rest of Sunday: dogs 24-24, overs 24-27. So in primetime: BET the underdog spread, LEAN the over (replaces the crowd-side total). 12 games: small.
    if (x.r.sport === 'NFL' && isPrime(x.r.time)) {
      if (x.kind === 'spread') x.v = x.side.includes(' +') && (x.crowd == null || x.crowd < 0.5) ? 'BET' : 'PASS';   // same as the moneyline: not when the crowd is already on the dog
      if (x.kind === 'total') x.v = x.side.startsWith('Over') ? 'LEAN' : 'PASS';
    }
    // NFL SPREADS, REBUILT 2026-10-16 (42 games, weeks 3-6, scored at the Robinhood ask + 1c fee). Replaces the two spread rules above.
    //   The side with LESS of the crowd's spread tape $ covered 29 of 42 (+35%); the side with more covered 13 of 42 (red every week).
    //   What decides it is how much money is in the market: less-$ side in a $300k+ spread market 18-2, under $300k 11-11.
    //   STRONG BET = primetime, less-$ side: 10-0 (it has always been the underdog).   BET = Sunday daytime, less-$ side, $300k+ market: 10-2 (favorites 7-1).
    //   PASS = Sunday less-$ side in a smaller market (9-11), and every side with more of the money.
    if (x.r.sport === 'NFL' && x.kind === 'spread' && x.crowd != null && x.tape >= 1000)
      x.v = x.crowd >= 0.5 ? 'PASS' : x.tape < 100000 ? 'PASS (wait)' : (isPrime(x.r.time) || x.tape >= 300000) ? 'LEAN' : 'PASS';   // under $100k the side has flipped before kickoff
    // 2026-12-22: the same rule went 40-19 in weeks 3-7 and 43-59 in weeks 8-15 (83-78 for the season, -0.7%). Following the money, Pinnacle edges,
    // all-money, Polymarket, primetime, $300k+, last-game margin and byes were all tested too: nothing held in both halves. NFL spreads are a LEAN (tracked,
    // not a bet) until something does.
    x.oldV = x.edge == null ? '—' : x.edge >= 5 ? 'STRONG BET' : x.edge >= 2 ? 'BET' : 'PASS'; }
  return out;
}
// ---- what the book needs: the book's net in each of the three results, from the crowd's spread + moneyline taker $ at Robinhood's asks.
// The book keeps every losing stake and pays every winner's profit (stake x (1-p)/p). A = favorite covers, B = favorite wins but doesn't cover, C = underdog wins.
// Weeks 3-7 (68 games): the book's best result happened 30 times (44%; a coin would give 33%) and the book netted about +$10M.
// The spread side that wins in the book's best result covered 41-27 (+20%), 12-3 in primetime: shown as a cross-check, the verdicts above don't use it.
function bookNeeds(r){
  const s = r.spread; if (!s || !s.ticker || r['mlHome$'] == null || !r.mlHomeAsk || !s.favAsk || !s.dogAsk) return null;
  const fh = s.fav === r.home, sf = s['tapeFav$'] || 0, sd = s['tapeDog$'] || 0, mf = fh ? r['mlHome$'] : r['mlAway$'], md = fh ? r['mlAway$'] : r['mlHome$'];
  const pf = fh ? r.mlHomeAsk : r.mlAwayAsk, pd = fh ? r.mlAwayAsk : r.mlHomeAsk, W = (S, p) => S * (1 - p) / p;
  const out = [sd + md - W(sf, s.favAsk) - W(mf, pf), sf + md - W(sd, s.dogAsk) - W(mf, pf), sf + mf - W(sd, s.dogAsk) - W(md, pd)];
  const best = out.indexOf(Math.max(...out)); let act = null;
  if (r.finalHome != null) { const mar = (r.finalHome - r.finalAway) * (fh ? 1 : -1); act = mar > s.line ? 0 : mar > 0 ? 1 : mar < 0 ? 2 : null; }
  return { s, out, best, act, side: best === 0 ? s.fav + ' -' + s.line : s.dog + ' +' + s.line, hit: act == null ? null : (best === 0) === (act === 0), all: sf + sd + mf + md };
}
function renderBook(games){
  const tb = $('#tblB tbody'); tb.innerHTML = ''; let n = 0, nb = 0, net = 0, w = 0, g = 0;
  const sgn = v => (v >= 0 ? '+' : '−') + money(Math.round(Math.abs(v))).slice(0);
  for (const r of games) { const b = bookNeeds(r); if (!b) continue; n++;
    if (b.act != null) { nb += b.act === b.best; net += b.out[b.act]; g++; w += b.hit ? 1 : 0; }
    const lab = [`${b.s.fav} covers −${b.s.line}`, `${b.s.fav} wins by less than ${b.s.line}`, `${b.s.dog} wins outright`];
    const cell = i => `<td class="num${i === b.best ? ' bk' : ''}${i === b.act ? ' ac' : ''}" title="${lab[i]}"><b class="${b.out[i] >= 0 ? 'pos' : 'neg'}">${sgn(b.out[i])}</b>${i === b.best ? '<br><span class="tm">book\'s best</span>' : ''}${i === b.act ? '<br><span class="tm">✔ happened</span>' : ''}</td>`;
    const tr = document.createElement('tr'); tr.className = 'row';
    tr.innerHTML = `<td><span class="nm">${r.away} @ ${r.home}</span><br><span class="tm">${when(r.time)}${isPrime(r.time) ? ' 🌙' : ''}</span></td><td class="num">${b.s.fav} −${b.s.line}</td>${cell(0)}${cell(1)}${cell(2)}<td class="num">${money(Math.round(b.all))}</td><td><span class="nm">${b.side}</span></td><td>${b.hit == null ? '<span class="res n">—</span>' : b.hit ? '<span class="res y">✓ covered</span>' : '<span class="res n">✗</span>'}${r.finalHome != null ? ' <span class="tm">' + r.finalAway + '-' + r.finalHome + '</span>' : ''}</td>`;
    tb.appendChild(tr); }
  if (!n) tb.innerHTML = '<tr><td colspan="8" class="tm" style="text-align:center;padding:16px">no games with both spread and moneyline money yet</td></tr>';
  $('#cntB').textContent = n + ' games' + (g ? ` · book's best happened ${nb} of ${g} · book net ${sgn(net)} · book's side covered ${w}-${g - w}` : '');
}
function render(){
  const rows = (tab === 'mlb' ? (BOARDS[day] || []) : (BOARDS[week] || [])).flatMap(sides);
  const hide = $('#onlyplays').checked, kind = $('#kind').value, hidefinal = $('#hidefinal').checked, hidestart = $('#hidestart').checked;
  const finished = x => x.hit != null || x.r.finalHome != null || (x.r.time && Date.now() - new Date(x.r.time).getTime() > 4 * 3600e3);
  const get = x => ({ time: x.r.time, kind: x.kind, side: x.side, ask: x.ask ?? -1, fair: x.fair ?? -1, edge: x.edge ?? -99, crowd: x.crowd ?? -1, tape: x.tape || 0, all: x.allOwn ?? -1, vol: x.vol || 0, v: x.v, hit: x.hit ?? -1, own: x.own || 0, take: x.take ?? -1, gave: x.gave ?? -1 })[sortKey];
  const gsel = $('#game'), gv = gsel.value, glist = [...new Map(rows.map(x => [x.r.away + ' @ ' + x.r.home, x.r.time])).entries()].sort((a, b) => a[1] < b[1] ? -1 : 1);
  gsel.innerHTML = '<option value="">all games</option>' + glist.map(([g, t]) => `<option value="${g}">${g} · ${when(t)}</option>`).join(''); gsel.value = glist.some(([g]) => g === gv) ? gv : '';
  const list = rows.filter(x => (!gsel.value || x.r.away + ' @ ' + x.r.home === gsel.value) && (!hidefinal || !finished(x)) && (!hidestart || (x.hit == null && x.r.finalHome == null && new Date(x.r.time).getTime() > Date.now())) && (!hide || x.v !== 'PASS') && (kind === 'all' || x.kind === kind)).sort((a, b) => { const A = get(a), B = get(b); return (A > B ? 1 : A < B ? -1 : 0) * sortDir; });
  document.querySelectorAll('#tblS thead th, #tblT thead th').forEach(th => th.textContent = th.dataset.l + (th.dataset.k === sortKey ? (sortDir < 0 ? ' ▼' : ' ▲') : ''));
  renderBook([...new Map(list.filter(x => x.kind === 'spread').map(x => [x.r.date + (x.r.gamePk || x.r.eventId), x.r])).values()].sort((a, b) => a.time < b.time ? -1 : 1));
  const tbS = $('#tblS tbody'), tbT = $('#tblT tbody'); tbS.innerHTML = ''; tbT.innerHTML = '';
  let g = 0, w = 0, u = 0, tg = 0, tw = 0, take = 0, gave = 0, nS = 0, nT = 0;
  // record = the spread plays actually bet: one side per game, never both (-2.5 and +2.5), and never a PASS. Totals are not bet, so they get their own tile.
  for (const x of list) { const r = x.r; take += x.take || 0; gave += x.gave || 0; if (x.hit != null && x.ask && !x.v.startsWith('PASS')) { if (x.kind === 'spread') { g++; w += x.hit; u += x.hit ? (1 / x.ask - 1) : -1; } else { tg++; tw += x.hit; } }
    const tr = document.createElement('tr'); tr.className = 'row';
    tr.innerHTML = `<td><span class="nm">${r.away} @ ${r.home}</span><br><span class="tm">${when(r.time)}</span></td><td><span class="nm">${x.side}</span>${x.shift ? `<br><span class="tm" title="Pinnacle's line is ${x.pinLine}; Robinhood only lists half points, so this is the nearest strike and Pinnacle's fair price is nudged for the half point">Pinnacle ${x.pinLine}~</span>` : ''}</td>
      <td class="num">${cents(x.ask)}</td><td class="num">${pct(x.fair)}</td><td class="num ${x.edge == null ? '' : x.edge >= 2 ? 'pos' : x.edge <= -2 ? 'neg' : ''}">${x.edge == null ? '—' : (x.edge >= 0 ? '+' : '') + x.edge.toFixed(1)}</td>
      <td class="num" title="share of the crowd's taker dollars on this side (trade tape)"><span class="bar"><i style="width:${x.crowd == null ? 0 : x.crowd * 100}%"></i></span> ${pct(x.crowd)}${x.mlCrowd == null ? '' : `<br><span class="tm" title="moneyline crowd on ${x.side.split(' ')[0]}: ${money(Math.round(x.mlOwn))} of ${money(Math.round(x.mlOwn / x.mlCrowd))}">ML $ ${pct(x.mlCrowd)}</span>${x.crowd != null && (x.crowd < 0.5) !== (x.mlCrowd < 0.5) ? ` <span class="tm" style="color:#e0a030" title="spread money and moneyline money are on different teams. The verdict follows the spread money: in these games (weeks 3-7) fading the spread money covered 17-8, fading the moneyline money 8-17.">⚠ ML split</span>` : ''}`}</td><td class="num">${x.tape ? money(Math.round(x.own)) : '—'}</td><td class="num" title="${x.allOwn == null ? '' : 'spread ' + money(Math.round(x.own || 0)) + ' + moneyline ' + money(Math.round(x.mlOwn)) + ' on ' + x.side.split(' ')[0]}">${x.allOwn == null ? '—' : `<b class="${x.allShare >= 0.5 ? 'neg' : ''}">${money(Math.round(x.allOwn))}</b><br><span class="tm">${pct(x.allShare)} of all $${x.allShare >= 0.5 ? ' · most $' : ''}</span>`}</td><td class="num">${money(x.tape)}</td><td class="num">${money(x.vol)}</td>
      <td><span class="v ${x.v.replace(/[^A-Za-z]/g, '')}">${x.v}</span>${topTag(x)}</td><td>${x.hit == null ? '<span class="res n">—</span>' : x.v.startsWith('PASS') ? '<span class="res d" title="not a bet: the other side was the play">no bet</span>' : x.hit ? '<span class="res y">✓ ' + (x.kind === 'spread' ? 'covered' : 'hit') + '</span>' : '<span class="res n">✗</span>'}${r.finalHome != null ? ' <span class="tm">' + r.finalAway + '-' + r.finalHome + '</span>' : ''}</td>
      <td class="num neg">${x.take == null ? '' : money(Math.round(x.take))}</td><td class="num pos">${x.gave == null ? '' : money(Math.round(x.gave))}</td>`;
    if (x.kind === 'spread') { tbS.appendChild(tr); nS++; } else { tbT.appendChild(tr); nT++; } }
  const empty = '<tr><td colspan="14" class="tm" style="text-align:center;padding:16px">nothing matches the filters</td></tr>';
  if (!nS) tbS.innerHTML = empty; if (!nT) tbT.innerHTML = empty;
  $('#secS').hidden = kind === 'total'; $('#secB').hidden = kind === 'total' || !$('#tblB tbody tr.row'); $('#secT').hidden = kind === 'spread';
  $('#cntS').textContent = nS + ' sides'; $('#cntT').textContent = nT + ' sides';
  const games = new Set(list.map(x => x.r.date + (x.r.gamePk || x.r.eventId))).size;
  $('#kpi').innerHTML = `<div>games<b>${games}</b></div><div>sides shown<b>${list.length}</b></div>` + (g ? `<div>spread plays graded<b>${g}</b></div><div>spread record<b>${w}-${g - w}</b></div><div>units, 1u each play<b class="${u >= 0 ? 'pos' : 'neg'}">${u >= 0 ? '+' : ''}${u.toFixed(2)}</b></div>` : '') + (tg ? `<div>totals LEAN (not bet)<b>${tw}-${tg - tw}</b></div>` : '') + (take + gave ? `<div>book take<b class="neg">${money(Math.round(take))}</b></div><div>book gave<b class="pos">${money(Math.round(gave))}</b></div>` : '');
}
function setTab(t){ tab = t; history.replaceState(null, '', '#' + t); if (window.navSport) navSport(t, t === 'mlb' ? day : week); render(); }
window.onNavSport = t => setTab(t);
window.onNavSlate = (sp, v) => { if (sp === 'mlb') day = v; else week = v; setTab(sp); };
['#onlyplays', '#hidestart', '#hidefinal', '#kind', '#game'].forEach(s => $(s).addEventListener('input', render));
document.querySelectorAll('#tblS thead th, #tblT thead th').forEach(th => { th.dataset.l = th.textContent; th.addEventListener('click', () => { const k = th.dataset.k; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === 'time' || k === 'side' ? 1 : -1; } render(); }); });
setTab(tab);
// ---- scorecard over every graded side ----
const G = Object.values(BOARDS).flat().flatMap(sides).filter(x => x.hit != null && x.ask);
const pay = x => x.hit ? (1 / x.ask - 1) : -1;
const bookSide = x => { const b = bookNeeds(x.r); return !!b && x.kind === 'spread' && x.side === b.side; };
const antiWorst = x => { const b = bookNeeds(x.r); if (!b || x.kind !== 'spread') return false; const worst = b.out.indexOf(Math.min(...b.out)); return x.side === (worst === 0 ? b.s.dog + ' +' + b.s.line : b.s.fav + ' -' + b.s.line); };
const nflS = x => x.r.sport === 'NFL' && x.kind === 'spread';
const STRATF = {
  'Every side, 1u each (should be about -vig)': x => true,
  'CROWD side (more taker $ on it)': (x => x.crowd != null && x.crowd > 0.5),
  'FADE the crowd (less taker $ on it)': (x => x.crowd != null && x.crowd < 0.5),
  'Heavy crowd: 70%+ of the $ on it': (x => x.crowd != null && x.crowd >= 0.7),
  'Fade heavy crowd: under 30% of the $ on it': (x => x.crowd != null && x.crowd < 0.3),
  'CURRENT LEAN: MLB run-line favorite and MLB over': (x => x.v === 'LEAN' && x.r.sport === 'MLB'),
  'NFL primetime: underdog spread': (x => x.r.sport === 'NFL' && x.kind === 'spread' && isPrime(x.r.time) && x.side.includes(' +')),
  'NFL primetime: over': (x => x.r.sport === 'NFL' && x.kind === 'total' && isPrime(x.r.time) && x.side.startsWith('Over')),
  'OLD NFL STRONG BET (now LEAN): primetime spread, side with less of the crowd $': (x => x.r.sport === 'NFL' && x.kind === 'spread' && x.crowd != null && x.crowd < 0.5 && x.tape >= 100000 && isPrime(x.r.time)),
  'OLD NFL BET (now LEAN): Sunday spread, less of the crowd $, $300k+ market': (x => x.r.sport === 'NFL' && x.kind === 'spread' && x.crowd != null && x.crowd < 0.5 && x.tape >= 300000 && !isPrime(x.r.time)),
  'NFL: spread side with less of the crowd $, every game': (x => x.r.sport === 'NFL' && x.kind === 'spread' && x.crowd != null && x.tape >= 1000 && x.crowd < 0.5),
  'OLD NFL BET (Oct 5-15): spread underdog with less of the crowd $': (x => x.r.sport === 'NFL' && x.kind === 'spread' && x.crowd != null && x.tape >= 1000 && x.crowd < 0.5 && x.side.includes(' +')),
  'OLD NFL LEAN (to 10-04): spread favorite with less of the crowd $': (x => x.r.sport === 'NFL' && x.kind === 'spread' && x.side.includes(' -') && x.crowd != null && x.crowd < 0.5),
  'CURRENT NFL LEAN: total, the crowd side': (x => x.r.sport === 'NFL' && x.kind === 'total' && x.v === 'LEAN'),
  'OLD verdict: Robinhood cheaper than Pinnacle fair by 2+ (BET)': (x => x.edge != null && x.edge >= 2),
  'Robinhood dearer than Pinnacle fair by 2+': (x => x.edge != null && x.edge <= -2),
  'Favorite covers': (x => x.kind === 'spread' && x.side.includes(' -')),
  'Underdog covers': (x => x.kind === 'spread' && x.side.includes(' +')),
  'Over': (x => x.kind === 'total' && x.side.startsWith('Over')),
  'Under': (x => x.kind === 'total' && x.side.startsWith('Under')),
  'MLB only: crowd side': (x => x.r.sport === 'MLB' && x.crowd != null && x.crowd > 0.5),
  'NFL only: crowd side': (x => x.r.sport === 'NFL' && x.crowd != null && x.crowd > 0.5),
  "NFL: the book's side (wins in the book's best result)": (x => nflS(x) && bookSide(x)),
  "NFL: against the book's worst result": (x => nflS(x) && antiWorst(x)),
  "NFL: less spread $ AND less of all $ (spread + ML)": (x => nflS(x) && x.crowd != null && x.tape >= 1000 && x.crowd < 0.5 && x.allShare != null && x.allShare < 0.5),
  "NFL: less spread $, $300k+ market, underdog": (x => nflS(x) && x.crowd != null && x.crowd < 0.5 && x.tape >= 300000 && x.side.includes(' +')),
  "NFL: less spread $, $300k+ market, favorite": (x => nflS(x) && x.crowd != null && x.crowd < 0.5 && x.tape >= 300000 && x.side.includes(' -')),
  "NFL: board pick that is also the book's side": (x => nflS(x) && !x.v.startsWith('PASS') && bookSide(x)),
};
const strat = Object.fromEntries(Object.entries(STRATF).map(([n, f]) => [n, G.filter(f)]));
const SROWS = Object.entries(strat).map(([name, b]) => { const w = b.filter(x => x.hit).length, pnl = b.reduce((s, x) => s + pay(x), 0); return { name, bets: b.length, w, l: b.length - w, pct: b.length ? w / b.length : -1, pnl, roi: b.length ? pnl / b.length : -99 }; });
let sSort = null, sDir = -1;
TOP = SROWS.filter(x => x.bets >= 15 && x.roi > 0 && !x.name.startsWith('Every side')).sort((a, b) => b.roi - a.roi).slice(0, 5).map((x, k) => ({ ...x, rank: k + 1, f: STRATF[x.name] }));
render();
function scoreRows(){ const rows = sSort ? [...SROWS].sort((a, b) => ((a[sSort] > b[sSort] ? 1 : a[sSort] < b[sSort] ? -1 : 0) * sDir)) : SROWS;
  return rows.map(x => { const t = TOP.find(s => s.name === x.name); return t ? { ...x, star: t.rank } : x; }).map(x => `<tr><td class="nm">${x.star ? '<span class="tg top">★ #' + x.star + '</span> ' : ''}${x.name}</td><td class="num">${x.bets}</td><td class="num">${x.w}-${x.l}</td><td class="num">${x.bets ? (x.pct * 100).toFixed(0) + '%' : '—'}</td><td class="num ${x.pnl >= 0 ? 'pos' : 'neg'}">${x.pnl >= 0 ? '+' : ''}${x.pnl.toFixed(1)}u</td><td class="num ${x.pnl >= 0 ? 'pos' : 'neg'}">${x.bets ? (x.roi * 100).toFixed(0) + '%' : '—'}</td></tr>`).join(''); }
const TK = G.reduce((a, x) => a + (x.take || 0), 0), GV = G.reduce((a, x) => a + (x.gave || 0), 0);
const BIG = G.filter(x => x.crowd != null && x.crowd > 0.5), BIGW = BIG.filter(x => x.hit).length;
$('#score').innerHTML = `<div class="kpi"><div>graded sides<b>${G.length}</b></div><div>games<b>${new Set(G.map(x => x.r.date + (x.r.gamePk || x.r.eventId))).size}</b></div><div>book take<b class="neg">${money(Math.round(TK))}</b></div><div>book gave<b class="pos">${money(Math.round(GV))}</b></div><div>bigger-$ side won<b>${BIGW} of ${BIG.length}</b></div></div>
  <div class="wrap"><table id="stbl"><thead><tr><th data-s="name">Strategy (flat 1u at Robinhood)</th><th class="num" data-s="bets">Bets</th><th class="num" data-s="pct">Record</th><th class="num" data-s="pct">Win %</th><th class="num" data-s="pnl">Units</th><th class="num" data-s="roi">ROI</th></tr></thead><tbody>${scoreRows()}</tbody></table></div>
  <p class="note">★ #1-5 = the five most profitable strategies here with 15+ bets: any side on the board that fits one carries a ★ top-5 tag next to its verdict (hover it for the record). They are picked by past results, so they can fall out of the top 5 as weeks are added. Click a header to sort. Every side of every graded market is counted once, so "every side" is what a coin flip returns minus the spread. The crowd rows are the test: if the side with more money covers less than its price, the fade rows go green.</p>`;
$('#stbl thead').querySelectorAll('th').forEach(th => th.addEventListener('click', () => { const k = th.dataset.s; if (sSort === k) sDir = -sDir; else { sSort = k; sDir = k === 'name' ? 1 : -1; } $('#stbl tbody').innerHTML = scoreRows(); }));
"""

def _check_page(html, name):
    """a broken inline script blanks the whole page, so syntax-check it before writing (needs node; skipped if node is missing)"""
    import subprocess, tempfile
    m = re.search(r'<script>const BOARDS = (.*?)</script>', html, re.S)
    if not m: return
    t = tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8'); t.write('const BOARDS = ' + m.group(1)); t.close()
    try: r = subprocess.run(['node', '--check', t.name], capture_output=True, text=True)
    except FileNotFoundError: return
    finally: os.unlink(t.name)
    if r.returncode != 0: raise SystemExit('page script has a syntax error, not writing ' + name + ': ' + r.stderr[:800])

def page():
    return f"""{head()}
<style>h2.mk{{margin:16px 0 8px}}.tg.top{{display:inline-block;font-size:11px;font-weight:700;border-radius:4px;padding:1px 6px;margin-top:3px;background:#3a2f0b;color:#f5c542;cursor:help;white-space:nowrap}}</style><div class="panel top">
<div class="kpi" id="kpi"></div>
<div class="ctl"><label><input type="checkbox" id="onlyplays"> hide PASS</label><label><input type="checkbox" id="hidestart"> hide started games</label><label><input type="checkbox" id="hidefinal"> hide finished games</label><label>game <select id="game"><option value="">all games</option></select></label><label>show <select id="kind"><option value="all">spreads and totals</option><option value="spread">spreads only</option><option value="total">totals only</option></select></label></div>
<style>td.bk{{background:rgba(224,160,48,.13)}}td.ac{{outline:2px solid #4caf50;outline-offset:-2px}}</style><div id="secB"><h2 class="mk">What the book needs <small id="cntB"></small></h2><p class="note">The book's net in each result, from all the crowd's money on the game (spread + moneyline). It keeps the losing stakes and pays the winners' profit. <b>Shaded</b> = the result that makes the book the most; <b>green outline</b> = what happened. <b>Book's side</b> = the spread bet that wins in the book's best result (weeks 3-7: 41-27, 12-3 in primetime). It's a cross-check on the verdicts below, not a separate pick.</p><div class="wrap"><table id="tblB" class="lt"><thead><tr><th>Game</th><th class="num">Spread</th><th class="num">Fav covers</th><th class="num">Fav wins, dog covers</th><th class="num">Dog wins outright</th><th class="num">All $ on game</th><th>Book's side</th><th>Result</th></tr></thead><tbody></tbody></table></div></div>
<div id="secS"><h2 class="mk">Spreads <small id="cntS"></small></h2><div class="wrap"><table id="tblS" class="lt"><thead><tr><th data-k="time">Game</th><th data-k="side">Side</th><th class="num" data-k="ask">Robinhood ask</th><th class="num" data-k="fair">Pinnacle fair</th><th class="num" data-k="edge">Edge</th><th class="num" data-k="crowd">Crowd share</th><th class="num" data-k="own">$ on this side</th><th class="num" data-k="all" title="spread + moneyline money on this team">All $ on team (spread + ML)</th><th class="num" data-k="tape">Tape $</th><th class="num" data-k="vol">$ traded</th><th data-k="v">Verdict</th><th data-k="hit">Result</th><th class="num" data-k="take">Book take</th><th class="num" data-k="gave">Book gave</th></tr></thead><tbody></tbody></table></div></div><div id="secT"><h2 class="mk">Totals <small id="cntT"></small></h2><div class="wrap"><table id="tblT" class="lt"><thead><tr><th data-k="time">Game</th><th data-k="side">Side</th><th class="num" data-k="ask">Robinhood ask</th><th class="num" data-k="fair">Pinnacle fair</th><th class="num" data-k="edge">Edge</th><th class="num" data-k="crowd">Crowd share</th><th class="num" data-k="own">$ on this side</th><th class="num" data-k="all" title="spread + moneyline money on this team">All $ on team (spread + ML)</th><th class="num" data-k="tape">Tape $</th><th class="num" data-k="vol">$ traded</th><th data-k="v">Verdict</th><th data-k="hit">Result</th><th class="num" data-k="take">Book take</th><th class="num" data-k="gave">Book gave</th></tr></thead><tbody></tbody></table></div></div>
<div class="legend"><b>No model here.</b> Each row is one side of a spread or total, so a 12-game slate is 48 rows (24 with spreads or totals only). Click any column header to sort; click again to flip. <b>Robinhood ask</b> = what a $1 contract on that side costs. <b>Pinnacle fair</b> = the sharpest book's de-vigged chance at the same line (a ~ means Pinnacle's line was a whole number, Robinhood only lists half points, so the nearest strike is shown and the fair price is nudged for the half point).
<b>NFL spreads are LEAN only (Dec 22):</b> fading the crowd's spread money went 40-19 in weeks 3-7, then 43-59 in weeks 8-15: 83-78 for the season, a coin flip. Nothing else tested (following the money, all money, Polymarket, Pinnacle's price, primetime, big markets, last game's margin, byes) held in both halves, so the less-money side is shown as a LEAN to track, not a bet. <b>Edge</b> = fair minus ask, in points. It is shown for reference only: betting the side Robinhood sells below Pinnacle's price lost money here. <b>LEAN</b> = the only trends that have paid so far, on 4 MLB days: the MLB run-line favorite (-1.5) and the MLB over. Small stakes only; <b>NFL spreads (rebuilt Oct 16, weeks 3-6):</b> the side with <i>less</i> of the crowd's spread money covered 29 of 42; the side with more covered 13 of 42. How much money is in the market decides it: in a spread market of $300k+ the less-money side covered 18 of 20, under $300k 11 of 22. <b>STRONG BET</b> = 🌙 primetime (Thursday, Sunday night, Monday), the side with less money: 10-0, always the underdog so far. <b>BET</b> = Sunday daytime, the side with less money in a $300k+ market, favorite or underdog: 10-2. Smaller markets are a PASS: check back near kickoff, when most of the money is in. NFL totals: <b>LEAN</b> the crowd's side (26-15); primetime <b>LEAN</b> the over (7-3). Four weeks of data, so size accordingly. <b>All $ on team</b> = spread + moneyline money on that team added together, and its share of all the money on the game (red = the team with most of the money). <b>ML $</b> (under the crowd share) = the moneyline crowd on the same team; <b>⚠ ML split</b> = moneyline money is on the other team (e.g. KC-SEA week 7: 85% of the spread $ on SEA, 77% of the ML $ on KC). The verdict still fades the spread money, because in those split games fading the spread $ covered 17-8 and fading the ML $ 8-17. <b>Crowd $ on this side</b> = share of the taker dollars on this exact market from the trade tape (each trade credited to the side the bettor backed); <b>$ on this side</b> = those taker dollars; <b>Tape $</b> = both sides together; <b>Book take</b> = once graded, the dollars on a side that lost (what the winners collected), <b>Book gave</b> = the dollars on a side that won; the tiles sum them. <b>$ traded</b> = the whole ladder of lines for this game.
Rows lock at first pitch / kickoff (volumes only ever go up before that) and grade from the final score. The scorecard at the bottom is the point: does the side with more of the crowd's money cover less than its price says?</div>
<h2 style="margin-top:18px">Scorecard</h2><div id="score"></div>
</div>
<script>const BOARDS = {jd(boards)}; const TODAY = {jd(today)}; const WEEK = {jd(week)};{JS}</script>"""

_html = page(); _check_page(_html, 'lines.html')
open(os.path.join(SITE, 'lines.html'), 'w', encoding='utf-8', newline='\n').write(_html)
print(f"lines.html: {len(mlb_days)} MLB days, {len(nfl_weeks)} NFL weeks, {sum(len(v) for v in boards.values())} games")
