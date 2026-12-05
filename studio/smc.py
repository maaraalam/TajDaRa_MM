"""
smc.py - موتور تحلیل اسمارت‌مانی (SMC) و تولید سیگنال
ورودی: DataFrame با ستون‌های open, high, low, close (و volume)
"""
import numpy as np
import pandas as pd

TF_ORDER = ['1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1d', '1w']


def _atr(df, n=14):
    pc = df['close'].shift()
    tr = pd.concat([df['high'] - df['low'],
                    (df['high'] - pc).abs(),
                    (df['low'] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def analyze(df, n=3):
    """تحلیل کامل یک تایم‌فریم. n = تعداد کندل برای تایید سوینگ."""
    df = df.reset_index(drop=True)
    N = len(df)
    h = df['high'].values.astype(float)
    l = df['low'].values.astype(float)
    o = df['open'].values.astype(float)
    c = df['close'].values.astype(float)

    atr_s = _atr(df).values
    atr_v = float(atr_s[-1]) if N > 14 and not np.isnan(atr_s[-1]) else float((h - l).mean())
    ema50 = float(df['close'].ewm(span=50, adjust=False).mean().iloc[-1])
    ema200 = float(df['close'].ewm(span=200, adjust=False).mean().iloc[-1])
    price = float(c[-1])

    sh, sl_ = [], []          # سوینگ‌ها: (index, price)
    events, obs = [], []
    trend = 0
    lh = ll = None

    for i in range(N):
        k = i - n
        if k >= n:
            if h[k] >= h[k - n:k + n + 1].max():
                lh = (k, float(h[k]))
                sh.append(lh)
            if l[k] <= l[k - n:k + n + 1].min():
                ll = (k, float(l[k]))
                sl_.append(ll)

        if lh is not None and c[i] > lh[1]:
            kind = 'BOS' if trend == 1 else 'CHoCH'
            events.append(dict(i0=lh[0], i1=i, level=lh[1], kind=kind, dir=1))
            j = lh[0] + int(l[lh[0]:i + 1].argmin())
            m = j
            for q in range(j, max(j - 6, -1), -1):
                if c[q] < o[q]:
                    m = q
                    break
            obs.append(dict(type='OB', dir=1, i=m, top=float(h[m]), bot=float(l[m]), brk=i))
            trend, lh = 1, None
        elif ll is not None and c[i] < ll[1]:
            kind = 'BOS' if trend == -1 else 'CHoCH'
            events.append(dict(i0=ll[0], i1=i, level=ll[1], kind=kind, dir=-1))
            j = ll[0] + int(h[ll[0]:i + 1].argmax())
            m = j
            for q in range(j, max(j - 6, -1), -1):
                if c[q] > o[q]:
                    m = q
                    break
            obs.append(dict(type='OB', dir=-1, i=m, top=float(h[m]), bot=float(l[m]), brk=i))
            trend, ll = -1, None

    # اوردر بلاک‌های میتیگیت‌نشده
    live = []
    for ob in obs:
        after = c[ob['brk'] + 1:]
        mit = (after < ob['bot']).any() if ob['dir'] == 1 else (after > ob['top']).any()
        if not mit:
            live.append(ob)
    obs = [x for x in live if x['dir'] == 1][-3:] + [x for x in live if x['dir'] == -1][-3:]

    # FVG
    fvgs = []
    for i in range(max(2, N - 300), N):
        if l[i] > h[i - 2] and l[i] - h[i - 2] > 0.1 * atr_v:
            bot, top = float(h[i - 2]), float(l[i])
            if not (i + 1 < N and (l[i + 1:] <= bot).any()):
                fvgs.append(dict(type='FVG', dir=1, i=i, top=top, bot=bot))
        elif h[i] < l[i - 2] and l[i - 2] - h[i] > 0.1 * atr_v:
            bot, top = float(h[i]), float(l[i - 2])
            if not (i + 1 < N and (h[i + 1:] >= top).any()):
                fvgs.append(dict(type='FVG', dir=-1, i=i, top=top, bot=bot))
    fvgs = [x for x in fvgs if x['dir'] == 1][-4:] + [x for x in fvgs if x['dir'] == -1][-4:]

    # نقدینگی برابر (EQH / EQL) که هنوز گرفته نشده
    def eq_levels(swings, kind):
        out, pts, used = [], swings[-30:], set()
        for a_i, (ia, pa) in enumerate(pts):
            if a_i in used:
                continue
            grp = [(ia, pa)]
            for b_i in range(a_i + 1, len(pts)):
                if abs(pts[b_i][1] - pa) <= 0.0015 * pa:
                    grp.append(pts[b_i])
                    used.add(b_i)
            if len(grp) >= 2:
                last = max(i for i, _ in grp)
                if kind == 'EQH':
                    lvl = max(p for _, p in grp)
                    swept = last + 1 < N and h[last + 1:].max() > lvl
                else:
                    lvl = min(p for _, p in grp)
                    swept = last + 1 < N and l[last + 1:].min() < lvl
                if not swept:
                    out.append(dict(kind=kind, level=float(lvl), i=min(i for i, _ in grp)))
        return out

    liq = eq_levels(sh, 'EQH') + eq_levels(sl_, 'EQL')

    # سوینگ‌های شکسته‌نشده = اهداف نقدینگی
    ub_h = sorted({p for (i, p) in sh if p > price and (i + 1 >= N or h[i + 1:].max() <= p)})
    ub_l = sorted({p for (i, p) in sl_ if p < price and (i + 1 >= N or l[i + 1:].min() >= p)}, reverse=True)

    # Liquidity sweep: سایه‌ی کندل سوینگ شکسته‌نشده را می‌گیرد و کلوز برمی‌گردد
    sweep = None
    for i in range(max(N - 15, 1), N):
        for (k, p) in sl_[-10:]:
            if k < i - n and l[i] < p < c[i] and (i - 1 <= k or l[k + 1:i].min() > p):
                sweep = dict(dir=1, level=float(p), i=i)
        for (k, p) in sh[-10:]:
            if k < i - n and h[i] > p > c[i] and (i - 1 <= k or h[k + 1:i].max() < p):
                sweep = dict(dir=-1, level=float(p), i=i)

    hi = lo = eq = None
    pd_zone = None
    if sh and sl_ and sh[-1][1] > sl_[-1][1]:
        hi, lo = sh[-1][1], sl_[-1][1]
        eq = (hi + lo) / 2
        pd_zone = 'premium' if price > eq else 'discount'

    return dict(bar_ms=int(df['t'].iloc[-1]) if 't' in df else None, trend=trend, events=events[-12:], obs=obs, fvgs=fvgs, liq=liq,
                swings_h=sh, swings_l=sl_, ub_h=ub_h, ub_l=ub_l,
                hi=hi, lo=lo, eq=eq, pd_zone=pd_zone, atr=atr_v, sweep=sweep,
                ema50=ema50, ema200=ema200, price=price,
                last_event=events[-1] if events else None)


def _invalid(reason):
    return dict(valid=False, reason=reason)


def generate_signal(symbol, an, entry_tf, tfs, opts=None):
    """
    تولید سیگنال بر اساس روند تایم‌فریم‌های بالاتر + ساختار تایم‌فریم ورود.
    an: dict {tf: analysis}
    """
    a = an.get(entry_tf)
    if a is None:
        return _invalid('داده کافی نیست')
    idx = TF_ORDER.index(entry_tf)
    higher = [t for t in tfs if t in an and TF_ORDER.index(t) > idx]
    s = sum(an[t]['trend'] for t in higher)
    bias = 1 if s > 0 else -1 if s < 0 else a['trend']
    if bias == 0:
        return _invalid('روند مشخص نیست (بازار رنج)')
    if a['trend'] != bias:
        return _invalid('روند تایم‌فریم ورود با تایم‌فریم‌های بالاتر هم‌جهت نیست؛ منتظر CHoCH/BOS بمانید')

    opts = opts or {}
    sweep_ok = bool(a.get('sweep') and a['sweep']['dir'] == bias)
    if opts.get('require_sweep') and not sweep_ok:
        return _invalid('تأیید نقدینگی (Liquidity Sweep) هم‌جهت دیده نشد')

    price, atr = a['price'], a['atr']
    cands = []
    for z in a['obs'] + a['fvgs']:
        if z['dir'] != bias:
            continue
        mid = (z['top'] + z['bot']) / 2
        if bias == 1 and z['bot'] < price:
            cands.append((abs(price - min(mid, price)), z, min(mid, price)))
        elif bias == -1 and z['top'] > price:
            cands.append((abs(price - max(mid, price)), z, max(mid, price)))
    if not cands:
        return _invalid('ناحیه OB/FVG معتبری برای ورود پیدا نشد')
    cands.sort(key=lambda x: x[0])
    _, zone, entry = cands[0]

    overlap = any(o['type'] != zone['type'] and o['dir'] == bias and
                  o['bot'] <= zone['top'] and o['top'] >= zone['bot']
                  for o in a['obs'] + a['fvgs'])

    sl = zone['bot'] - 0.3 * atr if bias == 1 else zone['top'] + 0.3 * atr
    if abs(entry - sl) < 0.5 * atr:
        sl = entry - bias * 0.5 * atr
    risk = abs(entry - sl)

    # اهداف: نقدینگی ساختاری، سپس مضرب‌های R
    tps = []
    for t in (a['ub_h'] if bias == 1 else a['ub_l']):
        if (t - entry) * bias < 1.2 * risk or (t - entry) * bias > 6 * risk:
            continue
        if tps and (t - tps[-1]) * bias < 0.5 * risk:
            continue
        tps.append(t)
        if len(tps) == 3:
            break
    for r in (1.5, 2.5, 4.0, 6.0, 8.0, 10.0):
        v = entry + bias * risk * r
        if len(tps) < 3 and (not tps or (v - tps[-1]) * bias > 0):
            tps.append(v)
    rrs = [abs(t - entry) / risk for t in tps]

    # امتیاز اطمینان
    conf = 40
    conf += 10 * min(3, sum(1 for t in higher if an[t]['trend'] == bias))
    if (a['ema50'] > a['ema200']) == (bias == 1):
        conf += 10
    if (bias == 1 and a['pd_zone'] == 'discount') or (bias == -1 and a['pd_zone'] == 'premium'):
        conf += 10
    if overlap:
        conf += 10
    if a['last_event'] and a['last_event']['dir'] == bias:
        conf += 5
    if sweep_ok:
        conf += 10
    conf = min(conf, 95)

    in_zone = zone['bot'] <= price <= zone['top']
    side = 'LONG' if bias == 1 else 'SHORT'
    return dict(
        valid=True, structure_event=({'kind': a['last_event']['kind'], 'level': float(a['last_event']['level'])} if a.get('last_event') else None), bar_ms=a.get('bar_ms'), sweep=sweep_ok, symbol=symbol, tf=entry_tf, side=side, entry=float(entry), sl=float(sl),
        tps=[float(t) for t in tps], rrs=rrs, zone_type=zone['type'] + ('+' + ('FVG' if zone['type'] == 'OB' else 'OB') if overlap else ''),
        zone=(zone['bot'], zone['top']), confidence=conf, price=price,
        status='in_zone' if in_zone else 'waiting',
        higher={t: an[t]['trend'] for t in higher},
        exit_rule=(f"بسته شدن کندل {entry_tf} "
                   f"{'زیر' if bias == 1 else 'بالای'} {sl:.6g} یا CHoCH "
                   f"{'نزولی' if bias == 1 else 'صعودی'} در {entry_tf}"),
        key=f"{symbol}|{entry_tf}|{side}|{entry:.4g}",
    )
