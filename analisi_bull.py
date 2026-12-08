# -*- coding: utf-8 -*-
r"""
analisi_bull.py  -  LETTURA DEI TIME FRAME GRANDI COME BULL (mensile, settimanale, daily)  -  solo Python standard

Scarica le candele dei futures USDT di Bybit (se Bybit non risponde usa Bitget), calcola le EMA 5/10/60/223
come TradingView e per ogni moneta scrive:
  - lo STATO di mensile, settimanale e daily: viagra, Shimano, incrocio, EMA in testa / sotto e spazio, target gia' preso
  - i LIVELLI TRIGGER sopra e sotto il prezzo, come li cerca Bull: massimo/minimo di ieri, terzi tocchi e livelli
    toccati piu' volte (la finta conta come tocco), livelli fintati, ICO (prima candela, anche vergine), ATH/ATL,
    EMA che coincidono con un livello, BUD/BAD
  - dove mettere l'ALERT (un po' prima del livello, nel verso da cui arriva il prezzo) e i due scenari:
    rottura (terzo tocco) oppure finta (rientra) -> verso del trade
Uso (dalla cartella C:\ScalpingTool):
  .\venv\Scripts\python.exe analisi_bull.py BTC ETH SOL         <- monete scelte
  .\venv\Scripts\python.exe analisi_bull.py --scan 60           <- le 60 monete con piu' volume: quelle vicine a un trigger
Il risultato viene scritto a schermo e salvato in output\analisi_bull_AAAAMMGG_HHMM.txt (e .json per Claude).
"""
import json, sys, time, math, urllib.request, datetime, os
from pathlib import Path

QUI = Path(__file__).resolve().parent
EMAS = (5, 10, 60, 223)
NOMI = {'M': 'MENSILE', 'W': 'SETTIMANALE', 'D': 'DAILY', '4h': '4H', '1h': '1H', '30m': '30M'}
GRANDI = ('M', 'W', 'D')


# ------------------------------------------------------------------ dati
def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'ScalpingTool/1.0'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def candele_bybit(sym, tf):
    iv = {'D': 'D', 'W': 'W', 'M': 'M'}[tf]
    out = []; end = None
    for _ in range(4):                                  # fino a 4000 candele (daily dal listing)
        u = f'https://api.bybit.com/v5/market/kline?category=linear&symbol={sym}&interval={iv}&limit=1000' + (f'&end={end}' if end else '')
        j = get(u)
        lst = j.get('result', {}).get('list', [])
        if not lst: break
        for r in lst: out.append((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])))
        if len(lst) < 1000: break
        end = int(lst[-1][0]) - 1
    out = sorted(set(out))
    return out


def candele_bitget(sym, tf):
    g = {'D': '1D', 'W': '1W', 'M': '1M'}[tf]
    j = get(f'https://api.bitget.com/api/v2/mix/market/history-candles?symbol={sym}&productType=usdt-futures&granularity={g}&limit=200')
    return sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in j.get('data', []))


def candele(sym, tf):
    try:
        c = candele_bybit(sym, tf)
        if c: return c, 'Bybit'
    except Exception:
        pass
    return candele_bitget(sym, tf), 'Bitget'


def piu_scambiate(n):
    j = get('https://api.bybit.com/v5/market/tickers?category=linear')
    t = [x for x in j['result']['list'] if x['symbol'].endswith('USDT')]
    t.sort(key=lambda x: -float(x.get('turnover24h', 0)))
    return [x['symbol'] for x in t[:n]]


# ------------------------------------------------------------------ indicatori
def ema_tv(v, n):
    """EMA come TradingView: parte dalla media semplice delle prime n candele"""
    out = [None] * len(v)
    if len(v) < n: return out
    a = 2 / (n + 1); out[n - 1] = sum(v[:n]) / n
    for i in range(n, len(v)): out[i] = a * v[i] + (1 - a) * out[i - 1]
    return out


def atr_pct(c, n=14):
    tr = [(h - l) / cl * 100 for _, o, h, l, cl in c[-n:] if cl > 0]
    return sum(tr) / len(tr) if tr else 3.0


# ------------------------------------------------------------------ mappa di un time frame
def mappa(c, tf):
    """c: candele (t, o, h, l, c) con l'ultima IN FORMAZIONE (come sul grafico dal vivo)"""
    n = len(c); C = [x[4] for x in c]; O = [x[1] for x in c]; H = [x[2] for x in c]; L = [x[3] for x in c]
    x = C[-1]
    E = {k: ema_tv(C, k) for k in EMAS}
    e = {k: E[k][-1] for k in EMAS if E[k][-1] is not None}
    st = {}
    su = 0
    for i in range(n - 1, max(-1, n - 40), -1):
        if E[5][i] is not None and C[i] > E[5][i]: su += 1
        else: break
    giu = 0
    for i in range(n - 1, max(-1, n - 40), -1):
        if E[5][i] is not None and C[i] < E[5][i]: giu += 1
        else: break
    st['viagra'] = ('su', su) if su >= 3 else (('giu', giu) if giu >= 3 else ('no', max(su, giu)))
    if 60 in e and 223 in e:
        lo, hi = sorted([e[60], e[223]]); st['shimano'] = lo <= x <= hi
        st['incrocio'] = 'ribassista (60 sotto 223)' if e[60] < e[223] else 'rialzista (60 sopra 223)'
    sopra = sorted([(v, k) for k, v in e.items() if v > x]); sotto = sorted([(v, k) for k, v in e.items() if v < x], reverse=True)
    st['ema_in_testa'] = (sopra[0][1], sopra[0][0], (sopra[0][0] / x - 1) * 100) if sopra else None
    st['ema_sotto'] = (sotto[0][1], sotto[0][0], (1 - sotto[0][0] / x) * 100) if sotto else None
    tp = set()
    for j in (n - 2, n - 1):
        if j < 1: continue
        for k in EMAS:
            v = E[k][j]
            if v is None: continue
            if C[j - 1] < v <= H[j]: tp.add(f'EMA{k} sopra')
            if C[j - 1] > v >= L[j]: tp.add(f'EMA{k} sotto')
    st['target_preso'] = sorted(tp)
    # ---------------- livelli
    lv = []
    def add(p, tipo, forza, nota=''):
        if p and p > 0: lv.append(dict(prezzo=p, tipo=tipo, forza=forza, tf=tf, nota=nota, dist=(p / x - 1) * 100))
    for k, v in e.items(): add(v, f'EMA{k} {NOMI[tf].lower()}', {5: 0.5, 10: 1.5, 60: 2.5, 223: 2.5}[k])
    nome_prec = {'D': 'di ieri', 'W': 'della settimana scorsa', 'M': 'del mese scorso'}.get(tf)
    if n >= 2 and nome_prec:
        add(H[-2], f'massimo {nome_prec}', 3 if tf == 'D' else 2); add(L[-2], f'minimo {nome_prec}', 3 if tf == 'D' else 2)
    chiuse = c[:-1]
    if chiuse and tf in GRANDI:
        ath = max(h for _, _, h, _, _ in chiuse); atl = min(l for _, _, _, l, _ in chiuse)
        if ath > x: add(ath, 'massimo storico (ATH)', 3)          # se gia' superato non e' piu' un livello
        if atl < x: add(atl, 'minimo storico (ATL)', 3)
        if tf == 'D':
            p0 = c[0]
            verg_su = all(h <= p0[2] for _, _, h, _, _ in chiuse[1:]); verg_giu = all(l >= p0[3] for _, _, _, l, _ in chiuse[1:])
            add(p0[2], 'massimo prima candela (ICO)' + (' VERGINE' if verg_su else ''), 3 if verg_su else 1.5)
            add(p0[3], 'minimo prima candela (ICO)' + (' VERGINE' if verg_giu else ''), 3 if verg_giu else 1.5)
    # tocchi: massimi, minimi e corpi delle ultime 120 candele chiuse; tolleranza = 1/4 della escursione media della candela
    q = chiuse[-120:]; m = len(q)
    tol = max(0.003, min(0.03, atr_pct(q) / 100 / 4)) if q else 0.01
    punti = sorted([(r[2], i) for i, r in enumerate(q)] + [(r[3], i) for i, r in enumerate(q)] + [(max(r[1], r[4]), i) for i, r in enumerate(q)] + [(min(r[1], r[4]), i) for i, r in enumerate(q)])
    trovati = []; i = 0
    while i < len(punti):
        j = i
        while j + 1 < len(punti) and punti[j + 1][0] <= punti[i][0] * (1 + tol): j += 1
        P = sorted(p for p, _ in punti[i:j + 1])[(j - i) // 2]
        tocc = sorted(set(k for k, r in enumerate(q) if min(abs(r[2] / P - 1), abs(r[3] / P - 1), abs(max(r[1], r[4]) / P - 1), abs(min(r[1], r[4]) / P - 1)) <= tol
                          or (r[2] > P * (1 + tol) and max(r[1], r[4]) < P) or (r[3] < P * (1 - tol) and min(r[1], r[4]) > P)))   # la finta conta come tocco
        g = 1 if tocc else 0
        for a, b in zip(tocc, tocc[1:]):
            if b - a > 1: g += 1
        if g >= 2 and m - 1 - max(tocc) <= 60:
            sopra_ = P > x
            fin = sum(1 for r in q if (r[2] > P * (1 + tol) and r[4] < P and r[1] < P) if sopra_) + sum(1 for r in q if (r[3] < P * (1 - tol) and r[4] > P and r[1] > P) if not sopra_)
            trovati.append(dict(P=P, tocchi=g, ultima=max(tocc), prima=min(tocc), finte=fin))
        i = j + 1
    trovati.sort(key=lambda z: (-z['ultima'], -z['tocchi']))      # prima i piu' recenti
    tenuti = []
    for t_ in trovati:
        if all(abs(t_['P'] / s['P'] - 1) > 2 * tol for s in tenuti): tenuti.append(t_)
    for t_ in tenuti:
        eta = m - 1 - t_['ultima']; ravv = t_['ultima'] - t_['prima'] <= 15
        nome = ('terzo tocco' if t_['tocchi'] == 2 else f"{t_['tocchi']} tocchi") + (' (resistenza)' if t_['P'] > x else ' (supporto)')
        if t_['finte']: nome += f", fintato {t_['finte']} volte"
        f = 1.5 + (1 if t_['finte'] else 0) + (1 if ravv else 0) + (1 if eta <= 5 else (0.5 if eta <= 15 else 0)) + (0.5 if t_['tocchi'] >= 3 else 0)
        add(t_['P'], nome, f, f'ultimo tocco {eta} candele fa' + (', tocchi ravvicinati' if ravv else ''))
    # BUD / BAD: rottura della EMA10 con almeno 2 candele di scarico
    if n >= 6 and E[10][-6] is not None:
        for j in range(n - 6, n - 3):
            if C[j] > E[10][j] and C[j - 1] <= E[10][j - 1] and all(L[k] > E[10][k] for k in range(j + 1, n - 1)):
                add(max(H[j:n - 1]), 'BUD (massimo della struttura)', 2.5)
            if C[j] < E[10][j] and C[j - 1] >= E[10][j - 1] and all(H[k] < E[10][k] for k in range(j + 1, n - 1)):
                add(min(L[j:n - 1]), 'BAD (minimo della struttura)', 2.5)
    # TIPOLOGIA DI CANDELA (Bull: "come ogni candela hammer, il livello trigger qual e'? E' il punto massimo")
    conf = []
    if n >= 3:
        j = n - 2                                                    # ultima candela CHIUSA
        f = forma(O[j], H[j], L[j], C[j])
        if f:
            v = 1 if f == 'hammer' else -1
            su = [k for k in (10, 60, 223) if E[k][j] is not None and (L[j] <= E[k][j] <= C[j] if v > 0 else H[j] >= E[k][j] >= C[j])]
            perf = E[5][j] is not None and (C[j] - E[5][j]) * v > 0
            nota = (f" che tocca la EMA{su[0]} e chiude {'sopra' if v > 0 else 'sotto'}" if su else '') + (' (chiusa oltre la EMA5: perfezione)' if perf else '')
            nome_c = 'hammer' if v > 0 else 'hammer rovesciato'
            add(H[j] if v > 0 else L[j], f"{'massimo' if v > 0 else 'minimo'} dell'{nome_c}" + nota, 1.5 + (1 if su else 0) + (0.5 if perf else 0),
                f"rottura -> {'LONG' if v > 0 else 'SHORT'}")
            add(L[j] if v > 0 else H[j], f"{'minimo' if v > 0 else 'massimo'} dell'{nome_c} (se lo perde e' finta)", 1.5)
            conf.append(f"{nome_c} {NOMI[tf].lower()}" + nota)
        fc = forma(O[-1], H[-1], L[-1], C[-1])
        if fc: conf.append(f"sta facendo un {'hammer' if fc == 'hammer' else 'hammer rovesciato'} (candela in corso)")
    # conformazioni in corso
    corpo = abs(C[-1] - O[-1]); cm = sum(abs(C[k] - O[k]) for k in range(max(0, n - 21), n - 1)) / max(1, min(20, n - 1))
    if cm and corpo >= 2.5 * cm: conf.append('candela di esplosione ' + ('verde' if C[-1] > O[-1] else 'rossa'))
    if n >= 2 and E[10][-2] is not None:
        if L[-2] < E[10][-2] < C[-2] and C[-1] > O[-1]: conf.append('finta sulla EMA10 (long)')
        if H[-2] > E[10][-2] > C[-2] and C[-1] < O[-1]: conf.append('finta sulla EMA10 (short)')
    return dict(tf=tf, x=x, stato=st, ema=e, livelli=lv, conformazioni=conf, tol=tol)


def forma(o, h, l, c):
    """'hammer' = ombra sotto almeno meta' della candela e chiusura nel terzo alto; 'rovesciato' = lo specchio"""
    r = h - l
    if r <= 0: return None
    if (min(o, c) - l) >= 0.5 * r and c >= l + 0.67 * r: return 'hammer'
    if (h - max(o, c)) >= 0.5 * r and c <= l + 0.33 * r: return 'rovesciato'
    return None


def punteggio(l, x):
    d = abs(l['prezzo'] / x - 1) * 100
    s = l['forza'] * {'M': 1.3, 'W': 1.15, 'D': 1.0, '4h': 0.85, '1h': 0.7, '30m': 0.6}[l['tf']]
    return s - 0.25 * d          # Bull mette l'alert sul PRIMO livello trigger vicino: la distanza pesa


def unisci(M, x, raggio=15):
    """livelli di tutti i time frame: quelli entro lo 0,6% si fondono (confluenza = piu' forza)"""
    tutti = [l for m in M.values() for l in m['livelli'] if abs(l['prezzo'] / x - 1) * 100 <= raggio]
    tutti.sort(key=lambda l: l['prezzo']); gruppi = []
    for l in tutti:
        if gruppi and abs(l['prezzo'] / gruppi[-1][-1]['prezzo'] - 1) <= 0.006: gruppi[-1].append(l)
        else: gruppi.append([l])
    out = []
    for g in gruppi:
        g.sort(key=lambda l: -punteggio(l, x)); top = g[0]
        conf = sorted(set(f"{l['tipo']} [{l['tf']}]" for l in g[1:]))
        s = punteggio(top, x) + 0.8 * min(3, len(conf))
        out.append(dict(top, punti=s, confluenze=conf))
    return out


def scenari(l, x):
    if l['prezzo'] > x:
        return ('il prezzo ci arriva da SOTTO', 'rompe e chiude sopra (terzo tocco / rottura) -> LONG', 'buca e richiude sotto (finta) -> SHORT', -1)
    return ('il prezzo ci arriva da SOPRA', 'rompe e chiude sotto (BAD / rottura) -> SHORT', 'buca e richiude sopra (finta) -> LONG', 1)


def analizza(sym):
    M = {}; fonte = ''
    for tf in ('M', 'W', 'D'):
        c, fonte = candele(sym, tf)
        if len(c) >= 3: M[tf] = mappa(c, tf)
    if 'D' not in M: return None
    x = M['D']['x']; L = unisci(M, x)
    chiave = {}
    for lato in (1, -1):
        cand = sorted([l for l in L if (l['prezzo'] - x) * lato > 0], key=lambda l: -l['punti'])
        sc = []
        for l in cand:
            if all(abs(l['prezzo'] / s['prezzo'] - 1) > 0.01 for s in sc): sc.append(l)
            if len(sc) >= 2: break
        chiave['sopra' if lato > 0 else 'sotto'] = sorted(sc, key=lambda l: abs(l['dist']))
    return dict(sym=sym, fonte=fonte, prezzo=x, mappe=M, chiave=chiave)


def fmt(p):
    return f'{p:.6g}'


def testo(r):
    s = [f"\n{'=' * 78}\n{r['sym']}   prezzo {fmt(r['prezzo'])}   (dati {r['fonte']}, {datetime.datetime.now():%d/%m/%Y %H:%M})\n{'=' * 78}"]
    for tf in ('M', 'W', 'D'):
        m = r['mappe'].get(tf)
        if not m: continue
        st = m['stato']; f = []
        v, nv = st['viagra']; f.append(f'viagra {v} ({nv} candele)' if v != 'no' else 'niente viagra')
        if 'shimano' in st: f.append('DENTRO lo Shimano' if st['shimano'] else 'fuori dallo Shimano')
        if 'incrocio' in st: f.append('incrocio ' + st['incrocio'])
        if not m['ema']: f.append('EMA non ancora calcolabili (moneta troppo giovane per questo time frame)')
        else:
            if st['ema_in_testa']: f.append(f"EMA in testa: EMA{st['ema_in_testa'][0]} a +{st['ema_in_testa'][2]:.1f}% ({fmt(st['ema_in_testa'][1])})")
            else: f.append('sopra tutte le EMA')
            if st['ema_sotto']: f.append(f"EMA sotto: EMA{st['ema_sotto'][0]} a -{st['ema_sotto'][2]:.1f}% ({fmt(st['ema_sotto'][1])})")
            else: f.append('sotto tutte le EMA')
            mancano = [k for k in EMAS if k not in m['ema']]
            if mancano: f.append('ancora senza ' + ', '.join(f'EMA{k}' for k in mancano))
        if st['target_preso']: f.append('target gia preso: ' + ', '.join(st['target_preso']))
        if m['conformazioni']: f.append('in corso: ' + ', '.join(m['conformazioni']))
        s.append(f"{NOMI[tf]:12s} " + ' | '.join(f))
    s.append('\nLIVELLI TRIGGER (dal piu vicino):')
    for nome in ('sopra', 'sotto'):
        for l in r['chiave'][nome]:
            da, rott, finta, seg = scenari(l, r['prezzo'])
            alert = l['prezzo'] * (1 + seg * 0.002)        # un alert prima del livello
            s.append(f"  {nome.upper():5s} {fmt(l['prezzo'])} ({l['dist']:+.1f}%)  {l['tipo']} [{l['tf']}]  {l.get('nota', '')}")
            if l['confluenze']: s.append(f"        confluenza con: {'; '.join(l['confluenze'][:4])}")
            s.append(f"        ALERT a {fmt(alert)} ({da}). Se {rott}. Se {finta}.")
    return '\n'.join(s)


def main():
    a = sys.argv[1:]
    if not a: print(__doc__); return
    if a[0] == '--scan':
        n = int(a[1]) if len(a) > 1 else 60; lista = piu_scambiate(n)
    else:
        lista = [x.upper() + ('' if x.upper().endswith('USDT') else 'USDT') for x in a]
    ris = []
    for k, s_ in enumerate(lista, 1):
        try:
            r = analizza(s_)
        except Exception as e:
            print(f'{s_}: errore {e}'); continue
        if r: ris.append(r)
        if a[0] == '--scan': print(f'  {k}/{len(lista)} {s_}', end='\r'); time.sleep(0.15)
    if a[0] == '--scan':   # solo quelle con un trigger forte entro il 3%
        ris = [r for r in ris if any(abs(l['dist']) <= 3 and l['punti'] >= 3 for v in r['chiave'].values() for l in v)]
        ris.sort(key=lambda r: min(abs(l['dist']) for v in r['chiave'].values() for l in v))
    out = '\n'.join(testo(r) for r in ris)
    print(out)
    (QUI / 'output').mkdir(exist_ok=True)
    nome = QUI / 'output' / f"analisi_bull_{datetime.datetime.now():%Y%m%d_%H%M}"
    Path(str(nome) + '.txt').write_text(out, encoding='utf-8')
    def pulito(r):
        return dict(sym=r['sym'], fonte=r['fonte'], prezzo=r['prezzo'], chiave=r['chiave'],
                    stato={tf: dict(m['stato'], ema=m['ema'], conformazioni=m['conformazioni']) for tf, m in r['mappe'].items()})
    Path(str(nome) + '.json').write_text(json.dumps([pulito(r) for r in ris], ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(f"\nSalvato in {nome}.txt e .json")


if __name__ == '__main__':
    main()
