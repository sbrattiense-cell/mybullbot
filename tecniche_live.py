# -*- coding: utf-8 -*-
"""
ARSENALE dal vivo - gira con la sentinella ogni 5 minuti, SU CARTA (nessun ordine vero). Massimo 10 trade aperti + 3 bombe.
Sempre dall'alto verso il basso: DAILY di ieri (contesto) -> TF della tecnica (conformazione) -> candele 5M (entrata e gestione).
Uscita sempre "alla stanchezza": chiusura del TF della tecnica oltre la EMA10, dopo il pareggio a +1R.

LONG (scelte di Flavio: conta la conformazione) e SHORT dopo esplosione di volume (backtest onesto: liquidita' di IERI,
volume calcolato solo PRIMA dell'entrata; scelte fino a giugno 2025, verificate dopo):
  BADV  BAD 4H short, daily misto, volume 24h >= 2,5x la media di 7 giorni  ~ +4,7%  (~11 al mese)
  TTPS  terzo tocco plus 1H SHORT, daily misto, volume >= 1,5x, 14:00-1:00 ~ +2,5%  (~18 al mese)
  T60S  terzo tocco sotto la EMA60 1H SHORT, daily misto, volume >= 2,5x, 14:00-1:00 ~ +2,1% (~20 al mese)
Long (backtest originale):
  BUDS  BUD 4H, daily in SALITA ritirato >=10% dal massimo di 10 giorni,
        entrata 1:00-14:00 (IN PROVA, ~10 al mese)                     ~ +3,4%   priorita' 0
  BUD4  BUD 4H, moneta in discesa sul daily, entrata 1:00-14:00          ~ +2,7%   priorita' 1
  TTP1  terzo tocco plus 1H long, daily in discesa, 1:00-14:00           ~ +2,2%   priorita' 2
  MDI1  rottura del massimo di ieri 1H long, daily in discesa, 1:00-14:00 ~ +1,9%   priorita' 3  (CAN = ieri candelina)
  BOM5  bomba 5M (candela >= 1%), long sempre, short con daily in discesa ~ +0,36%  priorita' 5  (scalping, ~15 min)
"""
import json, time, datetime as dt
from pathlib import Path
import bullbot as B
from analisi_bull import ema_tv

QUI = Path(__file__).resolve().parent
ST = QUI / 'stato'
FEE = 0.11
MAX_APERTI = 10          # vale l'impostazione max_aperti
# CONTO SIMULATO: parte da conto_usdt (1000), rischia rischio_pct (1%) del saldo a trade: size = rischio / distanza dello stop.
# Rischio per tecnica: long (BUD/TTP/MDI) rischio_pct; short (BADV/TTPS/T60S) rischio_short_pct; bomba 5M rischio_bomba_pct (0,25%).
# Esposizione totale massima = saldo x leva_max (5): se non c'e' spazio la size si riduce, sotto il 20% si salta.
def IMPV(k, d):
    try: return float(B.IMP.get(k, d))
    except Exception: return d
SEC = {'5m': 300, '30m': 1800, '1h': 3600, '4h': 14400, 'D': 86400}
# modo "alto_basso": daily -> TF di riferimento -> 5M (vedi alto_basso.py)
AB = {'ATTPL': ('TERZO TOCCO PLUS 1H', '1h', 1, 'TTP'), 'ATTPS': ('TERZO TOCCO PLUS 1H', '1h', -1, 'TTP'),
      'AMDIL': ('ROTTURA MASSIMO DI IERI 1H', '1h', 1, 'MDI'), 'AMDIS': ('ROTTURA MINIMO DI IERI 1H', '1h', -1, 'MDI'),
      'AT60L': ('TERZO TOCCO EMA60 1H', '1h', 1, 'T60'), 'AT60S': ('TERZO TOCCO EMA60 1H', '1h', -1, 'T60'),
      'ABUDL': ('BUD 4H', '4h', 1, 'BUD'), 'ABADS': ('BAD 4H', '4h', -1, 'BUD')}
PRIO = {'ZONA': 0, 'ABUDL': 0, 'ABADS': 0, 'ATTPL': 1, 'ATTPS': 1, 'AT60L': 2, 'AT60S': 2, 'AMDIL': 3, 'AMDIS': 3,
        'BADV': 0, 'BUDS': 1, 'BUD4': 2, 'TTPS': 3, 'TTP1': 4, 'T60S': 5, 'MDI1': 6, 'BOM5': 7}
NOMI = {k: v[0] for k, v in AB.items()}
NOMI['ZONA'] = 'ZONA TRIGGER DAILY'
NOMI.update({'BADV': 'BAD 4H SHORT VOLUME', 'TTPS': 'TERZO TOCCO PLUS 1H SHORT', 'T60S': 'TERZO TOCCO EMA60 1H SHORT', 'BUDS': 'BUD 4H DAILY IN SALITA (in prova)', 'BUD4': 'BUD 4H', 'TTP1': 'TERZO TOCCO PLUS 1H', 'MDI1': 'ROTTURA MASSIMO DI IERI 1H', 'BAD4': 'BAD 4H', 'BOM5': 'BOMBA 5M'})
MAXH = {k: (48 if v[1] == '1h' else 96) for k, v in AB.items()}
MAXH['ZONA'] = 72
MAXH.update({'BADV': 96, 'TTPS': 48, 'T60S': 48, 'BUDS': 96, 'BUD4': 96, 'BAD4': 96, 'TTP1': 48, 'MDI1': 48, 'BOM5': 4})          # ore massime di tenuta
TF_EMA = {k: v[1] for k, v in AB.items()}
TF_EMA['ZONA'] = '30m'
TF_EMA.update({'BADV': '4h', 'TTPS': '1h', 'T60S': '1h', 'BUDS': '4h', 'BUD4': '4h', 'BAD4': '4h', 'TTP1': '1h', 'MDI1': '1h', 'BOM5': '5m'})


def carica(nome, vuoto):
    try: return json.loads((ST / nome).read_text())
    except Exception: return vuoto


def salva(nome, d):
    ST.mkdir(exist_ok=True); (ST / nome).write_text(json.dumps(d, indent=1))


def rischio_tec(tec):
    if tec == 'BOM5': return IMPV('rischio_bomba_pct', 0.25)
    if tec in ('BADV', 'TTPS', 'T60S'): return IMPV('rischio_short_pct', 1.0)
    return IMPV('rischio_pct', 1.0)


def chiuse(c, tf, ora):
    return [x for x in c if x[0] + SEC[tf] <= ora]


def ora_buona(t):
    """1:00-14:00 ora italiana d'inverno = 0:00-13:00 UTC"""
    return dt.datetime.utcfromtimestamp(t).hour < 13


def contesto_daily(d):
    """d = candele daily CHIUSE. 'giu' = EMA10 sotto EMA60 e chiusura sotto la EMA10; piu' massimo/minimo/candelina di ieri"""
    if len(d) < 10: return None
    y = d[-1]
    if len(d) < 61:     # moneta nuova: le EMA del daily non ci sono ancora -> conta come "misto" (come nel backtest); niente long
        return dict(giu=False, su=False, nuova=True, giorni=len(d), ritiro=0, max_ieri=y[2], min_ieri=y[3],
                    candelina=bool(abs(y[4] - y[1]) < 0.25 * (y[2] - y[3])), giorno=y[0])
    C = [x[4] for x in d]; e10 = ema_tv(C, 10); e60 = ema_tv(C, 60); y = d[-1]
    ritiro = (C[-1] / max(x[2] for x in d[-10:]) - 1) * 100            # quanto e' sceso dal massimo degli ultimi 10 giorni
    return dict(giu=bool(e10[-1] < e60[-1] and C[-1] < e10[-1]), su=bool(e10[-1] > e60[-1] and C[-1] > e10[-1]),
                giorni=len(d), ritiro=round(ritiro, 2), max_ieri=y[2], min_ieri=y[3], candelina=bool(abs(y[4] - y[1]) < 0.25 * (y[2] - y[3])), giorno=y[0])


# ---------------------------------------------------------------- riconoscimento (ultima candela chiusa del TF)
def bud_bad(c4, v):
    """crossover della EMA10, 2-6 candele di riposo sopra la EMA10 -> trigger = estremo della struttura, stop = estremo opposto del riposo"""
    if len(c4) < 40: return None
    C = [x[4] for x in c4]; e10 = ema_tv(C, 10); n = len(c4); i = n - 1
    sopra = [e10[k] is not None and (C[k] - e10[k]) * v > 0 for k in range(n)]
    for X in range(i - 6, i - 1):
        if X < 1 or not (sopra[X] and not sopra[X - 1]): continue
        if i - X < 2 or not all(sopra[X + 1:i + 1]): continue
        st = c4[X:i + 1]; rip = c4[X + 1:i + 1]
        est = max(x[2] for x in st) if v > 0 else min(x[3] for x in st)
        stop = min(x[3] for x in rip) if v > 0 else max(x[2] for x in rip)
        return est, stop
    return None


def ttp(c1h):
    """terzo tocco plus long: massimo delle 30 candele prima toccato almeno 2 volte (0,3%), questa chiude oltre"""
    if len(c1h) < 35: return None
    q = [x[2] for x in c1h[-31:-1]]; P = max(q); r, p = c1h[-1], c1h[-2]
    if not (r[4] > P * 1.001 and p[4] <= P): return None
    tocc = [k for k, x in enumerate(q) if abs(x / P - 1) <= 0.003]
    g = 1 + sum(1 for a, b in zip(tocc, tocc[1:]) if b - a > 1) if tocc else 0
    return (min(r[3], p[3]), g, P) if g >= 2 else None


def ttp_short(c1h):
    """terzo tocco plus SHORT: minimo delle 30 candele prima toccato almeno 2 volte (0,3%), questa chiude sotto"""
    if len(c1h) < 35: return None
    q = [x[3] for x in c1h[-31:-1]]; P = min(q); r, p = c1h[-1], c1h[-2]
    if not (r[4] < P * 0.999 and p[4] >= P): return None
    tocc = [k for k, x in enumerate(q) if abs(x / P - 1) <= 0.003]
    g = 1 + sum(1 for a, b in zip(tocc, tocc[1:]) if b - a > 1) if tocc else 0
    return (max(r[2], p[2]), g, P) if g >= 2 else None


def t60_short(c1h):
    """terzo tocco sotto la EMA60 SHORT: nelle 30 candele prima almeno 2 rifiuti (minimo sotto la EMA60 ma chiusura sopra),
    poi la candela chiude sotto la EMA60 (la precedente sopra) -> entrata, stop sopra le ultime 2 candele"""
    if len(c1h) < 200: return None
    C = [x[4] for x in c1h]; e = ema_tv(C, 60); n = len(c1h); i = n - 1
    if e[i] is None or e[i - 1] is None or not (C[i] < e[i] and C[i - 1] >= e[i - 1]): return None
    rif = [j for j in range(i - 30, i) if e[j] is not None and c1h[j][3] <= e[j] and C[j] > e[j]]
    g = 1 + sum(1 for a, b in zip(rif, rif[1:]) if b - a > 1) if rif else 0
    return (max(c1h[i][2], c1h[i - 1][2]), g, e[i]) if g >= 2 else None


def volume_24h(st, s, ora):
    """volume delle ultime 24 ore CHIUSE rispetto alla media giornaliera dei 7 giorni prima, e volume di ieri (UTC).
    Dati 1H con il turnover in USDT da Bybit (o Bitget). Una richiesta per moneta all'ora, solo quando serve."""
    h = int(ora) // 3600
    c = st.setdefault('vol', {}).get(s)
    if c and c[0] == h: return c[1], c[2]
    righe = []
    fonti = (   # da GitHub (USA) Bybit e Bitget spesso rispondono di no: prima OKX
        (f'https://www.okx.com/api/v5/market/candles?instId={s}-USDT-SWAP&bar=1H&limit=300', lambda j: [(int(r[0]) // 1000, float(r[7])) for r in j['data']]),
        (f'https://api.bitget.com/api/v2/mix/market/candles?symbol={s}USDT&productType=usdt-futures&granularity=1H&limit=200', lambda j: [(int(r[0]) // 1000, float(r[6])) for r in j['data']]),
        (f'https://api.bybit.com/v5/market/kline?category=linear&symbol={s}USDT&interval=60&limit=200', lambda j: [(int(r[0]) // 1000, float(r[6])) for r in j['result']['list']]))
    for url, leggi in fonti:
        try:
            righe = leggi(B.get(url))
            if len(righe) >= 193: break
        except Exception: continue
    if not righe: return None, None
    d = {t: v for t, v in righe if t + 3600 <= ora}
    ts = sorted(d)
    if len(ts) < 192: return None, None
    ult = sum(d[t] for t in ts[-24:]); prima = sum(d[t] for t in ts[-192:-24]) / 7
    g0 = (int(ora) // 86400 - 1) * 86400; ieri = sum(v for t, v in d.items() if g0 <= t < g0 + 86400)
    r = round(ult / prima, 2) if prima > 0 else None
    st['vol'] = {k: x for k, x in st['vol'].items() if x[0] >= h - 1}; st['vol'][s] = [h, r, ieri]
    return r, ieri


def misto(ctx): return not ctx['giu'] and not ctx['su']


def ora_sera(t):
    """14:00-1:00 ora italiana d'inverno = 13:00-24:00 UTC"""
    return dt.datetime.utcfromtimestamp(t).hour >= 13


def mdi(c1h, ctx):
    """prima chiusura 1H del giorno sopra il massimo di ieri"""
    if len(c1h) < 3: return None
    r, p = c1h[-1], c1h[-2]
    if r[0] // 86400 != p[0] // 86400: return None
    if r[4] > ctx['max_ieri'] and p[4] <= ctx['max_ieri']: return min(r[3], p[3])
    return None


def bomba(c5, v):
    r = c5[-1]
    if (r[4] / r[1] - 1) * v >= 0.01: return (r[2] if v > 0 else r[3]), (r[1] + r[4]) / 2
    return None


# ---------------------------------------------------------------- gestione su candele 5M
def gestisci(tr, c5, ctf):
    v, en = tr['v'], tr['entrata']; R = abs(en - tr['stop_iniziale'])
    Ct = [x[4] for x in ctf]; e = ema_tv(Ct, 10); e_di = {x[0]: e[i] for i, x in enumerate(ctf)}; dur = SEC[TF_EMA[tr['tec']]]
    zona = tr['tec'] == 'ZONA'                   # gestione di Bull: pareggio a +1%, da +2,5% comanda la EMA10 30M, uscita al target
    for t, o, h, l, c in c5:
        if t < tr['t_ultimo']: continue
        fine = t + 300
        if ((l if v > 0 else h) - tr['stop']) * v <= 0:
            return chiudi(tr, tr['stop'] if (o - tr['stop']) * v > 0 else o, fine, 'pareggio' if tr['pareggio'] else 'stop')
        fav = ((h if v > 0 else l) - en) * v
        if zona and tr.get('target') and ((h if v > 0 else l) - tr['target']) * v >= 0:
            return chiudi(tr, tr['target'], fine, f"🎯 target preso ({tr.get('nome_target', '')})")
        if not tr['pareggio'] and fav >= (en * 0.01 if zona else R): tr['pareggio'] = True; tr['stop'] = en * (1 + v * FEE / 100)
        if zona and fav >= en * 0.025: tr['armato'] = True
        if (tr.get('armato') if zona else tr['pareggio']) and fine % dur == 0:
            x = e_di.get(fine - dur)
            if x is not None and (c - x) * v < 0: return chiudi(tr, c, fine, f"chiusura {TF_EMA[tr['tec']].upper()} oltre la EMA10 (stanchezza)")
        if fine - tr['t_entrata'] >= MAXH[tr['tec']] * 3600: return chiudi(tr, c, fine, 'tempo massimo')
        tr['t_ultimo'] = fine
    return None


def chiudi(tr, px, t, motivo):
    tr['uscita'] = px; tr['t_uscita'] = t; tr['motivo'] = motivo
    tr['pnl'] = round((px / tr['entrata'] - 1) * 100 * tr['v'] - FEE, 2)
    tr['pnl_usdt'] = round(tr.get('size', 0) * tr['pnl'] / 100, 2)
    durata = int((t - tr['t_entrata']) / 60)
    return (f"{'🟢' if tr['pnl'] > 0 else ('⚪' if tr['pnl'] > -0.2 else '🔴')} <b>{NOMI[tr['tec']]} · USCITA {B.h(tr['sym'])}</b> {B.f(px)} · <b>{tr['pnl']:+.2f}%</b>\n"
            f"{motivo} · durata {durata // 60}h {durata % 60}m · <b>{tr['pnl_usdt']:+.2f} USDT</b> (su carta)")


def apri(st, a, en, t, msg):
    rp = abs(en - a['stop']) / en * 100
    if rp < 0.2 or rp > 10: return False
    aperti = st['aperti']
    bom = a['tec'] == 'BOM5'                                        # la bomba ha 3 posti suoi: non ruba i posti alle altre tecniche
    if (bom and sum(1 for x in aperti if x['tec'] == 'BOM5') >= 3) or (not bom and sum(1 for x in aperti if x['tec'] != 'BOM5') >= int(IMPV('max_aperti', MAX_APERTI))):                                  # non si chiude un trade per aprirne un altro: si salta
        st['saltati'] = st.get('saltati', 0) + 1; return False
    rischio = st['saldo'] * rischio_tec(a['tec']) / 100; voluta = rischio / (rp / 100)
    if voluta <= 0: return False
    spazio = st['saldo'] * IMPV('leva_max', 5.0) - sum(x.get('size', 0) for x in aperti)
    size = min(voluta, spazio)
    if size < 0.2 * voluta:
        st['saltati'] = st.get('saltati', 0) + 1; return False
    tr = dict(sym=a['sym'], tec=a['tec'], v=a['v'], entrata=en, stop=a['stop'], stop_iniziale=a['stop'], t_entrata=t, t_ultimo=t, pareggio=False,
              size=round(size, 2), rischio_usdt=round(size * rp / 100, 2), tf=TF_EMA.get(a['tec'], '1h'))
    aperti.append(tr)
    verso = 'LONG' if a['v'] > 0 else 'SHORT'; tf = TF_EMA[a['tec']].upper(); R = abs(en - a['stop']); v = a['v']
    if a['tec'] == 'BOM5' and not B.IMP.get('messaggi_bomba'): return True       # bomba: trade su carta in silenzio (nel riepilogo e in /conto)
    msg.append(f"{'🟢' if v > 0 else '🔴'} <b>{verso} {B.h(a['sym'])}</b> · {NOMI[a['tec']]} (su carta)\n"
               f"Entrata <b>{B.f(en)}</b>\nStop <b>{B.f(a['stop'])}</b> (-{rp:.2f}%)\n"
               f"TP1 <b>{B.f(en + v * R)}</b> (+1R: stop a pareggio) · TP2 <b>{B.f(en + v * 2 * R)}</b> (+2R)\n"
               f"Poi esco alla prima chiusura {tf} oltre la EMA10\n"
               + (f"<i>{a['perche']}</i>\n" if a['tec'] in AB else '') +
               f"💰 Size {tr['size']:.0f} USDT · rischio {tr['rischio_usdt']:.2f} USDT")
    return True


def grafico_entrata(fonte, candele, a, en, t, msg, ora):
    """grafico del TF della tecnica con trigger, entrata e stop: il messaggio di entrata diventa (testo, png). Non per la bomba."""
    if a['tec'] == 'BOM5' or not B.IMP.get('grafici_entrata', True): return
    try:
        import grafico_live as G
        tf = TF_EMA[a['tec']]; c = chiuse(candele(fonte, a['sym'], tf, 300), tf, ora)
        R = abs(en - a['stop']); v = a['v']
        liv = [(a.get('liv'), 'TRIGGER ' + a.get('etich', ''), '#f1c40f', False), (en, 'entrata', '#14171c', True), (a['stop'], 'STOP', '#d64545', True),
               (en + v * R, 'TP1 +1R', '#1f9d6b', True), (en + v * 2 * R, 'TP2 +2R', '#1f9d6b', True)]
        zona = [(min(a['liv'], en), max(a['liv'], en), '#f1c40f')] if a.get('liv') else []
        png = G.disegna(c, f"{NOMI[a['tec']]} · {'LONG' if a['v'] > 0 else 'SHORT'} {a['sym']} · {tf.upper()}", liv, (t, en, a['v']), zona)
        msg[-1] = (msg[-1], png, bottoni(a['sym'], tf))
    except Exception as e: print('grafico', a['sym'], e)


def bottoni(sym, tf=None):
    """link che funzionano sempre: grafici TradingView (5M, 1H, daily) e la pagina del future su Bitget"""
    tv = lambda iv: f'https://www.tradingview.com/chart/?symbol=BITGET:{sym}USDT.P&interval={iv}'
    return json.dumps({'inline_keyboard': [[{'text': '📈 TV 5M', 'url': tv('5')}, {'text': '📈 TV 1H', 'url': tv('60')}, {'text': '📈 TV D', 'url': tv('D')}],
                                           [{'text': '💱 Bitget', 'url': f'https://www.bitget.com/futures/usdt/{sym}USDT'}]]})


def veloci(fonte, s, tf, n):
    """una sola richiesta per le candele recenti (le funzioni del bot scaricano anni di storia: troppo lente per 150 monete ogni 5 minuti)"""
    IV = B.IV
    vie = {
        'OKX': lambda: [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]))
                        for r in B.get(f"https://www.okx.com/api/v5/market/candles?instId={s}-USDT-SWAP&bar={IV['OKX'][tf]}&limit=300")['data']],
        'Bitget': lambda: [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]))
                           for r in B.get(f"https://api.bitget.com/api/v2/mix/market/candles?symbol={s}USDT&productType=usdt-futures&granularity={IV['Bitget'][tf]}&limit=300")['data']],
        'Bybit': lambda: [(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]))
                          for r in B.get(f"https://api.bybit.com/v5/market/kline?category=linear&symbol={s}USDT&interval={IV['Bybit'][tf]}&limit=300")['result']['list']],
    }
    for nome in [fonte] + [x for x in ('OKX', 'Bitget', 'Bybit') if x != fonte]:
        if nome not in vie: continue
        try:
            c = B.pulisci(vie[nome]())
            if len(c) >= 5: return [list(x) for x in c[-n:]]
        except Exception: continue
    return []


def riconosci_alto_basso(st, fonte, candele, monete, ora, occupate, nuovo_tf, inizio):
    """daily (contesto, una volta al giorno) -> conformazione 1H/4H sull'ultima candela chiusa -> attesa della conformazione 5M"""
    import alto_basso as A5
    attive = [x.strip().upper() for x in str(B.IMP.get('tecniche_ab', ','.join(AB))).split(',') if x.strip()]
    richiesti = [x.strip() for x in str(B.IMP.get('daily_richiesti', 'lv,conf,ema,spa')).split(',') if x.strip()]
    oggi = int(ora // 86400)
    if st.get('ab_giorno') != oggi:
        nuovo = {}
        for s in monete:
            try:
                x = A5.contesto(chiuse(candele(fonte, s, 'D', 300), 'D', ora))
                if x: nuovo[s] = x
            except Exception as e: print('daily', s, e)
        st['ab'] = nuovo; st['ab_giorno'] = oggi
    for s in monete:
        if time.perf_counter() - inizio > 240: print('alto-basso: tempo finito, riprendo al prossimo giro'); break
        ctx = st.get('ab', {}).get(s)
        if not ctx or s in occupate: continue
        for tf, sec, ore in (('4h', 14400, 8), ('1h', 3600, 4)):
            ultima = (int(ora) // sec) * sec - sec
            if not nuovo_tf(s, tf, ultima): continue
            try: c = chiuse(candele(fonte, s, tf, 300), tf, ora)
            except Exception as e: print('tf', s, e); continue
            if not c or c[-1][0] != ultima: continue
            for v in (1, -1):
                for tec, L in A5.segnali_tf(c, tf, v, ctx):
                    k = next((k for k, x in AB.items() if x[1] == tf and x[2] == v and x[3] == tec), None)
                    if not k or k not in attive: continue
                    ok, testo = A5.controlla_daily(ctx, v, c[-1][4], richiesti)
                    if not ok: continue
                    da = ultima + sec
                    st['attesa'].append(dict(sym=s, tec=k, v=v, trig=None, stop=None, liv=L, etich=A5.NOMI_TEC[tec], da=da, scade=da + ore * 3600,
                                             perche=f"Daily: {testo}\n{tf.upper()}: {A5.NOMI_TEC[tec]} a {B.f(L)}"))
                    occupate.add(s); break
                if s in occupate: break
            if s in occupate: break


def grafico_uscita(fonte, candele, tr, ora):
    """grafico di chiusura: entrata, stop iniziale, uscita"""
    try:
        import grafico_live as G
        tf = TF_EMA[tr['tec']]; c = chiuse(candele(fonte, tr['sym'], tf, 300), tf, ora)
        col = '#1f9d6b' if tr['pnl'] > 0 else '#d64545'
        liv = [(tr['entrata'], 'entrata', '#14171c', True), (tr['stop_iniziale'], 'STOP', '#d64545', True), (tr['uscita'], f"uscita {tr['pnl']:+.1f}%", col, False)]
        return G.disegna(c, f"{NOMI[tr['tec']]} · USCITA {tr['sym']} · {tf.upper()}", liv, (tr['t_entrata'], tr['entrata'], tr['v']))
    except Exception as e:
        print('grafico uscita', tr['sym'], e); return None


def giro(fonte, candele, monete, invia_fn):
    ora = time.time(); msg = []; inizio = time.perf_counter()
    if fonte != 'x':                                          # dal vivo: candele veloci, e se non rispondono quelle del bot
        lente = candele
        candele = lambda f, s, tf, n: veloci(f, s, tf, n) or lente(f, s, tf, n)
    st = carica('carta.json', {})
    for k, vu in (('attesa', []), ('aperti', []), ('chiusi', []), ('visti', {}), ('ctx', {})):
        if not isinstance(st.get(k), type(vu)): st[k] = vu
    oggi = int(ora // 86400)
    if not isinstance(st.get('saldo'), (int, float)):
        st['saldo'] = st['partenza'] = IMPV('conto_usdt', 1000.0); st['dal'] = int(ora)
    # 1) contesto daily, una volta al giorno
    if st['ctx'].get('_giorno') != oggi and B.IMP.get('modo', 'zone') != 'zone':
        nuovo = {'_giorno': oggi}
        for s in monete:
            try:
                c = contesto_daily(chiuse(candele(fonte, s, 'D', 120), 'D', ora))
                if c: nuovo[s] = c
            except Exception as e: print('ctx', s, e)
        st['ctx'] = nuovo
    # la bomba 5M (scalping) non blocca la moneta per le altre tecniche: tiene un suo elenco
    occupate = {t['sym'] for t in st['aperti'] if t['tec'] != 'BOM5'} | {a['sym'] for a in st['attesa'] if a['tec'] != 'BOM5'}
    bombe = {t['sym'] for t in st['aperti']} | {a['sym'] for a in st['attesa']}
    def nuovo_tf(s, tf, ultima):
        k = f'{s}|{tf}'
        if st['visti'].get(k) == ultima: return False
        st['visti'][k] = ultima; return True
    # 2) riconoscimento (al massimo ~4 minuti: il giro della sentinella ne ha 8)
    modo = B.IMP.get('modo', 'zone')
    if modo == 'alto_basso':
        riconosci_alto_basso(st, fonte, candele, monete, ora, occupate, nuovo_tf, inizio)
    if modo in ('alto_basso', 'zone'): monete = []          # 'zone': entrano solo i trade delle zone trigger daily (sentinella)
    for s in monete:
        if time.perf_counter() - inizio > 240: print('arsenale: tempo finito, riprendo al prossimo giro'); break
        ctx = st['ctx'].get(s)
        if not ctx or s in occupate: continue
        try:
            # BOMBA 5M (scalping): long sempre, short solo con daily in discesa. Spenta se rischio_bomba_pct = 0
            c5 = chiuse(candele(fonte, s, '5m', 120), '5m', ora) if rischio_tec('BOM5') > 0 else []
            if len(c5) >= 30 and nuovo_tf(s, '5m', c5[-1][0]) and s not in bombe:
                for v in (1, -1):
                    if v < 0 and not ctx['giu']: continue
                    b = bomba(c5, v)
                    if b:
                        st['attesa'].append(dict(sym=s, tec='BOM5', v=v, trig=b[0], stop=b[1], dal=max(c5[-1][0] + 300, int(ora) // 300 * 300 - 300), scade=c5[-1][0] + 300 + 15 * 60,
                                                 perche=f"Candela 5M di {'+' if v > 0 else '-'}{abs(c5[-1][4] / c5[-1][1] - 1) * 100:.1f}%: entro alla rottura del suo {'massimo' if v > 0 else 'minimo'}, stop a meta' candela"))
                        bombe.add(s); break
            ultima_h = (int(ora) // 3600) * 3600 - 3600
            lunga = ctx['giu'] and ora_buona(ora); corta = misto(ctx) and ora_sera(ora) and rischio_tec('TTPS') > 0
            if (lunga or corta) and nuovo_tf(s, '1h', ultima_h):
                c1h = chiuse(candele(fonte, s, '1h', 300), '1h', ora)
                if corta and c1h and c1h[-1][0] == ultima_h:
                    t_ = ttp_short(c1h); e_ = None if t_ else t60_short(c1h)
                    if t_ or e_:
                        r24, ieri = volume_24h(st, s, ora)
                        tec = 'TTPS' if t_ else 'T60S'
                        if r24 is not None and ieri >= 5e6 and r24 >= (1.5 if tec == 'TTPS' else 2.5):
                            x = t_ or e_
                            perche = (f"Daily misto · volume 24h {r24:.1f}x la media · 1H chiude sotto il minimo delle ultime 30 ore toccato {x[1]} volte (terzo tocco plus short)" if t_ else
                                      f"Daily misto · volume 24h {r24:.1f}x la media · 1H chiude sotto la EMA60 dopo {x[1]} rifiuti (terzo tocco short)")
                            st['attesa'].append(dict(sym=s, tec=tec, v=-1, trig=None, stop=x[0], liv=x[2], etich=('minimo toccato' if t_ else 'EMA60'), dal=max(c1h[-1][0] + 3600, int(ora) // 300 * 300 - 300), scade=max(c1h[-1][0] + 3600, int(ora) // 300 * 300) + 900, perche=perche))
                            occupate.add(s); continue
                if lunga and c1h and c1h[-1][0] == ultima_h:
                    t_ = ttp(c1h); m_ = None if t_ else mdi(c1h, ctx)
                    if t_ or m_:
                        tec = 'TTP1' if t_ else 'MDI1'; stop = t_[0] if t_ else m_
                        perche = (f"Daily in discesa (rimbalzo) · 1H chiude oltre il massimo delle ultime 30 ore toccato {t_[1]} volte (terzo tocco plus)" if t_ else
                                  f"Daily in discesa (rimbalzo) · prima chiusura 1H sopra il massimo di ieri {B.f(ctx['max_ieri'])}" + (" · ieri candelina daily" if ctx['candelina'] else ''))
                        st['attesa'].append(dict(sym=s, tec=tec, v=1, trig=None, stop=stop, liv=(t_[2] if t_ else ctx['max_ieri']), etich=('massimo toccato' if t_ else 'massimo di ieri'), dal=max(c1h[-1][0] + 3600, int(ora) // 300 * 300 - 300), scade=max(c1h[-1][0] + 3600, int(ora) // 300 * 300) + 900, perche=perche))
                        occupate.add(s); continue
            ultima_4 = (int(ora) // 14400) * 14400 - 14400
            if nuovo_tf(s, '4h', ultima_4):
                c4 = chiuse(candele(fonte, s, '4h', 80), '4h', ora)
                if c4 and c4[-1][0] == ultima_4:
                    for v in (1, -1):
                        salita = v > 0 and ctx.get('su') and ctx.get('ritiro', 0) <= -10
                        if v > 0 and not ((ctx['giu'] or salita) and ora_buona(ora)): continue
                        if v < 0 and not (misto(ctx) and rischio_tec('BADV') > 0 and ctx.get('giorni', 999) >= 39): continue
                        bb = bud_bad(c4, v)
                        if bb and v < 0:
                            r24, ieri = volume_24h(st, s, ora)
                            if r24 is None or ieri < 5e6 or r24 < 2.5: continue
                        if bb:
                            tec = ('BUDS' if salita else 'BUD4') if v > 0 else 'BADV'
                            pre = (f"Daily in salita, ritirato del {-ctx['ritiro']:.0f}% dal massimo di 10 giorni · " if tec == 'BUDS' else ('Daily in discesa · ' if v > 0 else f'Daily misto · volume 24h {r24:.1f}x la media · '))
                            st['attesa'].append(dict(sym=s, tec=tec, v=v, trig=bb[0], stop=bb[1], liv=bb[0], etich='rottura struttura', dal=max(c4[-1][0] + 14400, int(ora) // 300 * 300 - 300), scade=c4[-1][0] + 2 * 14400,
                                                     perche=f"{pre}4H: incrocio della EMA10 e candele di riposo, entro alla rottura di {B.f(bb[0])}"))
                            occupate.add(s); break
        except Exception as e: print('arsenale', s, e)
    # 3) entrate (sulle 5M dopo il segnale)
    resta = []
    for a in sorted(st['attesa'], key=lambda a: PRIO.get(a['tec'], 9)):
        try: c5 = chiuse(candele(fonte, a['sym'], '5m', 300), '5m', ora)
        except Exception: resta.append(a); continue
        v = a['v']; fatto = False
        if a['tec'] in AB:                                    # alto-basso: serve una conformazione a 5 minuti
            import alto_basso as A5
            if ora >= a['scade'] or a['sym'] in {t['sym'] for t in st['aperti'] if t['tec'] != 'BOM5'}: continue
            x = A5.trigger_5m(c5, a['da'], v, a['liv']) if c5 else None
            if x:
                a['stop'] = x['stop']; a['perche'] += f"\n5M: {x['tipo']}"
                if apri(st, a, x['entrata'], x['t'], msg): grafico_entrata(fonte, candele, a, x['entrata'], x['t'], msg, ora)
                continue
            if c5: a['da'] = c5[-1][0] + 300                 # le 5M gia' guardate non si riguardano
            resta.append(a); continue
        for t, o, h, l, c in c5:
            if t < a['dal']: continue
            if t >= a['scade']: fatto = True; break
            if a['trig'] is None:                                     # entrata a mercato sulla prima 5M dopo la chiusura del segnale
                en = o * (1 + v * 0.0003)
                if apri(st, a, en, t, msg): grafico_entrata(fonte, candele, a, en, t, msg, ora)
                fatto = True; break
            if ((l if v > 0 else h) - a['stop']) * v < 0: fatto = True; break
            if ((h if v > 0 else l) - a['trig']) * v > 0:
                en = (max if v > 0 else min)(a['trig'], o) * (1 + v * 0.0003)
                if apri(st, a, en, t, msg): grafico_entrata(fonte, candele, a, en, t, msg, ora)
                fatto = True; break
        if not fatto and ora < a['scade'] + 600: resta.append(a)
    st['attesa'] = resta
    # 4) gestione dei trade aperti
    ancora = []
    for tr in st['aperti']:
        try:
            c5 = chiuse(candele(fonte, tr['sym'], '5m', 300), '5m', ora)
            tf = TF_EMA[tr['tec']]; ctf = c5 if tf == '5m' else chiuse(candele(fonte, tr['sym'], tf, 60), tf, ora)
            m = gestisci(tr, c5, ctf)
        except Exception as e: print('gestione', tr['sym'], e); ancora.append(tr); continue
        if m:
            st['saldo'] = round(st['saldo'] + tr.get('pnl_usdt', 0), 2); st['chiusi'].append(tr)
            if tr['tec'] == 'BOM5' and not B.IMP.get('messaggi_bomba'): continue
            testo = m + f"\n💰 Conto {st['saldo']:.2f} USDT ({(st['saldo'] / st['partenza'] - 1) * 100:+.2f}% dalla partenza)"
            png = grafico_uscita(fonte, candele, tr, ora) if B.IMP.get('grafici_entrata', True) else None
            msg.append((testo, png, bottoni(tr['sym'], TF_EMA.get(tr['tec'], '1h'))) if png else testo)
        else: ancora.append(tr)
    st['aperti'] = ancora; st['chiusi'] = st['chiusi'][-3000:]
    # 5) riepilogo una volta al giorno (alle 8 italiane circa): quanti trade e PNL
    g = dt.datetime.utcfromtimestamp(ora)
    if g.hour == 7 and st.get('riepilogo') != oggi:
        st['riepilogo'] = oggi; ieri = [t for t in st['chiusi'] if t.get('t_uscita', 0) >= ora - 86400]
        if ieri:
            per = {}
            for t in ieri: per.setdefault(t['tec'], []).append(t['pnl'])
            righe = '\n'.join(f"• {NOMI.get(k, k)}{'' if k not in AB else (' long' if AB[k][2] > 0 else ' short')}: {len(x)} trade, {sum(x):+.2f}% totale" for k, x in sorted(per.items(), key=lambda z: PRIO.get(z[0], 9)))
            righe += f"\n💰 Conto {st['saldo']:.2f} USDT · ultime 24h {sum(t.get('pnl_usdt', 0) for t in ieri):+.2f} USDT · dalla partenza {(st['saldo'] / st['partenza'] - 1) * 100:+.2f}%"
            msg.append(f"📊 <b>Arsenale su carta · ultime 24 ore</b>\n{righe}\nTotale {sum(t['pnl'] for t in ieri):+.2f}% su {len(ieri)} trade · saltati per limite trade aperti: {st.get('saltati', 0)}")
            st['saltati'] = 0
    salva('carta.json', st)
    for m in msg: invia_fn(m)
    return msg
