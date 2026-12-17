# -*- coding: utf-8 -*-
"""
MyBullBot - il nostro "Bull bot".
Ogni giro:
  1. prende le monete con piu' volume sui futures USDT
  2. per ognuna legge MENSILE, SETTIMANALE e DAILY come Bull (EMA 5/10/60/223 come TradingView, terzi tocchi,
     finte, massimi/minimi di ieri, ATH/ATL, BUD/BAD, viagra, Shimano, target gia' preso)
  3. sceglie le 9 PIU' INTERESSANTI (alert vicino + livello forte + conformazioni in corso)
  4. disegna 9 grafici daily con EMA, livelli e linea di ALERT verde tratteggiata
  5. manda su Telegram i 9 grafici, ognuno con la spiegazione alla Bull del perche' l'alert e' li'

Variabili d'ambiente:  TELEGRAM_TOKEN (obbligatoria per l'invio), TELEGRAM_CHAT_ID (facoltativa: se manca la ricava
dall'ultimo messaggio scritto al bot e la salva in chat_id.txt), BULLBOT_N (monete da esaminare, default 60).
Uso locale:  python bullbot.py            -> analizza e manda
             python bullbot.py --no-send  -> analizza e salva solo i grafici in out/
"""
import json, os, sys, time, datetime as dt, urllib.request, urllib.parse, uuid, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import analisi_bull as A

QUI = Path(__file__).resolve().parent
OUT = QUI / 'out'
UA = {'User-Agent': 'Mozilla/5.0 MyBullBot'}
STABILI = {'USDC', 'USDE', 'FDUSD', 'TUSD', 'DAI', 'USDD', 'PYUSD', 'BUSD', 'USD1', 'RLUSD', 'XAUT', 'PAXG'}
# azioni, ETF e materie prime quotate come futures: il bot lavora solo sulle crypto (il backtest e' su crypto)
STABILI |= {'TSLA', 'NVDA', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'COIN', 'HOOD', 'MSTR', 'MSTU', 'MSTZ', 'CRCL', 'SOXL', 'SOXS', 'TQQQ', 'SQQQ',
            'SPY', 'QQQ', 'TSLL', 'NVDL', 'CBRS', 'H', 'PLTR', 'AMD', 'NFLX', 'INTC', 'GME', 'XAU', 'XAG', 'CL', 'NG', 'BZ', 'XPT', 'XPD', 'COPPER', 'GOLD', 'SILVER', 'OIL'}
LOG = []

# ---- impostazioni modificabili da Telegram (/imposta chiave valore) o mandando al bot il file impostazioni.json
DEFAULT = dict(monete=60, classifica=30, seconda_passata=24, distanza_max_trigger_pct=15, validita_minima='BASSA',
               escludi=[], sentinella_attiva=True, sentinella_distanza_pct=3, catalogo_attivo=True,
               conto_usdt=1000.0, rischio_pct=1.0, rischio_short_pct=1.0, rischio_bomba_pct=0.25, leva_max=5.0,
               max_aperti=10, tecniche_da=1, tecniche_a=150,
               classifica_telegram=False, zone_telegram=False, messaggi_bomba=False,
               modo='zone', rr_minimo=2.0, pulizia_minima=0.0, stile_minimo=0.0, solo_trigger_daily=True, escludi_ieri=True, salta_movimento_24h_pct=25.0, daily_richiesti='lv,conf,ema,spa', tecniche_ab='ATTPL,ATTPS,AMDIL,AMDIS,AT60L,AT60S,ABUDL,ABADS')
def impostazioni():
    d = dict(DEFAULT)
    try: d.update(json.load(open(QUI / 'impostazioni.json', encoding='utf-8')))
    except Exception: pass
    return d
IMP = impostazioni()


def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.append(s)


def get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


# =========================================================================== DATI (piu' borse, la prima che risponde)
VOL24, CHG24 = {}, {}        # volume 24h in USDT e variazione 24h % di ogni moneta (dai ticker della borsa)


def uni_bybit():
    j = get('https://api.bybit.com/v5/market/tickers?category=linear')
    t = [x for x in j['result']['list'] if x['symbol'].endswith('USDT')]
    for x in t: VOL24[x['symbol'][:-4]] = float(x.get('turnover24h', 0) or 0); CHG24[x['symbol'][:-4]] = float(x.get('price24hPcnt', 0) or 0) * 100
    t.sort(key=lambda x: -float(x.get('turnover24h', 0)))
    return [x['symbol'][:-4] for x in t]


def uni_bitget():
    j = get('https://api.bitget.com/api/v2/mix/market/tickers?productType=usdt-futures')
    t = [x for x in j['data'] if x['symbol'].endswith('USDT')]
    for x in t: VOL24[x['symbol'][:-4]] = float(x.get('usdtVolume') or x.get('quoteVolume') or 0); CHG24[x['symbol'][:-4]] = float(x.get('change24h', 0) or 0) * 100
    t.sort(key=lambda x: -float(x.get('usdtVolume') or x.get('quoteVolume') or 0))
    return [x['symbol'][:-4] for x in t]


def uni_okx():
    j = get('https://www.okx.com/api/v5/market/tickers?instType=SWAP')
    t = [x for x in j['data'] if x['instId'].endswith('-USDT-SWAP')]
    for x in t:
        b = x['instId'].split('-')[0]; VOL24[b] = float(x.get('volCcy24h', 0) or 0) * float(x.get('last', 0) or 0)
        CHG24[b] = (float(x.get('last', 0) or 0) / float(x.get('open24h', 0) or 1) - 1) * 100 if float(x.get('open24h', 0) or 0) else 0
    t.sort(key=lambda x: -float(x.get('volCcy24h', 0)) * float(x.get('last', 0) or 0))
    return [x['instId'].split('-')[0] for x in t]


def uni_mexc():
    j = get('https://contract.mexc.com/api/v1/contract/ticker')
    t = [x for x in j['data'] if x['symbol'].endswith('_USDT')]
    t.sort(key=lambda x: -float(x.get('amount24', 0)))
    return [x['symbol'][:-5] for x in t]


IV = {  # nome del time frame per ogni borsa
    'Bybit': {'M': 'M', 'W': 'W', 'D': 'D', '4h': '240', '1h': '60', '30m': '30', '5m': '5', '1m': '1'},
    'Bitget': {'M': '1Mutc', 'W': '1Wutc', 'D': '1Dutc', '4h': '4H', '1h': '1H', '30m': '30m', '5m': '5m', '1m': '1m'},
    'OKX': {'M': '1Mutc', 'W': '1Wutc', 'D': '1Dutc', '4h': '4H', '1h': '1H', '30m': '30m', '5m': '5m', '1m': '1m'},
    'MEXC': {'M': 'Month1', 'W': 'Week1', 'D': 'Day1', '4h': 'Hour4', '1h': 'Min60', '30m': 'Min30', '5m': 'Min5', '1m': 'Min1'}}
GRANDI = ('M', 'W', 'D')
PICCOLI = ('4h', '1h', '30m')


def c_bybit(b, tf):
    iv = IV['Bybit'][tf]; out = []; end = None
    for _ in range(4 if tf in GRANDI else 1):
        j = get(f'https://api.bybit.com/v5/market/kline?category=linear&symbol={b}USDT&interval={iv}&limit=1000' + (f'&end={end}' if end else ''))
        lst = j.get('result', {}).get('list', [])
        if not lst: break
        out += [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in lst]
        if len(lst) < 1000: break
        end = int(lst[-1][0]) - 1
    return out


def c_bitget(b, tf):
    g = IV['Bitget'][tf]; out = []; end = None
    for _ in range(8 if tf in GRANDI else 4):
        j = get(f'https://api.bitget.com/api/v2/mix/market/history-candles?symbol={b}USDT&productType=usdt-futures&granularity={g}&limit=200' + (f'&endTime={end}' if end else ''))
        lst = j.get('data') or []
        if not lst: break
        out += [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in lst]
        if len(lst) < 200: break
        end = min(int(r[0]) for r in lst) - 1
    try:   # history-candles non contiene la candela in formazione
        j = get(f'https://api.bitget.com/api/v2/mix/market/candles?symbol={b}USDT&productType=usdt-futures&granularity={g}&limit=5')
        out += [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in j.get('data') or []]
    except Exception:
        pass
    return out


def c_okx(b, tf):
    bar = IV['OKX'][tf]; out = []; after = None
    j = get(f'https://www.okx.com/api/v5/market/candles?instId={b}-USDT-SWAP&bar={bar}&limit=300')
    lst = j.get('data') or []
    out += [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in lst]
    if lst: after = min(int(r[0]) for r in lst)
    for k in range(12 if tf in GRANDI else 5):
        if not after: break
        j = get(f'https://www.okx.com/api/v5/market/history-candles?instId={b}-USDT-SWAP&bar={bar}&limit=100&after={after}')
        lst = j.get('data') or []
        if not lst: break
        out += [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in lst]
        after = min(int(r[0]) for r in lst)
        if len(lst) < 100: break
        time.sleep(0.12)
    return out


def c_mexc(b, tf):
    iv = IV['MEXC'][tf]
    j = get(f'https://contract.mexc.com/api/v1/contract/kline/{b}_USDT?interval={iv}')
    d = j.get('data') or {}
    return [(int(t), float(o), float(h), float(l), float(c)) for t, o, h, l, c in zip(d.get('time', []), d.get('open', []), d.get('high', []), d.get('low', []), d.get('close', []))]


FONTI = [('Bybit', uni_bybit, c_bybit), ('Bitget', uni_bitget, c_bitget), ('OKX', uni_okx, c_okx), ('MEXC', uni_mexc, c_mexc)]


def pulisci(c):
    """ordina, toglie i doppioni, scarta candele senza senso (dato sporco)"""
    d = {}
    for t, o, h, l, cl in c:
        if min(o, h, l, cl) <= 0 or h < max(o, cl) * 0.999999 or l > min(o, cl) * 1.000001: continue
        d[t] = (t, o, h, l, cl)
    return [d[t] for t in sorted(d)]


def universo_stabile(uni):
    """Le monete si scelgono sul volume MEDIANO degli ultimi 7 giorni (una foto ogni giro), non sul volume delle ultime 24 ore:
    cosi' una moneta non entra nella lista proprio quando ha appena fatto il megacandelone, ma gli alert ci sono gia' PRIMA del movimento.
    Fuori anche le monete che nelle ultime 24 ore si sono mosse piu' del 25%: il trigger e' gia' saltato."""
    f = QUI / 'stato' / 'volumi.json'
    try: storia = json.loads(f.read_text())
    except Exception: storia = {}
    ora = int(time.time())
    for b, v in VOL24.items(): storia.setdefault(b, []).append([ora, round(v)])
    storia = {b: [x for x in xs if x[0] >= ora - 7 * 86400] for b, xs in storia.items()}
    storia = {b: xs for b, xs in storia.items() if xs}
    (QUI / 'stato').mkdir(exist_ok=True); f.write_text(json.dumps(storia))
    def mediana(b):
        xs = sorted(x[1] for x in storia.get(b, []))
        return xs[len(xs) // 2] if xs else 0
    esplose = [b for b in uni if abs(CHG24.get(b, 0)) > float(IMP.get('salta_movimento_24h_pct', 25))]
    if esplose: log('saltate perche\' gia\' esplose nelle ultime 24h:', ', '.join(esplose[:20]))
    return sorted([b for b in uni if b not in esplose], key=lambda b: -mediana(b))


def scegli_fonte():
    for nome, uni, cand in FONTI:
        try:
            u = uni()
            test = pulisci(cand('BTC', 'D'))
            if len(u) > 5 and len(test) > 200:
                log(f'fonte dati: {nome} ({len(u)} monete, BTC daily {len(test)} candele)')
                return nome, u, cand
            log(f'{nome}: risposta incompleta')
        except Exception as e:
            log(f'{nome} non risponde: {str(e)[:120]}')
    raise SystemExit('nessuna borsa raggiungibile')


# =========================================================================== ANALISI
try:
    from zoneinfo import ZoneInfo
    ROMA = ZoneInfo('Europe/Rome')
except Exception:
    ROMA = dt.timezone(dt.timedelta(hours=1))


def gg(t, tf='D'):
    d = dt.datetime.fromtimestamp(t, ROMA)
    return d.strftime('%d/%m') if tf in GRANDI else d.strftime('%d/%m %H:%M')


def doppi(c, tf):
    """doppio minimo / doppio massimo ravvicinato (anche con la candela in formazione):
       due estremi quasi uguali, non attaccati, mai chiuso oltre -> il prossimo tocco e' il terzo tocco ravvicinato"""
    out = []; q = c[-12:] if tf in GRANDI else c[-15:]; n = len(q)
    if n < 4: return out
    tol = {'M': 0.006, 'W': 0.006, 'D': 0.0035}.get(tf, 0.0025)
    for lato in ('min', 'max'):
        ext = [r[3] if lato == 'min' else r[2] for r in q]
        trovato = None
        for j in range(n - 1, 1, -1):
            for i in range(j - 2, -1, -1):
                if abs(ext[i] / ext[j] - 1) <= tol:
                    P = (ext[i] + ext[j]) / 2
                    if lato == 'min': ok = all(r[4] >= P * (1 - tol) for r in q[i:])
                    else: ok = all(r[4] <= P * (1 + tol) for r in q[i:])
                    finte = [q[k] for k in range(i + 1, n) if (q[k][3] < P * (1 - tol) if lato == 'min' else q[k][2] > P * (1 + tol))]
                    if ok: trovato = (P, q[i][0], q[j][0], finte); break
            if trovato: break
        if trovato:
            P, ti, tj, finte = trovato
            nome = ('doppio minimo' if lato == 'min' else 'doppio massimo') + f' ravvicinato ({gg(ti, tf)} e {gg(tj, tf)})'
            if finte: nome += f', fintato il {", ".join(gg(f_[0], tf) for f_ in finte[:2])}'
            out.append(dict(prezzo=P, tipo=nome, forza=3.5 + (0.5 if finte else 0), tf=tf, nota='prossimo = terzo tocco ravvicinato'))
    return out


def leggi_tf(b, cand, tf):
    try:
        c = pulisci(cand(b, tf))
    except Exception:
        c = []
    if len(c) < (3 if tf in GRANDI else 30): return None
    m = A.mappa(c, tf)
    for l in doppi(c, tf):
        l['dist'] = (l['prezzo'] / m['x'] - 1) * 100; m['livelli'].append(l)
    m['candele'] = c
    return m


def analizza(b, cand):
    """1a passata: MENSILE, SETTIMANALE, DAILY -> livelli grandi e alert"""
    M = {}
    for tf in GRANDI:
        m = leggi_tf(b, cand, tf)
        if m: M[tf] = m
    if 'D' not in M or len(M['D']['candele']) < 15: return None
    soglia = float(IMP.get('salta_movimento_24h_pct', 25))
    for k, c_ in enumerate(M['D']['candele'][-5:][::-1]):     # candelone oltre il 25% ieri/oggi, o oltre il 40% negli ultimi 5 giorni:
        mov = (c_[4] / c_[1] - 1) * 100 if c_[1] > 0 else 0          # il trigger daily e' gia' stato rotto, la moneta e' "andata"
        if abs(mov) > (soglia if k < 2 else soglia * 1.6):
            log(f'{b}: candelone daily del {mov:+.0f}% {k} giorni fa, la salto'); return None
    m4 = leggi_tf(b, cand, '4h')
    MM = dict(M)
    if m4:   # i livelli 4H toccati piu' volte entrano tra i trigger possibili (Bull: "livello 4 ore")
        forti = [l for l in m4['livelli'] if (('tocc' in l['tipo'] or 'doppio' in l['tipo']) and l['forza'] >= 3)]
        MM['4h'] = dict(m4, livelli=forti)
    x = M['D']['x']; L = A.unisci(MM, x, raggio=25)
    chiave = {}
    for lato in (1, -1):
        cand_ = sorted([l for l in L if (l['prezzo'] - x) * lato > 0], key=lambda l: -l['punti']); sc = []
        for l in cand_:
            if all(abs(l['prezzo'] / s['prezzo'] - 1) > 0.01 for s in sc): sc.append(l)
            if len(sc) >= 2: break
        chiave['sopra' if lato > 0 else 'sotto'] = sorted(sc, key=lambda l: abs(l['dist']))
    r = dict(sym=b, prezzo=x, mappe=M, chiave=chiave, tutti=sorted(L, key=lambda l: l['prezzo']), m4=m4)
    r['interesse'], r['alert'] = interesse(r)
    return r


def interesse(r):
    """quanto e' 'caldo' il grafico: alert vicino su un livello forte + cose in corso"""
    best = None; bs = -99
    for lato in ('sopra', 'sotto'):
        for l in r['chiave'][lato][:1]:
            d = abs(l['dist'])
            s = l['punti'] + 2.5 * max(0, 3 - d) / 3 - (0.6 * (d - 6) if d > 6 else 0)
            if s > bs: bs, best = s, l
    if best is None: return -99, None
    D = r['mappe']['D']; st = D['stato']
    s = bs + 0.8 * len(D['conformazioni']) + 0.4 * len(st['target_preso'])
    if st['viagra'][0] != 'no' and st['viagra'][1] >= 3: s += 0.3
    if 'W' in r['mappe']: s += 0.4 * len(r['mappe']['W']['conformazioni'])
    return round(s, 2), best


def dettaglio(r, cand):
    """2a passata. Il trigger e' il primo livello FORTE dei TF grandi (anche lontano, come fa Bull: backtest su 147 alert);
       la conferma su 4H / 1H / 30M si guarda subito, e se non c'e' ancora la controlla la sentinella quando il prezzo arriva"""
    I = {}
    for tf in PICCOLI:
        m = r.get('m4') if tf == '4h' and r.get('m4') else leggi_tf(r['sym'], cand, tf)
        if m: I[tf] = m
    r['intra'] = I
    if '30m' in I: r['prezzo'] = I['30m']['x']          # prezzo piu' fresco
    x = r['prezzo']; r['trig'] = {}
    PESO = {'M': 1.3, 'W': 1.15, 'D': 1.0, '4h': 0.85}
    for lato, v in (('sopra', 1), ('sotto', -1)):
        cand_ = [l for l in r['tutti'] if (l['prezzo'] - x) * v > x * 0.002 and abs(l['prezzo'] / x - 1) <= IMP['distanza_max_trigger_pct'] / 100]
        cand_.sort(key=lambda l: abs(l['prezzo'] - x))
        forti = [l for l in cand_ if l['forza'] * PESO.get(l['tf'], 1) >= 3 or l['confluenze']]
        if IMP.get('solo_trigger_daily', True):            # il trigger nasce sul daily (o settimanale/mensile), non sul 4H
            forti = [l for l in forti if l['tf'] in ('M', 'W', 'D') or ha_daily(l)]
        if IMP.get('escludi_ieri', True):                  # il semplice massimo/minimo di ieri non basta come trigger daily
            forti = [l for l in forti if not ('ieri' in l['tipo'] and not l['confluenze'])]
        if forti and IMP.get('pulizia_minima', 6) > 0:     # "grafici puliti": il livello e il daily devono essere ordinati
            dc = r['mappe']['D']['candele']
            forti = [l for l in forti if pulizia(dc, l['prezzo'], v)[0] >= float(IMP.get('pulizia_minima', 6))]
        if not forti: r['trig'][lato] = dict(t=None, vicino=cand_[0] if cand_ else None, secondo=None); continue
        L = forti[0]
        try:                                               # fra i primi livelli forti, quello che assomiglia di piu' alle scelte di Bull
            import bull_stile as BS
            dch = [x for x in r['mappe']['D']['candele'] if x[0] < time.time() - 86400]
            vot = [(BS.somiglianza(dch, l['prezzo']), l) for l in forti[:4]]
            vot = [(sv, l) for sv, l in vot if sv is not None]
            if vot:
                sv, L = max(vot, key=lambda z: z[0])
                if sv < float(IMP.get('stile_minimo', 0)): r['trig'][lato] = dict(t=None, vicino=None, secondo=None); continue
        except Exception as e: log('stile', r['sym'], e)
        cf = conferme(L['prezzo'], I, escludi=L['tf'])
        ps = [L['prezzo']] + [c['prezzo'] for c in cf]
        t = dict(liv=L, conf=cf, confermato=bool(cf), zona=(min(ps), max(ps)))
        t['pulizia'], t['pulizia_txt'] = pulizia(r['mappe']['D']['candele'], L['prezzo'], v)
        try:
            import bull_stile as BS
            t['stile'] = BS.somiglianza([x for x in r['mappe']['D']['candele'] if x[0] < time.time() - 86400], L['prezzo'])
        except Exception: t['stile'] = None
        near = t['zona'][0] if v > 0 else t['zona'][1]; t['alert'] = near * (1 - v * 0.002)
        sec = next((l for l in forti[1:] if abs(l['prezzo'] / L['prezzo'] - 1) > 0.01), None)
        r['trig'][lato] = dict(t=t, vicino=None, secondo=sec)
    return r


def ha_daily(l):
    return l['tf'] == 'D' or any('[D]' in c for c in l['confluenze'])


def conferme(P, I, escludi=None):
    """per ogni TF stretto, il livello migliore che coincide con P (stessa zona): terzi tocchi, finte, doppi, EMA60/223"""
    out = []
    for tf in PICCOLI:
        m = I.get(tf)
        if tf == escludi: continue
        if not m: continue
        tol = min(0.006, max(0.0025, m['tol']))
        ok = [l for l in m['livelli'] if abs(l['prezzo'] / P - 1) <= tol
              and not l['tipo'].startswith(('EMA5 ', 'EMA10 '))]
        if ok: out.append(max(ok, key=lambda l: l['forza']))
    return out


def pulizia(dc, P, v):
    """PULIZIA DI CONFORMAZIONE sul daily (0-10), come dice Bull: un grafico pulito rispetta il livello e non fa avanti e indietro.
      - attraversamenti del livello in chiusura daily negli ultimi 60 giorni: -2,5 ciascuno dopo il primo
      - incroci della EMA10 daily negli ultimi 30 giorni (prezzo che sbanda): -0,6 ciascuno oltre 4
      - candele daily indecise (ombre piu' lunghe del corpo) nelle ultime 20: -0,15 ciascuna oltre 8"""
    c = [x for x in dc if x[0] < time.time() - 86400][-60:]            # solo daily chiuse
    if len(c) < 20: return 0.0, 'daily troppo corto'
    parte = [(x[4] - P) > 0 for x in c]
    oltre = sum(1 for a_, b_ in zip(parte, parte[1:]) if a_ != b_)        # quante volte le chiusure daily hanno attraversato il livello
    C = [x[4] for x in dc]; e = A.ema_tv(C, 10)
    lato = [(C[k] - e[k]) > 0 for k in range(len(C) - 30, len(C)) if e[k] is not None]
    incroci = sum(1 for a, b in zip(lato, lato[1:]) if a != b)
    indecise = sum(1 for x in c[-20:] if (x[2] - x[3]) > 0 and abs(x[4] - x[1]) < 0.35 * (x[2] - x[3]))
    p = 10 - 2.5 * max(0, oltre - 1) - 0.6 * max(0, incroci - 4) - 0.15 * max(0, indecise - 8)
    p = round(max(0.0, min(10.0, p)), 1)
    txt = (f"{p:.0f}/10 · livello {'mai attraversato' if oltre == 0 else ('attraversato 1 volta' if oltre == 1 else f'attraversato {oltre} volte')} in chiusura in 60 giorni"
           f" · {incroci} incroci EMA10 daily in 30 giorni")
    return p, txt


def interesse2(r):
    """classifica finale: trigger confermati, quante conferme, quanto e' vicino il prezzo"""
    s = r['interesse'] * 0.4; n = 0
    for lato in ('sopra', 'sotto'):
        t = r['trig'][lato]['t']
        if not t: continue
        n += 1; d = abs(t['alert'] / r['prezzo'] - 1) * 100
        s += 1.2 * len(t['conf']) + 2.0 * max(0, 4 - d) / 4 + (0.8 if ha_daily(t['liv']) else 0) + 0.8 * setup(r, lato)['punti'] + 0.3 * t.get('pulizia', 0) + 0.04 * (t.get('stile') or 0)
    return round(s, 2) if n else -99


# =========================================================================== TESTI ALLA BULL
NOME_TF = {'M': 'mensile', 'W': 'settimanale', 'D': 'daily', '4h': '4H', '1h': '1H', '30m': '30M'}
UNITA = {'M': 'mesi', 'W': 'settimane', 'D': 'giorni', '4h': 'candele 4H', '1h': 'candele 1H', '30m': 'candele 30M'}


def f(p):
    if p >= 1000: return f'{p:,.0f}'.replace(',', '.')
    if p >= 100: return f'{p:.2f}'.replace('.', ',')
    return f'{p:.4g}'.replace('.', ',')


def pc(v):
    return f'{v:+.1f}%'.replace('.', ',')


def h(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def nome(l):
    """nome breve del livello"""
    t = l['tipo']; tf = NOME_TF[l['tf']]
    if t.startswith('EMA'): return f"EMA{t.split()[0][3:]} {tf}"
    if 'doppio' in t:
        base = t.split(' ravvicinato')[0] + ' ' + tf
        return base + (' (fintato)' if 'fintato' in t else '')
    if 'tocchi' in t or 'terzo tocco' in t:
        n = 2 if t.startswith('terzo') else int(t.split()[0])
        s = f'{n} tocchi {tf}' if n > 2 else f'2 tocchi {tf} (prossimo = 3° tocco)'
        if 'fintato' in t: s += ', fintato ' + t.split('fintato ')[1].split(' ')[0] + 'x'
        if 'ravvicinati' in l.get('nota', ''): s += ', ravvicinati'
        return s
    if 'ATH' in t: return 'massimo storico (ATH)'
    if 'ATL' in t: return 'minimo storico (ATL)'
    return t.split(',')[0] + ('' if tf in t.lower() or 'ieri' in t or 'scors' in t else f' {tf}')


def perche(l):
    """la frase 'perche' l'alert e' li'' alla Bull"""
    t = l['tipo']
    if 'ieri' in t: return 'i massimi e minimi di ieri sono sempre trigger'
    if 'fintato' in t: return 'livello gia\' fintato: quando lo rompe davvero parte forte'
    if 'doppio' in t: return 'il prossimo tocco e\' il terzo tocco ravvicinato, il segnale piu\' forte'
    if 'terzo tocco' in t: return 'il prossimo tocco e\' il terzo tocco'
    if 'tocchi' in t: return 'livello toccato piu\' volte, il mercato lo rispetta'
    if 'ATH' in t or 'ATL' in t: return 'oltre c\'e\' prezzo vergine'
    if 'EMA223' in t or 'EMA60' in t: return 'EMA di peso: li\' il prezzo reagisce'
    if 'EMA10' in t: return 'la EMA10 e\' quella delle finte e dei BUD/BAD'
    if 'EMA5' in t: return 'EMA veloce: e\' il primo magnete'
    if 'BUD' in t or 'BAD' in t: return 'oltre c\'e\' la continuazione della struttura'
    return 'livello che il mercato guarda'


def stato(m):
    """una riga: posizione sulle EMA, viagra, EMA in testa, Shimano, target preso, conformazioni"""
    st = m['stato']; p = []
    if not m['ema']: return 'EMA non ancora calcolabili'
    if st['ema_in_testa'] is None: p.append('sopra tutte le EMA')
    elif st['ema_sotto'] is None: p.append('sotto tutte le EMA')
    v, nv = st['viagra']
    if v != 'no': p.append(f'viagra {"↑" if v == "su" else "↓"} {nv}')
    if st.get('shimano'): p.append('nello Shimano')
    if st['ema_in_testa'] and st['ema_in_testa'][2] < 15:
        k, pv, d = st['ema_in_testa']; p.append(f'in testa EMA{k} {pc(d)} ({f(pv)})')
    if st['ema_sotto'] and st['ema_sotto'][2] < 15:
        k, pv, d = st['ema_sotto']; p.append(f'sotto EMA{k} {pc(-d)} ({f(pv)})')
    if st['target_preso']: p.append('target preso ' + ', '.join(sorted(set(t.split()[0] for t in st['target_preso']))))
    for c_ in m['conformazioni']: p.append(c_)
    return ' · '.join(p)


def prossimo(r, p, verso):
    """il prossimo livello grande oltre p nel verso indicato (target)"""
    cand = [l for l in r['tutti'] if (l['prezzo'] - p) * verso > p * 0.008]
    cand.sort(key=lambda l: abs(l['prezzo'] - p))
    for l in cand[:6]:
        if l['punti'] > -2: return l
    return cand[0] if cand else None


def contro(r, verso):
    out = []
    for tf in ('W', 'D'):
        m = r['mappe'].get(tf)
        if not m: continue
        v, nv = m['stato']['viagra']
        if (v == 'giu' and verso > 0) or (v == 'su' and verso < 0): out.append(tf)
    return out


def alert_di(l, v):
    return l['prezzo'] * (1 - v * 0.002)      # un alert prima del livello, dal lato da cui arriva il prezzo


def blocco_lato(r, lato):
    v = 1 if lato == 'sopra' else -1; x = r['prezzo']
    T = r.get('trig', {}).get(lato) or {}
    t = T.get('t'); freccia = '▲ SOPRA' if v > 0 else '▼ SOTTO'
    if not t:
        o = [f"<b>{freccia}</b>: nessun livello forte dei TF grandi entro il 15%"]
        if T.get('vicino'):
            l = T['vicino']; o.append(h(f"da guardare (non confermato): {f(l['prezzo'])} {nome(l)}"))
        return o
    L = t['liv']; P = L['prezzo']; z0, z1 = t['zona']
    tfs = ' e '.join(NOME_TF[c['tf']] for c in t['conf'])
    stato_c = f"✅ confermato su {h(tfs)}" if t['conf'] else '⏳ da confermare sui TF stretti'
    o = [f"<b>{freccia}  {f(P)}</b>  ({pc((P / x - 1) * 100)})  {stato_c}"]
    conf = (' + ' + ', '.join(c.split(' [')[0] for c in L['confluenze'][:2])) if L['confluenze'] else ''
    o.append(h(f"Trigger: {nome(L)}{conf}"))
    o.append(h(f"Perche': {perche(L)}"))
    if t['conf']: o.append(h('Conferme: ' + ' · '.join(f"{nome(c)} {f(c['prezzo'])}" for c in t['conf'])))
    else: o.append(h("Conferme: ancora nessuna. Quando il prezzo arriva entro il 3% la sentinella controlla 4H/1H/30M: senza conferma niente entrata."))
    sec = T.get('secondo')
    if sec: o.append(h(f"Livello successivo: {f(sec['prezzo'])} {nome(sec)} ({pc((sec['prezzo'] / x - 1) * 100)})"))
    o.append(h(f"Zona {f(z0)} – {f(z1)}   🔔 ALERT {f(t['alert'])}"))
    S = setup(r, lato)
    stelle = {'ALTA': '★★★', 'MEDIA': '★★', 'BASSA': '★'}[S['validita']]
    o.append(f"<b>Setup:</b> {h(S['nome'])} · validita' {stelle} {S['validita']}")
    if S['fav']: o.append(h(f"Favorita: la {S['fav'].upper()}"))
    for p_ in S['pro']: o.append(h(f"  + {p_}"))
    for p_ in S['rischi']: o.append(h(f"  − {p_}"))
    lim_lo, lim_hi = (z0, z1) if v > 0 else (z1, z0)   # lim_lo = bordo da cui arriva il prezzo, lim_hi = bordo opposto
    # finta
    opp = r['trig']['sotto' if v > 0 else 'sopra']['t']
    t2 = opp['liv'] if opp else prossimo(r, x, -v)
    tg2 = f", target {f(t2['prezzo'])} {nome(t2)} ({pc((t2['prezzo'] / lim_lo - 1) * 100)})" if t2 else ''
    o.append('<b>Entrata quando suona</b> (TF di entrata 5M, 1M per anticipare):')
    o.append(h(f" • FINTA: buca la zona e la 30M richiude {'sotto' if v > 0 else 'sopra'} {f(lim_lo)} → {'SHORT' if v > 0 else 'LONG'} "
               f"sul 3° tocco 1M o sulla chiusura 5M che rientra. Stop 1 tick oltre {f(lim_hi)} (se ci torna oltre non era finta){tg2}"))
    # rottura
    t1 = prossimo(r, lim_hi, v); stop = lim_lo * (1 - v * 0.002); entra = lim_hi * (1 + v * 0.001)
    rk = abs(entra - stop) / entra * 100
    if t1:
        rw = abs(t1['prezzo'] - entra) / entra * 100
        tg1 = f", target {f(t1['prezzo'])} {nome(t1)} ({pc(v * rw)}), R/R {str(round(rw / rk, 1)).replace('.', ',')}"
    else:
        tg1 = ', target libero (prezzo vergine)'
    o.append(h(f" • ROTTURA: candela di forza 1M e chiusura 5M {'sopra' if v > 0 else 'sotto'} {f(lim_hi)} → {'LONG' if v > 0 else 'SHORT'}. "
               f"Stop {f(stop)} ({pc(-v * rk)}){tg1}. Se e' gia' scappato oltre l'1,5%: niente FOMO, aspetta il retest"))
    if S['nome'].startswith('T2'):
        o.append(h(f"   T2: entra sulla prima chiusura 1M sopra {f(lim_hi * 1.001)}, stop su chiusura 1M sotto {f(lim_hi * 0.998)}; "
                   f"gestione a scalini: sopra EMA223 1M esci se richiude sotto, da +1% esci sotto EMA60 1M, da +2,5% comanda EMA10 1M"))
    o.append(h(f" • Se la finta salta (5M richiude oltre {f(lim_hi)}): inverti, {'LONG' if v > 0 else 'SHORT'} sulla rottura"))
    cc = contro(r, v)
    if cc: o.append(h(f"⚠️ {'long' if v > 0 else 'short'} con il viagra {' e '.join(cc)} contro: mezza size"))
    return o


def setup(r, lato):
    """morfologia dei setup buoni studiati insieme (tecniche_confermate): riconosce T1/T2, terzo tocco ravvicinato,
       rischi (viagra, target gia' preso) e da' una VALIDITA' incrociando tutti i TF"""
    t = r['trig'][lato]['t']
    if not t: return None
    v = 1 if lato == 'sopra' else -1; z0, z1 = t['zona']
    D = r['mappe']['D']; e = D['ema']; C = [x[4] for x in D['candele']]; Lw = [x[3] for x in D['candele']]; Hh = [x[2] for x in D['candele']]
    st = D['stato']; pro = []; ris = []; fav = None; nome_s = None; punti = 1.0
    vicino_a = lambda p: z0 * 0.994 <= p <= z1 * 1.006
    ema_z = [k for k in (10, 60, 223) if k in e and vicino_a(e[k])]
    # T2: rottura del terzo tocco sull'EMA60 daily (long)
    if v > 0 and 60 in ema_z and len(C) > 6 and 10 in e:
        salita = min(Lw[-6:-1]) <= e[60] * 0.85; ieri_sotto = C[-2] < e[60]; e10_sotto = e[10] < e[60]
        if salita and ieri_sotto and e10_sotto:
            nome_s = 'T2 - rottura del 3° tocco sull\'EMA60 daily'; fav = 'rottura'; punti += 1.5
            pro.append('T2: salita forte (minimo ultimi 5 gg 15% sotto la EMA60), ieri chiuso sotto, EMA10 daily sotto')
    # T1: target EMA daily colpito + finta 30M (short). Backtest sui 39 casi coincidenti con Bull: con la EMA10 daily solo
    # "in zona" Bull voleva la rottura in 4 casi su 5 -> T1 solo se il trigger E' una EMA daily o se in zona c'e' la EMA60 daily
    e_trig = t['liv']['tipo'].startswith('EMA') and t['liv']['tf'] == 'D'
    if not nome_s and (60 in ema_z or e_trig):
        k = 60 if 60 in ema_z else int(t['liv']['tipo'].split()[0][3:])
        if v > 0:
            nome_s = f'T1 - target EMA{k} daily + finta 30M'; fav = 'finta'
            punti += 1.5 if k == 60 else 0.8
            pro.append(f'T1 sulla EMA{k} daily' + (' (confermata)' if k == 60 else ' (da confermare)'))
        else:
            nome_s = f'T1 speculare - EMA{k} daily come supporto'; fav = 'finta'; punti += 0.5
            pro.append(f'EMA{k} daily sotto come supporto (T1 al contrario: non ancora provato)')
    elif not nome_s and ema_z:
        pro.append(f'in zona anche la EMA{ema_z[0]} daily')
    # terzo tocco ravvicinato sui TF stretti (6-15 candele = piu' potente)
    if any('ravvicinat' in c['tipo'] or 'ravvicinat' in c.get('nota', '') for c in t['conf']):
        punti += 1; pro.append('terzo tocco ravvicinato sui TF stretti (il piu\' potente)')
    if len(t['conf']) >= 2:
        punti += 0.5 * (len(t['conf']) - 1); pro.append(f'conferma su {len(t["conf"])} TF stretti')
    if any('fintato' in c['tipo'] or 'fintato' in t['liv']['tipo'] for c in t['conf']): pro.append('livello gia\' fintato')
    # rischi del verso della continuazione (rottura) e del rimbalzo (finta)
    vg, nv = st['viagra']
    if vg == ('su' if v > 0 else 'giu') and nv >= 3:
        ris.append(f'{"long" if v > 0 else "short"} in rottura: daily gia\' in viagra da {nv} candele, entra a mezza size')
        punti -= 0.5
    preso = [x for x in st['target_preso'] if x.endswith('sopra' if v > 0 else 'sotto')]
    if preso:
        ris.append(f'{"long" if v > 0 else "short"} in rottura: target gia\' preso ({", ".join(x.split()[0] for x in preso)}), entra a mezza size')
        punti -= 0.5
    if fav is None: fav = 'rottura'          # backtest sugli alert di Bull: in 57 casi su 65 Bull lavora la rottura del livello
    cc = contro(r, v if fav != 'finta' else -v)
    if cc: ris.append(f'viagra {" e ".join(cc)} contro il verso favorito: mezza size'); punti -= 0.5
    val = 'ALTA' if punti >= 3 else ('MEDIA' if punti >= 2 else 'BASSA')
    return dict(nome=nome_s or 'nessun setup codificato (T1/T2)', fav=fav, pro=pro, rischi=ris, validita=val, punti=round(punti, 2))


def piano(r, lato):
    """i numeri del piano, uguali a quelli della scheda, per la sentinella"""
    v = 1 if lato == 'sopra' else -1; x = r['prezzo']; t = r['trig'][lato]['t']
    if not t: return None
    z0, z1 = t['zona']; lim_lo, lim_hi = (z0, z1) if v > 0 else (z1, z0)
    opp = r['trig']['sotto' if v > 0 else 'sopra']['t']
    t2 = opp['liv'] if opp else prossimo(r, x, -v); t1 = prossimo(r, lim_hi, v)
    return dict(confermato=bool(t['conf']), tf=t['liv']['tf'], v=v, zona=[z0, z1], bordo_vicino=lim_lo, bordo_lontano=lim_hi, alert=t['alert'], livello=t['liv']['prezzo'],
                nome=nome(t['liv']), conferme=[f"{nome(c)} {f(c['prezzo'])}" for c in t['conf']],
                target_finta=t2['prezzo'] if t2 else None, nome_target_finta=nome(t2) if t2 else '',
                target_rottura=t1['prezzo'] if t1 else None, nome_target_rottura=nome(t1) if t1 else 'prezzo vergine',
                stop_rottura=lim_lo * (1 - v * 0.002), stop_finta=lim_hi * (1 + v * 0.0005), mezza_rottura=bool(contro(r, v)), mezza_finta=bool(contro(r, -v)),
                setup=setup(r, lato), pulizia=t.get('pulizia'), pulizia_txt=t.get('pulizia_txt', ''), stile=t.get('stile'))


def scheda(r):
    x = r['prezzo']
    o = [f"<b>#{r['rank']}  {h(r['sym'])}  ·  {f(x)}</b>", '', '<b>TF GRANDI</b>']
    for tf in GRANDI:
        if tf in r['mappe']: o.append(h(f"{tf:<3} {stato(r['mappe'][tf])}"))
    if r.get('intra'):
        o += ['', '<b>TF STRETTI</b>']
        for tf in PICCOLI:
            if tf in r['intra']: o.append(h(f"{tf:<3} {stato(r['intra'][tf])}"))
    for lato in ('sopra', 'sotto'):
        o += [''] + blocco_lato(r, lato)
    o += ['', '<i>Gestione: BE a +1% · oltre +2,5% comanda la EMA10 30M · stop oltre 2% = size ridotta, oltre 5% = salta</i>']
    return '\n'.join(o)


def didascalia(r):
    o = [f"#{r['rank']} {r['sym']} · {f(r['prezzo'])}"]
    for lato, fr in (('sopra', '▲'), ('sotto', '▼')):
        t = r['trig'][lato]['t']
        if t: o.append(f"{fr} alert {f(t['alert'])} · {nome(t['liv'])} · " + (f"{len(t['conf'])} conferme ({', '.join(NOME_TF[c['tf']] for c in t['conf'])})" if t['conf'] else 'da confermare'))
    return '\n'.join(o)[:1024]


# =========================================================================== GRAFICI
COL = {5: '#ff3b30', 10: '#ffd60a', 60: '#2f80ff', 223: '#b45cff'}
BG, FG, GR = '#131722', '#d1d4dc', '#2a2e39'


def corto(l):
    t = l['tipo']; tf = NOME_TF[l['tf']]
    if t.startswith('EMA'): return f"EMA{t.split()[0][3:]} {tf}"
    if 'doppio' in t: return ('doppio min ' if 'minimo' in t else 'doppio max ') + tf
    if 'tocchi' in t or 'terzo tocco' in t:
        n = 2 if t.startswith('terzo') else int(t.split()[0])
        return (f'{n} tocchi {tf}' if n > 2 else f'3° tocco {tf}') + (' fintato' if 'fintato' in t else '')
    return nome(l)


def pannello(ax, c, N, titolo, livelli, tf, zoom=None):
    from matplotlib.patches import Rectangle
    C = [z[4] for z in c]; E = {k: A.ema_tv(C, k) for k in A.EMAS}
    q = c[-N:]; o = len(c) - len(q)
    ax.set_facecolor(BG)
    for i, (t, op, hi, lo, cl) in enumerate(q):
        col = '#26a69a' if cl >= op else '#ef5350'
        ax.plot([i, i], [lo, hi], color=col, lw=0.7, zorder=2)
        ax.add_patch(Rectangle((i - 0.35, min(op, cl)), 0.7, max(abs(cl - op), (hi - lo) * 0.004 + 1e-12), color=col, zorder=3))
    for k in A.EMAS:
        ys = E[k][o:]
        if any(v is not None for v in ys):
            ax.plot([i for i, v in enumerate(ys) if v is not None], [v for v in ys if v is not None], color=COL[k], lw=1.2, label=f'EMA{k}', zorder=4)
    ymin = min(z[3] for z in q); ymax = max(z[2] for z in q)
    if zoom: ymin, ymax = zoom
    livelli = sorted([l for l in livelli if ymin * 0.97 <= l[0] <= ymax * 1.03]) if zoom else sorted(livelli)
    for p, *_ in livelli: ymin = min(ymin, p); ymax = max(ymax, p)
    span = (ymax - ymin) or 1; pad = span * 0.06
    # etichette senza sovrapposizioni: due colonne (alert a destra, livelli a sinistra), spostate solo quanto basta
    gap = span * 0.032
    def posiziona(gruppo):
        ys = []
        for p in gruppo:
            ys.append(p if not ys else max(p, ys[-1] + gap))
        sh = max(0, ys[-1] - (ymax + pad * 0.6)) if ys else 0
        return [y - sh for y in ys]
    for chi in ('alert', 'altro'):
        g = [l for l in livelli if ('alert' in l[2]) == (chi == 'alert')]
        for (p, testo, stile), y in zip(g, posiziona([l[0] for l in g])):
            col, ls, lw = {'grande': ('#9aa0a6', '-', 1.0), 'det': ('#ff9f43', '-', 0.9), 'alert': ('#00e676', '--', 1.6), 'alert2': ('#00e676', ':', 1.4)}[stile]
            ax.axhline(p, color=col, lw=lw, ls=ls, zorder=5 if 'alert' in stile else 1)
            x0 = len(q) * (0.58 if chi == 'alert' else 0.01)
            ax.text(x0, y, f' {testo} ', color=col, fontsize=9 if chi == 'alert' else 8, fontweight='bold' if chi == 'alert' else 'normal', va='center', zorder=7,
                    bbox=dict(facecolor=BG, edgecolor=col if chi == 'alert' else 'none', alpha=0.9, pad=1.2))
    ax.set_ylim(ymin - pad, ymax + pad); ax.set_xlim(-1, len(q) + 1)
    passo = max(1, len(q) // 5); ticks = list(range(0, len(q), passo))
    ax.set_xticks(ticks); ax.set_xticklabels([gg(q[i][0], tf) for i in ticks])
    ax.tick_params(colors=FG, labelsize=7); [s_.set_color(GR) for s_ in ax.spines.values()]
    ax.yaxis.tick_right(); ax.grid(color=GR, lw=0.5)
    ax.set_title(titolo, color=FG, fontsize=12, loc='left')
    ax.legend(loc='upper left', fontsize=7, facecolor=BG, edgecolor=GR, labelcolor=FG, ncol=4)


def grafico(r, path):
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    x = r['prezzo']; liv_d = []; liv_s = []; zone = []
    for lato, v in (('sopra', 1), ('sotto', -1)):
        t = r['trig'][lato]['t']
        if not t: continue
        L = t['liv']
        liv_d.append((L['prezzo'], f"{corto(L)}  {f(L['prezzo'])}", 'grande'))
        liv_d.append((t['alert'], f"ALERT {f(t['alert'])}", 'alert'))
        liv_s.append((t['alert'], f"ALERT {f(t['alert'])}", 'alert'))
        liv_s.append((L['prezzo'], f"{corto(L)}  {f(L['prezzo'])}", 'grande'))
        for c in t['conf']: liv_s.append((c['prezzo'], f"{corto(c)}  {f(c['prezzo'])}", 'det'))
        zone.append(t['zona'])
    i1 = r.get('intra', {}).get('1h')
    if i1:
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 13), dpi=110, gridspec_kw=dict(height_ratios=[1, 1.2]))
    else:
        fig, a1 = plt.subplots(figsize=(9, 9), dpi=110); a2 = None
    fig.patch.set_facecolor(BG)
    pannello(a1, r['mappe']['D']['candele'], 60, f"#{r['rank']}  {r['sym']}USDT · DAILY · {f(x)}  (trigger)", liv_d, 'D')
    for z in zone: a1.axhspan(z[0], z[1], color='#00e676', alpha=0.10, zorder=0)
    if a2 is not None:
        q = i1['candele'][-72:]
        ps = [z[3] for z in q] + [z[2] for z in q] + [p for p, *_ in liv_s]
        lo = max(min(ps), x * 0.88); hi = min(max(ps), x * 1.12)
        pannello(a2, i1['candele'], 72, "CONFERME SUI TF STRETTI (1H · arancio = 4H/1H/30M)", liv_s, '1h', zoom=(lo, hi))
        for z in zone: a2.axhspan(z[0], z[1], color='#00e676', alpha=0.12, zorder=0)
    fig.tight_layout(); fig.savefig(path, facecolor=BG); plt.close(fig)


# =========================================================================== TELEGRAM
def tg(metodo, campi=None, files=None):
    tok = os.environ['TELEGRAM_TOKEN'].strip()
    url = f'https://api.telegram.org/bot{tok}/{metodo}'
    if files:
        b = uuid.uuid4().hex; body = b''
        for k, v in (campi or {}).items():
            body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, (nome, dati) in files.items():
            body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{nome}"\r\nContent-Type: image/png\r\n\r\n'.encode() + dati + b'\r\n'
        body += f'--{b}--\r\n'.encode()
        req = urllib.request.Request(url, data=body, headers={'Content-Type': f'multipart/form-data; boundary={b}'})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(campi or {}).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def chat_id():
    if os.environ.get('TELEGRAM_CHAT_ID', '').strip(): return os.environ['TELEGRAM_CHAT_ID'].strip()
    fp = QUI / 'chat_id.txt'
    if fp.exists() and fp.read_text().strip(): return fp.read_text().strip()
    j = tg('getUpdates')
    ids = [u.get('message', u.get('my_chat_member', {})).get('chat', {}).get('id') for u in j.get('result', [])]
    ids = [i for i in ids if i]
    if not ids: raise SystemExit('Scrivi un messaggio al tuo bot su Telegram e rilancia: non so ancora a chi scrivere.')
    fp.write_text(str(ids[-1])); log('chat id salvato in chat_id.txt')
    return str(ids[-1])


def manda(top, grafici, testata):
    cid = chat_id()
    tg('sendMessage', {'chat_id': cid, 'text': testata, 'parse_mode': 'HTML'})
    coppie = list(zip(top, grafici))
    for a in range(0, len(coppie), 10):                     # Telegram: album da 2 a 10 foto
        gruppo = coppie[a:a + 10]
        if len(gruppo) == 1:
            r, p = gruppo[0]; tg('sendPhoto', {'chat_id': cid, 'caption': didascalia(r)}, {'photo': (Path(p).name, Path(p).read_bytes())}); continue
        media = []; files = {}
        for i, (r, p) in enumerate(gruppo):
            k = f'g{i}'; files[k] = (Path(p).name, Path(p).read_bytes())
            media.append({'type': 'photo', 'media': f'attach://{k}', 'caption': didascalia(r)})
        tg('sendMediaGroup', {'chat_id': cid, 'media': json.dumps(media)}, files)
    for r in top:
        tg('sendMessage', {'chat_id': cid, 'text': scheda(r)[:4096], 'parse_mode': 'HTML'})
        time.sleep(0.5)


def classifica(top, fonte, n_lette):
    ora = dt.datetime.now(ROMA).strftime('%d/%m/%Y %H:%M')
    o = [f'📊 <b>MyBullBot</b> · {ora}', f'Le 9 con il trigger dei TF grandi piu\' interessante, su {n_lette} monete (dati {fonte})', '']
    for r in top:
        x = r['prezzo']; p = []
        for lato, fr in (('sopra', '▲'), ('sotto', '▼')):
            t = r['trig'][lato]['t']
            if t: p.append(f"{fr}{f(t['alert'])} ({pc((t['alert'] / x - 1) * 100)}, {len(t['conf'])}✅ {'★' * {'ALTA': 3, 'MEDIA': 2, 'BASSA': 1}[setup(r, lato)['validita']]})")
        o.append(h(f"{r['rank']}. {r['sym']}  {f(x)}   " + '  '.join(p)))
    o += ['', '✅ = su quanti TF stretti (4H/1H/30M) il livello trova gia\' conferma (0 = la controlla la sentinella quando il prezzo arriva) · ★ = validita\' del setup.']
    return '\n'.join(o)


# =========================================================================== GIRO COMPLETO
def main():
    invia = '--no-send' not in sys.argv and bool(os.environ.get('TELEGRAM_TOKEN', '').strip())
    if not invia: log('TELEGRAM_TOKEN mancante: faccio l\'analisi senza inviare (risultati in out/)')
    N = int(os.environ.get('BULLBOT_N') or IMP['monete'])
    OUT.mkdir(exist_ok=True)
    fonte, uni, cand = scegli_fonte()
    uni = universo_stabile(uni)
    monete = [b for b in uni if b not in STABILI and b.isascii() and b not in set(x.upper() for x in IMP['escludi'])][:N]
    (QUI / 'stato').mkdir(exist_ok=True)
    pulite = [b for b in uni if b not in STABILI and b.isascii() and b not in set(x.upper() for x in IMP['escludi'])]
    # le tecniche girano sulle prime 150 monete per volume (gli short controllano anche il volume di ieri >= 5M)
    tecn = pulite[max(0, int(IMP['tecniche_da']) - 1):int(IMP['tecniche_a'])]
    json.dump(dict(ora=int(time.time()), fonte=fonte, monete=monete, monete_tecniche=tecn), open(QUI / 'stato' / 'universo.json', 'w'))
    log(f'1a passata (M/W/D) su {len(monete)} monete')
    ris = []

    def uno(b):
        try: return analizza(b, cand)
        except Exception as e:
            log(f'{b}: errore {str(e)[:80]}'); return None
    with ThreadPoolExecutor(max_workers=5) as ex:
        for r in ex.map(uno, monete):
            if r and r['alert']: ris.append(r)
    ris.sort(key=lambda r: -r['interesse'])
    pre = ris[:int(IMP['seconda_passata'])]
    log('2a passata (4H/1H/30M) su: ' + ', '.join(r['sym'] for r in pre))

    def due(r):
        try:
            dettaglio(r, cand); r['interesse2'] = interesse2(r)
        except Exception as e:
            log(f"{r['sym']}: dettaglio non riuscito {str(e)[:80]}"); r['interesse2'] = -99
        return r
    with ThreadPoolExecutor(max_workers=3) as ex:
        pre = list(ex.map(due, pre))
    # livelli trigger dei TF grandi per il catalogo tecniche (contesto "vicino a un livello grande / fintato")
    liv = {}
    for r in pre:
        for lato in ('sopra', 'sotto'):
            t_ = r.get('trig', {}).get(lato, {}).get('t')
            if t_: liv.setdefault(r['sym'], []).append(dict(livello=t_['liv']['prezzo'], lato=lato, fintato='fintato' in t_['liv']['tipo'], tipo=t_['liv']['tipo']))
    json.dump(dict(ora=int(time.time()), livelli=liv), open(QUI / 'stato' / 'livelli.json', 'w'))
    ORD = ['BASSA', 'MEDIA', 'ALTA']; vmin = ORD.index(str(IMP['validita_minima']).upper()) if str(IMP['validita_minima']).upper() in ORD else 0
    def val_max(r):
        v = [ORD.index(setup(r, k)['validita']) for k in ('sopra', 'sotto') if r['trig'][k]['t']]
        return max(v) if v else -1
    top = sorted([r for r in pre if r['interesse2'] > -99 and val_max(r) >= vmin], key=lambda r: -r['interesse2'])[:int(IMP['classifica'])]
    if not top: log('nessuna moneta supera la validita\' minima'); return
    for i, r in enumerate(top, 1): r['rank'] = i
    grafici = []
    if IMP.get('classifica_telegram'):                       # i grafici della classifica servono solo se si manda su Telegram
        for r in top:
            p = OUT / f"{r['rank']}_{r['sym']}.png"; grafico(r, p); grafici.append(str(p))
    testata = classifica(top, fonte, len(ris))
    rep = '\n\n'.join([testata] + [scheda(r) for r in top])
    (OUT / 'report.html.txt').write_text(rep, encoding='utf-8')
    stato = dict(ora=int(time.time()), fonte=fonte,
                 trigger=[dict(sym=r['sym'], rank=r['rank'], prezzo=r['prezzo'], piani={k: piano(r, k) for k in ('sopra', 'sotto')}) for r in top])
    (QUI / 'stato').mkdir(exist_ok=True)
    json.dump(stato, open(QUI / 'stato' / 'trigger.json', 'w'), indent=1)
    print(rep)
    if invia and IMP.get('classifica_telegram'):          # serve solo per i livelli interni: su Telegram solo se richiesta
        manda(top, grafici, testata); log('inviato su Telegram')


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') and not os.environ.get('BULLBOT_FORZA'):
        print('analisi zone spenta: operano solo le tecniche di Bull (motore.py)')
    else:
        main()
