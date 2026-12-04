"""
pro_tabs.py - تب‌های حرفه‌ای: بک‌تست، داشبورد آمار، مدیریت ریسک و فیلترها، هشدار قیمت
"""
import time
import datetime as dt

import ccxt
import pyqtgraph as pg
from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import Qt, QThread, pyqtSignal

from smc import TF_ORDER
from backtest import fetch_history, run_backtest, tf_ms
from trading import summarize, report_text

GREEN, RED, YELLOW = '#26a69a', '#ef5350', '#f0b90b'


def _fmt(v):
    return f'{v:,.2f}' if abs(v) >= 100 else f'{v:.6g}'


def _item(text, color=None):
    it = QtWidgets.QTableWidgetItem(str(text))
    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    if color:
        it.setForeground(QtGui.QBrush(QtGui.QColor(color)))
    return it


def _table(headers, rows=0):
    t = QtWidgets.QTableWidget(rows, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().hide()
    return t


STAT_HEADERS = ['', 'تعداد', 'نرخ برد %', 'میانگین R', 'ضریب سود', 'مجموع R', 'بیشینه افت R', 'بازده % (بدون مرکب)']


def stat_row(table, r, name, s):
    vals = [name, s['n'], f"{s['win_rate']:.0f}", f"{s['avg_r']:+.2f}", f"{s['pf']:.2f}",
            f"{s['total_r']:+.1f}", f"{s['max_dd_r']:.1f}", f"{s['ret_pct']:+.1f}"]
    for c, v in enumerate(vals):
        col = None
        if c == 3 and s['n']:
            col = GREEN if s['avg_r'] > 0 else RED
        table.setItem(r, c, _item(v, col))


def equity_plot(plot, values, marker_index=None):
    plot.clear()
    if not values:
        return
    xs = list(range(len(values) + 1))
    ys = [0.0] + list(values)
    plot.plot(xs, ys, pen=pg.mkPen(GREEN if ys[-1] >= 0 else RED, width=2))
    plot.addLine(y=0, pen=pg.mkPen('#787b86', style=Qt.PenStyle.DashLine))
    if marker_index is not None:
        plot.addLine(x=marker_index, pen=pg.mkPen(YELLOW, style=Qt.PenStyle.DashLine), label='OOS',
                     labelOpts={'color': YELLOW, 'position': 0.9})


# ------------------------------------------------------------------ بک‌تست
class BacktestWorker(QThread):
    progress = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, exchange, symbol, entry_tf, bars, params, proxy=''):
        super().__init__()
        self.exchange, self.symbol, self.entry_tf = exchange, symbol, entry_tf
        self.bars, self.P, self.proxy = bars, params, proxy
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            cfg = {'enableRateLimit': True, 'timeout': 20000}
            if self.proxy:
                cfg['proxies'] = {'http': self.proxy, 'https': self.proxy}
            ex = getattr(ccxt, self.exchange)(cfg)
            idx = TF_ORDER.index(self.entry_tf)
            tfs = [t for t in ('5m', '15m', '1h', '4h', '1d') if TF_ORDER.index(t) >= idx]
            frames = {}
            for tf in tfs:
                bars = self.bars if tf == self.entry_tf else int(self.bars * tf_ms(self.entry_tf) / tf_ms(tf)) + 320
                frames[tf] = fetch_history(ex, self.symbol, tf, bars, self.progress.emit, lambda: self._stop)
                if self._stop:
                    return
            if len(frames[self.entry_tf]) < 400:
                raise RuntimeError('داده‌ی کافی برای بک‌تست دریافت نشد')
            res = run_backtest(frames, self.entry_tf, self.P, self.progress.emit, lambda: self._stop)
            if not self._stop:
                self.done.emit(res)
        except Exception as e:
            self.failed.emit(f'{type(e).__name__}: {str(e)[:200]}')


class BacktestTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.worker = None
        v = QtWidgets.QVBoxLayout(self)
        f = QtWidgets.QGridLayout()
        self.ex = QtWidgets.QComboBox()
        self.ex.setEditable(True)
        self.ex.addItems(main.exchanges)
        self.ex.setCurrentText(main.exchange)
        self.sym = QtWidgets.QLineEdit(main.sym)
        self.tf = QtWidgets.QComboBox()
        self.tf.addItems(['15m', '1h', '4h'])
        self.tf.setCurrentText('1h')
        self.bars = QtWidgets.QSpinBox()
        self.bars.setRange(800, 20000)
        self.bars.setValue(3000)
        self.conf = QtWidgets.QSpinBox()
        self.conf.setRange(0, 100)
        self.conf.setValue(int(main.S.get('min_conf', 60)))

        def dsp(v_, hi, dec=2):
            d = QtWidgets.QDoubleSpinBox()
            d.setDecimals(dec)
            d.setRange(0, hi)
            d.setValue(v_)
            return d
        self.risk = dsp(main.S.get('risk_pct', 1.0), 100)
        self.fee = dsp(main.S.get('fee_pct', 0.1), 5, 3)
        self.slip = dsp(main.S.get('slip_pct', 0.05), 5, 3)
        self.oos = dsp(30, 80, 0)
        self.sweep = QtWidgets.QCheckBox('فقط با تأیید Liquidity Sweep')
        self.sweep.setChecked(bool(main.S.get('require_sweep', False)))
        self.be = QtWidgets.QCheckBox('سربه‌سر بعد از TP1')
        self.be.setChecked(bool(main.S.get('be_after_tp1', True)))
        items = [('صرافی', self.ex), ('نماد', self.sym), ('تایم‌فریم ورود', self.tf), ('تعداد کندل', self.bars),
                 ('حداقل اطمینان', self.conf), ('ریسک هر معامله %', self.risk), ('کارمزد هر سمت %', self.fee),
                 ('اسلیپیج %', self.slip), ('درصد داده‌ی خارج از نمونه (OOS)', self.oos)]
        for n, (lbl, w) in enumerate(items):
            f.addWidget(QtWidgets.QLabel(lbl), n // 3 * 2, n % 3)
            f.addWidget(w, n // 3 * 2 + 1, n % 3)
        f.addWidget(self.sweep, 6, 0)
        f.addWidget(self.be, 6, 1)
        self.btn = QtWidgets.QPushButton('▶ اجرای بک‌تست')
        self.btn.clicked.connect(self.toggle)
        f.addWidget(self.btn, 6, 2)
        v.addLayout(f)
        self.status = QtWidgets.QLabel('بک‌تست روی داده‌ی تاریخی همان صرافی اجرا می‌شود (می‌تواند چند دقیقه طول بکشد).')
        v.addWidget(self.status)
        self.sum_t = _table(STAT_HEADERS, 3)
        self.sum_t.setMaximumHeight(130)
        v.addWidget(self.sum_t)
        self.bk_t = _table(['اطمینان'] + STAT_HEADERS[1:], 3)
        self.bk_t.setMaximumHeight(130)
        v.addWidget(QtWidgets.QLabel('عملکرد به تفکیک درصد اطمینان سیگنال (برای کالیبره کردن حداقل اطمینان)'))
        v.addWidget(self.bk_t)
        self.plot = pg.PlotWidget()
        self.plot.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.setLabel('left', 'R تجمعی')
        v.addWidget(self.plot, 1)

    def toggle(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.status.setText('در حال توقف...')
            return
        ex = self.ex.currentText().strip().lower()
        if ex not in ccxt.exchanges:
            self.status.setText('صرافی نامعتبر است.')
            return
        P = dict(min_conf=self.conf.value(), risk_pct=self.risk.value(), fee_pct=self.fee.value(),
                 slip_pct=self.slip.value(), oos=self.oos.value() / 100, require_sweep=self.sweep.isChecked(),
                 be=self.be.isChecked())
        sym = self.main.normalize(self.sym.text())
        self.sym.setText(sym)
        self.worker = BacktestWorker(ex, sym, self.tf.currentText(), self.bars.value(), P,
                                     self.main.S.get('proxy', ''))
        self.worker.progress.connect(self.status.setText)
        self.worker.done.connect(self.show_result)
        self.worker.failed.connect(lambda m: self.status.setText('⚠️ ' + m))
        self.worker.finished.connect(lambda: self.btn.setText('▶ اجرای بک‌تست'))
        self.btn.setText('⏹ توقف')
        self.worker.start()

    def show_result(self, res):
        rows = [('همه', res['all']), ('داخل نمونه (IS)', res['is_']), ('خارج از نمونه (OOS)', res['oos'])]
        for r, (n, s) in enumerate(rows):
            stat_row(self.sum_t, r, n, s)
        for r, (n, s) in enumerate(res['buckets'].items()):
            stat_row(self.bk_t, r, n, s)
        cum, c = [], 0.0
        marker = None
        for k, t in enumerate(res['trades']):
            c += t['r']
            cum.append(c)
            if marker is None and t['t_signal'] >= res['split_t']:
                marker = k
        equity_plot(self.plot, cum, marker)
        a, o = res['all'], res['oos']
        verdict = ''
        if a['n'] < 30:
            verdict = ' ⚠️ تعداد معاملات کم است؛ نتیجه قابل اعتماد نیست.'
        elif o['n'] and o['avg_r'] <= 0:
            verdict = ' ⚠️ نتیجه‌ی خارج از نمونه منفی است؛ احتمال بیش‌برازش.'
        self.status.setText(f"پایان: {a['n']} معامله روی {res['bars']} کندل.{verdict}")


# ------------------------------------------------------------------ داشبورد آمار
class StatsTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        v = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        b1 = QtWidgets.QPushButton('🔄 بروزرسانی')
        b1.clicked.connect(self.refresh)
        b2 = QtWidgets.QPushButton('📨 ارسال گزارش ۷ روزه به تلگرام')
        b2.clicked.connect(self.send_report)
        bar.addWidget(b1)
        bar.addWidget(b2)
        bar.addStretch()
        v.addLayout(bar)
        self.info = QtWidgets.QLabel('')
        self.info.setStyleSheet('font-size:14px')
        v.addWidget(self.info)
        self.all_t = _table(STAT_HEADERS, 1)
        self.all_t.setMaximumHeight(70)
        v.addWidget(self.all_t)
        self.plot = pg.PlotWidget()
        self.plot.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.setLabel('left', 'R تجمعی (دمو)')
        v.addWidget(self.plot, 2)
        row = QtWidgets.QHBoxLayout()
        self.sym_t = _table(STAT_HEADERS)
        self.conf_t = _table(STAT_HEADERS)
        row.addWidget(self.sym_t)
        row.addWidget(self.conf_t)
        v.addLayout(row, 1)
        self.refresh()

    def refresh(self):
        rows = self.main.paper.closed()
        S = self.main.S
        s = summarize(rows, S['risk_pct'])
        n_open = len(self.main.paper.open_rows())
        self.info.setText(f"حساب دمو (همه‌ی سیگنال‌های پیگیری‌شده)  |  بسته‌شده: {len(rows)}  |  باز: {n_open}")
        stat_row(self.all_t, 0, 'کل', s['all'])
        equity_plot(self.plot, s['equity'])
        items = list(s['by_symbol'].items()) + list(s['by_side'].items())
        self.sym_t.setRowCount(len(items))
        for r, (n, st) in enumerate(items):
            stat_row(self.sym_t, r, n, st)
        self.conf_t.setRowCount(len(s['by_conf']))
        for r, (n, st) in enumerate(s['by_conf'].items()):
            stat_row(self.conf_t, r, 'اطمینان ' + n, st)

    def send_report(self):
        self.main.notify(report_text(self.main.paper.closed(), 7, self.main.S['risk_pct']))


# ------------------------------------------------------------------ ریسک و فیلترها
class RiskTab(QtWidgets.QWidget):
    FIELDS = [
        ('risk_on', 'check', 'فعال بودن قوانین مدیریت ریسک پرتفوی', None),
        ('max_total_risk', 'dbl', 'سقف ریسک کل معاملات باز (% از موجودی)', (0.1, 100, 1)),
        ('max_same_dir', 'int', 'حداکثر معامله‌ی هم‌جهت هم‌زمان', (1, 50)),
        ('max_daily_loss', 'dbl', 'توقف بعد از ضرر روزانه (%)', (0.1, 100, 1)),
        ('max_consec_losses', 'int', 'توقف بعد از چند ضرر پشت‌سرهم', (0, 20)),
        ('pause_hours', 'dbl', 'مدت توقف بعد از ضررهای متوالی (ساعت)', (0, 72, 1)),
        ('be_after_tp1', 'check', 'انتقال حد ضرر به نقطه ورود بعد از TP1', None),
        ('slip_pct', 'dbl', 'اسلیپیج فرضی در دمو و بک‌تست (%)', (0, 5, 3)),
        ('paper_on', 'check', 'ثبت دمو (پیپر‌تریدینگ) برای همه‌ی سیگنال‌های پیگیری‌شده', None),
        ('btc_filter', 'check', 'فیلتر روند بیت‌کوین (سیگنال خلاف روند ۴ساعته‌ی BTC ارسال نشود)', None),
        ('min_volume_usd', 'dbl', 'حداقل حجم معاملات ۲۴ ساعته (دلار)؛ ۰ = غیرفعال', (0, 1e12, 0)),
        ('require_sweep', 'check', 'فقط سیگنال‌های دارای تأیید Liquidity Sweep', None),
        ('weekly_report', 'check', 'ارسال خودکار گزارش هفتگی به تلگرام', None),
    ]

    def __init__(self, main):
        super().__init__()
        self.main = main
        f = QtWidgets.QFormLayout(self)
        self.w = {}
        for key, kind, label, rng in self.FIELDS:
            if kind == 'check':
                w = QtWidgets.QCheckBox(label)
                w.setChecked(bool(main.S[key]))
                w.toggled.connect(lambda *_: main.save_all())
                f.addRow(w)
            else:
                if kind == 'int':
                    w = QtWidgets.QSpinBox()
                    w.setRange(int(rng[0]), int(rng[1]))
                    w.setValue(int(main.S[key]))
                else:
                    w = QtWidgets.QDoubleSpinBox()
                    w.setDecimals(rng[2])
                    w.setRange(rng[0], rng[1])
                    w.setValue(float(main.S[key]))
                w.editingFinished.connect(main.save_all)
                f.addRow(label, w)
            self.w[key] = (kind, w)
        f.addRow(QtWidgets.QLabel('این قوانین فقط روی ارسال خودکار سیگنال‌های اسکنر اعمال می‌شوند.'))

    def read(self, S):
        for key, (kind, w) in self.w.items():
            S[key] = w.isChecked() if kind == 'check' else (int(w.value()) if kind == 'int' else float(w.value()))


# ------------------------------------------------------------------ هشدار قیمت
class AlertsTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        v = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.ex = QtWidgets.QComboBox()
        self.ex.setEditable(True)
        self.ex.addItems(main.exchanges)
        self.ex.setCurrentText(main.exchange)
        self.sym = QtWidgets.QLineEdit()
        self.sym.setPlaceholderText('BTC یا ETH/USDT یا GOLD')
        self.cond = QtWidgets.QComboBox()
        self.cond.addItems(['بالاتر از', 'پایین‌تر از'])
        self.price = QtWidgets.QDoubleSpinBox()
        self.price.setDecimals(8)
        self.price.setRange(0, 1e12)
        b = QtWidgets.QPushButton('➕ افزودن هشدار')
        b.clicked.connect(self.add)
        d = QtWidgets.QPushButton('🗑 حذف')
        d.clicked.connect(self.remove)
        for x in [self.ex, self.sym, self.cond, self.price, b, d]:
            row.addWidget(x)
        v.addLayout(row)
        self.t = _table(['صرافی', 'نماد', 'شرط', 'قیمت'])
        self.t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        v.addWidget(self.t, 1)
        v.addWidget(QtWidgets.QLabel('با رسیدن قیمت، پیام به تلگرام ارسال می‌شود و هشدار حذف می‌شود.'))
        self.refresh()

    def add(self):
        ex = self.ex.currentText().strip().lower()
        if ex not in ccxt.exchanges or self.price.value() <= 0 or not self.sym.text().strip():
            return
        self.main.alerts.append(dict(exchange=ex, symbol=self.main.normalize(self.sym.text()),
                                     cond='above' if self.cond.currentIndex() == 0 else 'below',
                                     price=self.price.value(), since=int(time.time() * 1000)))
        self.sym.clear()
        self.main.alerts_changed()

    def remove(self):
        r = self.t.currentRow()
        if 0 <= r < len(self.main.alerts):
            del self.main.alerts[r]
            self.main.alerts_changed()

    def refresh(self):
        al = self.main.alerts
        self.t.setRowCount(len(al))
        for r, a in enumerate(al):
            for c, val in enumerate([a['exchange'], a['symbol'],
                                     'بالاتر از' if a['cond'] == 'above' else 'پایین‌تر از', _fmt(a['price'])]):
                self.t.setItem(r, c, _item(val))
