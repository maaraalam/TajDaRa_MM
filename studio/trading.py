"""
trading.py - مدیریت ریسک پرتفوی، پیپر‌تریدینگ (دمو) و آمار عملکرد
بدون وابستگی به رابط گرافیکی.
"""
import json
import time
import sqlite3
import datetime as dt

from backtest import compute_stats, norm_weights

DEFAULT_WEIGHTS = (0.5, 0.3, 0.2)


class PaperBroker:
    """حساب دمو: هر سیگنال پیگیری‌شده با ریسک ثابت، تقسیم خروج و سربه‌سر پس از TP1 ثبت می‌شود."""

    def __init__(self, db_file):
        self.con = sqlite3.connect(db_file, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("""CREATE TABLE IF NOT EXISTS paper(
            id INTEGER PRIMARY KEY AUTOINCREMENT, opened_at REAL, closed_at REAL, exchange TEXT,
            symbol TEXT, side TEXT, entry REAL, sl REAL, tps TEXT, weights TEXT, conf REAL, tf TEXT,
            risk_amt REAL, units REAL, remaining REAL, realized REAL, hits INTEGER, status TEXT, r REAL,
            source TEXT)""")
        self.con.commit()

    def open(self, sig, exchange, balance, risk_pct, fee_pct, source='auto'):
        entry, sl = sig['entry'], sig['sl']
        risk = abs(entry - sl)
        if risk <= 0:
            return None
        risk_amt = balance * risk_pct / 100
        units = risk_amt / risk
        w = norm_weights(DEFAULT_WEIGHTS, len(sig['tps']))
        realized = -entry * units * fee_pct / 100
        cur = self.con.execute(
            "INSERT INTO paper(opened_at,exchange,symbol,side,entry,sl,tps,weights,conf,tf,risk_amt,units,"
            "remaining,realized,hits,status,r,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), exchange, sig['symbol'], sig['side'], entry, sl, json.dumps(sig['tps']),
             json.dumps(w), sig.get('confidence') or 0, sig.get('tf', ''), risk_amt, units, 1.0, realized,
             0, 'open', 0.0, source))
        self.con.commit()
        return cur.lastrowid

    def _row(self, pid):
        return self.con.execute("SELECT * FROM paper WHERE id=?", (pid,)).fetchone()

    def _exit(self, pid, portion, price, fee_pct, hit_n=None):
        r = self._row(pid)
        if not r or r['status'] != 'open':
            return
        d = 1 if r['side'] == 'LONG' else -1
        portion = min(portion, r['remaining'])
        pnl = (price - r['entry']) * d * r['units'] * portion - price * r['units'] * portion * fee_pct / 100
        realized = r['realized'] + pnl
        remaining = r['remaining'] - portion
        hits = max(r['hits'], hit_n or 0)
        if remaining <= 1e-9:
            self.con.execute("UPDATE paper SET realized=?, remaining=0, hits=?, status='closed', closed_at=?, r=? "
                             "WHERE id=?", (realized, hits, time.time(),
                                            realized / r['risk_amt'] if r['risk_amt'] else 0, pid))
        else:
            self.con.execute("UPDATE paper SET realized=?, remaining=?, hits=? WHERE id=?",
                             (realized, remaining, hits, pid))
        self.con.commit()

    def tp(self, pid, n, price, fee_pct):
        r = self._row(pid)
        if not r or n <= r['hits']:
            return
        w = json.loads(r['weights'])
        self._exit(pid, w[n - 1] if n - 1 < len(w) else r['remaining'], price, fee_pct, hit_n=n)

    def stop(self, pid, price, slip_pct, fee_pct):
        r = self._row(pid)
        if not r:
            return
        slip = slip_pct / 100
        px = price * (1 - slip) if r['side'] == 'LONG' else price * (1 + slip)
        self._exit(pid, r['remaining'], px, fee_pct)

    def closed(self):
        return [dict(x) for x in self.con.execute(
            "SELECT * FROM paper WHERE status='closed' ORDER BY closed_at").fetchall()]

    def open_rows(self):
        return [dict(x) for x in self.con.execute("SELECT * FROM paper WHERE status='open'").fetchall()]


class RiskManager:
    """قوانین ریسک سطح پرتفوی؛ قبل از ارسال هر سیگنال خودکار بررسی می‌شود."""

    def __init__(self, S):
        self.S = S

    def check(self, sig, tracked, closed_rows, now=None):
        S = self.S
        if not S.get('risk_on', True):
            return True, ''
        now = now or time.time()
        rp = S['risk_pct']
        if (len(tracked) + 1) * rp > S['max_total_risk'] + 1e-9:
            return False, f"سقف ریسک کل ({S['max_total_risk']:g}%) پر است"
        same = sum(1 for t in tracked if t['sig']['side'] == sig['side'])
        if same >= S['max_same_dir']:
            return False, f"سقف معاملات هم‌جهت ({S['max_same_dir']}) پر است"
        d0 = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        day_r = sum(r['r'] for r in closed_rows if r['closed_at'] and r['closed_at'] >= d0)
        if day_r * rp <= -S['max_daily_loss'] + 1e-9:
            return False, f"سقف ضرر روزانه ({S['max_daily_loss']:g}%) رسیده؛ توقف تا فردا"
        k = int(S['max_consec_losses'])
        last = closed_rows[-k:] if k > 0 else []
        if k > 0 and len(last) == k and all(r['r'] < -0.05 for r in last) \
                and now - last[-1]['closed_at'] < S['pause_hours'] * 3600:
            return False, f"{k} ضرر پشت‌سرهم؛ توقف {S['pause_hours']:g} ساعته"
        return True, ''


def summarize(rows, risk_pct=1.0):
    """آمار کلی + تفکیک بر اساس نماد، جهت و درصد اطمینان + منحنی سرمایه (R تجمعی)."""
    rs = [r['r'] for r in rows]
    out = dict(all=compute_stats(rs, risk_pct), by_symbol={}, by_side={}, by_conf={}, equity=[], times=[])
    for key, field in (('by_symbol', 'symbol'), ('by_side', 'side')):
        for v in sorted({r[field] for r in rows}):
            out[key][v] = compute_stats([r['r'] for r in rows if r[field] == v], risk_pct)
    for name, lo, hi in (('<70', 0, 70), ('70-79', 70, 80), ('80+', 80, 101)):
        out['by_conf'][name] = compute_stats([r['r'] for r in rows if lo <= (r['conf'] or 0) < hi], risk_pct)
    c = 0.0
    for r in rows:
        c += r['r']
        out['equity'].append(c)
        out['times'].append(r['closed_at'])
    return out


def report_text(rows, days, risk_pct, title='Tajdara M&M'):
    since = time.time() - days * 86400
    sel = [r for r in rows if r['closed_at'] and r['closed_at'] >= since]
    s = summarize(sel, risk_pct)['all']
    L = [f"📊 <b>{title}</b> - گزارش {days} روز اخیر",
         f"تعداد معاملات بسته‌شده: {s['n']}",
         f"نرخ برد: {s['win_rate']:.0f}%   |   میانگین R: {s['avg_r']:+.2f}",
         f"ضریب سود (PF): {s['pf']:.2f}   |   مجموع: {s['total_r']:+.2f}R ({s['ret_pct']:+.1f}%)",
         f"بیشینه افت: {s['max_dd_r']:.2f}R ({s['dd_pct']:.1f}%)",
         "⚠️ نتایج دمو است و آینده را تضمین نمی‌کند."]
    return '\n'.join(L)


PRO_DEFAULTS = dict(
    risk_on=True, max_total_risk=3.0, max_same_dir=3, max_daily_loss=3.0, max_consec_losses=3,
    pause_hours=6.0, be_after_tp1=True, slip_pct=0.05, paper_on=True,
    btc_filter=True, min_volume_usd=2_000_000.0, require_sweep=False,
    weekly_report=False, last_report=0.0,
)
