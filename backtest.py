"""
backtest.py - بک‌تست استراتژی SMC روی داده‌ی تاریخی (با کارمزد، اسلیپیج و تقسیم خروج)
بدون وابستگی به رابط گرافیکی.
"""
import numpy as np
import pandas as pd

from smc import analyze, generate_signal, TF_ORDER

COLS = ['t', 'open', 'high', 'low', 'close', 'volume']


def tf_ms(tf):
    return int(tf[:-1]) * {'m': 60000, 'h': 3600000, 'd': 86400000, 'w': 604800000}[tf[-1]]


def fetch_history(ex, symbol, tf, bars, progress=None, should_stop=None):
    """دریافت تاریخچه‌ی کندل با صفحه‌بندی از ccxt."""
    ms = tf_ms(tf)
    now = ex.milliseconds()
    since = now - bars * ms
    rows = []
    while True:
        if should_stop and should_stop():
            break
        raw = ex.fetch_ohlcv(symbol, tf, since=since, limit=1000)
        if not raw:
            break
        rows += raw
        last = raw[-1][0]
        if progress:
            progress(f'دریافت {symbol} {tf}: {len(rows)} کندل')
        if last + ms >= now or last < since:
            break
        since = last + ms
    df = pd.DataFrame(rows, columns=COLS).drop_duplicates('t').sort_values('t').reset_index(drop=True)
    return df


def compute_stats(rs, risk_pct=1.0):
    arr = np.array(rs, dtype=float)
    n = len(arr)
    if n == 0:
        return dict(n=0, win_rate=0.0, avg_r=0.0, pf=0.0, total_r=0.0, max_dd_r=0.0,
                    avg_win=0.0, avg_loss=0.0, ret_pct=0.0, dd_pct=0.0)
    wins, losses = arr[arr > 0.05], arr[arr < -0.05]
    cum = np.cumsum(arr)
    peak = np.maximum.accumulate(np.r_[0.0, cum])[1:]
    dd = float((peak - cum).max())
    if len(losses) and losses.sum() != 0:
        pf = float(wins.sum() / abs(losses.sum()))
    else:
        pf = 999.0 if len(wins) else 0.0
    return dict(n=n, win_rate=len(wins) / n * 100, avg_r=float(arr.mean()), pf=min(pf, 999.0),
                total_r=float(arr.sum()), max_dd_r=dd,
                avg_win=float(wins.mean()) if len(wins) else 0.0,
                avg_loss=float(losses.mean()) if len(losses) else 0.0,
                ret_pct=float(arr.sum() * risk_pct), dd_pct=dd * risk_pct)


def conf_buckets(trades, risk_pct=1.0):
    out = {}
    for name, lo, hi in [('60-69', 0, 70), ('70-79', 70, 80), ('80+', 80, 101)]:
        rs = [t['r'] for t in trades if lo <= t['conf'] < hi]
        out[name] = compute_stats(rs, risk_pct)
    return out


def trade_r(side, entry, sl, exits, fee_pct):
    """exits: [(portion, price)] -> سود/زیان خالص به واحد R."""
    d = 1 if side == 'LONG' else -1
    risk = abs(entry - sl)
    gross = sum(p * (px - entry) * d for p, px in exits)
    fees = fee_pct / 100 * (entry + sum(p * px for p, px in exits))
    return (gross - fees) / risk if risk else 0.0


def norm_weights(w, n):
    w = list(w)[:n] if len(w) >= n else list(w) + [1.0] * (n - len(w))
    t = sum(w)
    return [x / t for x in w]


def run_backtest(frames, entry_tf, params=None, progress=None, should_stop=None):
    P = dict(min_conf=60, step=2, warm=250, window=300, max_wait=24, max_hold=300,
             fee_pct=0.1, slip_pct=0.05, risk_pct=1.0, be=True, require_sweep=False,
             oos=0.3, weights=(0.5, 0.3, 0.2))
    P.update(params or {})
    df = frames[entry_tf].reset_index(drop=True)
    N = len(df)
    idx = TF_ORDER.index(entry_tf)
    higher = [t for t in frames if t != entry_tf and TF_ORDER.index(t) > idx]
    tfs = [entry_tf] + higher
    T, H, L, C = (df[c].values.astype(float) for c in ('t', 'high', 'low', 'close'))
    ems = tf_ms(entry_tf)
    hclose = {t: frames[t]['t'].values + tf_ms(t) for t in higher}
    hcache = {t: {} for t in higher}
    opts = dict(require_sweep=P['require_sweep'])
    slip = P['slip_pct'] / 100
    trades = []

    def hist_an(t, tclose):
        k = int(np.searchsorted(hclose[t], tclose, side='right'))
        if k < 40:
            return None
        if k not in hcache[t]:
            hcache[t][k] = analyze(frames[t].iloc[max(0, k - P['window']):k])
        return hcache[t][k]

    i = P['warm']
    while i < N - 2:
        if should_stop and should_stop():
            break
        if progress and i % 50 == 0:
            progress(f'بک‌تست... {i}/{N}  ({len(trades)} معامله)')
        an = {entry_tf: analyze(df.iloc[max(0, i + 1 - P['window']):i + 1])}
        ok = True
        for t in higher:
            a = hist_an(t, T[i] + ems)
            if a is None:
                ok = False
                break
            an[t] = a
        sg = generate_signal('X', an, entry_tf, tfs, opts) if ok else None
        if not sg or not sg.get('valid') or sg['confidence'] < P['min_conf']:
            i += P['step']
            continue

        side, entry, sl, tps = sg['side'], sg['entry'], sg['sl'], sg['tps']
        long = side == 'LONG'
        w = norm_weights(P['weights'], len(tps))
        # --- انتظار برای پر شدن سفارش لیمیت
        j = None
        for k in range(i + 1, min(i + 1 + P['max_wait'], N)):
            if (long and L[k] <= entry) or (not long and H[k] >= entry):
                j = k
                break
            if (long and H[k] >= tps[0]) or (not long and L[k] <= tps[0]):
                break                                   # هدف اول بدون ورود لمس شد
        if j is None:
            i += P['step']
            continue
        # --- مدیریت معامله
        sl_now, hits, exits, done_k = sl, 0, [], None
        remaining = 1.0
        for k in range(j, min(j + P['max_hold'], N)):
            stop_hit = (long and L[k] <= sl_now) or (not long and H[k] >= sl_now)
            if stop_hit:
                px = sl_now * (1 - slip) if long else sl_now * (1 + slip)
                exits.append((remaining, px))
                remaining, done_k = 0.0, k
                break
            if k == j:
                continue                                 # ترتیب نامشخص در کندل ورود؛ محافظه‌کارانه
            for n_, tp in enumerate(tps):
                if n_ < hits:
                    continue
                if (long and H[k] >= tp) or (not long and L[k] <= tp):
                    exits.append((w[n_], tp))
                    remaining -= w[n_]
                    hits += 1
                    if n_ == 0 and P['be']:
                        sl_now = entry
                else:
                    break
            if hits == len(tps):
                remaining, done_k = 0.0, k
                break
        if done_k is None:
            done_k = min(j + P['max_hold'], N) - 1
            px = C[done_k] * (1 - slip) if long else C[done_k] * (1 + slip)
            exits.append((max(remaining, 0.0), px))
        exits = [(p, x) for p, x in exits if p > 1e-9]
        r = trade_r(side, entry, sl, exits, P['fee_pct'])
        trades.append(dict(i=i, t_signal=int(T[i]), t_exit=int(T[done_k]), side=side, entry=entry, sl=sl,
                           tp1=tps[0], conf=sg['confidence'], hits=hits, r=r))
        i = done_k + 1

    split_t = T[int(N * (1 - P['oos']))] if N else 0
    rs_all = [t['r'] for t in trades]
    rs_is = [t['r'] for t in trades if t['t_signal'] < split_t]
    rs_oos = [t['r'] for t in trades if t['t_signal'] >= split_t]
    rp = P['risk_pct']
    return dict(trades=trades, split_t=int(split_t),
                all=compute_stats(rs_all, rp), is_=compute_stats(rs_is, rp), oos=compute_stats(rs_oos, rp),
                buckets=conf_buckets(trades, rp), bars=N)
