# -*- coding: utf-8 -*-
"""Grafici da mandare su Telegram (PNG in memoria).
 disegna        un solo time frame (comando /grafico, uscite)
 disegna_doppio DAILY sopra (livello trigger, zona, target, EMA in testa) + 5 MINUTI sotto (entrata, stop, target): per ogni ENTRATA"""
import io, datetime as dt
from analisi_bull import ema_tv

SU, GIU, E10, E60, E223, BG = '#1f9d6b', '#d64545', '#e08a00', '#3a6fd8', '#8e44ad', '#ffffff'


def _pannello(ax, c, titolo, livelli=(), entrata=None, zone=(), mostra=80, formato='%d/%m %H:%M'):
    from matplotlib.patches import Rectangle
    C = [x[4] for x in c]                                   # le EMA si calcolano su tutte le candele, se ne mostrano le ultime 'mostra'
    e10, e60, e223 = ema_tv(C, 10), ema_tv(C, 60), ema_tv(C, 223)
    k0 = max(0, len(c) - mostra); c = c[k0:]; e10, e60, e223 = e10[k0:], e60[k0:], e223[k0:]; n = len(c)
    ax.set_facecolor(BG)
    for i, (t, o, h, l, cl) in enumerate(c):
        col = SU if cl >= o else GIU
        ax.plot([i, i], [l, h], color=col, lw=0.9, zorder=2)
        ax.add_patch(Rectangle((i - 0.32, min(o, cl)), 0.64, max(abs(cl - o), (h - l) * 0.01 + 1e-12), color=col, zorder=3))
    x = list(range(n))
    lo = min(x_[3] for x_ in c); hi = max(x_[2] for x_ in c)
    for serie, col, nome, lw in ((e10, E10, 'EMA10', 1.6), (e60, E60, 'EMA60', 1.3), (e223, E223, 'EMA223', 1.1)):
        pts = [(i, y) for i, y in zip(x, serie) if y is not None]
        if len(pts) > 5: ax.plot([p[0] for p in pts], [p[1] for p in pts], color=col, lw=lw, label=nome, zorder=4)
    vicino = c[-1][4]
    livelli = [l for l in livelli if l[0] and 0.6 * vicino <= l[0] <= 1.4 * vicino]
    for basso, alto, col in zone:
        ax.axhspan(basso, alto, color=col, alpha=0.2, zorder=1)
    for prezzo, etich, col, tratt in livelli:
        lo = min(lo, prezzo); hi = max(hi, prezzo)
    gap = (hi - lo) * 0.06; ultimo = None                   # etichette distanziate per non sovrapporsi
    for prezzo, etich, col, tratt in sorted(livelli, key=lambda l: l[0]):
        ax.axhline(prezzo, color=col, lw=1.6, ls='--' if tratt else '-', zorder=5)
        y = prezzo if ultimo is None or prezzo - ultimo >= gap else ultimo + gap; ultimo = y
        ax.annotate(f'{etich} {prezzo:.6g}', xy=(n - 0.5, prezzo), xytext=(n + 1.5, y), color=col, va='center', fontsize=9, fontweight='bold',
                    arrowprops=dict(arrowstyle='-', color=col, lw=0.8), bbox=dict(fc='white', ec=col, lw=0.8, alpha=0.95, boxstyle='round,pad=0.2'), zorder=6)
        hi = max(hi, y)
    if entrata:
        t, p, v = entrata
        i = max(0, min(n - 1, next((k for k, y in enumerate(c) if y[0] >= t), n - 1)))
        ax.scatter([i], [p], marker='^' if v > 0 else 'v', s=160, color=SU if v > 0 else GIU, edgecolor='black', zorder=7)
    pad = (hi - lo) * 0.06
    ax.set_ylim(lo - pad, hi + pad); ax.set_xlim(-1, n + 1)
    passo = max(1, n // 6)
    ax.set_xticks(range(0, n, passo))
    ax.set_xticklabels([dt.datetime.utcfromtimestamp(c[k][0] + 3600).strftime(formato) for k in range(0, n, passo)], fontsize=8)
    ax.grid(alpha=0.15)
    for s in ('top', 'right'): ax.spines[s].set_visible(False)
    ax.tick_params(axis='y', labelsize=8)
    ax.legend(loc='best', fontsize=8, framealpha=0.85)
    ax.set_title(titolo, loc='left', fontsize=12, fontweight='bold')


def _png(fig):
    import matplotlib.pyplot as plt
    b = io.BytesIO(); fig.savefig(b, format='png', facecolor=BG); plt.close(fig)
    return b.getvalue()


def disegna(c, titolo, livelli=(), entrata=None, zone=(), mostra=80):
    """c = candele [t, o, h, l, c]; livelli = [(prezzo, etichetta, colore, tratteggio)]; entrata = (t, prezzo, verso); zone = [(basso, alto, colore)]"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 5), dpi=120, facecolor=BG)
    _pannello(ax, c, titolo, livelli, entrata, zone, mostra)
    fig.subplots_adjust(left=0.08, right=0.74, top=0.92, bottom=0.1)
    return _png(fig)


def disegna_doppio(cD, c5, titolo_D, titolo_5, livelli_D=(), livelli_5=(), entrata=None, zone=()):
    """DAILY sopra (ultimi 90 giorni) e 5 MINUTI sotto (ultime 8 ore): la stessa zona trigger evidenziata in tutti e due"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 9.5), dpi=110, facecolor=BG, gridspec_kw=dict(height_ratios=[1, 1]))
    _pannello(a1, cD, titolo_D, livelli_D, None, zone, mostra=90, formato='%d/%m')
    _pannello(a2, c5, titolo_5, livelli_5, entrata, zone, mostra=96)
    fig.subplots_adjust(left=0.08, right=0.74, top=0.95, bottom=0.05, hspace=0.25)
    return _png(fig)


def disegna_multi(pannelli, titolo, livelli=(), entrata=None):
    """Un pannello per ogni time frame della tecnica, dall'alto (contesto) al basso (entrata).
    pannelli = [(candele [t, o, h, l, c] con t in secondi, titolo del pannello, quante candele mostrare, formato date)]"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    n = len(pannelli)
    fig, axs = plt.subplots(n, 1, figsize=(10, 4.6 * n), dpi=100, facecolor=BG)
    axs = [axs] if n == 1 else list(axs)
    for ax, (c, tit, mostra, fmt) in zip(axs, pannelli):
        _pannello(ax, c, tit, livelli, entrata, [], mostra=mostra, formato=fmt)
    fig.suptitle(titolo, x=0.08, ha='left', fontsize=13, fontweight='bold')
    fig.subplots_adjust(left=0.08, right=0.74, top=1 - 0.55 / (4.6 * n) - 0.02, bottom=0.04, hspace=0.32)
    return _png(fig)
