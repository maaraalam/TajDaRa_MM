LESSONS = [
    ('ساختار و شکست', 'مرجع این تمرین، بالاترین سقف یا پایین‌ترین کف ۲۰ کندل قبلی است. شکست وقتی تأیید می‌شود که کندل آن‌سوی سطح بسته شود.'),
    ('سایه و نقدینگی', 'عبور سایه و بازگشت کلوز به داخل محدوده را با شکست مقایسه کن. شکل کندل به‌تنهایی قصد معامله‌گران را معلوم نمی‌کند.'),
    ('ورود و ابطال', 'در این تمرین ابطال خرید را زیر کف کندل تصمیم و ابطال فروش را بالای سقف آن بگذار. فاصله تا آن سطح را با فاصله تا هدف بسنج. صبر هم یک تصمیم قابل ثبت است.'),
]
ANSWERS = ['شکست با کلوز', 'عبور سایه و بازگشت', 'بدون عبور']
SIDES = ['صبر', 'خرید', 'فروش']


def reference(bars):
    past, bar = bars[-21:-1], bars[-1]
    upper, lower = max(r['high'] for r in past), min(r['low'] for r in past)
    high_side = abs(bar['high'] - upper) <= abs(bar['low'] - lower)
    level = upper if high_side else lower
    sign = 1 if high_side else -1
    extreme = bar['high' if high_side else 'low']
    answer = 0 if (bar['close'] - level)*sign > 0 else 1 if (extreme - level)*sign > 0 else 2
    return high_side, level, answer


def settle(s, price, fraction, reason):
    plan = s['plan']
    direction = 1 if plan['side'] == 1 else -1
    unit_risk = abs(plan['entry'] - plan['stop'])
    s['result'] += fraction * direction * (price - s['fill']) / unit_risk
    s['left'] -= fraction
    s['last'] = reason
    if s['left'] <= 0:
        s['phase'] = 'done'


def advance(s):
    s['cursor'] += 1
    r = s['bars'][s['cursor']]
    p = s['plan']
    if p['side']:
        long = p['side'] == 1
        new_fill = s['phase'] == 'pending'
        if new_fill:
            touched = r['low'] <= p['entry'] if long else r['high'] >= p['entry']
            if touched:
                s['fill'] = (min if long else max)(r['open'], p['entry'])
                s['phase'], s['last'] = 'open', 'ورود آزمایشی انجام شد.'
        if s['phase'] == 'open':
            hit_stop = r['low'] <= p['stop'] if long else r['high'] >= p['stop']
            hit_target = r['high'] >= p['target'] if long else r['low'] <= p['target']
            if hit_stop:
                price = (min if long else max)(p['stop'], r['open'])
                settle(s, price, s['left'], 'خروج در حد ابطال')
            elif hit_target and (not new_fill or s['fill'] == r['open']):
                settle(s, p['target'], s['left'], 'هدف تمرین لمس شد.')
    if s['cursor'] == len(s['bars'])-1 and s['phase'] != 'done':
        if s['phase'] == 'open':
            settle(s, r['close'], s['left'], 'پایان بازپخش؛ خروج با کلوز')
        else:
            s['phase'], s['last'] = 'done', 'پایان بازپخش؛ معامله‌ای انجام نشد.'


