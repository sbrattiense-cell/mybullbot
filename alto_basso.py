# -*- coding: utf-8 -*-
"""
DALL'ALTO VERSO IL BASSO (come Bull):
 1) DAILY: livello grande vicino · conformazione daily nel verso · EMA10 daily a favore · spazio libero (quali servono: impostazione daily_richiesti)
 2) TF DI RIFERIMENTO (1H / 4H): la conformazione - terzo tocco plus, rottura massimo/minimo di ieri, terzo tocco sulla EMA60, BUD/BAD 4H
 3) 5 MINUTI: entro 4 ore (1H) / 8 ore (4H), vicino al livello (max 1,5%), la prima conformazione 5M nel verso:
    rottura con forza · terzo tocco 5M · BUD/BAD 5M · finta 5M  -> entrata
 4) GESTIONE: stop sotto la struttura 5M, pareggio a +1R, poi esco alla chiusura del TF di riferimento oltre la EMA10
Le funzioni lavorano su liste di candele [t, o, h, l, c] gia' CHIUSE.
"""
from analisi_bull import ema_tv

NOMI_TEC = {'TTP': 'terzo tocco plus', 'MDI': 'rottura del massimo di ieri', 'T60': 'terzo tocco sulla EMA60', 'BUD': 'BUD'}


# ------------------------------------------------------------------ 1) DAILY
def livelli_daily(d):
    """massimi e minimi daily toccati almeno 2 volte (0,5%) negli ultimi 90 giorni"""
    v = [x[2] for x in d[-90:]] + [x[3] for x in d[-90:]]
    out = set()
    for x in v:
        if sum(1 for y in v if abs(y / x - 1) <= 0.005) >= 2: out.add(round(x, 12))
    return sorted(out)


def daily_verso(d, v):
    """conformazione e EMA del daily (ultima candela chiusa) nel verso v"""
    C = [x[4] for x in d]; e = ema_tv(C, 10)
    if len(d) < 40 or e[-1] is None or e[-2] is None: return dict(conf=False, ema=False, tipo='')
    sopra = [(C[k] - e[k]) * v > 0 if e[k] is not None else False for k in range(len(d) - 7, len(d))]
    bud = False
    if sopra[-1] and not all(sopra[:-1]):
        ult_sotto = max(k for k in range(len(sopra) - 1) if not sopra[k])
        bud = all(sopra[ult_sotto + 1:])
    ext = [x[3] if v > 0 else x[2] for x in d[-11:-1]]; e10 = min(ext) if v > 0 else max(ext)
    y = d[-1]
    finta = ((y[3] if v > 0 else y[2]) - e10) * v < 0 and (y[4] - e10) * v > 0
    q = [x[2] if v > 0 else x[3] for x in d[-31:-1]]; P30 = max(q) if v > 0 else min(q)
    tt = sum(1 for x in q if abs(x / P30 - 1) <= 0.005) >= 2 and (y[4] - P30) * v > 0
    tipo = 'BUD daily' if bud else ('finta daily' if finta else ('terzo tocco daily' if tt else ''))
    ema = (C[-1] - e[-1]) * v > 0 and (e[-1] - e[-2]) * v > 0
    return dict(conf=bool(bud or finta or tt), ema=bool(ema), tipo=tipo)


def contesto(d):
    """da salvare una volta al giorno per moneta"""
    if len(d) < 100: return None
    y = d[-1]
    return dict(liv=livelli_daily(d), su=daily_verso(d, 1), giu=daily_verso(d, -1), max_ieri=y[2], min_ieri=y[3], giorno=y[0])


def controlla_daily(ctx, v, P, richiesti):
    """quattro controlli; ritorna (ok, testo)"""
    dv = ctx['su'] if v > 0 else ctx['giu']
    dist = [(P / L - 1) * v for L in ctx['liv']]
    vicino = [L for L, x in zip(ctx['liv'], dist) if 0 <= x <= 0.02]
    contro = [L for L, x in zip(ctx['liv'], dist) if -0.03 < x < 0]
    f = dict(lv=bool(vicino), conf=dv['conf'], ema=dv['ema'], spa=not contro)
    ok = all(f[k] for k in richiesti)
    parti = [('✔' if f['lv'] else '✘') + (f" livello {vicino[-1 if v > 0 else 0]:.6g}" if vicino else ' livello grande'),
             ('✔ ' + dv['tipo']) if f['conf'] else '✘ conformazione daily',
             ('✔' if f['ema'] else '✘') + ' EMA10',
             ('✔ spazio libero' if f['spa'] else f"✘ livello contro a {contro[0 if v > 0 else -1]:.6g}")]
    return ok, ' · '.join(parti)


# ------------------------------------------------------------------ 2) TF DI RIFERIMENTO
def segnali_tf(c, tf, v, ctx):
    """conformazioni sull'ultima candela chiusa del TF: lista di (tecnica, livello)"""
    out = []; n = len(c)
    if n < 60: return out
    C = [x[4] for x in c]
    if tf == '1h':
        q = [x[2] if v > 0 else x[3] for x in c[-31:-1]]; P = max(q) if v > 0 else min(q)
        if (C[-1] - P * (1 + v * 0.001)) * v > 0 and (C[-2] - P) * v <= 0:
            toc = [k for k, x in enumerate(q) if abs(x / P - 1) <= 0.003]
            if toc and 1 + sum(1 for a, b in zip(toc, toc[1:]) if b - a > 1) >= 2: out.append(('TTP', P))
        P = ctx['max_ieri'] if v > 0 else ctx['min_ieri']
        if c[-1][0] // 86400 == c[-2][0] // 86400 and (C[-1] - P) * v > 0 and (C[-2] - P) * v <= 0: out.append(('MDI', P))
        e = ema_tv(C, 60)
        if n >= 200 and e[-1] is not None and e[-2] is not None and (C[-1] - e[-1]) * v > 0 and (C[-2] - e[-2]) * v <= 0:
            rif = [j for j in range(n - 31, n - 1) if e[j] is not None and ((c[j][3] if v > 0 else c[j][2]) - e[j]) * v <= 0 and (C[j] - e[j]) * v > 0]
            if rif and 1 + sum(1 for a, b in zip(rif, rif[1:]) if b - a > 1) >= 2: out.append(('T60', e[-1]))
    else:
        e = ema_tv(C, 10); i = n - 1
        sopra = [e[k] is not None and (C[k] - e[k]) * v > 0 for k in range(n)]
        for X in range(i - 6, i - 1):
            if X < 1 or not (sopra[X] and not sopra[X - 1]) or i - X < 2 or not all(sopra[X + 1:i + 1]): continue
            est = max(x[2] for x in c[X:i + 1]) if v > 0 else min(x[3] for x in c[X:i + 1])
            out.append(('BUD', est)); break
    return out


# ------------------------------------------------------------------ 3) 5 MINUTI
def trigger_5m(c5, da, v, L):
    """prima conformazione 5M nel verso fra le candele con t >= da; ritorna dict(tipo, t, entrata, stop, rischio) o None"""
    n = len(c5)
    if n < 40: return None
    O = [x[1] for x in c5]; H = [x[2] for x in c5]; Lo = [x[3] for x in c5]; C = [x[4] for x in c5]; T = [x[0] for x in c5]
    E = ema_tv(C, 10); corpo = [abs(C[k] - O[k]) for k in range(n)]
    for j in range(max(30, next((k for k in range(n) if T[k] >= da), n)), n):
        if abs(C[j] / L - 1) > 0.015: continue
        prossima = (O[j + 1], T[j + 1]) if j + 1 < n else (C[j], T[j] + 300)   # entrata all'apertura della 5M dopo
        cand = []
        cm = sum(corpo[j - 20:j]) / 20
        if (C[j] - L) * v > 0 and (C[j - 1] - L) * v <= 0 and cm > 0 and (C[j] - O[j]) * v >= 1.5 * cm:
            rg = H[j] - Lo[j]
            if rg > 0 and ((C[j] - Lo[j]) / rg if v > 0 else (H[j] - C[j]) / rg) >= 0.7:
                cand.append(('rottura con forza 5M', prossima, min(Lo[j - 5:j + 1]) if v > 0 else max(H[j - 5:j + 1])))
        q = (H if v > 0 else Lo)[j - 24:j]; P = max(q) if v > 0 else min(q)
        if (C[j] - P * (1 + v * 0.0005)) * v > 0 and (C[j - 1] - P) * v <= 0:
            toc = [k for k, x in enumerate(q) if abs(x / P - 1) <= 0.0015]
            if toc and 1 + sum(1 for a, b in zip(toc, toc[1:]) if b - a > 1) >= 2:
                cand.append(('terzo tocco 5M', prossima, min(Lo[j - 5:j + 1]) if v > 0 else max(H[j - 5:j + 1])))
        q2 = (Lo if v > 0 else H)[j - 24:j]; S = min(q2) if v > 0 else max(q2)
        if ((Lo[j] if v > 0 else H[j]) - S) * v < 0 and (C[j] - S) * v > 0:
            toc = [k for k, x in enumerate(q2) if abs(x / S - 1) <= 0.0015]
            if toc and 1 + sum(1 for a, b in zip(toc, toc[1:]) if b - a > 1) >= 2:
                cand.append(('finta 5M', prossima, Lo[j] if v > 0 else H[j]))
        for X in range(j - 7, j - 2):
            if X < 1 or E[X - 1] is None: continue
            s = [(C[k] - E[k]) * v > 0 for k in range(X - 1, j)]
            if s[0] or not all(s[1:]): continue
            est = max(H[X:j]) if v > 0 else min(Lo[X:j])
            if ((H[j] if v > 0 else Lo[j]) - est) * v > 0:
                cand.append(('BUD 5M' if v > 0 else 'BAD 5M', ((max if v > 0 else min)(est, O[j]), T[j]), min(Lo[X + 1:j]) if v > 0 else max(H[X + 1:j])))
            break
        for tipo, (en, te), st in cand:
            en *= (1 + v * 0.0003); st *= (1 - v * 0.0005)
            r = (en - st) * v / en * 100
            if 0.2 <= r <= 3: return dict(tipo=tipo, t=te, entrata=en, stop=st, rischio=round(r, 2))
    return None
