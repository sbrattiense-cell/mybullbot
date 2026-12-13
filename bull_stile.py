# -*- coding: utf-8 -*-
"""SOMIGLIANZA A BULL (0-100%): quanto un livello daily assomiglia ai livelli che Bull ha scelto davvero nei video (alert e trade).
Il modello (modello_stile.json) e' allenato sui suoi esempi contro gli altri livelli dello stesso grafico che lui NON ha scelto.
Si aggiorna quando arrivano esempi nuovi (alert dei video, i tuoi 👍/👎)."""
import json, math
from pathlib import Path
from analisi_bull import ema_tv

_M = None


def modello():
    global _M
    if _M is None:
        try: _M = json.loads((Path(__file__).resolve().parent / 'modello_stile.json').read_text())
        except Exception: _M = {}
    return _M


def caratteristiche(dc, P):
    """dc = candele daily CHIUSE [t, o, h, l, c]; P = prezzo del livello"""
    C = [x[4] for x in dc]; H = [x[2] for x in dc]; L = [x[3] for x in dc]; x = C[-1]; v = 1 if P > x else -1
    h, l, c = H[-120:], L[-120:], C[-120:]
    toc = [i for i in range(len(h)) if abs(h[i] / P - 1) <= 0.006 or abs(l[i] / P - 1) <= 0.006]
    gruppi = 1 + sum(1 for a, b in zip(toc, toc[1:]) if b - a > 2) if toc else 0
    finte = sum(1 for i in range(len(h)) if (h[i] > P * 1.003 and c[i] < P) or (l[i] < P * 0.997 and c[i] > P))
    parte = [(cc - P) > 0 for cc in C[-60:]]
    attr = sum(1 for a, b in zip(parte, parte[1:]) if a != b)
    e10, e60, e223 = ema_tv(C, 10), ema_tv(C, 60), ema_tv(C, 223)
    lato = [(C[k] - e10[k]) > 0 for k in range(max(0, len(C) - 30), len(C)) if e10[k] is not None]
    incroci = sum(1 for a, b in zip(lato, lato[1:]) if a != b)
    de = lambda e: min(abs(P / e - 1) * 100, 50) if e else 50
    atr = lambda k: sum((H[i] - L[i]) / C[i] for i in range(len(C) - k, len(C))) / k
    estremo = float(abs(P / max(h) - 1) < 0.006 or abs(P / min(l) - 1) < 0.006)
    primo = next((i for i in range(len(h)) if abs(h[i] / P - 1) <= 0.006 or abs(l[i] / P - 1) <= 0.006), len(h))
    return dict(dist=abs(P / x - 1) * 100, tocchi=min(gruppi, 8), finte=min(finte, 6), attraversamenti=min(attr, 12), incroci_ema10=incroci,
                vicino_ema60=de(e60[-1]), vicino_ema223=de(e223[-1]), vicino_ema10=de(e10[-1]),
                compressione=atr(10) / max(atr(60), 1e-9) if len(C) >= 60 else 1.0, estremo=estremo, eta=len(h) - primo,
                mossa5=(C[-1] / C[-6] - 1) * 100 * v if len(C) > 6 else 0, sopra_ema60=float((x - e60[-1]) * v > 0) if e60[-1] else 0.5)


def somiglianza(dc, P):
    """probabilita' (0-100) che Bull scelga questo livello, fra quelli del grafico"""
    m = modello()
    if not m or len(dc) < 40: return None
    f = caratteristiche(dc, P)
    z = m['intercetta'] + sum(w * (f[k] - mu) / (s or 1) for k, w, mu, s in zip(m['caratteristiche'], m['pesi'], m['media'], m['scala']))
    return round(100 / (1 + math.exp(-z)))
