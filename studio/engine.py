import json
import math
import random
import numpy as np
import pandas as pd
from smc import analyze, generate_signal
from backtest import run_backtest, tf_ms
from lessons import LESSONS, ANSWERS, reference, advance, settle
from trading import PaperBroker, RiskManager, PRO_DEFAULTS, summarize

def frame(rows):
    return pd.DataFrame(rows).rename(columns=dict(o='open', h='high', l='low', c='close', v='volume'))

def run(task, q):
    if task == 'terminal':
        analyses = {tf:analyze(frame(bars)) for tf,bars in q['frames'].items() if len(bars)>=40}
        selected = analyses[q['tf']]
        table = {tf:{key:a[key] for key in ('trend','last_event','pd_zone','ema50','ema200')} for tf,a in analyses.items()}
        return dict(table=table,signal=generate_signal(q['symbol'],analyses,q['tf'],list(analyses),q.get('params')),
                    zones=(selected['obs']+selected['fvgs'])[-10:], events=selected['events'][-6:])
    if task in ('signal', 'backtest'):
        frames = {key:frame(rows) for key,rows in q['frames'].items()}
        if task == 'backtest':
            r = run_backtest(frames, q['tf'], q['params'])
            return {k:r[k] for k in ('bars','all','is_','oos','trades')}
        return generate_signal(q['symbol'], {k:analyze(f) for k,f in frames.items()},q['tf'],list(frames),q['params'])
    if task.startswith('coach'):
        if task=='coachStart':
            bars=frame(q['rows']).to_dict('records')
            cut=random.randrange(39,len(bars)-15)
            return dict(bars=bars[cut-39:cut+16],cursor=39,phase='choose',left=1.,result=0.,fill=None,last='',lesson=q['lesson'],symbol=q['symbol'],tf=q['tf'],exchange=q['exchange'])
        s=q['session']
        if task=='coachCommit' and s['phase']=='choose':
            p=q['plan']; high,level,answer=reference(s['bars'][:40])
            close=s['bars'][39]['close']; side=p['side']
            if p['marked']<=0 or not p['note'].strip():raise ValueError('سطح مرجع و دلیل تصمیم را وارد کن.')
            if side and not (0<p['stop']<p['entry']<p['target'] and p['entry']<=close if side==1 else 0<p['target']<p['entry']<p['stop'] and p['entry']>=close):
                raise ValueError('ترتیب ورود، حد ابطال و هدف با جهت معامله سازگار نیست.')
            past=s['bars'][19:39];tol=max(level*1e-8,(max(b['high'] for b in past)-min(b['low'] for b in past))*.015)
            s.update(plan=p,phase='pending' if side else 'wait',why=f"مرجع {level:.8g} · {ANSWERS[answer]}",score=int(answer==p['answer'])+int(abs(p['marked']-level)<=tol))
        elif task=='coachNext' and s['phase'] in ('pending','open','wait'):advance(s)
        elif task=='coachExit' and s['phase']=='open':settle(s,s['bars'][s['cursor']]['close'],s['left']*q['fraction'],'خروج انتخابی')
        return s
    db=PaperBroker(':memory:')
    saved=q.get('book',{})
    for row in saved.get('rows',[]):
        keys=[i[1] for i in db.con.execute('PRAGMA table_info(paper)')]
        db.con.execute('INSERT INTO paper VALUES('+','.join('?' for _ in keys)+')',[row[k] for k in keys])
    cursors=saved.get('cursors',{})
    settings=dict(PRO_DEFAULTS)
    settings.update(q['risk'])
    fee=settings['fee_pct'];slip=settings['slip_pct']
    if task=='paperOpen':
        sig=q['sig'];side=sig['side'];entry=sig['entry'];sl=sig['sl'];tps=sig['tps']
        d=1 if side=='LONG' else -1
        if not (sl>0 and (entry-sl)*d>0 and all(x>0 and (x-entry)*d>0 for x in tps)):raise ValueError('حد ضرر و اهداف معتبر نیستند.')
        opens=db.open_rows()
        if any(r['symbol']==sig['symbol'] and r['exchange']==q['exchange'] for r in opens):raise ValueError('برای این نماد معاملهٔ دمو باز داری.')
        ok,reason=RiskManager(settings).check(sig,[{'sig':r} for r in opens],db.closed())
        if not ok:raise ValueError(reason)
        balance=settings['balance']+sum(r['realized'] for r in db.closed())
        if balance<=0:raise ValueError('موجودی دمو کافی نیست.')
        pid=db.open(sig,q['exchange'],balance,settings['risk_pct'],fee,'mobile')
        cursors[str(pid)]=q['bar']
    if task=='paperUpdate':
        for r in db.open_rows():
            key=str(r['id']);rows=q['histories'].get(key,[])
            fresh=[b for b in rows if b['t']>cursors[key]]
            step=tf_ms(r['tf'])
            for bar in fresh:
                if bar['t']!=cursors[key]+step:raise ValueError('تاریخچهٔ پیوسته برای '+r['symbol']+' در دسترس نیست. نتیجه ثبت نشد.')
                long=r['side']=='LONG';targets=json.loads(r['tps'])
                stop=r['entry'] if r['hits'] and settings['be_after_tp1'] else r['sl']
                if bar['l']<=stop if long else bar['h']>=stop:
                    db.stop(r['id'],min(stop,bar['o']) if long else max(stop,bar['o']),slip,fee)
                else:
                    for i,target in enumerate(targets,1):
                        if i>r['hits'] and (bar['h']>=target if long else bar['l']<=target):db.tp(r['id'],i,target,fee)
                cursors[key]=bar['t'];r=dict(db._row(r['id']))
                if r['status']=='closed':break
    rows=[dict(r) for r in db.con.execute('SELECT * FROM paper ORDER BY id')]
    return dict(rows=rows,cursors=cursors,stats=summarize(db.closed(),settings['risk_pct'])['all'])

def encode(value):
    if isinstance(value,np.generic):return value.item()
    raise TypeError(str(type(value)))

def dispatch(task,payload):
    try:return json.dumps({'value':run(task,json.loads(payload))},default=encode,allow_nan=False)
    except ValueError as error:return json.dumps({'error':str(error)})
