"""Tecniche di Bull: UNA PER OGNI TRADE (o famiglia di trade identici) che Bull ha mostrato.
Ogni tecnica e' a se': ha il suo riconoscimento, il suo livello, il suo trigger, il suo stop, il suo target e la sua
gestione. Non condividono livelli ne' soglie con le altre, e ognuna ha il suo conto di carta: cambiare una tecnica
non puo' cambiare le altre. Le funzioni di conformazioni.py usate qui sono solo strumenti di lettura (candele, EMA, volume).
Ogni tecnica porta con se' l'esempio di Bull da cui nasce (campo 'esempio') e viene verificata su quel trade."""
import numpy as np
from datetime import datetime, timezone
import conformazioni as C
from conformazioni import chiusa, ema, setup, tondo_oltre, M1, M5, M30, H1

TECNICHE = []


def tecnica(id, nome, esempio):
    def reg(f):
        f.id, f.nome, f.esempio = id, nome, esempio
        TECNICHE.append(f)
        return f
    return reg


def _cluster_30m(k30, tipo, ref, tol=0.004, n=96, minimo=3):
    """Livello a 30M con almeno `minimo` tocchi (massimi o minimi entro `tol`) piu' vicino al prezzo `ref`,
    dalla parte giusta (i massimi sopra, i minimi sotto). Ritorna (prezzo_estremo, tocchi)."""
    k = k30[-n:]
    v = k[:, 2] if tipo == 'massimo' else k[:, 3]
    best = None
    for p in v:
        vic = v[np.abs(v / p - 1) < tol]
        if len(vic) >= minimo:
            est = float(vic.max() if tipo == 'massimo' else vic.min())
            if (tipo == 'massimo' and not ref * 0.985 <= est <= ref * 1.05) or (tipo == 'minimo' and not ref * 0.95 <= est <= ref * 1.015):
                continue
            if best is None or abs(est / ref - 1) < abs(best[0] / ref - 1):
                best = (est, len(vic))
    return best


def _ok(K, mov_min=None, mov_max=None, pd_min=None, vx_min=None, r8_min=None, r8_max=None, o5=False):
    """Condizioni di contesto che distinguono il setup di Bull da quelli solo simili (valgono per tutte le monete)."""
    d, k5, k1 = chiusa(K, '1d'), chiusa(K, '5m'), K['1m']
    if len(d) < 3 or len(k5) < 70 or len(k1) < 30:
        return False
    p = k1[-1, 4]; mov = C.mov24(K); pd = (p / d[-1, 4] - 1) * 100
    if mov_min is not None and mov < mov_min: return False
    if mov_max is not None and mov > mov_max: return False
    if pd_min is not None and pd < pd_min: return False
    if vx_min is not None and C.vol_x(k1) < vx_min: return False
    r8 = (k5[-8:, 2].max() / k5[-8:, 3].min() - 1) * 100
    if r8_min is not None and r8 < r8_min: return False
    if r8_max is not None and r8 > r8_max: return False
    if o5:
        c = k5[:, 4]
        if not (ema(c, 5)[-1] > ema(c, 10)[-1] > ema(c, 60)[-1]): return False
    return True


# ---------------------------------------------------------------------------------------------------- SLX 03/06

def _top(K, lato, d_ext=None, h4_opp=None, m30_opp=None, m30_opp_max=None, m30_ext=None, h1_opp=None):
    """Scala top-down di Bull: prima i time frame grandi (daily, 4H, 1H), poi il segnale.
    ext = distanza % dalla EMA10 (in valore assoluto); opp = quante delle ultime candele chiudono dal lato opposto alla EMA5 rispetto al trade."""
    s = 1 if lato == 'long' else -1
    def opp(tf, n):
        x = chiusa(K, tf)
        if len(x) < 12: return None
        e = ema(x[:, 4], 5); return int((((x[-n:, 4] - e[-n:]) * s) < 0).sum())
    def ext(tf):
        x = chiusa(K, tf)
        if len(x) < 12: return None
        return abs(float(K['1m'][-1, 4]) / ema(x[:, 4], 10)[-1] - 1) * 100
    if d_ext is not None:
        v = ext('1d')
        if v is None or v < d_ext: return False
    if m30_ext is not None:
        v = ext('30m')
        if v is None or v < m30_ext: return False
    if h4_opp is not None:
        v = opp('4h', 6)
        if v is None or v < h4_opp: return False
    if h1_opp is not None:
        v = opp('1h', 8)
        if v is None or v < h1_opp: return False
    if m30_opp is not None:
        v = opp('30m', 12)
        if v is None or v < m30_opp: return False
    if m30_opp_max is not None:
        v = opp('30m', 12)
        if v is None or v > m30_opp_max: return False
    return True


@tecnica('SLX_ICO_3TOCCO_30M', 'Short su livello 30M a 3 tocchi verso il minimo della prima candela daily (ICO)',
         dict(trade='2026-06-03 SLX', lato='short', entrata=0.3309, uscita=0.2902))
def t_slx(K, liv=None):
    d, k30, k5, k1 = chiusa(K, '1d'), chiusa(K, '30m'), chiusa(K, '5m'), K['1m']
    if not (2 <= len(d) <= 15) or len(k30) < 40 or len(k5) < 40 or len(k1) < 30:
        return None
    ico = float(d[0, 3])                      # minimo della prima candela giornaliera (tecnica ICO)
    ult = k30[-3:, 3]                         # pavimento a 30M: le ultime 3 candele toccano lo stesso livello (3o tocco)
    if ult.max() / ult.min() - 1 > 0.004:
        return None
    pav, tocchi = float(ult.min()), 3
    p = k1[-1, 4]
    if pav < ico * 1.05 or not (pav <= p <= pav * 1.007):
        return None
    if (k5[-3:, 4] < ema(k5[:, 4], 10)[-3:]).sum() < 2:
        return None
    if not ema(k30[:, 4], 5)[-1] < ema(k30[:, 4], 10)[-1]:      # a 30M la 5 e' gia' sotto la 10: il ribasso e' iniziato
        return None
    trig = pav * 0.9992
    stop = min(max(k5[-6:, 2].max(), pav * 1.012), pav * 1.022)
    return setup('SLX_ICO_3TOCCO_30M', 'short', trig, stop, 'strappo_verso_livello',
                 f"Come SLX: pavimento 30M a {pav:.6g} (3o tocco) rotto con volume, in strada verso il minimo della prima candela daily (ICO) {ico:.6g}",
                 f"pavimento 30M {pav:.6g} (3 tocchi)", tondo_oltre(ico, 'short'), scade=10 * M1,
                 extra=dict(vol_min=4.0, entra_a_chiusura=True, livello_p=pav))


# -------------------------------------------------------------------------------------------------- VELVET 14/07
@tecnica('VELVET_3TOCCO_30M_DAILY', 'Long sul ritest di un livello 30M a 3 tocchi rotto, sotto un livello daily fintato',
         dict(trade='2026-07-14 VELVET', lato='long', entrata=0.63961, uscita=0.66609))
def t_velvet(K, liv=None):
    if not _ok(K, mov_min=14):
        return None
    d, k30, k5, k1 = chiusa(K, '1d'), chiusa(K, '30m'), chiusa(K, '5m'), K['1m']
    if len(d) < 3 or len(k30) < 40 or len(k5) < 40 or len(k1) < 80:
        return None
    cl = _cluster_30m(k30, 'massimo', k1[-1, 4])
    if not cl:
        return None
    L30, tocchi = cl
    dh = float(d[-1, 2])                      # massimo di ieri = livello daily fintato appena sopra
    if not (0.002 < dh / L30 - 1 < 0.015):
        return None
    v = k1[:, 5]; n = len(k1)
    rotto = False                              # rottura del 30M con volume negli ultimi 10 minuti (non nelle ultime 3)
    for i in range(n - 10, n - 3):
        if k1[i, 2] >= L30 * 1.002 and v[i] >= 4 * max(v[i - 48:i].mean(), 1e-9):
            rotto = True
    ritest = L30 * 0.996 <= k1[-3:, 3].min() <= L30 * 1.003 and L30 * 1.002 <= k1[-1, 4] <= L30 * 1.012
    if not (rotto and ritest):
        return None
    trig = k1[-1, 4]
    stop = min(k1[-3:, 3].min() * 0.9985, L30 * 0.995)
    return setup('VELVET_3TOCCO_30M_DAILY', 'long', trig, stop, 'tp_fisso',
                 f"Come VELVET: livello 30M {L30:.6g} ({tocchi} tocchi) rotto con volume, ritest che tiene, sotto il massimo daily fintato {dh:.6g}",
                 f"livello 30M {L30:.6g} ({tocchi} tocchi) + daily {dh:.6g}", trig * 1.04, scade=10 * M1,
                 extra=dict(livello_p=L30))


# ------------------------------------------------------------------------------------------------ MU 16/07 (Nasdaq)
TITOLI_NASDAQ = {'MU', 'SOXL', 'SPACEX', 'ARM', 'SKHYNIX', 'NVDA', 'TSLA', 'AMD', 'AAPL', 'MSFT', 'META', 'GOOGL', 'AMZN'}


def apertura_nasdaq(t):
    dt = datetime.fromtimestamp(t / 1000, timezone.utc)
    estate = (dt.month, dt.day) >= (3, 15) and (dt.month, dt.day) < (11, 2)
    a = dt.replace(hour=13 if estate else 14, minute=30, second=0, microsecond=0)
    return int(a.timestamp() * 1000)


@tecnica('NASDAQ_VIAGRA_SHORT_MINIMO_FINTATO', 'Long prima dell\'apertura Nasdaq: Viagra short 5M con secondo minimo fintato e rimangiato',
         dict(trade='2026-07-16 MU', lato='long', entrata=859, uscita=874))
def t_mu_nasdaq(K, liv=None):
    if not _top(K, 'long', m30_opp=9, h1_opp=6):
        return None
    if not _ok(K, mov_max=-10):
        return None
    t = K['t']; ap = apertura_nasdaq(t)
    if K.get('sym') not in TITOLI_NASDAQ:
        return None
    if not (ap - 45 * M1 <= t < ap):
        return None
    k5, k30, k1 = chiusa(K, '5m'), chiusa(K, '30m'), K['1m']
    if len(k5) < 60 or len(k30) < 20:
        return None
    e5, e10 = ema(k5[:, 4], 5), ema(k5[:, 4], 10)
    if (k5[-12:, 4] < e5[-12:]).sum() < 8:    # mega Viagra short a 5M
        return None
    m2 = k5[-8:, 3].min(); m1 = k5[-20:-8, 3].min()
    if not (m2 < m1 * 0.9995):                 # secondo minimo fintato sotto il primo
        return None
    if not (k5[-1, 4] < k5[-1, 1] and k5[-1, 2] >= e10[-1] * 0.999):   # candelina rossa che testa la EMA10 dal basso (il test di Bull)
        return None
    trig = max(e10[-1], m1) * 1.0003           # si entra quando rimangia il livello e riprende la 10
    gruppo = max(ema(k30[:, 4], 10)[-1], ema(k5[:, 4], 60)[-1], ema(chiusa(K, '1h')[:, 4], 5)[-1])
    tgt = gruppo * 1.003                        # limit appena sopra il gruppo di EMA
    if (tgt / trig - 1) < 0.008 or k1[-1, 4] > trig * 1.004:
        return None
    return setup('NASDAQ_VIAGRA_SHORT_MINIMO_FINTATO', 'long', trig, m2 * 0.999, 'finta_nasdaq',
                 f"Come MU 16/07: Viagra short a 5M che sta per rompersi, candelina rossa che testa la EMA10 (secondo minimo {m2:.6g} fintato sotto {m1:.6g}), poi la supera: long prima dell'apertura del Nasdaq, stop se una 5M chiude sotto la EMA10",
                 f"minimo fintato {m2:.6g} sotto {m1:.6g}", tgt, scade=30 * M1,
                 extra=dict(livello_p=m1, esci_alle=ap + M1))


# ---------------------------------------------------------------------------------------------------- BTC 05/06
@tecnica('BTC_3TOCCO_1H_ROTTURA_MINIMO_IERI', 'Short sulla rottura del 3o tocco a 1H, che coincide con il minimo di ieri',
         dict(trade='2026-06-05 BTC', lato='short', entrata=61300, uscita=60695.4))
def t_btc(K, liv=None):
    if not _ok(K, vx_min=4, r8_max=5):
        return None
    d, k1h, k5, k1 = chiusa(K, '1d'), chiusa(K, '1h'), chiusa(K, '5m'), K['1m']
    if len(d) < 3 or len(k1h) < 30 or len(k5) < 40 or len(k1) < 30:
        return None
    yl = float(d[-1, 3]); p = k1[-1, 4]
    if not (yl <= p <= yl * 1.006):
        return None
    tocchi = int((np.abs(k1h[-72:, 3] / yl - 1) < 0.0025).sum())      # tocchi del livello sul grafico a 1H
    if tocchi != 2:                                              # i 2 tocchi gia' fatti + quello di adesso = TERZO tocco
        return None
    if (k5[-3:, 4] < ema(k5[:, 4], 10)[-3:]).sum() < 2:
        return None
    trig = yl * 0.9993
    stop = min(max(k5[-6:, 2].max(), yl * 1.008), yl * 1.015)
    passo = 10 ** np.floor(np.log10(yl))
    tgt = float(np.floor(yl / passo) * passo * 1.0)                   # numero tondo sotto il livello (60.000)
    return setup('BTC_3TOCCO_1H_ROTTURA_MINIMO_IERI', 'short', trig, stop, 'strappo_30m',
                 f"Come BTC 05/06: terzo tocco a 1H sul minimo di ieri {yl:.6g} ({tocchi + 1} tocchi) rotto con volume",
                 f"1H terzo tocco = minimo di ieri {yl:.6g}", tgt, scade=10 * M1, extra=dict(livello_p=yl))


# ---------------------------------------------------------------------------------------------------- BEAT 28/06
@tecnica('BEAT_BAD_DAILY_RITEST_RIMANGIATO', 'Long al ritest del massimo di una BAD daily rotto e rimangiato',
         dict(trade='2026-06-28 BEAT', lato='long', entrata=2.7079, uscita=2.8723))
def t_beat(K, liv=None):
    if not _ok(K, mov_min=15, pd_min=3):
        return None
    d, k5, k30, k1 = chiusa(K, '1d'), chiusa(K, '5m'), chiusa(K, '30m'), K['1m']
    if len(d) < 10 or len(k5) < 70 or len(k30) < 30 or len(k1) < 90:
        return None
    lw = k1[-30:, 3]                                              # terzo tocco (a 1M) di un pavimento: 3 minimi locali entro 0,25%
    mins = [i for i in range(1, len(lw) - 1) if lw[i] < lw[i - 1] and lw[i] < lw[i + 1]]
    if len(lw) < 30 or not mins or mins[-1] != len(lw) - 2:         # il terzo minimo e' appena stato confermato
        return None
    ult = [lw[i] for i in mins[-3:]]
    if len(ult) < 3 or max(ult) / min(ult) - 1 > 0.0025:
        return None
    c30 = k30[:, 4]; e5_30, e10_30 = ema(c30, 5), ema(c30, 10)
    if not (c30[-1] > e10_30[-1] and c30[-1] > e5_30[-1]):       # l'ultima 30M ha ricostruito: sopra EMA5 e 10
        return None
    if not c30[-2] < e10_30[-2]:                                 # la finta: la 30M subito prima ha chiuso sotto la 10 (poi ricostruisce)
        return None
    if False:
        return None
    p = k1[-1, 4]
    c5 = k5[:, 4]; e5, e10, e60 = ema(c5, 5), ema(c5, 10), ema(c5, 60)
    if not (e5[-1] > e10[-1] > e60[-1]):
        return None
    best = None
    for l in (liv if liv is not None else C.livelli(K)):
        L = l['p']
        if l['tf'] != '1d' or l['tocchi'] < 2 or 'ieri' in l['tipo'] or not (L * 1.0005 <= p <= L * 1.03):
            continue
        sopra = [x['p'] for x in (liv or []) if x['tf'] in ('1d', '1w') and L * 1.03 < x['p'] < L * 1.12]
        up = min(sopra) if sopra else L * 1.0677                 # senza livello vicino sopra: movimento misurato come in BEAT (+6,8%)
        if best is None or abs(L / p - 1) < abs(best[0] / p - 1):
            best = (L, up, l['tocchi'])
    if not best:
        return None
    L, up, tocchi = best
    trig = p
    tgt = trig + 0.90 * (up - trig)                               # Bull esce al 90% della strada verso il livello sopra
    return setup('BEAT_BAD_DAILY_RITEST_RIMANGIATO', 'long', trig, trig * 0.98, 'tp_fisso',
                 f"Come BEAT: BAD daily {L:.6g} fintato, la 30M ricostruisce sopra la 10 e si forma un terzo tocco long (pavimento a 1M): entro in anticipo, verso {up:.6g}",
                 f"BAD daily {L:.6g} ({tocchi} tocchi) + finta 30M", tgt, scade=2 * M1, extra=dict(limite=True, livello_p=L))


# ---------------------------------------------------------------------------------------------------- ALLO 29/05
@tecnica('ALLO_VIAGRA_30M_SOTTO_MASSIMO_IERI', 'Long con mega Viagra 30M e daily esteso: entra appena sotto il massimo di ieri',
         dict(trade='2026-05-29 ALLO', lato='long', entrata=0.16704, uscita=0.17263))
def t_allo(K, liv=None):
    if not _top(K, 'long', d_ext=40, m30_opp_max=3):
        return None
    if not _ok(K, mov_min=20, r8_min=4, o5=True):
        return None
    d, k30, k1 = chiusa(K, '1d'), chiusa(K, '30m'), K['1m']
    if len(d) < 3 or len(k30) < 70 or len(k1) < 30:
        return None
    if C.mov24(K) < 25 or not C.viagra(k30, 'long', 6):           # daily esteso + mega Viagra a 30M
        return None
    yh = float(d[-1, 2]); p = k1[-1, 4]
    if not (0.005 < yh / p - 1 < 0.035):
        return None
    trig = yh * 0.9967
    tgt = trig * 1.0335
    return setup('ALLO_VIAGRA_30M_SOTTO_MASSIMO_IERI', 'long', trig, trig * 0.978, 'strappo_rapido',
                 f"Come ALLO: daily esteso, mega Viagra 30M che non cede, ingresso appena sotto il massimo di ieri {yh:.6g}",
                 f"massimo di ieri {yh:.6g}", tgt, scade=15 * M1, extra=dict(livello_p=yh))


# ---------------------------------------------------------------------------------------------------- SNXX 14/08
@tecnica('SNXX_STRAPPO_SOTTO_3TOCCO', 'Long: strappo dal range stretto a 5M sotto il livello daily di terzo tocco',
         dict(trade='2026-08-14 SNXX', lato='long', entrata=14.8, uscita=15.39))
def t_snxx(K, liv=None):
    if not _top(K, 'long', d_ext=20, h4_opp=0, m30_ext=0.5):
        return None
    if not _ok(K, mov_min=20):
        return None
    d, k5, k1 = chiusa(K, '1d'), chiusa(K, '5m'), K['1m']
    if len(d) < 3 or len(k5) < 70 or len(k1) < 90:
        return None
    r = k5[-8:]
    alto, basso = r[:, 2].max(), r[:, 3].min()
    if alto / basso - 1 > 0.012:                                   # range compresso a 5M
        return None
    yh = float(d[-1, 2]); p = k1[-1, 4]
    if not (0.004 < yh / alto - 1 < 0.015):                         # livello daily (terzo tocco) subito sopra
        return None
    trig = alto * 1.0015
    return setup('SNXX_STRAPPO_SOTTO_3TOCCO', 'long', trig, basso * 0.999, 'strappo_rapido',
                 f"Come SNXX: range compresso a 5M {basso:.6g}-{alto:.6g} sotto il massimo daily {yh:.6g}, strappo con volume",
                 f"massimo di ieri {yh:.6g}", trig * 1.04, scade=10 * M1, extra=dict(livello_p=yh))


# -------------------------------------------------------------------------------------------------- MU 26/05
@tecnica('MU_3ROSSE_5M_TEST_EMA10', 'Long: 30M dritto per dritto, 3 candele rosse a 5M che testano la EMA10, ingresso sulla rottura dell\'ultima rossa',
         dict(trade='2026-05-26 MU', lato='long', entrata=814.92, uscita=848.96))
def t_mu26(K, liv=None):
    if not _ok(K, pd_min=3):
        return None
    k30, k5, k1 = chiusa(K, '30m'), chiusa(K, '5m'), K['1m']
    if len(k30) < 70 or len(k5) < 70 or len(k1) < 30:
        return None
    if not C.viagra(k30, 'long', 6):                                  # a 30M e' "dritto per dritto"
        return None
    c5 = k5[:, 4]; e5, e10, e60 = ema(c5, 5), ema(c5, 10), ema(c5, 60)
    if not (e5[-1] > e10[-1] > e60[-1]):
        return None
    u = k5[-3:]
    if not (u[:, 4] < u[:, 1]).all():                                 # 3 candele rosse a 5M
        return None
    if u[:, 3].min() > e10[-1] * 1.003:                               # che arrivano a testare la EMA10
        return None
    trig = float(u[-1, 2]) * 1.00025                                  # rottura del massimo dell'ultima rossa
    lv = liv if liv is not None else C.livelli(K)
    if not any(x['tf'] in ('1d', '1w') and x.get('tocchi', 0) >= 2 and trig < x['p'] <= trig * 1.01 for x in lv):   # livello daily di TERZO tocco (gia' toccato 2 volte) subito sopra (entro l'1%)
        return None
    dd = chiusa(K, '1d')
    if len(dd) >= 62:
        e60d = float(ema(dd[:, 4], 60)[-1])
        if trig < e60d <= trig * 1.0418:                                  # EMA60 daily in testa, sul percorso verso il target: Bull non entra
            return None
    stop = float(u[:, 3].min()) * 0.9995
    ex = {}
    if K.get('sym') in TITOLI_NASDAQ:                                 # titolo: esce 10 minuti dopo l'apertura del Nasdaq
        ap = apertura_nasdaq(K['t'])
        if K['t'] >= ap + 60 * M1:
            return None
        ex = dict(esci_alle=ap + 10 * M1)
        tgt = trig * 1.06
    else:
        tgt = trig * 1.0418
    return setup('MU_3ROSSE_5M_TEST_EMA10', 'long', trig, stop, 'tp_fisso',
                 "Come MU 26/05: 30M dritto per dritto, 3 candele rosse a 5M che testano la EMA10: long sulla rottura dell'ultima rossa",
                 f"EMA10 5M {e10[-1]:.6g} testata", tgt, scade=15 * M1, extra=dict(livello_p=float(e10[-1]), **ex))


# ----------------------------------------------------------------------------------------------- ESPORTS 01/11 (2)
@tecnica('ESPORTS2_FINTA_NUOVA_4H', 'Short: daily estesissimo, nuova candela 4H che fa un nuovo massimo e torna giu\' (finta); stop al massimo della candela',
         dict(trade='2026-11-01 ESPORTS#2', lato='short', entrata=0.021454, uscita=0.01911))
def t_esports2(K, liv=None):
    k4, k5, k1 = chiusa(K, '4h'), chiusa(K, '5m'), K['1m']
    if len(k4) < 5 or len(k5) < 70 or len(k1) < 300 or C.mov24(K) < 25:
        return None
    t = K['t']; inizio = (t // (4 * H1)) * (4 * H1)
    if not (0 < t - inizio <= 60 * M1) or C.mov24(K) < 100:                                 # appena iniziata la nuova candela 4H
        return None
    nuova = k1[k1[:, 0] >= inizio]
    if len(nuova) < 5:
        return None
    mx = float(nuova[:, 2].max())
    if mx <= float(k4[-1, 2]):                                          # nuovo massimo oltre la candela 4H precedente
        return None
    p = k1[-1, 4]
    if k5[-1, 2] < mx * 0.9999:                                          # la 5M del massimo deve essere chiusa
        return None
    e5 = ema(k5[:, 4], 5)[-1]
    if not (p > e5 and p < mx * 0.98):                                  # e' gia' tornato giu' dal massimo
        return None
    stop = mx
    trig = e5 * 0.9985
    return setup('ESPORTS2_FINTA_NUOVA_4H', 'short', trig, stop, 'finta_30m',
                 f"Come ESPORTS: daily estesissimo, la nuova candela 4H ha fatto il massimo {mx:.6g} oltre la precedente e torna giu' (finta); short con stop sul massimo",
                 f"massimo fintato {mx:.6g} (nuova 4H)", trig * 0.90, scade=30 * M1, extra=dict(rischio_max=5.5))


# ------------------------------------------------------------------------------------------------- SKHYNIX 31/07
@tecnica('SKHYNIX_VIAGRA_30M_MASSIMO_FALLITO', 'Short: mega Viagra a 30M dopo una salita enorme; la candela 30M non rifa il massimo e inverte; target prima della EMA10 30M',
         dict(trade='2026-07-31 SKHYNIX', lato='short', entrata=1203.02, uscita=1175))
def t_skhynix(K, liv=None):
    if not _top(K, 'short', m30_opp=9):
        return None
    d, k30, k1 = chiusa(K, '1d'), chiusa(K, '30m'), K['1m']
    if len(d) < 3 or len(k30) < 70 or len(k1) < 40 or not C.viagra(k30, 'long', 6):
        return None
    t = K['t']; ini = (t // M30) * M30
    cur = k1[k1[:, 0] >= ini]
    if len(cur) < 6:
        return None
    if t - ini < 24 * M1:                                            # Bull ha comprato a 26 minuti su 30: aspetta che la candela 30M sia quasi chiusa
        return None
    H30 = float(cur[:, 2].max()); iH = int(np.argmax(cur[:, 2]))
    p = k1[-1, 4]; e10 = ema(np.append(k30[:, 4], p), 10)[-1]       # EMA10 30M con la candela in formazione, come sul grafico di Bull
    if not (p / e10 - 1 >= 0.02):                                    # salita enorme: prezzo lontano dalla EMA10 30M
        return None
    if C.mov24(K) < 28 or not (len(cur) - 1 - iH >= 4):              # il massimo della candela 30M e' fermo da almeno 4 minuti
        return None
    if not (0.005 <= H30 / p - 1 <= 0.009):                          # ha fallito il rilancio: prezzo appena sotto il massimo
        return None
    if H30 < k30[-1, 2] * 1.005:                                     # la candela 30M ha fatto un nuovo massimo (spike) oltre la precedente e poi non l'ha rifatto
        return None
    if not (k1[-1, 4] < k1[-2, 4]):                                  # ultima candela 1M rossa
        return None
    trig = k1[-1, 3] * 0.9999                                        # rottura del minimo dell'ultima 1M
    return setup('SKHYNIX_VIAGRA_30M_MASSIMO_FALLITO', 'short', trig, H30 * 1.001, 'tp_fisso',
                 f"Come SKHYNIX: mega Viagra a 30M, massimo {H30:.6g} non rifatto, inversione: short, target prima della EMA10 30M",
                 f"massimo 30M {H30:.6g} non rifatto", e10 * 1.003, scade=3 * M1, extra=dict(livello_p=H30))


# ------------------------------------------------------------------------------------------------------- ICNT 03/08
@tecnica('ICNT_VIAGRA_5M_HAMMER_FALLITO', 'Short: 30M estremamente esteso, Viagra a 5M, candela hammer che prova un nuovo massimo e non ce la fa, la candela dopo chiude sotto la EMA5; target sul livello sotto',
         dict(trade='2026-08-03 ICNT', lato='short', entrata=0.1849, uscita=0.1751))
def t_icnt(K, liv=None):
    if not _top(K, 'short', d_ext=20, m30_ext=10):
        return None
    k5, k30, k1 = chiusa(K, '5m'), chiusa(K, '30m'), K['1m']
    if len(k5) < 70 or len(k30) < 70 or len(k1) < 30:
        return None
    p = k1[-1, 4]
    e10_30 = ema(np.append(k30[:, 4], p), 10)[-1]
    if p / e10_30 - 1 < 0.08:                                        # 30M estremamente esteso
        return None
    c5 = k5[:, 4]; e5, e10, e60 = ema(c5, 5), ema(c5, 10), ema(c5, 60)
    if (c5[-14:-2] > e5[-14:-2]).sum() < 9 or not (e5[-1] > e10[-1] > e60[-1]):   # Viagra a 5M
        return None
    h, ult = k5[-2], k5[-1]
    if not (h[2] >= k5[-14:-2, 2].max() * 1.0005 and h[4] < h[1]):   # candela che prova un nuovo massimo e chiude rossa (hammer fallito)
        return None
    sup = (h[2] - max(h[1], h[4])) / h[2]; inf = (min(h[1], h[4]) - h[3]) / h[2]
    if not (inf >= 0.01 and inf > 2 * sup):                          # forma di hammer: lunga ombra sotto, poca sopra
        return None
    if not (ult[4] < ult[1] and ult[4] < e5[-1]):                    # la candela dopo e' rossa e chiude sotto la EMA5
        return None
    sotto = [l['p'] for l in (liv or []) if l['p'] < p * 0.975]
    tgt = max(sotto) * 0.999 if sotto else p * 0.95                 # primo livello (daily/4H/settimanale) sotto, a distanza utile
    trig = p * 1.001
    stop = max(k5[-3:, 2].max() * 1.001, trig * 1.012)
    return setup('ICNT_VIAGRA_5M_HAMMER_FALLITO', 'short', trig, stop, 'stop_ema5_5m_target_ema',
                 "Come ICNT: 30M estremamente esteso, Viagra a 5M, hammer che non fa il nuovo massimo, la candela dopo chiude sotto la EMA5: short",
                 f"massimo 5M {h[2]:.6g} non tenuto", tgt, scade=3 * M1, extra=dict(limite=True, livello_p=float(h[2])))


# ------------------------------------------------------------------------------------------------------ MU 13/07
@tecnica('MU13_FINTA_LIVELLO_SHORT_30M', 'Long: livello a 2 tocchi a 30M (dove gli short entrano) bucato con una finta e ripreso; ingresso sul ritest, stop sotto il minimo della finta, target prima della EMA10 1H',
         dict(trade='2026-07-13 MU', lato='long', entrata=916.66, uscita=932.49))
def t_mu13(K, liv=None):
    if not _top(K, 'long', m30_opp=9, h1_opp=6):
        return None
    k30, k1h, k1 = chiusa(K, '30m'), chiusa(K, '1h'), K['1m']
    if len(k30) < 70 or len(k1h) < 30 or len(k1) < 40:
        return None
    p = k1[-1, 4]
    lows = k30[-24:, 3]
    cl = None
    for v in lows:                                                   # livello: almeno 2 minimi a 30M entro 0,15%, quello piu' vicino al prezzo
        vic = lows[np.abs(lows / v - 1) < 0.0015]
        if len(vic) >= 2:
            c = float(vic.max())
            if cl is None or abs(c / p - 1) < abs(cl / p - 1):
                cl = c
    if cl is None or not (cl * 0.9995 <= p <= cl * 1.008) or cl > lows.min() * 1.0015:   # il livello e' il minimo dell'ultimo tratto (dove gli short aspettano la rottura)
        return None
    if not (k30[-1, 3] > cl * 1.002):                                # l'ultima 30M ha tenuto il livello (minimo piu' alto): non e' una discesa ancora in corso
        return None
    w = k1[-10:]
    mn = float(w[:, 3].min())
    if not (mn <= cl * 0.9985):                                      # la finta: ha bucato il livello di almeno 0,15% negli ultimi 10 minuti
        return None
    e10_30 = ema(np.append(k30[:, 4], p), 10)[-1]
    e10_1h = ema(np.append(k1h[:, 4], p), 10)[-1]
    if not (e10_30 * 0.99 <= p < e10_30 and e10_1h / p - 1 >= 0.01):  # appena sotto la EMA10 30M (entro 1%), con spazio fino alla EMA10 1H
        return None
    if k30[-6:, 2].max() / k30[-6:, 3].min() - 1 > 0.0175:           # 30M compresso (poca escursione nelle ultime 3 ore)
        return None
    trig = cl * 1.0011
    return setup('MU13_FINTA_LIVELLO_SHORT_30M', 'long', trig, mn * 0.9995, 'tp_fisso',
                 f"Come MU 13/07: livello {cl:.6g} a 2 tocchi (30M) bucato con una finta e ripreso: long sul ritest, stop sotto il minimo della finta",
                 f"livello 30M {cl:.6g} (2 tocchi) + finta", e10_1h * 0.9985, scade=6 * M1, extra=dict(limite=True, livello_p=cl))


# ---------------------------------------------------------------------------------------------------- H 17/08
@tecnica('H_CAPITOLAZIONE_5M_ROTTURA_MAX', 'Long dopo capitolazione: moneta -25% in 24h, 5M in Viagra short, minimo formato e rottura del massimo dell\'ultima 5M; target verso la EMA10 5M',
         dict(trade='2026-08-17 H', lato='long', entrata=0.110627, uscita=0.1149))
def t_h(K, liv=None):
    if not _top(K, 'long', h4_opp=3):
        return None
    k5, k1 = chiusa(K, '5m'), K['1m']
    if len(k5) < 70 or len(k1) < 30 or C.mov24(K) > -25:
        return None
    c = k5[:, 4]; e5, e10, e60 = ema(c, 5), ema(c, 10), ema(c, 60)
    if not (e5[-1] < e10[-1] < e60[-1]):                              # 5M in Viagra short (la discesa e' ancora tutta sotto le EMA)
        return None
    w = k5[-12:]
    im = int(np.argmin(w[:, 3]))
    if not (3 <= len(w) - 1 - im <= 9):                               # il minimo e' gia' alle spalle di 3-9 candele: i minimi dopo sono piu' alti
        return None
    p = k1[-1, 4]
    if p / e10[-1] - 1 > -0.03:                                        # ancora ben sotto la EMA10 5M
        return None
    ult = k5[-1]
    trig = float(ult[2]) * 0.9995
    if not (p < trig and p > w[im, 3] * 1.01):
        return None
    stop = float(k5[-3:, 3].min()) * 0.9995
    return setup('H_CAPITOLAZIONE_5M_ROTTURA_MAX', 'long', trig, stop, 'tp_fisso',
                 "Come H 17/08: dopo la capitolazione il 5M ha fatto minimo e minimi piu' alti, long sulla rottura del massimo dell'ultima 5M",
                 "massimo ultima 5M", trig + 0.78 * (e10[-1] - trig), scade=8 * M1)


# ---------------------------------------------------------------------------------------------------- SOXL 01/09
@tecnica('SOXL_BAD_SHORT_4H_RIMBALZO_SOTTO_EMA', 'Short: dopo il bad short daily, la 4H in formazione scende forte; il prezzo resta sotto EMA5/10 a 30M; stop = chiusura 4H sopra EMA5, target = misura dello spike',
         dict(trade='2026-09-01 SOXL', lato='short', entrata=108.69, uscita=101.3))
def t_soxl(K, liv=None):
    k30, k4, d, k1 = chiusa(K, '30m'), K['4h'], chiusa(K, '1d'), K['1m']
    if len(k30) < 70 or len(k4) < 12 or len(d) < 4 or len(k1) < 40:
        return None
    p = float(k1[-1, 4])
    if not (p < k4[-1, 1] * 0.97):                                   # la 4H in formazione ha gia' perso almeno il 3%
        return None
    c4 = np.append(chiusa(K, '4h')[:, 4], p)
    e5_4 = ema(c4, 5)[-1]
    if not (0.01 <= e5_4 / p - 1 <= 0.04):                            # ancora sotto la EMA5 4H, con la EMA5 non lontana
        return None
    k5 = chiusa(K, '5m'); c5 = k5[:, 4]
    f5, f10, f60 = ema(c5, 5), ema(c5, 10), ema(c5, 60)
    # le EMA 5 e 10 a 5M si appiattiscono e la 5 scende sotto la 10 (appena incrociata): il prezzo e' sul loro ritest, con la 60 lontana sopra
    if not (f5[-1] <= f10[-1] * 1.0001 and f5[-2] <= f10[-2] * 1.0001 and f5[-3] > f10[-3] and abs(p / f10[-1] - 1) <= 0.0025 and f60[-1] / p - 1 >= 0.015):
        return None
    mx = float(d[-3:, 2].max())
    if not (0.04 <= mx / p - 1 <= 0.10):                              # reduce dal massimo (spike) degli ultimi 3 giorni
        return None
    dd = d[-1]
    if not ((dd[2] - max(dd[1], dd[4])) / max(dd[2] - dd[3], 1e-9) >= 0.25):     # daily di ieri con coda sopra (bad short)
        return None
    trig = p * 0.9999
    tgt = p - 1.1 * (mx - p)
    return setup('SOXL_BAD_SHORT_4H_RIMBALZO_SOTTO_EMA', 'short', trig, e5_4 * 1.003, 'tenuta_4h_ema5',
                 "Come SOXL 01/09: bad short daily, 4H in discesa, prezzo sotto EMA5/10 a 30M; stop con chiusura 4H oltre EMA5",
                 f"massimo 3 giorni {mx:.6g}", tgt, scade=3 * M1)


# ---------------------------------------------------------------------------------------------------- SPACEX 05/08
@tecnica('SPACEX_COMPRESSIONE_5M_ROTTURA_VOLUME', 'Short: EMA 5/10/60 a 5M compresse in un range stretto, 5M di volume enorme che rompe il minimo: short sulla continuazione, uscita alla chiusura 5M sopra la EMA5',
         dict(trade='2026-08-05 SPACEX', lato='short', entrata=114.54, uscita=110.56))
def t_spacex(K, liv=None):
    k5, k1 = chiusa(K, '5m'), K['1m']
    if len(k5) < 70 or len(k1) < 30:
        return None
    k30 = chiusa(K, '30m')                                            # contesto 30M di Bull: dopo una spinta violenta nelle ultime 24 ore (qui 14,6%) il prezzo si e' compresso
    if len(k30) < 48 or float(k30[-48:, 2].max()) / float(k30[-48:, 3].min()) - 1 < 0.10:
        return None
    w = k5[-25:-1]                                                    # le 24 candele 5M prima dell'ultima chiusa
    rng_lo, rng_hi = float(w[:, 3].min()), float(w[:, 2].max())
    if rng_hi / rng_lo - 1 > 0.012:                                   # range di 2 ore compresso
        return None
    c = k5[:, 4]; e5, e10, e60 = ema(c, 5)[-1], ema(c, 10)[-1], ema(c, 60)[-1]
    if max(e5, e10, e60) / min(e5, e10, e60) - 1 > 0.008:             # EMA 5/10/60 a 5M tutte vicine
        return None
    med = float(np.median(w[:, 5]))
    if not (k5[-1, 5] >= 8 * max(med, 1e-9) and k5[-1, 4] < k5[-1, 1]):   # ultima 5M chiusa: volume enorme e rossa
        return None
    p = float(k1[-1, 4])
    trig = rng_lo * 0.992
    if not (p > trig * 0.997 and p < rng_lo):                          # sta rompendo il range verso il basso ma non e' ancora scappato
        return None
    return setup('SPACEX_COMPRESSIONE_5M_ROTTURA_VOLUME', 'short', trig, rng_hi * 1.002, 'minimi_crescenti_1m',
                 "Come SPACEX 05/08: EMA 5/10/60 a 5M compresse, 5M di volume enorme rompe il range: short sulla continuazione",
                 f"minimo del range {rng_lo:.6g}", trig * 0.93, scade=5 * M1)


# ---------------------------------------------------------------------------------------------------- BTC 21/09
@tecnica('BTC21_HAMMER_30M_TIENE_EMA10', 'Long: a 30M una candela hammer buca la EMA10 ma chiude sopra (non la rompe); ordine limite sul suo massimo, stop = EMA10 30M, target +4%',
         dict(trade='2026-09-21 BTC', lato='long', entrata=81611.3, uscita=84892.7))
def t_btc21(K, liv=None):
    k30, k5, d, k1 = chiusa(K, '30m'), chiusa(K, '5m'), chiusa(K, '1d'), K['1m']
    if len(k30) < 70 or len(k5) < 70 or len(d) < 3 or len(k1) < 30:
        return None
    u, pv = k30[-1], k30[-2]                                   # u = candela rossa di conferma, pv = hammer precedente
    e10 = ema(k30[:, 4], 10)[-1]; e10p = ema(k30[:-1, 4], 10)[-1]; e60 = ema(k30[:, 4], 60)[-1]
    if not e10 > e60:
        return None
    rp = max(pv[2] - pv[3], 1e-9)
    if not (pv[3] <= e10p * 1.0003 and pv[4] > e10p * 1.001 and pv[4] > pv[1]                 # hammer precedente: buca la EMA10 e chiude sopra
            and (min(pv[1], pv[4]) - pv[3]) / rp >= 0.2 and (pv[4] - pv[3]) / rp >= 0.6):
        return None
    if not (u[4] < u[1] and u[3] > e10 and u[4] > e10):        # candela rossa che NON rompe la EMA10 al ribasso: segno di forza
        return None
    p = float(k1[-1, 4])
    # contesto daily di Bull: sotto un massimo daily gia' respinto piu' volte (finte), mai chiuso sopra
    dd = d[-30:]
    L = float(dd[:, 2].max())
    vicini = int(((dd[:, 2] >= L * 0.994) & (dd[:, 2] < L)).sum())
    k30r = k30[-48:]
    if L * 0.994 <= float(k30r[:, 2].max()) < L:
        vicini += 1
    if not (vicini >= 2 and L * 0.985 <= p <= L * 0.998 and float(k30r[:, 4].max()) < L):
        return None
    trig = float(pv[2])                                         # si entra quando supera il massimo dell'hammer precedente
    if not (trig * 0.99 < p < trig):
        return None
    return setup('BTC21_HAMMER_30M_TIENE_EMA10', 'long', trig, e10 * 0.999, 'tp_fisso_lungo',
                 "Come BTC 21/09: dopo un hammer 30M, candela rossa che non rompe la EMA10; long quando supera il massimo dell'hammer, stop sotto EMA10 30M",
                 f"massimo hammer precedente {trig:.6g}", trig * 1.04, scade=15 * M1)


# BTC 21/09: riproduce il trade ma scatta su quasi ogni moneta (145 volte nel replay): NON attiva finche' non si aggiunge la condizione del livello daily di Bull
#TECNICHE.remove(t_btc21)

# Spente il 18/12 su richiesta di Flavio: restano attive solo le tecniche con contesto sui time frame grandi verificato.
# Da analizzare insieme: ESPORTS2, BTC_3TOCCO, SPACEX, SKHYNIX, ALLO, SNXX.
_SPENTE = ('ESPORTS2', 'BTC_3TOCCO', 'SPACEX', 'SKHYNIX', 'ALLO', 'SNXX')
TECNICHE[:] = [f for f in TECNICHE if not f.id.startswith(_SPENTE)]

# Stop massimo (% dal trigger) per tecnica: massima escursione contraria del trade di Bull + margine (replay 1m).
# Lo stop strutturale resta se e' piu' stretto. I target dei trade di Bull restano tutti raggiunti.
STOP_MAX = {
    'MU_3ROSSE_5M_TEST_EMA10': 0.90, 'ALLO_VIAGRA_30M_SOTTO_MASSIMO_IERI': 1.90,
    'BTC_3TOCCO_1H_ROTTURA_MINIMO_IERI': 0.65, 'BEAT_BAD_DAILY_RITEST_RIMANGIATO': 1.70,
    'VELVET_3TOCCO_30M_DAILY': 0.25, 'SKHYNIX_VIAGRA_30M_MASSIMO_FALLITO': 0.85,
    'ICNT_VIAGRA_5M_HAMMER_FALLITO': 1.00, 'ESPORTS2_FINTA_NUOVA_4H': 3.10,
    'MU13_FINTA_LIVELLO_SHORT_30M': 0.30, 'NASDAQ_VIAGRA_SHORT_MINIMO_FINTATO': 0.55,
    'SLX_ICO_3TOCCO_30M': 0.95, 'BTC21_HAMMER_30M_TIENE_EMA10': 0.45, 'H_CAPITOLAZIONE_5M_ROTTURA_MAX': 2.10,
    'SOXL_BAD_SHORT_4H_RIMBALZO_SOTTO_EMA': 1.10, 'SPACEX_COMPRESSIONE_5M_ROTTURA_VOLUME': 0.60, 'SNXX_STRAPPO_SOTTO_3TOCCO': 1.20,
}


def cerca_tecniche(K, liv=None):
    out = []
    for f in TECNICHE:
        try:
            s = f(K, liv)
        except Exception:
            s = None
        if s:
            sg = 1 if s['lato'] == 'long' else -1
            m = STOP_MAX.get(s['conf'])
            if m:
                lim = s['trigger'] * (1 - sg * m / 100)
                s['stop'] = max(s['stop'], lim) if sg > 0 else min(s['stop'], lim)
            r = abs(s['trigger'] / s['stop'] - 1) * 100
            if 0.15 <= r <= s.get('rischio_max', 4.0) and (s['target'] / s['trigger'] - 1) * sg > 0.008:
                s['rischio'] = r
                out.append(s)
    return out
