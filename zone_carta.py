# -*- coding: utf-8 -*-
"""
I trade delle ZONE TRIGGER, su carta (come lavora Bull):
  1) DAILY (o settimanale/mensile): il livello trigger con la sua conformazione -> zona e alert (bullbot.py, ogni 4 ore)
  2) TF piccoli 4H / 1H / 30M: lo stesso livello deve valere anche li' (conferme)
  3) alert suonato -> 5 MINUTI (e 1M): finta o rottura -> entrata (sentinella.py)
  4) SPAZIO sul daily: dal prezzo d'entrata al target non ci devono essere EMA daily "in testa" troppo vicine:
     se il rapporto spazio/rischio e' sotto rr_minimo (2) si salta e si aspetta una moneta con piu' spazio
Gestione: stop della zona, pareggio a +1%, da +2,5% esce alla chiusura 30M oltre la EMA10, oppure al target.
"""
import time, json
import bullbot as B
import tecniche_live as TL
from analisi_bull import ema_tv


def spazio(candele, fonte, sym, v, entra, stop, target):
    """(rapporto spazio/rischio, testo): lo spazio arriva fino al target o alla prima EMA daily in testa, se e' prima"""
    d = TL.chiuse(candele(fonte, sym, 'D', 400), 'D', time.time())
    rischio = abs(entra - stop)
    if not d or rischio <= 0: return None, 'daily non disponibile'
    C = [x[4] for x in d]
    ostacoli = []
    for n in (10, 60, 223):
        e = ema_tv(C, n)[-1]
        if e is not None and (e - entra) * v > 0: ostacoli.append((abs(e - entra), f'EMA{n} daily', e))
    fino = abs(target - entra) if target else None
    testa = min(ostacoli) if ostacoli else None
    if testa and (fino is None or testa[0] < fino):
        return testa[0] / rischio, f"{testa[1]} in testa a {B.f(testa[2])} ({B.pc(testa[0] / entra * 100 * v)})"
    if fino: return fino / rischio, 'nessuna EMA daily in testa prima del target'
    return 9.9, 'nessuna EMA daily in testa'


def entra(p, sym, verso, titolo, entra_px, stop, target, nome_t, spiega, fonte, candele):
    """apre il trade su carta se c'e' spazio; ritorna (testo, png, bottoni) oppure (testo_interno, None, None) se saltato"""
    v = 1 if verso == 'LONG' else -1
    rr, sp = spazio(candele, fonte, sym, v, entra_px, stop, target)
    minimo = float(B.IMP.get('rr_minimo', 2.0))
    if rr is None or rr < minimo:
        return (f"⛔ {sym} {verso} saltato: poco spazio sul daily ({sp}, spazio/rischio {rr or 0:.1f} < {minimo}). Meglio una moneta con piu' spazio.", None, None)
    st = TL.carica('carta.json', {})
    for k, vu in (('attesa', []), ('aperti', []), ('chiusi', []), ('visti', {}), ('ctx', {})):
        if not isinstance(st.get(k), type(vu)): st[k] = vu
    if not isinstance(st.get('saldo'), (int, float)):
        st['saldo'] = st['partenza'] = TL.IMPV('conto_usdt', 1000.0); st['dal'] = int(time.time())
    if any(t['sym'] == sym for t in st['aperti']): return (f'{sym}: trade gia\' aperto', None, None)
    ora = int(time.time()); tmp = []
    a = dict(sym=sym, tec='ZONA', v=v, stop=stop, perche='')
    if not TL.apri(st, a, entra_px, ora, tmp): TL.salva('carta.json', st); return (f'{sym}: non aperto (limite trade o rischio)', None, None)
    tr = st['aperti'][-1]
    tr.update(target=target, nome_target=nome_t, tf='30m', livello=p['livello'], zona=p['zona'], id=f'{sym}-{ora}',
              nome_livello=p.get('nome', ''), conferme=p.get('conferme', []), pulizia=p.get('pulizia'), stile=p.get('stile'), titolo=titolo, motivo_5m=spiega, spazio=sp, rr=round(rr, 2))
    TL.salva('carta.json', st)
    rk = abs(entra_px - stop) / entra_px * 100
    righe = [f"{'🟢' if v > 0 else '🔴'} <b>{verso} {B.h(sym)}</b> · {B.h(titolo)} (su carta)",
             f"Daily: {B.h(p['nome'])} {B.f(p['livello'])}" + (f" · vale anche su {B.h(', '.join(p['conferme']))}" if p.get('conferme') else ''),
             f"5M: {B.h(spiega)}",
             *([f"Somiglianza ai livelli di Bull: <b>{p['stile']}%</b>"] if p.get('stile') is not None else []),
             *([f"Pulizia del grafico: {B.h(p['pulizia_txt'])}"] if p.get('pulizia_txt') else []),
             f"Entrata <b>{B.f(entra_px)}</b> · Stop <b>{B.f(stop)}</b> (-{rk:.2f}%)"]
    if target:
        rw = abs(target - entra_px) / entra_px * 100
        righe.append(f"🎯 Target <b>{B.f(target)}</b> {B.h(nome_t)} (+{rw:.1f}%)")
    righe += [f"Spazio: {B.h(sp)} · spazio/rischio {rr:.1f}",
              "Gestione: pareggio a +1% · da +2,5% esco sotto la EMA10 30M",
              f"💰 Size {tr['size']:.0f} USDT · rischio {tr['rischio_usdt']:.2f} USDT"]
    png = None
    try:
        import grafico_live as G
        cD = TL.chiuse(candele(fonte, sym, 'D', 400), 'D', time.time())
        c5 = TL.chiuse(candele(fonte, sym, '5m', 300), '5m', time.time())
        z = (min(p['zona']), max(p['zona']), '#f1c40f')
        lD = [(p['livello'], 'TRIGGER daily', '#d4a017', False)] + ([(target, 'TARGET', '#1f9d6b', True)] if target else [])
        l5 = [(entra_px, 'entrata', '#14171c', True), (stop, 'STOP', '#d64545', True)] + ([(target, 'TARGET', '#1f9d6b', True)] if target else [])
        png = G.disegna_doppio(cD, c5, f'{sym} · DAILY · livello trigger', f'{sym} · 5M · {verso} · {titolo}', lD, l5, (ora, entra_px, v), [z])
    except Exception as e: print('grafico zona', sym, e)
    kb = json.loads(TL.bottoni(sym))
    kb['inline_keyboard'].append([{'text': '👍 Giusto', 'callback_data': f"f|{tr['id']}|ok"}, {'text': '👎 Sbagliato', 'callback_data': f"f|{tr['id']}|no"}])
    righe.append('<i>Dimmi come la vedi: 👍/👎 qui sotto, oppure rispondi a questo messaggio con il tuo ragionamento.</i>')
    return ('\n'.join(righe), png, json.dumps(kb), tr['id'])
