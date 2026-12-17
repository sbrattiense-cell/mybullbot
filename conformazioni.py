# -*- coding: utf-8 -*-
"""Catalogo delle conformazioni di Scalping The Bull, ricavate dai suoi trade esatti (schermate P&L Bybit).

Ogni conformazione: riconoscimento dai timeframe grandi ai piccoli -> ordine di INNESCO (prezzo trigger,
come un ordine stop che Bull fa a mano) -> stop e gestione propri della conformazione, controllati a 1 minuto.
Candele: array numpy [t_apertura_ms, o, h, l, c, v]. K = dict '1m','5m','30m','1h','4h','1d','1w' (+ 't').
"""
import numpy as np

M1, M5, M30, H1, H4, D1 = 60000, 300000, 1800000, 3600000, 14400000, 86400000


# ================================================================ strumenti
def ema(c, n):
    c = np.asarray(c, dtype=float)
    if len(c) == 0:
        return c
    a = 2.0 / (n + 1)
    o = np.empty(len(c)); o[0] = c[0]
    for i in range(1, len(c)):
        o[i] = a * c[i] + (1 - a) * o[i - 1]
    return o


def ricampiona(k, passo, settimana=False):
    if len(k) == 0:
        return k
    if settimana:
        chiave = ((k[:, 0] - 4 * D1) // (7 * D1)) * (7 * D1) + 4 * D1
    else:
        chiave = (k[:, 0] // passo) * passo
    idx = np.flatnonzero(np.r_[True, chiave[1:] != chiave[:-1], True])
    out = np.empty((len(idx) - 1, 6))
    for j in range(len(idx) - 1):
        a, b = idx[j], idx[j + 1]
        s = k[a:b]
        out[j] = (chiave[a], s[0, 1], s[:, 2].max(), s[:, 3].min(), s[-1, 4], s[:, 5].sum())
    return out


def costruisci(k1, k5, kd, t):
    """Candele viste all'istante t (ms): 1m chiuse, TF superiori con l'ultima candela in formazione."""
    c1 = k1[k1[:, 0] + M1 <= t]
    t5 = (t // M5) * M5
    c5 = k5[k5[:, 0] + M5 <= t5] if len(k5) else k5
    ult5 = c5[-1, 0] + M5 if len(c5) else 0
    extra = c1[c1[:, 0] >= ult5]
    if len(extra):
        c5 = np.vstack([c5, ricampiona(extra, M5)]) if len(c5) else ricampiona(extra, M5)
    K = {'1m': c1, '5m': c5, '30m': ricampiona(c5, M30), '1h': ricampiona(c5, H1), '4h': ricampiona(c5, H4)}
    # i giorni coperti dai 5m li costruisco dai 5m (cosi' "ieri" c'e' sempre, anche appena dopo mezzanotte)
    oggi = (t // D1) * D1
    inizio5 = ((c5[0, 0] + D1 - 1) // D1) * D1 if len(c5) else oggi
    inizio5 = min(inizio5, oggi)
    d = kd[kd[:, 0] < inizio5] if len(kd) else kd
    pz = c5[c5[:, 0] >= inizio5]
    if len(pz):
        part = ricampiona(pz, D1)
        d = np.vstack([d, part]) if len(d) else part
    K['1d'] = d
    K['1w'] = ricampiona(d, None, settimana=True) if len(d) else d
    K['t'] = t
    return K


PASSO = {'1m': M1, '5m': M5, '30m': M30, '1h': H1, '4h': H4, '1d': D1, '1w': 7 * D1}


def chiusa(K, tf):
    k = K[tf]
    if tf == '1m' or len(k) == 0:
        return k
    return k[k[:, 0] + PASSO[tf] <= K['t']]


def vol_x(k, n=48):
    if len(k) < 8:
        return 0.0
    base = np.median(k[-n - 1:-1, 5])
    return float(k[-1, 5] / max(base, 1e-12))


def viagra(k, lato, n=6):
    """Viagra: ultime n candele chiuse dalla parte giusta dell'EMA5 (al massimo una eccezione), EMA5>EMA10>EMA60."""
    if len(k) < 70:
        return False
    c = k[:, 4]; e5, e10, e60 = ema(c, 5), ema(c, 10), ema(c, 60)
    if lato == 'long':
        return bool((c[-n:] > e5[-n:]).sum() >= n - 1 and e5[-1] > e10[-1] > e60[-1])
    return bool((c[-n:] < e5[-n:]).sum() >= n - 1 and e5[-1] < e10[-1] < e60[-1])


def mov24(K):
    k = K['5m']
    if len(k) < 3:
        return 0.0
    rif = k[max(0, len(k) - 288), 4]
    return (k[-1, 4] / rif - 1) * 100


def livelli(K):
    """Livelli trigger: massimi/minimi su settimanale, daily e 4H, con i tocchi; piu' massimi/minimi di ieri e
    della settimana scorsa. I livelli vicini vengono fusi tenendo il timeframe piu' grande."""
    out = []
    for tf, fin, tol in (('1w', 2, 0.006), ('1d', 3, 0.004), ('4h', 3, 0.003)):
        k = chiusa(K, tf)
        if len(k) < 2 * fin + 2:
            continue
        H, L = k[:, 2], k[:, 3]
        for i in range(fin, len(k) - 1):
            a, b = max(0, i - fin), min(len(k), i + fin + 1)
            for p, tipo in ((H[i], 'massimo'), (L[i], 'minimo')):
                if (tipo == 'massimo' and H[i] >= H[a:b].max()) or (tipo == 'minimo' and L[i] <= L[a:b].min()):
                    tocchi = int(((np.abs(H / p - 1) < tol) | (np.abs(L / p - 1) < tol)).sum())
                    out.append(dict(p=float(p), tf=tf, tipo=tipo, tocchi=tocchi))
    d = chiusa(K, '1d')
    if len(d):
        out.append(dict(p=float(d[-1, 2]), tf='1d', tipo='massimo di ieri', tocchi=1))
        out.append(dict(p=float(d[-1, 3]), tf='1d', tipo='minimo di ieri', tocchi=1))
    w = chiusa(K, '1w')
    if len(w):
        out.append(dict(p=float(w[-1, 2]), tf='1w', tipo='massimo settimana scorsa', tocchi=1))
        out.append(dict(p=float(w[-1, 3]), tf='1w', tipo='minimo settimana scorsa', tocchi=1))
    peso = {'1w': 3, '1d': 2, '4h': 1}
    out.sort(key=lambda x: x['p'])
    fusi = []
    for l in out:
        if fusi and abs(l['p'] / fusi[-1]['p'] - 1) < 0.004:
            f = fusi[-1]
            if peso[l['tf']] > peso[f['tf']]:
                f.update(p=l['p'], tf=l['tf'], tipo=l['tipo'])
            f['tocchi'] = max(f['tocchi'], l['tocchi'])
        else:
            fusi.append(dict(l))
    return fusi


def nome_livello(l):
    tf = {'1w': 'settimanale', '1d': 'daily', '4h': '4H', 'range': 'range 5M'}[l['tf']]
    return f"{l['tipo']} {tf} {l['p']:.6g}" + (f" ({l['tocchi']} tocchi)" if l.get('tocchi', 0) > 1 else '')


def prossimo(liv, p, lato, minimo=0.008):
    if lato == 'long':
        c = sorted([x for x in liv if x['p'] > p * (1 + minimo)], key=lambda x: x['p'])
    else:
        c = sorted([x for x in liv if x['p'] < p * (1 - minimo)], key=lambda x: -x['p'])
    return c[0] if c else None


def setup(conf, lato, trigger, stop, gestione, motivo, livello=None, target=None, scade=20 * M1, extra=None):
    d = dict(conf=conf, lato=lato, trigger=float(trigger), stop=float(stop), gestione=gestione, motivo=motivo,
             livello=livello, target=None if target is None else float(target), scade=scade)
    if extra:
        d.update(extra)
    return d


# ================================================================ conformazioni (armano un trigger)
def c_viagra_pullback(K, liv):
    """ALLO 29-05 / MU 26-05. 30M in Viagra (la candela che doveva chiudere sotto EMA5/10 non lo fa), livello W/D
    vicino sopra. A 5M: candela d'impulso, pullback (BAD/hammer o 3 rosse sulla 10) che tiene l'EMA10/la struttura.
    Trigger: rottura del massimo dell'impulso. Uscita: strappo rapido."""
    k30, k5 = chiusa(K, '30m'), chiusa(K, '5m')
    if len(k30) < 70 or len(k5) < 30 or not viagra(k30, 'long', 6):
        return None
    c30 = k30[:, 4]
    if c30[-1] < ema(c30, 10)[-1]:
        return None
    p = k5[-1, 4]
    vicini = [l for l in liv if l['tf'] in ('1w', '1d') and -0.015 <= l['p'] / p - 1 <= 0.035]
    if not vicini:
        return None
    r = k5[-6:]
    i_imp = int(np.argmax(r[:, 2]))
    if i_imp >= len(r) - 1:                       # l'impulso deve essere gia' stato seguito da un pullback
        return None
    H = r[i_imp, 2]
    pull = r[i_imp + 1:]
    e10 = ema(k5[:, 4], 10)[-len(pull):]
    tiene = (pull[:, 4] >= e10 * 0.995).all() or (pull[-1, 4] - pull[-1, 3]) >= 0.5 * (pull[-1, 2] - pull[-1, 3])
    if not tiene or pull[:, 3].min() > H * 0.997:
        return None
    vicini = [l for l in vicini if -0.012 <= l['p'] / H - 1 <= 0.02]
    if not vicini:
        return None
    stop = max(min(pull[:, 3].min() * 0.998, H * 0.985), H * 0.975)
    l = min(vicini, key=lambda x: abs(x['p'] / H - 1))
    tgt = max(l['p'] * 1.015, H * 1.025)
    return setup('VIAGRA_PULLBACK', 'long', H * 1.0005, stop, 'strappo_rapido',
                 'Viagra a 30M che non chiude sotto EMA5/10; a 5M impulso, pullback (BAD) che tiene; rottura del massimo',
                 nome_livello(l), tgt, scade=15 * M1)


def c_short_viagra_esteso(K, liv):
    """SKHYNIX 31-07 / ICNT 03-08. Moneta esplosa, Viagra 30M o 5M esteso. A 5M la candela A fa il massimo,
    la B non fa il nuovo massimo: short appena scende sotto la chiusura di B (inversione).
    Stop: chiusura 5M sopra EMA5 (e sopra il massimo). Target: prima dell'EMA10 30M."""
    k30, k5 = chiusa(K, '30m'), chiusa(K, '5m')
    if len(k30) < 70 or len(k5) < 30:
        return None
    p = k5[-1, 4]
    esteso = mov24(K) >= 25 or p / ema(k30[:, 4], 60)[-1] - 1 >= 0.12
    if not esteso or not (viagra(k30, 'long', 5) or viagra(k5, 'long', 8)):
        return None
    A, B = k5[-2], k5[-1]
    if not (A[2] >= k5[-48:-1, 2].max() and B[2] < A[2]):
        return None
    # Bull va short solo quando il rialzo ha raggiunto il suo obiettivo: resistenza W/D toccata o superata da poco
    res = [l for l in liv if l['tf'] in ('1w', '1d') and -0.01 <= A[2] / l['p'] - 1 <= 0.04]
    if not res and p / ema(k30[:, 4], 10)[-1] - 1 < 0.12 and mov24(K) < 30:
        return None
    trig = min(B[4], B[1]) * 0.999
    stop = min(A[2] * 1.003, trig * 1.03)
    e10 = ema(k30[:, 4], 10)[-1]
    tgt = e10 * 1.002 if e10 < trig * 0.985 else ema(k30[:, 4], 60)[-1] * 1.002
    return setup('SHORT_VIAGRA_ESTESO', 'short', trig, stop, 'stop_ema5_5m_target_ema',
                 'Moneta esplosa in Viagra: a 5M la candela non fa il nuovo massimo, short sull\'inversione',
                 None, tgt, scade=10 * M1)


def c_finta_nuovi_massimi(K, liv):
    """ESPORTS 01-11 (x2) / MON 24-11. Moneta estesa: la candela 30M in corso (anche la prima di una nuova 4H)
    supera i massimi e torna sotto (finta). Short negli ultimi minuti della candela.
    Stop: sopra la finta; uscita se la 30M della finta chiude verde. Target: l'EMA sotto (5 o 10 a 30M)."""
    k30 = K['30m']
    if len(k30) < 70 or len(K['1m']) < 5:
        return None
    t = K['t']; dentro = t - k30[-1, 0]
    if dentro < 18 * M1:
        return None
    p = K['1m'][-1, 4]
    c30 = k30[:-1, 4]
    esteso = mov24(K) >= 20 or p / ema(c30, 60)[-1] - 1 >= 0.10
    if not esteso:
        return None
    cur = k30[-1]; prev_max = k30[-13:-1, 2].max()
    if not (cur[2] > prev_max and p < prev_max and K['1m'][-1, 4] < K['1m'][-1, 1]):
        return None
    if cur[2] < k30[-49:-1, 2].max() or p / ema(c30, 10)[-1] - 1 < 0.06:     # nuovo massimo del giorno, ben esteso
        return None
    e5, e10 = ema(c30, 5)[-1], ema(c30, 10)[-1]
    tgt = e5 * 1.004 if e5 < p * 0.975 else e10 * 1.004
    return setup('FINTA_NUOVI_MASSIMI', 'short', p, cur[2] * 1.003, 'finta_30m',
                 'Nuovo massimo della candela 30M e rientro sotto i massimi precedenti (finta) su moneta estesa',
                 None, tgt, scade=3 * M1, extra=dict(t30=cur[0]))


def tondo_oltre(p, lato):
    """Numero intero (tondo) subito oltre il livello p, nella direzione del trade, un soffio prima."""
    passo = 10 ** (np.floor(np.log10(p)) - 1)
    if lato == 'short':
        return float(np.floor(p / passo) * passo * 1.0007)
    return float(np.ceil(p / passo) * passo * 0.9993)


def c_rottura_strappo(K, liv):
    """BTC 05-06 (terzo tocco 1H) / SNXX / VELVET / SOL / AKE / SLX / SPACEX / H.
    Livello (W/D/4H con tocchi) o tetto/pavimento di un range stretto a 5M: il prezzo ci arriva compresso
    e la candela di strappo lo rompe con volume. Trigger appena oltre il livello. Stop: dall'altra parte del range.
    Uscita: target prima del livello successivo, oppure chiusura della candela di strappo 30M."""
    k5, k1 = chiusa(K, '5m'), K['1m']
    if len(k5) < 40 or len(k1) < 30:
        return None
    p = k1[-1, 4]
    r = k5[-12:]
    alto, basso = r[:, 2].max(), r[:, 3].min()
    cand = [dict(l) for l in liv if abs(l['p'] / p - 1) < 0.006 and (l['tocchi'] >= 2 or l['tf'] in ('1w', '1d'))]
    if alto / basso - 1 < 0.012:
        for x, tipo in ((alto, 'tetto'), (basso, 'pavimento')):
            if any(abs(l['p'] / x - 1) < 0.006 for l in liv if l['tf'] in ('1w', '1d') or l['tocchi'] >= 2):
                cand.append(dict(p=float(x), tf='range', tipo=tipo, tocchi=int((np.abs(r[:, 2 if tipo == 'tetto' else 3] / x - 1) < 0.002).sum())))
    out = None
    for l in cand:
        L = l['p']
        sotto = p < L and p > L * 0.994
        sopra = p > L and p < L * 1.006
        if sotto and (k5[-3:, 4] > ema(k5[:, 4], 10)[-3:]).sum() >= 2:
            lato, trig = 'long', L * 1.0008
            stop = max(min(r[-6:, 3].min(), L * 0.988), L * 0.978)
        elif sopra and (k5[-3:, 4] < ema(k5[:, 4], 10)[-3:]).sum() >= 2:
            lato, trig = 'short', L * 0.9992
            stop = min(max(r[-6:, 2].max(), L * 1.012), L * 1.022)
        else:
            continue
        nx = prossimo(liv, trig, lato, 0.012)
        tgt = (nx['p'] * (0.997 if lato == 'long' else 1.003)) if nx else trig * (1.04 if lato == 'long' else 0.96)
        if abs(tgt / trig - 1) > 0.08:
            tgt = trig * (1.04 if lato == 'long' else 0.96)
        s = setup('ROTTURA_CON_STRAPPO', lato, trig, stop, 'strappo_30m',
                  f"Prezzo compresso sotto/sopra {nome_livello(l)}: rottura con candela di strappo (volume)",
                  nome_livello(l), tgt, scade=10 * M1, extra=dict(vol_min=4.0, livello_p=L))
        if out is None or (l['tf'] != 'range' and out.get('_range')):
            out = s; out['_range'] = l['tf'] == 'range'
    return out


def c_finta_ricostruzione(K, liv):
    """BTC 21-09 / BEAT 28-06 / MU 13-07. Livello (D/W/4H) fintato nelle ultime ore (sotto e rientro), a 30M
    ricostruisce sopra EMA10 con candela d'indecisione/hammer che non rompe la 10. Trigger: rottura del massimo
    dell'ultima 5M. Stop: chiusura 30M sotto EMA10. Uscita: dopo lo strappo, candela 5M d'inversione."""
    k30, k5 = chiusa(K, '30m'), chiusa(K, '5m')
    if len(k30) < 70 or len(k5) < 20:
        return None
    p = k5[-1, 4]
    e10_30 = ema(k30[:, 4], 10)
    if not (k30[-1, 4] > e10_30[-1] and k30[-2:, 3].min() <= e10_30[-1] * 1.008):
        return None
    finta = None
    for l in liv:
        L = l['p']
        if not (-0.012 <= p / L - 1 <= 0.02):
            continue
        rec = k30[-36:]
        sotto = np.flatnonzero(rec[:, 3] < L * 0.997)
        if len(sotto) and sotto[-1] < len(rec) - 1 and (rec[sotto[-1] + 1:, 4] > L * 0.997).all():
            finta = l; break
    if finta is None:
        return None
    if not (k5[-1, 4] > ema(k5[:, 4], 5)[-1]):
        return None
    trig = k5[-1, 2] * 1.0005
    stop = max(min(k30[-6:, 3].min() * 0.998, e10_30[-1] * 0.993), trig * 0.97)
    nx = prossimo(liv, trig, 'long', 0.012)
    tgt = nx['p'] * 0.997 if nx else trig * 1.05
    return setup('FINTA_E_RICOSTRUZIONE', 'long', trig, stop, 'ema10_30m_poi_inversione_5m',
                 'Livello fintato e ricostruzione sopra EMA10 a 30M (hammer/indecisione che non rompe la 10)',
                 nome_livello(finta), tgt, scade=10 * M1)


def c_tocco_ema60_30m(K, liv):
    """FLOCK 22-09. Trend a 30M, secondo tocco dell'EMA60 tenuto; target il livello daily sopra.
    Uscita al livello dando una candela in piu' per il nuovo massimo; stop chiusura 30M sotto EMA60."""
    k30 = chiusa(K, '30m')
    if len(k30) < 80:
        return None
    c = k30[:, 4]; e60 = ema(c, 60)
    if not (e60[-1] > e60[-12] and (c[-20:] > e60[-20:]).mean() > 0.6):
        return None
    toccano = (np.abs(k30[-12:, 3] / e60[-12:] - 1) < 0.005) & (k30[-12:, 4] > e60[-12:])
    if toccano.sum() < 2 or not toccano[-1]:
        return None
    p = c[-1]
    sopra = sorted([x for x in liv if x['tf'] in ('1d', '1w') and 1.03 < x['p'] / p < 1.2], key=lambda x: x['p'])
    if not sopra:
        return None
    trig = k30[-1, 2] * 1.0005
    stop = min(e60[-1] * 0.993, k30[-3:, 3].min() * 0.998)
    return setup('TOCCO_EMA60_30M', 'long', trig, stop, 'corri_fino_al_livello',
                 'Trend a 30M, secondo tocco dell\'EMA60 tenuto', nome_livello(sopra[0]), sopra[0] * 0.998, scade=30 * M1)


CATALOGO = [c_finta_nuovi_massimi, c_short_viagra_esteso, c_viagra_pullback, c_finta_ricostruzione,
            c_rottura_strappo, c_tocco_ema60_30m]


def cerca(K, liv=None):
    liv = livelli(K) if liv is None else liv
    out = []
    for f in CATALOGO:
        try:
            s = f(K, liv)
        except Exception:
            s = None
        if s:
            sg = 1 if s['lato'] == 'long' else -1
            if s.get('target') and (s['target'] / s['trigger'] - 1) * sg < 0.008:
                s['target'] = s['trigger'] * (1 + 0.025 * sg)
            r = abs(s['trigger'] / s['stop'] - 1) * 100
            if 0.15 <= r <= 4.0:
                s['rischio'] = r
                out.append(s)
    return out


def innesco(s, c1, vx):
    """Controlla se la candela 1m appena chiusa ha toccato il trigger. Ritorna il prezzo d'entrata o None."""
    if s.get('entra_a_chiusura'):  # ingresso a mercato dopo la candela di strappo: serve il volume, si entra al prezzo di chiusura
        if vx < s.get('vol_min', 0):
            return None
        if s['lato'] == 'long' and c1[2] >= s['trigger'] and c1[3] > s['stop']:
            return float(c1[4])
        if s['lato'] == 'short' and c1[3] <= s['trigger'] and c1[2] < s['stop']:
            return float(c1[4])
        return None
    if s.get('limite'):  # ordine limite: si entra quando il prezzo TORNA sul livello (ritest dall'alto per i long, dal basso per gli short)
        if s['lato'] == 'long' and c1[3] <= s['trigger'] and c1[3] > s['stop']:
            return min(s['trigger'], c1[1])
        if s['lato'] == 'short' and c1[2] >= s['trigger'] and c1[2] < s['stop']:
            return max(s['trigger'], c1[1])
        return None
    if s['lato'] == 'long':
        if c1[2] >= s['trigger'] and c1[3] > s['stop']:
            if vx < s.get('vol_min', 0):
                return None
            if c1[1] > s['trigger'] * 1.005:      # gap: l'ordine non sarebbe stato eseguito al trigger come per Bull
                return None
            return max(s['trigger'], c1[1])
    else:
        if c1[3] <= s['trigger'] and c1[2] < s['stop']:
            if vx < s.get('vol_min', 0):
                return None
            if c1[1] < s['trigger'] * 0.995:
                return None
            return min(s['trigger'], c1[1])
    return None


# ================================================================ gestione (a 1 minuto)
def gestisci(tr, K):
    """Aggiorna un trade aperto con la candela 1m appena chiusa. Ritorna (chiudi, prezzo, motivo)."""
    k1 = K['1m']
    c = k1[-1]; s = 1 if tr['lato'] == 'long' else -1
    pe = tr['entrata']; t = K['t']
    tr['mfe'] = max(tr.get('mfe', 0.0), ((c[2] if s > 0 else c[3]) / pe - 1) * 100 * s)
    tr['mae'] = max(tr.get('mae', 0.0), -((c[3] if s > 0 else c[2]) / pe - 1) * 100 * s)
    if (s > 0 and c[3] <= tr['stop']) or (s < 0 and c[2] >= tr['stop']):
        return True, tr['stop'], 'stop'
    if tr.get('esci_alle') and t >= tr['esci_alle']:
        return True, c[4], 'primo minuto del Nasdaq'
    g = tr['gestione']
    if tr.get('target') and ((s > 0 and c[2] >= tr['target']) or (s < 0 and c[3] <= tr['target'])):
        if g != 'corri_fino_al_livello':
            return True, tr['target'], 'target'
        if not tr.get('al_livello'):
            tr['al_livello'] = t
    k5 = chiusa(K, '5m'); k30 = chiusa(K, '30m')
    nuova5 = len(k5) and k5[-1, 0] + M5 == t
    nuova30 = len(k30) and k30[-1, 0] + M30 == t
    eta = t - tr['t_entrata']
    if g == 'strappo_rapido':
        if tr['mfe'] >= 1.2 and nuova5 and (k5[-1, 4] - ema(k5[:, 4], 10)[-1]) * s < 0:
            return True, k5[-1, 4], 'chiusura 5M oltre EMA10 dopo lo strappo'
        if eta >= 45 * M1 and tr['mfe'] < 1.0:
            return True, c[4], 'tempo: lo strappo non e\' arrivato'
    elif g == 'stop_ema5_5m_target_ema':
        if nuova5 and (k5[-1, 4] - ema(k5[:, 4], 5)[-1]) * s < 0 and eta >= M5:
            return True, k5[-1, 4], 'chiusura 5M oltre EMA5 (stop di Bull)'
    elif g == 'finta_30m':
        if nuova30 and k30[-1, 0] == tr.get('t30'):
            u = k30[-1]
            if (u[4] - u[1]) * s < 0:
                return True, u[4], 'la candela 30M della finta ha chiuso dalla parte sbagliata'
        if nuova5 and tr['mfe'] >= 4:
            u = k5[-1]; e60 = ema(k5[:, 4], 60)[-1]
            if (u[4] - e60) * s > 0 and abs(u[4] - u[1]) >= 2 * np.median(np.abs(k5[-20:-1, 4] - k5[-20:-1, 1])):
                return True, u[4], 'strappo oltre la EMA60 a 5M'
        if eta >= 6 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'strappo_30m':
        if nuova5 and (k5[-1, 4] / tr['livello_p'] - 1) * s < -0.004 and eta >= M5:
            return True, k5[-1, 4], 'la 5M rientra oltre il livello rotto'
        if nuova30 and k30[-1, 0] <= tr['t_entrata'] and (k30[-1, 4] / pe - 1) * 100 * s >= 0.5:
            return True, k30[-1, 4], 'chiusura della candela di strappo 30M'
        if tr['mfe'] >= 3 and nuova5 and (k5[-1, 4] - ema(k5[:, 4], 5)[-1]) * s < 0:
            return True, k5[-1, 4], 'dopo lo strappo la 5M chiude oltre EMA5'
        if eta >= 3 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'strappo_verso_livello':
        if tr['mfe'] >= 3 and nuova30 and (k30[-1, 4] - ema(k30[:, 4], 10)[-1]) * s < 0:
            return True, k30[-1, 4], 'dopo lo strappo la 30M chiude oltre EMA10 (contro il trade)'
        if eta >= 8 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'minimi_crescenti_1m':
        # dopo una lunga serie di candele a favore (mfe >= 3%) chiude quando il 1M fa tre minimi crescenti che partono dal minimo degli ultimi 30 minuti
        if tr['mfe'] >= 3.6 and len(k1) >= 30:
            ext = k1[-30:, 3].min() if s > 0 else k1[-30:, 2].max()
            if s < 0 and k1[-3, 3] < k1[-2, 3] < k1[-1, 3] and k1[-3, 3] <= ext * 1.0005:
                return True, c[4], 'tre minimi crescenti dopo la lunga discesa'
            if s > 0 and k1[-3, 2] > k1[-2, 2] > k1[-1, 2] and k1[-3, 2] >= ext * 0.9995:
                return True, c[4], 'tre massimi decrescenti dopo la lunga salita'
        if eta >= 6 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'tenuta_4h_ema5':
        k4 = chiusa(K, '4h')
        if len(k4) and k4[-1, 0] + H4 == t and eta >= M5 and (k4[-1, 4] - ema(k4[:, 4], 5)[-1]) * s < 0:
            return True, k4[-1, 4], 'chiusura 4H oltre EMA5 (stop di Bull)'
        if eta >= 36 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'tp_fisso_lungo':
        if eta >= 8 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'tp_fisso':
        if eta >= 2 * H1:
            return True, c[4], 'tempo massimo'
    elif g == 'finta_nasdaq':
        if nuova5 and eta >= M5 and (k5[-1, 4] - ema(k5[:, 4], 10)[-1]) * s < 0:
            return True, k5[-1, 4], 'chiusura 5M oltre EMA10 (stop di Bull)'
    elif g == 'ema10_30m_poi_inversione_5m':
        if nuova30 and (k30[-1, 4] - ema(k30[:, 4], 10)[-1]) * s < 0:
            return True, k30[-1, 4], 'chiusura 30M sotto EMA10 (stop di Bull)'
        if nuova5 and tr['mfe'] >= 2.0:
            u = k5[-1]
            if (u[4] - u[1]) * s < 0 and (u[4] - ema(k5[:, 4], 10)[-1]) * s < 0:
                return True, u[4], 'candela 5M d\'inversione sotto la 10 dopo lo strappo'
    elif g == 'corri_fino_al_livello':
        if tr.get('al_livello') and nuova5 and t - tr['al_livello'] >= 2 * M5:
            return True, k5[-1, 4], 'livello raggiunto, la candela dopo non ha fatto il nuovo massimo'
        if nuova30 and (k30[-1, 4] - ema(k30[:, 4], 60)[-1]) * s < 0:
            return True, k30[-1, 4], 'chiusura 30M sotto EMA60'
    if eta >= 48 * H1:
        return True, c[4], 'tempo massimo 48h'
    return False, None, ''
