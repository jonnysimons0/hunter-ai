"""HUNTER AI: public market data + simulated execution only. Python 3.11+."""
import base64, copy, hmac, json, math, os, statistics, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit, quote as urlquote
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
from datetime import timedelta

PAIRS={'BTC':'XBTUSD','ETH':'ETHUSD','XRP':'XRPUSD','SOL':'SOLUSD','ADA':'ADAUSD','DOGE':'DOGEUSD','LINK':'LINKUSD','AVAX':'AVAXUSD','LTC':'LTCUSD','DOT':'DOTUSD'}
INTERVALS=(5,15,60)
HOLD=4
FEE=float(os.getenv('FEE_BPS','40'))/10000
SLIP=float(os.getenv('SLIPPAGE_BPS','10'))/10000
# Historical fills use a further spread allowance; live fills use actual bid/ask.
HIST_COST=FEE+SLIP+float(os.getenv('SPREAD_BPS','5'))/10000
START=10000.0
POLL=max(30,int(os.getenv('POLL_SECONDS','60')))
PATH=Path(os.getenv('DATA_DIR','data'))/'state.json'
LOCK=threading.RLock()
ROOT=Path(__file__).resolve().parent

def stamp(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def initial(): return {'cash':START,'positions':{},'trades':[],'markets':{},'seen':{},'equity':START,'history':[],'last_scan':None,'errors':[], 'mode':'PAPER ONLY'}
def load():
    if PATH.exists(): return json.loads(PATH.read_text())
    return initial()
STATE=load()
def save():
    PATH.parent.mkdir(parents=True,exist_ok=True)
    tmp=PATH.with_suffix('.tmp'); tmp.write_text(json.dumps(STATE,allow_nan=False)); tmp.replace(PATH)

def api(endpoint, **params):
    url='https://api.kraken.com/0/public/'+endpoint+'?'+urlencode(params)
    with urlopen(Request(url,headers={'User-Agent':'HunterPaperResearch/1.0'}),timeout=10) as r:
        data=json.load(r)
    if data.get('error'): raise ValueError(str(data['error']))
    return data['result']

def candles(pair, interval):
    data=api('OHLC',pair=pair,interval=interval)
    raw=next(v for k,v in data.items() if k!='last')
    # Kraken's final row is the unfinished candle; exclude it from all signals.
    rows=[(int(r[0]),float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[6])) for r in raw[:-1]]
    rows.sort()
    if len(rows)<250 or any(r[1]<=0 or r[4]<=0 for r in rows): raise ValueError('insufficient/invalid candles')
    if time.time()-(rows[-1][0]+interval*60)>interval*60*2: raise ValueError('stale candles')
    return rows

def quote(pair):
    row=next(iter(api('Ticker',pair=pair).values()))
    bid,ask=float(row['b'][0]),float(row['a'][0])
    if not 0<bid<=ask: raise ValueError('invalid quote')
    return bid,ask

def features(rows):
    c=[r[4] for r in rows]; v=[r[5] for r in rows]
    out=[]
    for i in range(30,len(c)):
        ma=statistics.mean(c[i-19:i+1]); sd=statistics.pstdev(c[i-19:i+1])
        vol=statistics.mean(v[i-20:i]); prior=c[i-20:i]
        f=[(c[i]/c[i-3]-1)*100,(c[i]/c[i-12]-1)*100,(c[i]/ma-1)*100,
           (c[i]-ma)/max(sd,ma*1e-6), min(10,v[i]/max(vol,1e-9))-1,
           (c[i]/max(prior)-1)*100, sd/ma*100]
        out.append((i,[max(-20,min(20,x)) for x in f]))
    return out

def sigmoid(x): return 1/(1+math.exp(-max(-40,min(40,x))))
def fit(samples):
    # Small L2-regularized logistic model; labels and normalization use training only.
    d=len(samples[0][0]); mu=[statistics.mean(x[j] for x,y in samples) for j in range(d)]
    sd=[max(.01,statistics.pstdev(x[j] for x,y in samples)) for j in range(d)]
    z=[([1]+[(x[j]-mu[j])/sd[j] for j in range(d)],y) for x,y in samples]; w=[0.]*(d+1)
    for _ in range(100):
        g=[0.]*(d+1)
        for x,y in z:
            p=sigmoid(sum(a*b for a,b in zip(w,x)))
            for j in range(d+1): g[j]+=(p-y)*x[j]
        for j in range(d+1): w[j]-=.1*(g[j]/len(z)+(.025*w[j] if j else 0))
    return lambda x:sigmoid(sum(a*b for a,b in zip(w,[1]+[(x[j]-mu[j])/sd[j] for j in range(d)])))

def net_return(rows,i,cost=HIST_COST):
    # Signal on closed bar i; buy next open, sell open HOLD bars later.
    return rows[i+1+HOLD][1]*(1-cost)/(rows[i+1][1]*(1+cost))-1

def evaluate(rows, feats, start, end, signal,cost=HIST_COST):
    returns=[]; next_i=start
    for i,x in feats:
        if i<next_i or i<start or i+1+HOLD>=end: continue
        if signal(x): returns.append(net_return(rows,i,cost)); next_i=i+1+HOLD
    n=len(returns); compounded=1.; peak=1.; dd=0.
    for r in returns:
        compounded*=1+r; peak=max(peak,compounded); dd=max(dd,1-compounded/peak)
    return {'n':n,'mean':statistics.mean(returns) if n else 0.,'return':compounded-1,'drawdown':dd,'win_rate':sum(r>0 for r in returns)/n if n else 0.}

def research(rows,cost=HIST_COST):
    feats=features(rows); n=len(rows); a=int(n*.5); b=int(n*.75)
    training=[(x,int(net_return(rows,i,cost)>0)) for i,x in feats if i+1+HOLD<a]
    ml=fit(training)
    candidates={}
    for t in (.1,.25,.5):
        candidates[f'Momentum {t}']=lambda x,t=t:x[0]>t and x[1]>0 and x[2]>0
    for t in (1.,1.5,2.):
        candidates[f'Reversion {t}']=lambda x,t=t:x[3]<-t and x[0]>-.8
    for t in (.2,.5,1.):
        candidates[f'Breakout {t}']=lambda x,t=t:x[5]>0 and x[4]>t
    for t in (.5,.55,.6): candidates[f'ML {t}']=lambda x,t=t:ml(x)>t
    for t in (.1,.25,.5):
        candidates[f'Trend pullback {t}']=lambda x,t=t:x[1]>t and x[2]>0 and x[0]<0 and x[3]>-1
        candidates[f'Low-vol trend {t}']=lambda x,t=t:x[0]>t and x[1]>0 and x[6]<1
        candidates[f'Volume reversal {t}']=lambda x,t=t:x[3]<-1 and x[4]>t and x[0]>0
        candidates[f'ML trend {t}']=lambda x,t=t:ml(x)>.5+t*.2 and x[1]>0
    ranked=[]
    for name,fn in candidates.items():
        m=evaluate(rows,feats,a,b,fn,cost)
        if m['n']>=8: ranked.append((m['mean']-.1*m['drawdown'],name,m))
    if not ranked: return {'strategy':'None','status':'NO EDGE','qualified':False,'signal':False,'validation':None,'holdout':None,'ml_score':round(ml(feats[-1][1]),4),'tested':len(candidates)}
    _,name,validation=max(ranked,key=lambda r:r[0]); fn=candidates[name]
    holdout=evaluate(rows,feats,b,n,fn,cost)
    qualified=validation['mean']>0 and holdout['n']>=8 and holdout['mean']>0 and holdout['drawdown']<.08
    signal=qualified and fn(feats[-1][1])
    return {'strategy':name,'status':'SIGNAL' if signal else 'WATCH' if qualified else 'REJECTED', 'qualified':qualified,'signal':signal,'raw_signal':bool(fn(feats[-1][1])),'regime':('UPTREND' if feats[-1][1][1]>0 and feats[-1][1][2]>0 else 'DOWNTREND' if feats[-1][1][1]<0 and feats[-1][1][2]<0 else 'MIXED'),'validation':validation,'holdout':holdout,'ml_score':round(ml(feats[-1][1]),4),'tested':len(candidates)}

def close_position(asset,bid,reason,now):
    p=STATE['positions'].pop(asset); price=bid*(1-SLIP); proceeds=p['qty']*price*(1-FEE)
    STATE['cash']+=proceeds
    STATE['trades'].append({**p,'asset':asset,'exit':price,'closed':now,'reason':reason,'pnl':proceeds-p['cost'],'return':proceeds/p['cost']-1})

def scan():
    results={}; errors=[]; quotes={}; series={}
    for asset,pair in PAIRS.items():
        for interval in INTERVALS:
            key=f'{asset}-{interval}m'
            try:
                rows=candles(pair,interval); r=research(rows); series[key]=rows
                results[key]={**r,'asset':asset,'interval':interval,'bar':rows[-1][0],'last':rows[-1][4],'updated':stamp(),'source':'Kraken','group':'Crypto'}
            except Exception as exc: errors.append(f'{key}: {exc}'); results[key]={'asset':asset,'interval':interval,'status':'DATA ERROR','signal':False,'qualified':False}
        try: quotes[asset]=quote(pair)
        except Exception as exc: errors.append(f'{asset} quote: {exc}')
    now=time.time()
    with LOCK:
        STATE['markets']=results; STATE['errors']=errors
        for key,rows in series.items(): shadow_observe(key,results[key],rows,HIST_COST)
        activity('Crypto scan', f'{len(results)} lanes, {sum(bool(r.get("qualified")) for r in results.values())} passed, {len(errors)} errors')
        exited=set()
        for asset,p in list(STATE['positions'].items()):
            if asset not in quotes: continue
            bid,ask=quotes[asset]; p['mark']=bid*(1-SLIP)*(1-FEE)*p['qty']
            if now>=p['expires']: close_position(asset,bid,'Timed exit',now); exited.add(asset)
        # One position per asset, maximum two positions, max 10% of equity each.
        for key,r in sorted(results.items(),key=lambda kv:(kv[1].get('holdout') or {}).get('mean',-1),reverse=True):
            if 'bar' not in r or r['bar']<=STATE['seen'].get(key,0): continue
            STATE['seen'][key]=r['bar']
            asset=r['asset']
            if not r['signal'] or asset in STATE['positions'] or asset in exited or asset not in quotes or len(STATE['positions'])>=2: continue
            if now-(r['bar']+r['interval']*60)>max(POLL*2,120): continue
            bid,ask=quotes[asset]
            if (ask-bid)/ask>.003: continue
            equity=STATE['cash']+sum(p['mark'] for p in STATE['positions'].values())
            cost=min(STATE['cash'],equity*.1)
            if cost<10: continue
            price=ask*(1+SLIP); qty=cost/(price*(1+FEE)); STATE['cash']-=cost
            STATE['positions'][asset]={'asset':asset,'strategy':r['strategy'],'interval':r['interval'],'entry':price,'qty':qty,'cost':cost,'opened':now,'expires':now+HOLD*r['interval']*60,'mark':qty*bid*(1-SLIP)*(1-FEE)}
        STATE['equity']=STATE['cash']+sum(p['mark'] for p in STATE['positions'].values()); STATE['last_scan']=stamp()
        STATE['history'].append({'time':STATE['last_scan'],'equity':STATE['equity']}); STATE['history']=STATE['history'][-2000:]
        save()

# Daily, broad-market research only. No broker, leverage, or derivative execution.
# Yahoo's public chart endpoint is unofficial; availability and delay are not guaranteed.
GROUPS={
 'US stocks':'AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO JPM BAC WMT COST HD XOM CVX UNH LLY JNJ CAT DE GE BA AMD INTC NFLX ORCL CRM KO PEP DIS MCD UBER',
 'Equity ETFs':'SPY QQQ DIA IWM VTI RSP XLK XLF XLE XLV XLI XLY XLP XLU XLB XLRE SMH',
 'International ETFs':'VEA VWO EFA EEM EWJ EWZ FXI INDA EWG EWU EWC',
 'Bond ETFs':'TLT IEF SHY AGG HYG LQD TIP BND',
 'Commodity ETFs':'GLD SLV USO UNG DBA DBC',
 'Indices':'^GSPC ^DJI ^IXIC ^RUT ^VIX ^FTSE ^N225 ^GDAXI ^HSI',
 'Forex':'EURUSD=X GBPUSD=X JPY=X CAD=X AUDUSD=X CHF=X',
 'Futures reference':'GC=F SI=F CL=F NG=F HG=F ES=F NQ=F ZC=F ZW=F ZS=F',
 'Real estate ETFs':'VNQ IYR'
}
GLOBAL={ticker:group for group,tickers in GROUPS.items() for ticker in tickers.split()}
GLOBAL_COST=.001 # illustrative per side; not a broker quote
GLOBAL_POLL=max(300,int(os.getenv('GLOBAL_POLL_SECONDS','21600')))

def activity(kind,detail):
    log=STATE.setdefault('activity',[]); log.append({'time':stamp(),'kind':kind,'detail':detail}); del log[:-150]

def shadow_observe(key,result,rows,cost):
    # Independent forward observations of raw signals, including rejected candidates.
    # Next completed bar's open is the hypothetical entry; never use pre-signal data.
    pending=STATE.setdefault('shadow_pending',{}); journal=STATE.setdefault('shadow_journal',[])
    seen=STATE.setdefault('shadow_seen',{}); latest=rows[-1][0]
    if key in pending:
        p=pending[key]; later=[r for r in rows if r[0]>p['bar']]
        if len(later)>=HOLD+1:
            ret=later[HOLD][1]*(1-p['cost'])/(later[0][1]*(1+p['cost']))-1
            journal.append({**p,'lane':key,'return':ret,'entry':later[0][1],'exit':later[HOLD][1],'closed':later[HOLD][0]}); del journal[:-1000]; del pending[key]
    if latest<=seen.get(key,0): return
    seen[key]=latest
    if key not in pending and result.get('raw_signal'):
        pending[key]={'bar':latest,'strategy':result['strategy'],'qualified':bool(result.get('qualified')),'cost':cost,'recorded':stamp()}

def parse_daily(payload,now=None):
    now=now or datetime.now(timezone.utc)
    chart=payload.get('chart',{}); results=chart.get('result')
    if not results: raise ValueError('no chart data')
    r=results[0]; meta=r['meta']; tz=ZoneInfo(meta.get('exchangeTimezoneName','UTC'))
    today=now.astimezone(tz).date(); q=r['indicators']['quote'][0]
    adj=r['indicators'].get('adjclose',[{}])[0].get('adjclose',[]); rows=[]
    for i,t in enumerate(r['timestamp']):
        # Skip the current exchange-local day even after close; conservative against incomplete bars.
        if datetime.fromtimestamp(t,tz).date()>=today: continue
        vals=[q[k][i] for k in ('open','high','low','close')]
        if any(x is None or not math.isfinite(x) or x<=0 for x in vals): continue
        factor=adj[i]/vals[3] if i<len(adj) and adj[i] and adj[i]>0 else 1
        rows.append((int(t),*[x*factor for x in vals],float((q.get('volume') or [0]*len(r['timestamp']))[i] or 0)))
    rows=sorted({x[0]:x for x in rows}.values())[-720:]
    if len(rows)<250: raise ValueError('insufficient daily history')
    if (today-datetime.fromtimestamp(rows[-1][0],tz).date()).days>7: raise ValueError('stale daily history')
    return rows,meta.get('currency','?'),meta.get('exchangeName','?')

def global_candles(symbol):
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+urlquote(symbol,safe='')+'?'+urlencode({'range':'5y','interval':'1d','includePrePost':'false','events':'history'})
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0 HunterResearch/2.0'}),timeout=12) as f: data=json.load(f)
    return parse_daily(data)

def global_one(symbol):
    group=GLOBAL[symbol]; key=symbol+'-1d'
    try:
        rows,currency,exchange=global_candles(symbol); r=research(rows,GLOBAL_COST)
        return key,{**r,'asset':symbol,'group':group,'source':'Yahoo chart (unofficial)','interval':1440,'bar':rows[-1][0],'last':rows[-1][4],'currency':currency,'exchange':exchange,'updated':stamp(),'research_only':True},rows,None
    except Exception as e:
        return key,{'asset':symbol,'group':group,'source':'Yahoo chart (unofficial)','interval':1440,'status':'DATA ERROR','research_only':True},None,f'{symbol}: {e}'

def global_loop():
    while True:
        try:
            # Small batches; update incrementally. Slow down on provider failure, no bypass.
            errors=[]; successes=0
            with LOCK: STATE['global_target']=len(GLOBAL); STATE['global_running']=True
            with ThreadPoolExecutor(max_workers=3) as pool:
                symbols=list(GLOBAL)
                for start in range(0,len(symbols),6):
                    batch=list(pool.map(global_one,symbols[start:start+6]))
                    with LOCK:
                        for key,r,rows,error in batch:
                            STATE.setdefault('global_markets',{})[key]=r
                            if rows: shadow_observe(key,r,rows,GLOBAL_COST); successes+=1
                            if error: errors.append(error)
                        STATE['global_errors']=errors[-150:]; STATE['global_last']=stamp()
                        activity('Global research',f'{successes} successful / {start+len(batch)} attempted of {len(symbols)}'); save()
                    if len(errors)>=12 and successes==0:
                        with LOCK: activity('Global feed','Provider unavailable; pausing until next scheduled sweep')
                        break
                    time.sleep(3)
            with LOCK: STATE['global_running']=False; save()
        except Exception as e:
            with LOCK: STATE['global_running']=False; STATE['global_errors']=[str(e)]
        time.sleep(GLOBAL_POLL)

def loop():
    while True:
        try: scan()
        except Exception as exc:
            with LOCK: STATE['errors']=[f'Scanner failure: {exc}']
        time.sleep(POLL)

class Handler(BaseHTTPRequestHandler):
    def authorized(self):
        password=os.getenv('HUNTER_PASSWORD','')
        if not password: return True
        expected='Basic '+base64.b64encode(('hunter:'+password).encode()).decode()
        return hmac.compare_digest(self.headers.get('Authorization',''),expected)
    def send(self,code,body,kind):
        self.send_response(code); self.send_header('Content-Type',kind); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/health': return self.send(200,b'ok','text/plain')
        if not self.authorized():
            self.send_response(401); self.send_header('WWW-Authenticate','Basic realm="HUNTER"'); self.end_headers(); return
        if path=='/api/state':
            with LOCK: body=json.dumps(STATE,allow_nan=False).encode()
            return self.send(200,body,'application/json')
        if path=='/': return self.send(200,(ROOT/'dashboard.html').read_bytes(),'text/html; charset=utf-8')
        return self.send(404,b'Not found','text/plain')

def main():
    host=os.getenv('HOST','127.0.0.1'); port=int(os.getenv('PORT','8080'))
    if host not in ('127.0.0.1','localhost','::1') and len(os.getenv('HUNTER_PASSWORD',''))<16: raise SystemExit('Set HUNTER_PASSWORD to at least 16 characters for nonlocal hosting')
    if min(FEE,SLIP,HIST_COST)<0 or HIST_COST>=.1: raise SystemExit('Invalid cost assumptions')
    server=ThreadingHTTPServer((host,port),Handler); threading.Thread(target=loop,daemon=True).start(); threading.Thread(target=global_loop,daemon=True).start()
    print(f'HUNTER paper dashboard: http://{host}:{port}',flush=True); server.serve_forever()

if __name__=='__main__': main()
