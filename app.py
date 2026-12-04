"""
Tajdara M&M - تحلیلگر اسمارت‌مانی، اسکنر، بک‌تست و دمو برای کریپتو و طلا
اجرا:  python app.py
"""
import sys
import os
import re
import shutil
import json
import time
import sqlite3
import threading
import datetime as dt
from bisect import bisect_left
from html import escape

import pandas as pd
import requests
import ccxt
import pyqtgraph as pg
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QRectF, QPointF

from smc import analyze, generate_signal, TF_ORDER
from trading import PaperBroker, RiskManager, PRO_DEFAULTS, report_text
from pro_tabs import BacktestTab, StatsTab, RiskTab, AlertsTab

# ---------------------------------------------------------------- تنظیمات
APP_NAME = 'Tajdara M&M'
APP_DIR = os.path.join(os.path.expanduser('~'), '.tajdara_mm')
_OLD_DIR = os.path.join(os.path.expanduser('~'), '.smc_trader')
if not os.path.exists(APP_DIR) and os.path.isdir(_OLD_DIR):
    try:
        shutil.copytree(_OLD_DIR, APP_DIR)        # انتقال داده‌های نسخه‌ی قبلی
    except Exception:
        pass
os.makedirs(APP_DIR, exist_ok=True)
SETTINGS_FILE = os.path.join(APP_DIR, 'settings.json')
DB_FILE = os.path.join(APP_DIR, 'journal.db')
TRACK_FILE = os.path.join(APP_DIR, 'tracked.json')
WATCH_FILE = os.path.join(APP_DIR, 'watchlist.json')
LAST_FILE = os.path.join(APP_DIR, 'last_sent.json')
ALERT_FILE = os.path.join(APP_DIR, 'alerts.json')

DEFAULTS = dict(exchange='binance', symbol='BTC/USDT', tf='1h',
                tg_token='', tg_chat='', auto_send=False, min_conf=60,
                balance=1000.0, risk_pct=1.0, fee_pct=0.1, refresh=5, proxy='',
                near_pct=0.5, scan_on=False, scan_tfs=['15m', '1h'], scan_interval=120, cooldown_h=4.0)
DEFAULTS.update(PRO_DEFAULTS)
TFS = ['5m', '15m', '1h', '4h', '1d']
TF_SEC = {'5m': 300, '15m': 900, '1h': 3600, '4h': 14400, '1d': 86400}
_POPULAR = ['binance', 'bybit', 'okx', 'kucoin', 'bitget', 'gate', 'mexc', 'kraken', 'coinbase']
EXCHANGES = _POPULAR + [e for e in sorted(ccxt.exchanges) if e not in _POPULAR]
SCAN_TF_OPTIONS = ['5m', '15m', '1h', '4h']
# طلا: توکن‌های طلا روی صرافی‌های کریپتو (هر توکن ≈ ۱ اونس طلا)
ALIASES = {'GOLD': 'PAXG/USDT', 'XAU': 'PAXG/USDT', 'طلا': 'PAXG/USDT',
           'PAXG': 'PAXG/USDT', 'XAUT': 'XAUT/USDT'}
TREND_TXT = {1: 'صعودی ▲', -1: 'نزولی ▼', 0: 'رنج ─'}
GREEN, RED, BLUE, YELLOW = '#26a69a', '#ef5350', '#2962ff', '#f0b90b'


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s):
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def normalize_symbol(text):
    s = text.strip().upper()
    if s in ALIASES:
        return ALIASES[s]
    s = s.replace('-', '/').replace(' ', '')
    if '/' not in s:
        s += '/USDT'
    return s


def fmt(v):
    if v is None:
        return '—'
    return f'{v:,.2f}' if abs(v) >= 100 else f'{v:.6g}'


# ---------------------------------------------------------------- ژورنال معاملات
def calc_pnl(side, entry, exit_price, size, fee_pct, lev=1):
    d = 1 if side == 'LONG' else -1
    gross = (exit_price - entry) * size * d
    fees = (entry + exit_price) * size * fee_pct / 100
    net = gross - fees
    margin = entry * size / max(lev, 1)
    return net, (net / margin * 100 if margin else 0)


class Journal:
    def __init__(self):
        self.con = sqlite3.connect(DB_FILE, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("""CREATE TABLE IF NOT EXISTS trades(
            id INTEGER PRIMARY KEY AUTOINCREMENT, opened_at TEXT, symbol TEXT, side TEXT,
            entry REAL, size REAL, lev REAL, sl REAL, tp REAL, exit_price REAL,
            status TEXT, closed_at TEXT, note TEXT, fee_pct REAL)""")
        self.con.commit()

    def add(self, v, fee_pct):
        self.con.execute(
            "INSERT INTO trades(opened_at,symbol,side,entry,size,lev,sl,tp,status,note,fee_pct) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (dt.datetime.now().strftime('%Y-%m-%d %H:%M'), v['symbol'], v['side'], v['entry'],
             v['size'], v['lev'], v['sl'], v['tp'], 'open', v['note'], fee_pct))
        self.con.commit()

    def get(self, tid):
        return self.con.execute('SELECT * FROM trades WHERE id=?', (tid,)).fetchone()

    def all(self):
        return self.con.execute("SELECT * FROM trades ORDER BY id DESC").fetchall()

    def close(self, tid, price):
        self.con.execute("UPDATE trades SET exit_price=?, status='closed', closed_at=? WHERE id=?",
                         (price, dt.datetime.now().strftime('%Y-%m-%d %H:%M'), tid))
        self.con.commit()

    def delete(self, tid):
        self.con.execute("DELETE FROM trades WHERE id=?", (tid,))
        self.con.commit()


class AddTradeDialog(QtWidgets.QDialog):
    def __init__(self, parent, symbol='', side='LONG', entry=0.0, sl=0.0, tp=0.0, size=0.0):
        super().__init__(parent)
        self.setWindowTitle('ثبت معامله جدید')
        f = QtWidgets.QFormLayout(self)

        def spin(v, dec=8):
            s = QtWidgets.QDoubleSpinBox()
            s.setDecimals(dec)
            s.setRange(0, 1e12)
            s.setValue(v)
            return s
        self.sym = QtWidgets.QLineEdit(symbol)
        self.side = QtWidgets.QComboBox()
        self.side.addItems(['LONG', 'SHORT'])
        self.side.setCurrentText(side)
        self.entry, self.size = spin(entry), spin(size)
        self.sl, self.tp = spin(sl), spin(tp)
        self.lev = spin(1, 1)
        self.lev.setRange(1, 125)
        self.note = QtWidgets.QLineEdit()
        for lbl, w in [('نماد', self.sym), ('جهت', self.side), ('قیمت ورود', self.entry),
                       ('حجم (واحد دارایی)', self.size), ('حد ضرر', self.sl),
                       ('حد سود', self.tp), ('اهرم', self.lev), ('یادداشت', self.note)]:
            f.addRow(lbl, w)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                        QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return dict(symbol=self.sym.text().strip().upper(), side=self.side.currentText(),
                    entry=self.entry.value(), size=self.size.value(), sl=self.sl.value(),
                    tp=self.tp.value(), lev=self.lev.value(), note=self.note.text())


class ManualSignalDialog(QtWidgets.QDialog):
    def __init__(self, parent, symbol='', price=0.0):
        super().__init__(parent)
        self.setWindowTitle('تعریف سیگنال دستی')
        self.setMinimumWidth(380)
        f = QtWidgets.QFormLayout(self)

        def spin(v=0.0, dec=8):
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(dec)
            sp.setRange(0, 1e12)
            sp.setValue(v)
            return sp
        self.sym = QtWidgets.QLineEdit(symbol)
        self.side = QtWidgets.QComboBox()
        self.side.addItems(['LONG', 'SHORT'])
        self.entry, self.sl = spin(price), spin()
        self.tp1, self.tp2, self.tp3 = spin(), spin(), spin()
        self.note = QtWidgets.QLineEdit()
        self.chk_tg = QtWidgets.QCheckBox('ارسال به تلگرام و پیگیری (ورود / TP / خروج)')
        self.chk_tg.setChecked(True)
        self.chk_j = QtWidgets.QCheckBox('ثبت در ژورنال هم')
        self.size, self.lev = spin(0.0), spin(1.0, 1)
        self.lev.setRange(1, 125)
        for lbl, w in [('نماد', self.sym), ('جهت', self.side), ('نقطه ورود', self.entry),
                       ('حد ضرر', self.sl), ('سیو سود 1', self.tp1),
                       ('سیو سود 2 (اختیاری)', self.tp2), ('سیو سود 3 (اختیاری)', self.tp3),
                       ('توضیح (اختیاری)', self.note), ('', self.chk_tg), ('', self.chk_j),
                       ('حجم برای ژورنال', self.size), ('اهرم', self.lev)]:
            f.addRow(lbl, w)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                        QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.try_accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        long = self.side.currentText() == 'LONG'
        tps = sorted([x for x in (self.tp1.value(), self.tp2.value(), self.tp3.value()) if x > 0],
                     reverse=not long)
        return dict(symbol=self.sym.text(), side=self.side.currentText(), entry=self.entry.value(),
                    sl=self.sl.value(), tps=tps, note=self.note.text().strip(), tg=self.chk_tg.isChecked(),
                    journal=self.chk_j.isChecked(), size=self.size.value(), lev=self.lev.value())

    def try_accept(self):
        v = self.values()
        long = v['side'] == 'LONG'
        ok = v['entry'] > 0 and v['sl'] > 0 and v['tps'] and (
            (long and v['sl'] < v['entry'] < min(v['tps'])) or
            (not long and v['sl'] > v['entry'] > max(v['tps'])))
        if not ok:
            QtWidgets.QMessageBox.warning(
                self, 'مقادیر نامعتبر',
                'برای LONG باید: حد ضرر < ورود < سیو سودها\nبرای SHORT باید: حد ضرر > ورود > سیو سودها')
            return
        self.accept()


# ---------------------------------------------------------------- دریافت داده زنده
class DataWorker(QThread):
    data = pyqtSignal(object, object)   # key, {tf: DataFrame}
    error = pyqtSignal(str)
    ticks = pyqtSignal(object, object)  # key, {symbol: DataFrame 1m}

    def __init__(self, exchange_id, symbol, active_tf, refresh, proxy=''):
        super().__init__()
        self.proxy = proxy
        self.extra = set()
        self.exchange_id, self.symbol = exchange_id, symbol
        self.active_tf, self.refresh = active_tf, refresh
        self.key = (exchange_id, symbol)
        self._run = True

    def stop(self):
        self._run = False

    def run(self):
        try:
            cfg = {'enableRateLimit': True, 'timeout': 20000}
            if self.proxy:
                cfg['proxies'] = {'http': self.proxy, 'https': self.proxy}
            ex = getattr(ccxt, self.exchange_id)(cfg)
        except Exception as e:
            self.error.emit(f'خطا در ساخت اتصال: {e}')
            return
        last_full = {}
        while self._run:
            out, now = {}, time.time()
            try:
                for tf in TFS:
                    if not self._run:
                        return
                    if tf == self.active_tf or now - last_full.get(tf, 0) > 30:
                        raw = ex.fetch_ohlcv(self.symbol, tf, limit=500)
                        out[tf] = pd.DataFrame(raw, columns=['t', 'open', 'high', 'low', 'close', 'volume'])
                        last_full[tf] = now
                if out:
                    self.data.emit(self.key, out)
                    self.error.emit('')
            except Exception as e:
                self.error.emit(f'{type(e).__name__}: {str(e)[:160]}')
            for _ in range(int(self.refresh * 10)):
                if not self._run:
                    return
                self.msleep(100)


class ScanWorker(QThread):
    """اسکن خودکار واچ‌لیست: تحلیل SMC و تولید سیگنال برای هر ارز/صرافی."""
    result = pyqtSignal(object)
    status = pyqtSignal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._run = True
        self.pool = {}
        self.btc_cache = {}

    def stop(self):
        self._run = False

    def exch(self, eid):
        if eid not in self.pool:
            c = {'enableRateLimit': True, 'timeout': 20000}
            if self.cfg.get('proxy'):
                c['proxies'] = {'http': self.cfg['proxy'], 'https': self.cfg['proxy']}
            self.pool[eid] = getattr(ccxt, eid)(c)
        return self.pool[eid]

    def btc_trend(self, eid):
        """روند ساختاری ۴ساعته‌ی BTC (کش ۱۵ دقیقه‌ای)."""
        c = self.btc_cache.get(eid)
        if c and time.time() - c[0] < 900:
            return c[1]
        try:
            raw = self.exch(eid).fetch_ohlcv('BTC/USDT', '4h', limit=300)
            df = pd.DataFrame(raw, columns=['t', 'open', 'high', 'low', 'close', 'volume'])
            tr = analyze(df)['trend'] if len(df) > 40 else None
        except Exception:
            tr = None
        self.btc_cache[eid] = (time.time(), tr)
        return tr

    def run(self):
        while self._run:
            items, entry = list(self.cfg['items']), list(self.cfg['entry_tfs'])
            if items and entry:
                idx = min(TF_ORDER.index(t) for t in entry)
                need = [t for t in TFS if TF_ORDER.index(t) >= idx]
                for n, (eid, sym) in enumerate(items, 1):
                    if not self._run:
                        return
                    self.status.emit(f'در حال اسکن {sym} @ {eid} ({n}/{len(items)})')
                    res = dict(ex=eid, sym=sym, price=None, trends={}, signals=[], reason='', error='')
                    try:
                        ex = self.exch(eid)
                        an = {}
                        for tf in need:
                            raw = ex.fetch_ohlcv(sym, tf, limit=500)
                            df = pd.DataFrame(raw, columns=['t', 'open', 'high', 'low', 'close', 'volume'])
                            if len(df) > 40:
                                an[tf] = analyze(df)
                        res['trends'] = {tf: a['trend'] for tf, a in an.items()}
                        if an:
                            res['price'] = next(iter(an.values()))['price']
                        flt = self.cfg.get('filters') or {}
                        for tf in entry:
                            if tf in an:
                                sg = generate_signal(sym, an, tf, TFS, dict(require_sweep=flt.get('sweep', False)))
                                if sg.get('valid'):
                                    res['signals'].append(sg)
                                else:
                                    res['reason'] = sg.get('reason', '')
                        base = sym.split('/')[0]
                        if res['signals'] and flt.get('vol', 0) > 0:
                            try:
                                qv = ex.fetch_ticker(sym).get('quoteVolume')
                            except Exception:
                                qv = None
                            res['volume'] = qv
                            if qv is not None and qv < flt['vol']:
                                res['signals'] = []
                                res['reason'] = f'حجم ۲۴ساعته کم است ({qv:,.0f}$)'
                        if res['signals'] and flt.get('btc') and base not in ('BTC', 'PAXG', 'XAUT'):
                            bt = self.btc_trend(eid)
                            if bt:
                                keep = [x for x in res['signals']
                                        if not ((x['side'] == 'LONG' and bt == -1) or (x['side'] == 'SHORT' and bt == 1))]
                                if not keep:
                                    res['reason'] = 'خلاف روند ۴ساعته‌ی BTC (فیلتر بازار)'
                                res['signals'] = keep
                    except Exception as e:
                        res['error'] = f'{type(e).__name__}: {str(e)[:90]}'
                    self.result.emit(res)
                self.status.emit('آخرین اسکن کامل: ' + dt.datetime.now().strftime('%H:%M:%S'))
            for _ in range(int(max(self.cfg['interval'], 10) * 10)):
                if not self._run:
                    return
                self.msleep(100)


class TrackWorker(QThread):
    """دریافت قیمت (کندل ۱ دقیقه) برای سیگنال‌های در حال پیگیری."""
    ticks = pyqtSignal(object)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._run = True
        self.pool = {}

    def stop(self):
        self._run = False

    def exch(self, eid):
        if eid not in self.pool:
            c = {'enableRateLimit': True, 'timeout': 20000}
            if self.cfg.get('proxy'):
                c['proxies'] = {'http': self.cfg['proxy'], 'https': self.cfg['proxy']}
            self.pool[eid] = getattr(ccxt, eid)(c)
        return self.pool[eid]

    def run(self):
        while self._run:
            out = {}
            for (eid, sym) in list(self.cfg['targets']):
                if not self._run:
                    return
                try:
                    raw = self.exch(eid).fetch_ohlcv(sym, '1m', limit=5)
                    out[(eid, sym)] = pd.DataFrame(raw, columns=['t', 'open', 'high', 'low', 'close', 'volume'])
                except Exception:
                    pass
            if out:
                self.ticks.emit(out)
            for _ in range(80):
                if not self._run:
                    return
                self.msleep(100)


# ---------------------------------------------------------------- کندل‌استیک
class CandleItem(pg.GraphicsObject):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.times = []
        self.w = 1.0
        self.br = QRectF(0, 0, 1, 1)

    def set_data(self, df, tf_sec):
        self.prepareGeometryChange()
        self.w = tf_sec * 0.35
        self.rows = list(zip((df['t'] / 1000).tolist(), df['open'].tolist(), df['high'].tolist(),
                             df['low'].tolist(), df['close'].tolist()))
        self.times = [r[0] for r in self.rows]
        lo, hi = float(df['low'].min()), float(df['high'].max())
        t0, t1 = float(df['t'].iloc[0]) / 1000, float(df['t'].iloc[-1]) / 1000
        self.br = QRectF(t0 - self.w, lo, (t1 - t0) + 2 * self.w, max(hi - lo, 1e-9))
        self.update()

    def nearest(self, timestamp, interval):
        index = bisect_left(self.times, timestamp)
        candidates = self.rows[max(0, index - 1):index + 1]
        if candidates:
            row = min(candidates, key=lambda bar: abs(timestamp - bar[0]))
            if abs(timestamp - row[0]) <= interval / 2:
                return row

    def paint(self, p, *args):
        w = self.w
        for t, o, h, l, c in self.rows:
            col = GREEN if c >= o else RED
            p.setPen(pg.mkPen(col))
            p.setBrush(pg.mkBrush(col))
            p.drawLine(QPointF(t, l), QPointF(t, h))
            p.drawRect(QRectF(t - w, min(o, c), 2 * w, abs(c - o)))

    def boundingRect(self):
        return self.br


def rect_item(x0, x1, y0, y1, color, alpha=55):
    r = QtWidgets.QGraphicsRectItem(QRectF(x0, y0, x1 - x0, y1 - y0))
    c = QtGui.QColor(color)
    c.setAlpha(alpha)
    r.setBrush(QtGui.QBrush(c))
    r.setPen(pg.mkPen(None))
    r.setZValue(-5)
    return r


# ---------------------------------------------------------------- متن سیگنال
def signal_text(sig, exchange, settings, html=True):
    b = (lambda s: f'<b>{s}</b>') if html else (lambda s: s)
    code = (lambda s: f'<code>{s}</code>') if html else (lambda s: s)
    if not sig.get('valid'):
        return f"⚪ سیگنالی وجود ندارد\n{sig.get('reason', '')}"
    long = sig['side'] == 'LONG'
    risk = abs(sig['entry'] - sig['sl'])
    size = settings['balance'] * settings['risk_pct'] / 100 / risk if risk else 0
    L = [f"{'🟢 خرید (LONG)' if long else '🔴 فروش (SHORT)'} {b(sig['symbol'])} | {exchange} | {sig['tf']}",
         f"📍 نقطه ورود: {code(fmt(sig['entry']))}   ({sig['zone_type']}: {fmt(sig['zone'][0])} – {fmt(sig['zone'][1])})",
         f"🛑 حد ضرر: {code(fmt(sig['sl']))}"]
    aligned = [tf for tf, trend in sig['higher'].items() if trend == (1 if long else -1)]
    reason = f"انتخاب ناحیهٔ {sig['zone_type']} در روند {'صعودی' if long else 'نزولی'} {sig['tf']}"
    if aligned:
        reason += ' · هم‌جهتی ' + '، '.join(aligned)
    if sig.get('sweep'):
        reason += ' · تأیید جمع‌آوری نقدینگی'
    L.append('دلیل سیگنال: ' + reason)
    for i, (t, r) in enumerate(zip(sig['tps'], sig['rrs']), 1):
        L.append(f"🎯 سیو سود {i}: {code(fmt(t))}   (RR {r:.1f})")
    L.append(f"🚪 خروج: {sig['exit_rule']}")
    L.append("🔒 پس از TP1 حد ضرر را به نقطه ورود ببرید.")
    L.append(f"🧭 روند تایم‌فریم‌های بالاتر: " +
             ' | '.join(f"{t}: {TREND_TXT[v]}" for t, v in sig['higher'].items()))
    L.append(f"⚡ اطمینان: {sig['confidence']}%   |   وضعیت: " +
             ('در ناحیه ورود' if sig['status'] == 'in_zone' else 'منتظر پولبک'))
    L.append(f"💼 حجم پیشنهادی ({settings['risk_pct']}% ریسک از {settings['balance']:g}): {size:.6g}")
    L.append("⚠️ تحلیل آموزشی است و توصیه مالی نیست.")
    return '\n'.join(L)


def manual_text(sig, exchange, settings):
    long = sig['side'] == 'LONG'
    risk = abs(sig['entry'] - sig['sl'])
    size = settings['balance'] * settings['risk_pct'] / 100 / risk if risk else 0
    L = [f"{'🟢 خرید (LONG)' if long else '🔴 فروش (SHORT)'} <b>{sig['symbol']}</b> | {exchange}",
         f"📍 نقطه ورود: <code>{fmt(sig['entry'])}</code>",
         f"🛑 حد ضرر: <code>{fmt(sig['sl'])}</code>"]
    for i, (t, r) in enumerate(zip(sig['tps'], sig['rrs']), 1):
        L.append(f"🎯 سیو سود {i}: <code>{fmt(t)}</code>   (RR {r:.1f})")
    if sig.get('note'):
        L.append(f"📝 {escape(sig['note'])}")
    L.append("🔒 پس از TP1 حد ضرر را به نقطه ورود ببرید.")
    L.append(f"💼 حجم پیشنهادی ({settings['risk_pct']}% ریسک از {settings['balance']:g}): {size:.6g}")
    L.append("⚠️ توصیه مالی نیست.")
    return '\n'.join(L)


def send_telegram(token, chat, text, cb=None, proxy=''):
    def run():
        try:
            r = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                              json={'chat_id': chat, 'text': text, 'parse_mode': 'HTML'}, timeout=15,
                              proxies={'http': proxy, 'https': proxy} if proxy else None)
            ok, msg = r.ok, ('' if r.ok else r.text[:200])
        except Exception as e:
            ok, msg = False, type(e).__name__
        if cb:
            cb(ok, msg)
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- پنجره اصلی
class MainWindow(QtWidgets.QMainWindow):
    tg_result = pyqtSignal(bool, str)
    near_result = pyqtSignal(object, str, bool, str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle('Tajdara M&M - تحلیلگر اسمارت‌مانی')
        self.resize(1500, 900)
        self.S = load_settings()
        self.journal = Journal()
        self.paper = PaperBroker(DB_FILE)
        self.exchanges = EXCHANGES
        self.normalize = normalize_symbol
        self.alerts = load_json(ALERT_FILE, [])
        self.frames, self.an = {}, {}
        self.sig = None
        self.sent_keys = set()
        self.tracked_list = self.load_tracked()
        self.dirty = False
        self.watch = [tuple(x) for x in load_json(WATCH_FILE, [])]
        if not self.watch:
            self.watch = [(self.S['exchange'], normalize_symbol(self.S['symbol']))]
        self.last_sent = load_json(LAST_FILE, {})
        self.scan_res = {}
        self.scanner = None
        self.tracker = None
        self.scan_cfg = dict(items=list(self.watch), entry_tfs=list(self.S['scan_tfs']),
                             interval=self.S['scan_interval'], proxy=self.S.get('proxy', ''),
                             filters=dict(btc=self.S['btc_filter'], vol=self.S['min_volume_usd'],
                                          sweep=self.S['require_sweep']))
        self.track_cfg = dict(targets=set(), proxy=self.S.get('proxy', ''))
        self.overlay = []
        self.worker = None
        self.old_workers = []
        self.key = None
        self.first_view = True
        self.last_price = {}
        self.sym = self.S['symbol']
        self.tf = self.S['tf']
        self.exchange = self.S['exchange']

        tabs = QtWidgets.QTabWidget()
        self.tabs = tabs
        self.setCentralWidget(tabs)
        tabs.addTab(self.build_chart_tab(), '📈 نمودار و سیگنال')
        tabs.addTab(self.build_watch_tab(), '🔍 واچ‌لیست و اسکنر خودکار')
        tabs.addTab(self.build_journal_tab(), '📒 ژورنال معاملات')
        self.bt_tab = BacktestTab(self)
        self.stats_tab = StatsTab(self)
        self.risk_tab = RiskTab(self)
        self.alerts_tab = AlertsTab(self)
        tabs.addTab(self.bt_tab, '🧪 بک‌تست')
        tabs.addTab(self.stats_tab, '📊 آمار و دمو')
        tabs.addTab(self.risk_tab, '🛡 ریسک و فیلترها')
        tabs.addTab(self.alerts_tab, '🔔 هشدار قیمت')
        tabs.addTab(self.build_settings_tab(), '⚙️ تنظیمات')
        self.pending_near = set()
        self.near_result.connect(self.on_near_result)
        self.tg_result.connect(self.on_tg_result)
        self.refresh_track_list()
        self.refresh_watch_table()
        self.sync_extra()
        self.start_tracker()
        self.start_stream()
        self.report_timer = QtCore.QTimer(self)
        self.report_timer.timeout.connect(self.weekly_check)
        self.report_timer.start(3600 * 1000)
        QtCore.QTimer.singleShot(20000, self.weekly_check)

    # ---------- تب نمودار
    def build_chart_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        top = QtWidgets.QHBoxLayout()
        self.ex_cb = QtWidgets.QComboBox()
        self.ex_cb.setEditable(True)
        self.ex_cb.addItems(EXCHANGES)
        self.ex_cb.setCurrentText(self.exchange)
        self.sym_edit = QtWidgets.QLineEdit(self.sym)
        self.sym_edit.setPlaceholderText('BTC یا ETH/USDT یا GOLD')
        self.sym_edit.setMaximumWidth(180)
        self.tf_cb = QtWidgets.QComboBox()
        self.tf_cb.addItems(TFS)
        self.tf_cb.setCurrentText(self.tf)
        go = QtWidgets.QPushButton('اتصال / بروزرسانی')
        go.clicked.connect(self.on_go)
        self.sym_edit.returnPressed.connect(self.on_go)
        self.tf_cb.currentTextChanged.connect(self.on_tf_change)
        self.cb_smc = QtWidgets.QCheckBox('SMC')
        self.cb_smc.setChecked(True)
        self.cb_ema = QtWidgets.QCheckBox('EMA 50/200')
        self.cb_ema.setChecked(True)
        self.cb_smc.toggled.connect(self.render)
        self.cb_ema.toggled.connect(self.render)
        self.price_lbl = QtWidgets.QLabel('—')
        self.price_lbl.setStyleSheet('font-size:18px;font-weight:bold;color:#f0b90b')
        self.status_lbl = QtWidgets.QLabel('')
        for x in [QtWidgets.QLabel('صرافی'), self.ex_cb, QtWidgets.QLabel('نماد'), self.sym_edit,
                  QtWidgets.QLabel('تایم‌فریم'), self.tf_cb, go, self.cb_smc, self.cb_ema]:
            top.addWidget(x)
        top.addStretch()
        top.addWidget(self.price_lbl)
        v.addLayout(top)

        body = QtWidgets.QHBoxLayout()
        self.plot = pg.PlotWidget(axisItems={'bottom': pg.DateAxisItem()})
        self.plot.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.getPlotItem().getAxis('right').show()
        self.plot.getPlotItem().getAxis('left').hide()
        self.candles = CandleItem()
        self.plot.addItem(self.candles)
        self.cursor_line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen('#97acbf', style=Qt.PenStyle.DashLine))
        self.plot.addItem(self.cursor_line, ignoreBounds=True)
        self.cursor_line.hide()
        self.candle_hint = 'موس را روی کندل ببرید تا زمان و قیمت آن را ببینید.'
        self.candle_info = QtWidgets.QLabel(self.candle_hint)
        self.candle_info.setStyleSheet('background:#202633;padding:6px;color:#dde8f4')
        chart = QtWidgets.QVBoxLayout()
        chart.addWidget(self.candle_info)
        chart.addWidget(self.plot, 1)
        body.addLayout(chart, 4)
        self.plot.scene().sigMouseMoved.connect(self.inspect_candle)
        self.plot.viewport().installEventFilter(self)

        side = QtWidgets.QVBoxLayout()
        self.mtf = QtWidgets.QTableWidget(len(TFS), 5)
        self.mtf.setHorizontalHeaderLabels(['TF', 'روند', 'آخرین ساختار', 'ناحیه', 'EMA'])
        self.mtf.verticalHeader().hide()
        self.mtf.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.mtf.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.mtf.setMaximumHeight(230)
        side.addWidget(QtWidgets.QLabel('روند و اسمارت‌مانی در تایم‌فریم‌ها'))
        side.addWidget(self.mtf)
        side.addWidget(QtWidgets.QLabel('سیگنال'))
        self.sig_box = QtWidgets.QTextEdit()
        self.sig_box.setReadOnly(True)
        side.addWidget(self.sig_box, 1)
        row = QtWidgets.QHBoxLayout()
        self.btn_send = QtWidgets.QPushButton('📨 ارسال به تلگرام')
        self.btn_send.clicked.connect(self.send_current)
        self.btn_journal = QtWidgets.QPushButton('📒 ثبت در ژورنال')
        self.btn_journal.clicked.connect(self.journal_from_signal)
        row.addWidget(self.btn_send)
        row.addWidget(self.btn_journal)
        side.addLayout(row)
        self.btn_manual = QtWidgets.QPushButton('✍️ تعریف سیگنال دستی')
        self.btn_manual.clicked.connect(self.manual_signal)
        side.addWidget(self.btn_manual)
        side.addWidget(QtWidgets.QLabel('سیگنال‌های در حال پیگیری'))
        self.track_lw = QtWidgets.QListWidget()
        self.track_lw.setMaximumHeight(110)
        self.track_lw.setToolTip('برای باز کردن نمودار همین سیگنال دوبار کلیک کنید.')
        self.track_lw.itemDoubleClicked.connect(self.open_tracked_chart)
        side.addWidget(self.track_lw)
        b_stop = QtWidgets.QPushButton('⛔ توقف پیگیری مورد انتخابی')
        b_stop.clicked.connect(self.stop_tracking)
        side.addWidget(b_stop)
        self.log = QtWidgets.QLabel('')
        self.log.setWordWrap(True)
        side.addWidget(self.log)
        body.addLayout(side, 2)
        v.addLayout(body, 1)
        v.addWidget(self.status_lbl)
        return w

    def reset_cursor(self):
        self.cursor_line.hide()
        self.candle_info.setText(self.candle_hint)

    def eventFilter(self, obj, event):
        if hasattr(self, 'cursor_line') and obj is self.plot.viewport() and event.type() == QtCore.QEvent.Type.Leave:
            self.reset_cursor()
        return super().eventFilter(obj, event)

    def inspect_candle(self, point):
        view = self.plot.getViewBox()
        if self.tf not in self.frames or not view.sceneBoundingRect().contains(point):
            self.reset_cursor()
            return
        row = self.candles.nearest(view.mapSceneToView(point).x(), TF_SEC[self.tf])
        if row is None:
            self.reset_cursor()
            return
        t, op, hi, lo, cl = row
        stamp = dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M')
        self.candle_info.setText(f'{stamp}   |   باز {fmt(op)}   ·   بالا {fmt(hi)}   ·   پایین {fmt(lo)}   ·   بسته {fmt(cl)}')
        self.cursor_line.setValue(t)
        self.cursor_line.show()

    # ---------- تب ژورنال
    def build_journal_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        bar = QtWidgets.QHBoxLayout()
        for txt, fn in [('➕ معامله جدید', self.add_trade), ('✅ بستن معامله انتخابی', self.close_trade),
                        ('📨 پیگیری معامله انتخابی در تلگرام', self.track_journal_trade),
                        ('🗑 حذف', self.delete_trade)]:
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        v.addLayout(bar)
        self.jt = QtWidgets.QTableWidget(0, 13)
        self.jt.setHorizontalHeaderLabels(['#', 'تاریخ', 'نماد', 'جهت', 'ورود', 'حجم', 'اهرم', 'SL', 'TP',
                                           'خروج', 'وضعیت', 'سود/زیان', '٪ روی مارجین'])
        self.jt.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.jt.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.jt.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.jt, 1)
        self.j_stats = QtWidgets.QLabel('')
        self.j_stats.setStyleSheet('font-size:14px')
        v.addWidget(self.j_stats)
        self.refresh_journal()
        return w

    # ---------- تب تنظیمات
    def build_settings_tab(self):
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        self.e_token = QtWidgets.QLineEdit(self.S['tg_token'])
        self.e_token.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.e_chat = QtWidgets.QLineEdit(self.S['tg_chat'])
        self.e_chat.setPlaceholderText('@channel_username یا -100123456789')
        self.e_proxy = QtWidgets.QLineEdit(self.S.get('proxy', ''))
        self.e_proxy.setPlaceholderText('مثال: http://127.0.0.1:10809  یا  socks5h://127.0.0.1:10808  (خالی = بدون پروکسی)')
        self.c_auto = QtWidgets.QCheckBox('ارسال خودکار سیگنال‌های اسکنر واچ‌لیست به تلگرام (ورود، TP، خروج)')
        self.c_auto.setChecked(self.S['auto_send'])

        def spin(v, lo, hi, dec=2):
            s = QtWidgets.QDoubleSpinBox()
            s.setDecimals(dec)
            s.setRange(lo, hi)
            s.setValue(v)
            return s
        self.s_conf = spin(self.S['min_conf'], 0, 100, 0)
        self.s_bal = spin(self.S['balance'], 0, 1e12)
        self.s_risk = spin(self.S['risk_pct'], 0.01, 100)
        self.s_fee = spin(self.S['fee_pct'], 0, 5, 3)
        self.s_ref = spin(self.S['refresh'], 2, 60, 0)
        f.addRow('پروکسی/VPN (برای صرافی و تلگرام)', self.e_proxy)
        f.addRow('توکن ربات تلگرام', self.e_token)
        f.addRow('Chat ID / کانال', self.e_chat)
        f.addRow('', self.c_auto)
        self.near_spin = spin(self.S['near_pct'], 0, 10)
        self.near_spin.setSpecialValueText('خاموش')
        f.addRow('فاصله پیش‌هشدار ورود و سیو سود (%)', self.near_spin)
        f.addRow(QtWidgets.QLabel('هشدارها هنگام اجرای برنامه برای سیگنال‌های در حال پیگیری بررسی می‌شوند.'))
        f.addRow('حداقل اطمینان برای ارسال خودکار (%)', self.s_conf)
        f.addRow('موجودی حساب (برای محاسبه حجم)', self.s_bal)
        f.addRow('ریسک هر معامله (%)', self.s_risk)
        f.addRow('کارمزد هر سمت معامله (%)', self.s_fee)
        f.addRow('فاصله بروزرسانی (ثانیه)', self.s_ref)
        row = QtWidgets.QHBoxLayout()
        b1 = QtWidgets.QPushButton('💾 ذخیره')
        b1.clicked.connect(self.save_click)
        b2 = QtWidgets.QPushButton('🧪 تست تلگرام')
        b2.clicked.connect(self.test_tg)
        row.addWidget(b1)
        row.addWidget(b2)
        f.addRow(row)
        f.addRow(QtWidgets.QLabel('ربات را در BotFather بسازید و در کانال به‌عنوان ادمین اضافه کنید.'))
        return w

    def save_click(self):
        old = self.S.get('proxy', '')
        self.save_all()
        if self.S.get('proxy', '') != old:
            self.start_stream()
            self.restart_bg()

    def save_all(self):
        self.S.update(proxy=self.e_proxy.text().strip(), tg_token=self.e_token.text().strip(), tg_chat=self.e_chat.text().strip(),
                      near_pct=self.near_spin.value(), auto_send=self.c_auto.isChecked(), min_conf=self.s_conf.value(),
                      balance=self.s_bal.value(), risk_pct=self.s_risk.value(),
                      fee_pct=self.s_fee.value(), refresh=int(self.s_ref.value()),
                      exchange=self.exchange, symbol=self.sym, tf=self.tf)
        self.S.update(scan_on=self.c_scan.isChecked(),
                      scan_tfs=[tf for tf, cb in self.scan_tf_cbs.items() if cb.isChecked()],
                      scan_interval=int(self.s_scan_int.value()), cooldown_h=self.s_cool.value())
        self.risk_tab.read(self.S)
        save_settings(self.S)
        if self.worker:
            self.worker.refresh = self.S['refresh']
        self.scan_cfg.update(items=list(self.watch), entry_tfs=list(self.S['scan_tfs']),
                             interval=self.S['scan_interval'],
                             filters=dict(btc=self.S['btc_filter'], vol=self.S['min_volume_usd'],
                                          sweep=self.S['require_sweep']))
        self.apply_scan_state()
        self.log.setText('تنظیمات ذخیره شد ✔')

    def test_tg(self):
        self.save_all()
        self.notify('✅ اتصال Tajdara M&M به تلگرام برقرار است.')

    # ---------- اتصال به صرافی
    def on_go(self):
        ex = self.ex_cb.currentText().strip().lower()
        if ex not in ccxt.exchanges:
            self.status_lbl.setText(f'⚠️ صرافی «{ex}» در ccxt وجود ندارد.')
            return
        self.exchange = ex
        self.sym = normalize_symbol(self.sym_edit.text())
        self.sym_edit.setText(self.sym)
        self.start_stream()

    def on_tf_change(self, tf):
        self.tf = tf
        self.focus_trade = None
        self.reset_cursor()
        self.sig = generate_signal(self.sym, self.an, tf, TFS) if tf in self.an else None
        if self.worker:
            self.worker.active_tf = tf
        self.first_view = True
        self.render()

    def start_stream(self):
        if self.worker:
            self.worker.stop()
            w = self.worker
            self.old_workers.append(w)
            w.finished.connect(lambda w=w: self.old_workers.remove(w) if w in self.old_workers else None)
        self.focus_trade = None
        self.reset_cursor()
        self.frames, self.an, self.sig = {}, {}, None
        self.render()
        self.first_view = True
        self.key = (self.exchange, self.sym)
        self.worker = DataWorker(self.exchange, self.sym, self.tf, self.S['refresh'], self.S.get('proxy', ''))
        self.worker.data.connect(self.on_data)
        self.sync_extra()
        self.worker.error.connect(lambda m: self.status_lbl.setText(('⚠️ ' + m) if m else '🟢 متصل - داده زنده'))
        self.worker.start()
        self.status_lbl.setText('در حال اتصال...')
        self.save_all()

    def on_data(self, key, out):
        if key != self.key:
            return
        for tf, df in out.items():
            self.frames[tf] = df
            if len(df) > 40:
                try:
                    self.an[tf] = analyze(df)
                except Exception as e:
                    self.status_lbl.setText(f'خطای تحلیل {tf}: {e}')
        if self.tf in self.frames:
            self.last_price[self.sym] = float(self.frames[self.tf]['close'].iloc[-1])
        self.sig = generate_signal(self.sym, self.an, self.tf, TFS) if self.tf in self.an else None
        self.render()
        self.refresh_journal()

    # ---------- رسم نمودار
    def clear_overlay(self):
        for it in self.overlay:
            self.plot.removeItem(it)
        self.overlay = []

    def add(self, it):
        self.plot.addItem(it)
        self.overlay.append(it)

    def render(self, *_):
        df, a = self.frames.get(self.tf), self.an.get(self.tf)
        if df is None or df.empty:
            self.clear_overlay()
            self.candles.hide()
            self.price_lbl.setText('—')
            self.sig_box.setPlainText('در انتظار دادهٔ بازار…')
            self.btn_send.setEnabled(False)
            self.btn_journal.setEnabled(False)
            return
        self.candles.show()
        sec = TF_SEC[self.tf]
        self.candles.set_data(df, sec)
        self.clear_overlay()
        t = (df['t'] / 1000).values
        t_end = t[-1] + sec * 12
        price = float(df['close'].iloc[-1])
        self.price_lbl.setText(f'{self.sym}  {fmt(price)}')
        if self.first_view:
            seg = df.tail(150)
            self.plot.setXRange(seg['t'].iloc[0] / 1000, t[-1] + sec * 15, padding=0)
            lo, hi = seg['low'].min(), seg['high'].max()
            pad = (hi - lo) * 0.08
            self.plot.setYRange(lo - pad, hi + pad, padding=0)
            self.first_view = False


        if self.cb_ema.isChecked():
            for span, col in [(50, '#2196f3'), (200, '#ff9800')]:
                self.add(pg.PlotDataItem(t, df['close'].ewm(span=span, adjust=False).mean().values,
                                         pen=pg.mkPen(col, width=1.2)))
        if a and self.cb_smc.isChecked():
            for ob in a['obs']:
                col = GREEN if ob['dir'] == 1 else RED
                self.add(rect_item(t[ob['i']], t_end, ob['bot'], ob['top'], col, 70))
                tx = pg.TextItem('OB', color=col, anchor=(0, 1))
                tx.setPos(t[ob['i']], ob['top'])
                self.add(tx)
            for fv in a['fvgs']:
                col = '#4fc3f7' if fv['dir'] == 1 else '#ffb74d'
                self.add(rect_item(t[max(fv['i'] - 2, 0)], t_end, fv['bot'], fv['top'], col, 55))
                tx = pg.TextItem('FVG', color=col, anchor=(0, 1))
                tx.setPos(t[max(fv['i'] - 2, 0)], fv['top'])
                self.add(tx)
            for ev in a['events']:
                col = GREEN if ev['dir'] == 1 else RED
                x0, x1 = t[ev['i0']], t[ev['i1']]
                self.add(pg.PlotDataItem([x0, x1], [ev['level']] * 2,
                                         pen=pg.mkPen(col, width=1, style=Qt.PenStyle.DashLine)))
                tx = pg.TextItem(ev['kind'], color=col, anchor=(0.5, 1 if ev['dir'] == 1 else 0))
                tx.setPos((x0 + x1) / 2, ev['level'])
                self.add(tx)
            for lq in a['liq']:
                self.add(pg.PlotDataItem([t[lq['i']], t_end], [lq['level']] * 2,
                                         pen=pg.mkPen(YELLOW, width=1, style=Qt.PenStyle.DotLine)))
                tx = pg.TextItem(lq['kind'], color=YELLOW, anchor=(0, 1))
                tx.setPos(t_end - sec * 4, lq['level'])
                self.add(tx)
            if a['eq']:
                self.add(pg.InfiniteLine(pos=a['eq'], angle=0,
                                         pen=pg.mkPen('#9e9e9e', width=1, style=Qt.PenStyle.DotLine),
                                         label='EQ 50%', labelOpts={'position': 0.03, 'color': '#9e9e9e'}))
        focus = getattr(self, 'focus_trade', None)
        if focus and not any(tr is focus for tr in self.tracked_list):
            focus = self.focus_trade = None
        s = focus['sig'] if focus else self.sig
        if s and s.get('valid'):
            reason = pg.TextItem(f"{'خرید' if s['side']=='LONG' else 'فروش'} · {s.get('zone_type','دستی')}", color='#bcd4ff', anchor=(1, 1))
            stamp = s.get('bar_ms')
            anchor = stamp / 1000 if stamp else t[-1]
            if focus and stamp and t[0] <= anchor <= t[-1] and self.focus_center:
                self.plot.setXRange(anchor - sec * 48, anchor + sec * 15, padding=0)
                self.focus_center = False
            reason.setPos(anchor, s['entry'])
            self.add(reason)
            self.add(pg.InfiniteLine(pos=s['entry'], angle=0, pen=pg.mkPen(BLUE, width=2),
                                     label=f"Entry {fmt(s['entry'])}",
                                     labelOpts={'position': 0.1, 'color': '#82b1ff'}))
            self.add(pg.InfiniteLine(pos=s['sl'], angle=0, pen=pg.mkPen(RED, width=2),
                                     label=f"SL {fmt(s['sl'])}", labelOpts={'position': 0.1, 'color': RED}))
            for i, tp in enumerate(s['tps'], 1):
                self.add(pg.InfiniteLine(pos=tp, angle=0, pen=pg.mkPen(GREEN, width=2),
                                         label=f'TP{i} {fmt(tp)}',
                                         labelOpts={'position': 0.1, 'color': GREEN}))
        self.fill_mtf()
        if focus and focus['manual']:
            self.sig_box.setHtml(manual_text(s, self.exchange, self.S).replace('\n', '<br>'))
        else:
            self.sig_box.setPlainText(signal_text(s, self.exchange, self.S, html=False) if s else 'در حال تحلیل...')
        if focus:
            self.status_lbl.setText('نمایش سیگنال پیگیری‌شده · برای بازگشت به تحلیل زنده، دکمهٔ اتصال / بروزرسانی را بزنید.')
        ok = not focus and bool(s and s.get('valid'))
        self.btn_send.setEnabled(ok)
        self.btn_journal.setEnabled(ok)

    def fill_mtf(self):
        for r, tf in enumerate(TFS):
            a = self.an.get(tf)
            vals = [tf, '...', '', '', '']
            colr = None
            if a:
                le = a['last_event']
                vals = [tf, TREND_TXT[a['trend']],
                        f"{le['kind']} {'↑' if le['dir'] == 1 else '↓'}" if le else '—',
                        {'premium': 'پریمیوم', 'discount': 'دیسکانت', None: '—'}[a['pd_zone']],
                        'بالای 200' if a['price'] > a['ema200'] else 'زیر 200']
                colr = GREEN if a['trend'] == 1 else RED if a['trend'] == -1 else '#9e9e9e'
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 1 and colr:
                    it.setForeground(QtGui.QBrush(QtGui.QColor(colr)))
                self.mtf.setItem(r, c, it)

    # ---------- سیگنال و تلگرام
    def notify(self, text):
        if not self.S['tg_token'] or not self.S['tg_chat']:
            self.log.setText('توکن یا Chat ID تلگرام در تنظیمات وارد نشده است.')
            return
        send_telegram(self.S['tg_token'], self.S['tg_chat'], text,
                      cb=lambda ok, msg: self.tg_result.emit(ok, msg), proxy=self.S.get('proxy', ''))

    def on_tg_result(self, ok, msg):
        self.log.setText('✔ ارسال شد به تلگرام' if ok else f'✖ خطای تلگرام: {msg}')

    def send_current(self):
        s = self.sig
        if s and s.get('valid'):
            self.notify(signal_text(s, self.exchange, self.S))
            self.sent_keys.add(s['key'])
            self.add_tracked(s, manual=False)

    # ---------- پیگیری سیگنال‌ها
    def load_tracked(self):
        try:
            with open(TRACK_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return []

    def save_tracked(self):
        try:
            with open(TRACK_FILE + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(self.tracked_list, f, ensure_ascii=False)
            os.replace(TRACK_FILE + '.tmp', TRACK_FILE)
        except (OSError, TypeError) as exc:
            self.log.setText(f'ذخیرهٔ فهرست پیگیری انجام نشد: {exc}')
        self.refresh_track_list()

    def refresh_track_list(self):
        if not hasattr(self, 'track_lw'):
            return
        self.track_lw.clear()
        for t in self.tracked_list:
            s = t['sig']
            st = 'فعال' if t['entered'] else 'منتظر ورود'
            self.track_lw.addItem(f"{'✍️' if t['manual'] else '🤖'} {s['symbol']} {s['side']} "
                                  f"@ {fmt(s['entry'])} | {st} | TP {len(t['hits'])}/{len(s['tps'])}")

    def open_tracked_chart(self, item):
        tr = self.tracked_list[self.track_lw.row(item)]
        sig = tr['sig']
        self.ex_cb.setCurrentText(tr['exchange'])
        self.sym_edit.setText(sig['symbol'])
        if sig.get('tf') in TFS:
            self.tf_cb.setCurrentText(sig['tf'])
        self.on_go()
        self.focus_trade = tr
        self.focus_center = True

    def sync_extra(self):
        self.track_cfg['targets'] = ({(t['exchange'], t['symbol']) for t in self.tracked_list} |
                                     {(a['exchange'], a['symbol']) for a in self.alerts})

    def add_tracked(self, sig, manual, exchange=None):
        exchange = exchange or self.exchange
        if any(t['exchange'] == exchange and t['sig'].get('key') == sig['key'] for t in self.tracked_list):
            return
        self.tracked_list.append(dict(sig=sig, entered=sig['key'].startswith('journal|'), hits=[], symbol=sig['symbol'],
                                      exchange=exchange or self.exchange, manual=manual,
                                      since=int(time.time() * 1000)))
        self.sync_extra()
        self.save_tracked()

    def stop_tracking(self):
        r = self.track_lw.currentRow()
        if 0 <= r < len(self.tracked_list):
            tr = self.tracked_list[r]
            if tr.get('paper_id'):        # بستن موقعیت دمو با آخرین قیمت شناخته‌شده
                self.paper.stop(tr['paper_id'], self.last_price.get(tr['symbol'], tr['sig']['entry']), 0,
                                self.S['fee_pct'])
            del self.tracked_list[r]
            self.sync_extra()
            self.save_tracked()
            self.stats_tab.refresh()

    def finish_tracked(self, done):
        if done:
            self.tracked_list = [t for t in self.tracked_list if t not in done]
            self.sync_extra()
            self.dirty = True
        if self.dirty:
            self.dirty = False
            self.save_tracked()
        if done:
            self.stats_tab.refresh()

    def process_tracked(self, tr, hi, lo, closed, check_stop=True):
        """closed=None -> حد ضرر با لمس قیمت؛ در غیر این صورت با قیمت بسته‌شدن کندل ۱ دقیقه."""
        s = tr['sig']
        long = s['side'] == 'LONG'
        sym = s['symbol']
        sl = tr.get('sl_now', s['sl'])
        be = 'sl_now' in tr
        pid = tr.get('paper_id')
        if closed is None:
            sl_hit = lo <= sl if long else hi >= sl
        else:
            sl_hit = closed < sl if long else closed > sl
        sl_hit = check_stop and sl_hit
        if not tr['entered']:
            if (long and lo <= s['entry']) or (not long and hi >= s['entry']):
                tr['entered'] = True
                self.dirty = True
                if self.S['paper_on']:
                    tr['paper_id'] = self.paper.open(s, tr['exchange'], self.S['balance'], self.S['risk_pct'],
                                                     self.S['fee_pct'], 'manual' if tr['manual'] else 'auto')
                self.notify(f"✅ ورود فعال شد: {sym} {s['side']} @ {fmt(s['entry'])}")
            elif sl_hit:
                self.notify(f"❌ سیگنال {sym} لغو شد (قبل از ورود، حد ضرر شکسته شد).")
                return 'done'
            return None
        if sl_hit:
            if be:
                self.notify(f"🚪 خروج سربه‌سر: {sym} {s['side']} - قیمت به نقطه ورود برگشت ({fmt(sl)}).")
            else:
                why = 'حد ضرر لمس شد' if closed is None else 'قیمت (کلوز ۱ دقیقه) بیرون حد ضرر بسته شد'
                self.notify(f"🚪 خروج: {sym} {s['side']} - {why} ({fmt(sl)}).")
            if pid:
                self.paper.stop(pid, sl, self.S['slip_pct'], self.S['fee_pct'])
            return 'done'
        for i, tp in enumerate(s['tps'], 1):
            if i not in tr['hits'] and ((long and hi >= tp) or (not long and lo <= tp)):
                tr['hits'].append(i)
                self.dirty = True
                extra = ''
                if i == 1 and self.S['be_after_tp1']:
                    tr['sl_now'] = s['entry']
                    extra = '  → حد ضرر به نقطه ورود منتقل شد.'
                if pid:
                    self.paper.tp(pid, i, tp, self.S['fee_pct'])
                self.notify(f"🎯 TP{i} رسید: {sym} @ {fmt(tp)}{extra}")
        if len(tr['hits']) == len(s['tps']):
            self.notify(f"🏁 همه اهداف {sym} فعال شد. معامله کامل است.")
            return 'done'
        return None

    def warn_if_near(self, tr, price):
        if not self.S['near_pct'] or not (self.S['tg_token'] and self.S['tg_chat']):
            return
        sig = tr['sig']
        direction = 1 if sig['side'] == 'LONG' else -1
        if tr['entered']:
            remaining = [(i, tp) for i, tp in enumerate(sig['tps'], 1) if i not in tr['hits']]
            if not remaining:
                return
            i, target = remaining[0]
            key, label = f'tp{i}', f'سیو سود {i}'
            gap = (target - price) * direction
        else:
            key, target = 'entry', sig['entry']
            label = 'ورود خرید' if direction == 1 else 'ورود فروش'
            gap = (price - target) * direction
        if target <= 0 or not 0 < gap <= target * self.S['near_pct'] / 100:
            return
        if key in tr.get('near_sent', []) or (id(tr), key) in self.pending_near:
            return
        self.pending_near.add((id(tr), key))
        text = (f"🔔 نزدیک {label} · {escape(sig['symbol'])} · {escape(tr['exchange'])} {sig.get('tf','')}"
                f"\nقیمت فعلی {fmt(price)} · سطح {fmt(target)} · فاصله {gap / target:.2%}"
                f"\nورود {fmt(sig['entry'])} · حد ابطال {fmt(tr.get('sl_now', sig['sl']))}")
        send_telegram(self.S['tg_token'], self.S['tg_chat'], text,
                      cb=lambda ok, msg: self.near_result.emit(tr, key, ok, msg), proxy=self.S.get('proxy', ''))

    def on_near_result(self, tr, key, ok, msg):
        self.pending_near.discard((id(tr), key))
        if ok and any(item is tr for item in self.tracked_list):
            tr.setdefault('near_sent', []).append(key)
            self.save_tracked()
        self.on_tg_result(ok, msg)

    def on_ticks(self, out):
        """پیگیری همه سیگنال‌ها با کندل‌های ۱ دقیقه‌ای (هر صرافی/نماد)."""
        done = []
        for tr in self.tracked_list:
            k = (tr['exchange'], tr['symbol'])
            if k not in out:
                continue
            full = out[k]
            if full.empty:
                continue
            latest = full.iloc[-1]
            now_ms = time.time() * 1000
            if not 0 <= now_ms - latest['t'] <= 120000:
                continue
            price = float(latest['close'])
            self.last_price[tr['symbol']] = price
            df = full[full['t'] >= tr['since'] - 60000]
            if df.empty:
                continue
            cutoff = tr.get('entered_at', tr['since'])
            observed = df[df['t'] >= cutoff]
            hi = max(price, float(observed['high'].max())) if not observed.empty else price
            lo = min(price, float(observed['low'].min())) if not observed.empty else price
            was_entered = tr['entered']
            closed = None if tr['manual'] else (float(full['close'].iloc[-2]) if len(full) > 1 else None)
            check_stop = tr['manual'] or (len(full) >= 2 and full['t'].iloc[-2] >= cutoff)
            if self.process_tracked(tr, hi, lo, closed, check_stop) == 'done':
                done.append(tr)
            else:
                if not was_entered and tr['entered']:
                    tr['entered_at'] = int(now_ms)
                self.warn_if_near(tr, price)
        self.finish_tracked(done)
        self.check_alerts(out)

    # ---------- هشدار قیمت و گزارش
    def check_alerts(self, out):
        changed = False
        for al in list(self.alerts):
            k = (al['exchange'], al['symbol'])
            if k not in out:
                continue
            df = out[k]
            df = df[df['t'] >= al['since'] - 60000]
            if df.empty:
                continue
            up = al['cond'] == 'above'
            hit = float(df['high'].max()) >= al['price'] if up else float(df['low'].min()) <= al['price']
            if hit:
                self.notify(f"🔔 هشدار قیمت: {al['symbol']} ({al['exchange']}) "
                            f"{'بالاتر از' if up else 'پایین‌تر از'} {fmt(al['price'])} رسید.")
                self.alerts.remove(al)
                changed = True
        if changed:
            self.alerts_changed()

    def alerts_changed(self):
        save_json(ALERT_FILE, self.alerts)
        self.sync_extra()
        self.alerts_tab.refresh()

    def weekly_check(self):
        if self.S['weekly_report'] and time.time() - self.S['last_report'] > 7 * 86400:
            self.notify(report_text(self.paper.closed(), 7, self.S['risk_pct']))
            self.S['last_report'] = time.time()
            save_settings(self.S)

    # ---------- واچ‌لیست و اسکنر
    def build_watch_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        row = QtWidgets.QHBoxLayout()
        self.w_ex = QtWidgets.QComboBox()
        self.w_ex.setEditable(True)
        self.w_ex.addItems(EXCHANGES)
        self.w_ex.setCurrentText(self.exchange)
        self.w_sym = QtWidgets.QLineEdit()
        self.w_sym.setPlaceholderText('BTC, ETH, SOL/USDT, GOLD  (چند نماد با ویرگول)')
        self.w_sym.returnPressed.connect(self.add_watch)
        b_add = QtWidgets.QPushButton('➕ افزودن به واچ‌لیست')
        b_add.clicked.connect(self.add_watch)
        b_del = QtWidgets.QPushButton('🗑 حذف انتخاب‌شده')
        b_del.clicked.connect(self.remove_watch)
        for x in [QtWidgets.QLabel('صرافی'), self.w_ex, QtWidgets.QLabel('نماد(ها)'), self.w_sym, b_add, b_del]:
            row.addWidget(x)
        v.addLayout(row)

        row2 = QtWidgets.QHBoxLayout()
        self.c_scan = QtWidgets.QCheckBox('اسکن خودکار فعال')
        self.c_scan.setChecked(self.S['scan_on'])
        self.c_scan.toggled.connect(lambda *_: self.save_all())
        row2.addWidget(self.c_scan)
        row2.addWidget(QtWidgets.QLabel('تایم‌فریم ورود:'))
        self.scan_tf_cbs = {}
        for tf in SCAN_TF_OPTIONS:
            cb = QtWidgets.QCheckBox(tf)
            cb.setChecked(tf in self.S['scan_tfs'])
            cb.toggled.connect(lambda *_: self.save_all())
            self.scan_tf_cbs[tf] = cb
            row2.addWidget(cb)
        self.s_scan_int = QtWidgets.QSpinBox()
        self.s_scan_int.setRange(30, 3600)
        self.s_scan_int.setValue(int(self.S['scan_interval']))
        self.s_scan_int.editingFinished.connect(self.save_all)
        row2.addWidget(QtWidgets.QLabel('فاصله اسکن (ثانیه):'))
        row2.addWidget(self.s_scan_int)
        self.s_cool = QtWidgets.QDoubleSpinBox()
        self.s_cool.setRange(0, 72)
        self.s_cool.setValue(float(self.S['cooldown_h']))
        self.s_cool.editingFinished.connect(self.save_all)
        row2.addWidget(QtWidgets.QLabel('حداقل فاصله دو سیگنال هر ارز (ساعت):'))
        row2.addWidget(self.s_cool)
        row2.addStretch()
        v.addLayout(row2)
        self.scan_status = QtWidgets.QLabel('اسکن خاموش است.')
        v.addWidget(self.scan_status)
        v.addWidget(QtWidgets.QLabel(
            'ارسال به تلگرام فقط وقتی انجام می‌شود که «ارسال خودکار» در تب تنظیمات فعال و اطمینان سیگنال ≥ حداقل تعیین‌شده باشد. '
            'دابل‌کلیک روی هر ردیف، آن را در نمودار باز می‌کند.'))

        self.wt = QtWidgets.QTableWidget(0, 6)
        self.wt.setHorizontalHeaderLabels(['صرافی', 'نماد', 'قیمت', 'روند تایم‌فریم‌ها', 'سیگنال', 'وضعیت'])
        self.wt.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.wt.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.wt.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.wt.cellDoubleClicked.connect(self.open_watch_in_chart)
        v.addWidget(self.wt, 1)
        return w

    def add_watch(self):
        ex = self.w_ex.currentText().strip().lower()
        if ex not in ccxt.exchanges:
            QtWidgets.QMessageBox.warning(self, 'صرافی نامعتبر', f'«{ex}» در لیست صرافی‌های ccxt نیست.')
            return
        for tok in [x for x in re.split(r'[,\s،]+', self.w_sym.text()) if x]:
            item = (ex, normalize_symbol(tok))
            if item not in self.watch:
                self.watch.append(item)
        self.w_sym.clear()
        self.watch_changed()

    def remove_watch(self):
        rows = sorted({i.row() for i in self.wt.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.watch):
                self.scan_res.pop(self.watch[r], None)
                del self.watch[r]
        self.watch_changed()

    def watch_changed(self):
        save_json(WATCH_FILE, [list(x) for x in self.watch])
        self.scan_cfg['items'] = list(self.watch)
        self.refresh_watch_table()

    def open_watch_in_chart(self, row, _col):
        if 0 <= row < len(self.watch):
            ex, sym = self.watch[row]
            self.ex_cb.setCurrentText(ex)
            self.sym_edit.setText(sym)
            self.tabs.setCurrentIndex(0)
            self.on_go()

    def refresh_watch_table(self):
        if not hasattr(self, 'wt'):
            return
        self.wt.setRowCount(len(self.watch))
        for r, (ex, sym) in enumerate(self.watch):
            res = self.scan_res.get((ex, sym))
            price = trend = sig = stat = ''
            color = None
            if res is None:
                stat = 'در انتظار اسکن...' if self.S['scan_on'] else 'اسکن خاموش'
            elif res['error']:
                stat = '⚠️ ' + res['error']
            else:
                price = fmt(res['price'])
                trend = '  '.join(f"{tf}{'▲' if v == 1 else '▼' if v == -1 else '─'}"
                                  for tf, v in res['trends'].items())
                if res['signals']:
                    b = max(res['signals'], key=lambda x: x['confidence'])
                    sig = (f"{'🟢 LONG' if b['side'] == 'LONG' else '🔴 SHORT'} {b['tf']} | "
                           f"ورود {fmt(b['entry'])} | SL {fmt(b['sl'])} | {b['confidence']}%")
                    color = GREEN if b['side'] == 'LONG' else RED
                    stat = ('⛔ ' + res['blocked']) if res.get('blocked') else ('در ناحیه ورود' if b['status'] == 'in_zone' else 'منتظر پولبک')
                else:
                    sig = '—'
                    stat = res['reason'] or 'بدون سیگنال'
            for c, val in enumerate([ex, sym, price, trend, sig, stat]):
                it = QtWidgets.QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 4 and color:
                    it.setForeground(QtGui.QBrush(QtGui.QColor(color)))
                self.wt.setItem(r, c, it)

    def on_scan_result(self, res):
        k = (res['ex'], res['sym'])
        if k not in self.watch:
            return
        self.scan_res[k] = res
        if self.S['auto_send'] and res['signals']:
            self.try_auto_send(res)
        self.refresh_watch_table()

    def try_auto_send(self, res):
        if any(t['exchange'] == res['ex'] and t['symbol'] == res['sym'] for t in self.tracked_list):
            return                      # سیگنال قبلی این ارز هنوز در حال پیگیری است
        ck = f"{res['ex']}|{res['sym']}"
        if time.time() - self.last_sent.get(ck, 0) < self.S['cooldown_h'] * 3600:
            return
        best = max(res['signals'], key=lambda x: x['confidence'])
        if best['confidence'] < self.S['min_conf']:
            return
        ok, why = RiskManager(self.S).check(best, self.tracked_list, self.paper.closed())
        if not ok:
            res['blocked'] = why
            return
        self.notify(signal_text(best, res['ex'], self.S))
        self.last_sent[ck] = time.time()
        save_json(LAST_FILE, self.last_sent)
        self.add_tracked(best, manual=False, exchange=res['ex'])

    def retire(self, w):
        if w:
            w.stop()
            self.old_workers.append(w)
            w.finished.connect(lambda w=w: self.old_workers.remove(w) if w in self.old_workers else None)

    def start_tracker(self):
        self.tracker = TrackWorker(self.track_cfg)
        self.tracker.ticks.connect(self.on_ticks)
        self.tracker.start()

    def apply_scan_state(self):
        running = self.scanner is not None and self.scanner.isRunning()
        if self.S['scan_on'] and not running:
            self.scanner = ScanWorker(self.scan_cfg)
            self.scanner.result.connect(self.on_scan_result)
            self.scanner.status.connect(self.scan_status.setText)
            self.scanner.start()
        elif not self.S['scan_on'] and self.scanner:
            self.retire(self.scanner)
            self.scanner = None
            self.scan_status.setText('اسکن خاموش است.')
        self.refresh_watch_table()

    def restart_bg(self):
        self.retire(self.scanner)
        self.retire(self.tracker)
        self.scanner = None
        self.scan_cfg['proxy'] = self.track_cfg['proxy'] = self.S.get('proxy', '')
        self.start_tracker()
        self.apply_scan_state()

    # ---------- سیگنال دستی
    def manual_signal(self):
        d = ManualSignalDialog(self, self.sym, self.last_price.get(self.sym, 0.0))
        if not d.exec():
            return
        v = d.values()
        sym = normalize_symbol(v['symbol'])
        risk = abs(v['entry'] - v['sl'])
        sig = dict(valid=True, symbol=sym, tf='', side=v['side'], entry=v['entry'], sl=v['sl'],
                   tps=v['tps'], rrs=[abs(t - v['entry']) / risk for t in v['tps']],
                   key=f"manual|{sym}|{time.time()}", manual=True, note=v['note'])
        if v['tg']:
            self.notify(manual_text(sig, self.exchange, self.S))
            self.add_tracked(sig, manual=True)
        if v['journal']:
            self.journal.add(dict(symbol=sym, side=v['side'], entry=v['entry'], size=v['size'], lev=v['lev'],
                                  sl=v['sl'], tp=v['tps'][0], note=v['note'] or 'سیگنال دستی'),
                             self.S['fee_pct'])
            self.refresh_journal()

    def track_journal_trade(self):
        tid = self.selected_id()
        row = self.journal.get(tid) if tid is not None else None
        if not row or row['status'] != 'open':
            QtWidgets.QMessageBox.information(self, 'پیگیری', 'یک معامله‌ی باز را انتخاب کنید.')
            return
        if not row['sl'] or not row['tp']:
            QtWidgets.QMessageBox.information(self, 'پیگیری', 'برای پیگیری، حد ضرر و حد سود معامله باید ثبت شده باشد.')
            return
        sym = normalize_symbol(row['symbol'])
        risk = abs(row['entry'] - row['sl'])
        sig = dict(valid=True, symbol=sym, tf='', side=row['side'], entry=row['entry'], sl=row['sl'],
                   tps=[row['tp']], rrs=[abs(row['tp'] - row['entry']) / risk if risk else 0],
                   key=f"journal|{tid}", manual=True, note=row['note'] or '')
        self.notify(manual_text(sig, self.exchange, self.S))
        self.add_tracked(sig, manual=True)

    # ---------- ژورنال
    def refresh_journal(self):
        rows = self.journal.all()
        self.jt.setRowCount(len(rows))
        total, wins, closed, unreal = 0.0, 0, 0, 0.0
        for r, x in enumerate(rows):
            if x['status'] == 'closed':
                pnl, pct = calc_pnl(x['side'], x['entry'], x['exit_price'], x['size'], x['fee_pct'], x['lev'])
                total += pnl
                closed += 1
                wins += pnl > 0
                st, pnl_txt = 'بسته', f'{pnl:+,.2f}'
            else:
                lp = self.last_price.get(normalize_symbol(x['symbol']))
                if lp:
                    pnl, pct = calc_pnl(x['side'], x['entry'], lp, x['size'], x['fee_pct'], x['lev'])
                    unreal += pnl
                    pnl_txt = f'{pnl:+,.2f} (شناور)'
                else:
                    pnl, pct, pnl_txt = 0, 0, '—'
                st = 'باز'
            vals = [x['id'], x['opened_at'], x['symbol'], x['side'], fmt(x['entry']), f"{x['size']:g}",
                    f"{x['lev']:g}x", fmt(x['sl']), fmt(x['tp']),
                    fmt(x['exit_price']) if x['exit_price'] else '—', st, pnl_txt,
                    f'{pct:+.2f}%' if pnl_txt != '—' else '—']
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(str(v))
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c in (11, 12) and pnl_txt != '—':
                    it.setForeground(QtGui.QBrush(QtGui.QColor(GREEN if pnl > 0 else RED)))
                self.jt.setItem(r, c, it)
        wr = wins / closed * 100 if closed else 0
        self.j_stats.setText(f'سود/زیان بسته‌شده: {total:+,.2f}   |   نرخ برد: {wr:.0f}% ({wins}/{closed})   |   '
                             f'سود/زیان شناور: {unreal:+,.2f}   |   کل معاملات: {len(rows)}')

    def selected_id(self):
        r = self.jt.currentRow()
        return int(self.jt.item(r, 0).text()) if r >= 0 and self.jt.item(r, 0) else None

    def add_trade(self, prefill=None):
        d = AddTradeDialog(self, **(prefill if isinstance(prefill, dict) else {}))
        if d.exec():
            self.journal.add(d.values(), self.S['fee_pct'])
            self.refresh_journal()

    def journal_from_signal(self):
        s = self.sig
        if not (s and s.get('valid')):
            return
        risk = abs(s['entry'] - s['sl'])
        size = self.S['balance'] * self.S['risk_pct'] / 100 / risk if risk else 0
        self.add_trade(dict(symbol=s['symbol'], side=s['side'], entry=s['entry'], sl=s['sl'],
                            tp=s['tps'][0], size=round(size, 6)))

    def close_trade(self):
        tid = self.selected_id()
        if tid is None:
            return
        p, ok = QtWidgets.QInputDialog.getDouble(self, 'بستن معامله', 'قیمت خروج:', 0, 0, 1e12, 8)
        if ok and p > 0:
            self.journal.close(tid, p)
            self.refresh_journal()

    def delete_trade(self):
        tid = self.selected_id()
        if tid is not None and QtWidgets.QMessageBox.question(self, 'حذف', 'این معامله حذف شود؟') == \
                QtWidgets.QMessageBox.StandardButton.Yes:
            self.journal.delete(tid)
            self.refresh_journal()

    def closeEvent(self, e):
        self.save_all()
        for w in [self.worker, self.scanner, self.tracker, self.bt_tab.worker] + self.old_workers:
            if w:
                w.stop()
                w.wait(2000)
        e.accept()


def make_icon():
    pix = QtGui.QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setBrush(QtGui.QColor('#f0b90b'))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(2, 2, 60, 60)
    p.setPen(QtGui.QColor('#131722'))
    f = QtGui.QFont('Arial', 30, QtGui.QFont.Weight.Bold)
    p.setFont(f)
    p.drawText(QRectF(0, 0, 64, 64), int(Qt.AlignmentFlag.AlignCenter), 'T')
    p.end()
    return QtGui.QIcon(pix)


DARK_QSS = """
QWidget{background:#1e222d;color:#d1d4dc;font-family:Tahoma,Segoe UI,sans-serif;font-size:13px}
QLineEdit,QComboBox,QTextEdit,QTableWidget,QDoubleSpinBox{background:#131722;border:1px solid #363a45;padding:3px}
QHeaderView::section{background:#2a2e39;color:#d1d4dc;border:0;padding:4px}
QPushButton{background:#2962ff;border:0;padding:6px 12px;border-radius:4px;color:white}
QPushButton:hover{background:#1e53e5} QPushButton:disabled{background:#363a45;color:#787b86}
QTabBar::tab{background:#2a2e39;padding:8px 16px} QTabBar::tab:selected{background:#2962ff}
"""

if __name__ == '__main__':
    pg.setConfigOption('background', '#131722')
    pg.setConfigOption('foreground', '#d1d4dc')
    import traceback

    def _hook(et, ev, tb):
        traceback.print_exception(et, ev, tb)
        try:
            win.status_lbl.setText('⚠️ خطای برنامه: ' + str(ev)[:200])
        except Exception:
            pass
    sys.excepthook = _hook
    app = QtWidgets.QApplication(sys.argv)
    app.setStyleSheet(DARK_QSS)
    app.setApplicationName('Tajdara M&M')
    app.setWindowIcon(make_icon())
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
