# -*- coding: utf-8 -*-
"""
Sentinella di MyBullBot - gira ogni 5 minuti.
Legge le zone trigger dell'ultimo giro (stato/trigger.json) e per ognuna guarda 30M, 5M e 1M:
  1. ALERT SUONATO  - il prezzo arriva sull'alert
  2. FINTA          - una candela 30M chiusa buca la zona e richiude dentro -> entrata contro il livello
     ANTICIPO 1M    - prima della 30M: buca, poi 3 chiusure 1M di nuovo dentro e un massimo/minimo che non supera la finta
  3. ROTTURA        - chiusura 5M oltre la zona + candela di forza 1M -> entrata a favore (niente FOMO oltre +1,5%)
  4. INVERSIONE     - dopo una finta il 5M richiude oltre la zona: la finta e' saltata, si gira sulla rottura
Ogni messaggio parte una volta sola (memoria in stato/sentinella.json).
"""
import json, sys, time, os
from pathlib import Path
import bullbot as B

QUI = Path(__file__).resolve().parent
ST = QUI / 'stato'
FONTI = {n: c for n, _, c in B.FONTI}


def carica(nome, vuoto):
    try: return json.loads((ST / nome).read_text())
    except Exception: return vuoto


def candele(fonte, sym, tf, n):
    ordine = [fonte] + [x for x in FONTI if x != fonte]
    for fo in ordine:
        try:
            c = B.pulisci(FONTI[fo](sym, tf))
            if len(c) >= 5: return c[-n:]
        except Exception:
            continue
    return []


def chiuse(c, sec):
    """solo le candele gia' chiuse"""
    ora = time.time()
    return [x for x in c if x[0] + sec <= ora]


def corpo(x): return abs(x[4] - x[1])


def forza_1m(c1, v, oltre):
    """candela di forza 1M nelle ultime 15: corpo >= 2x la media delle 20 prima, nel verso giusto, chiusa oltre la zona"""
    for i in range(max(20, len(c1) - 15), len(c1)):
        media = sum(corpo(x) for x in c1[i - 20:i]) / 20 or 1e-12
        x = c1[i]
        if corpo(x) >= 2 * media and (x[4] - x[1]) * v > 0 and (x[4] - oltre) * v > 0: return x
    return None


def debolezza(c5, c1, verso):
    """segni che il trade nel verso indicato e' debole (risposte di Flavio sul caso ESPORTS):
       5M: testa piu' volte la EMA60 5M senza chiudere oltre; 1M: nessuna chiusura oltre la EMA223 e nessun incrocio"""
    out = []
    if len(c5) >= 80:
        C5 = [x[4] for x in c5]; e = B.A.ema_tv(C5, 60); q = range(len(c5) - 24, len(c5))
        if verso == 'SHORT':
            test = sum(1 for i in q if c5[i][3] <= e[i] < c5[i][4]); rotta = any(c5[i][4] < e[i] for i in range(len(c5) - 6, len(c5)))
        else:
            test = sum(1 for i in q if c5[i][4] < e[i] <= c5[i][2]); rotta = any(c5[i][4] > e[i] for i in range(len(c5) - 6, len(c5)))
        if test >= 2 and not rotta: out.append(f'5M: ha testato {test} volte la EMA60 5M senza chiudere oltre')
    if len(c1) >= 260:
        C1 = [x[4] for x in c1]; e223 = B.A.ema_tv(C1, 223); e60 = B.A.ema_tv(C1, 60); u = range(len(c1) - 30, len(c1))
        if verso == 'SHORT':
            nessuna = not any(c1[i][4] < e223[i] for i in u); incrocio = e60[-1] < e223[-1]
        else:
            nessuna = not any(c1[i][4] > e223[i] for i in u); incrocio = e60[-1] > e223[-1]
        if nessuna and not incrocio: out.append('1M: nessuna rottura della EMA223 e nessun incrocio')
    if verso == 'LONG': out = [o + ' (regola speculare, da confermare)' for o in out]
    return out


_ZONA = {}


def analizza_zona(sym, lato, p, fonte, t0, fatti):
    _ZONA.clear(); _ZONA.update(p=p, fonte=fonte)
    v = p['v']; vic = p['bordo_vicino']; lon = p['bordo_lontano']; al = p['alert']
    chiave = f"{sym}|{lato}|{round(p['livello'], 8)}"
    gia = set(fatti.get(chiave, []))
    c5 = chiuse(candele(fonte, sym, '5m', 300), 300)
    if not c5: return [], chiave, gia
    ora_prezzo = c5[-1][4]
    dopo = [x for x in c5 if x[0] >= t0]
    msg = []
    # 1. alert suonato
    ta = next((x[0] for x in dopo if (x[2] >= al if v > 0 else x[3] <= al)), None)
    if ta is None: return [], chiave, gia
    if 'alert' not in gia:
        gia.add('alert')
        msg.append(f"🔔 <b>ALERT {B.h(sym)}</b> {B.f(al)} suonato\nZona {B.f(min(p['zona']))} – {B.f(max(p['zona']))} · {B.h(p['nome'])}\n"
                   f"Conferme: {B.h(', '.join(p['conferme']))}\nOra guarda 5M e 1M: finta o rottura? Ti scrivo io quando si conferma.")
    c30 = [x for x in chiuse(candele(fonte, sym, '30m', 60), 1800) if x[0] + 1800 > ta]
    c1 = chiuse(candele(fonte, sym, '1m', 600), 60)
    S = p.get('setup') or {}
    estremo = max((x[2] for x in dopo if x[0] >= ta), default=None) if v > 0 else min((x[3] for x in dopo if x[0] >= ta), default=None)
    verso_f = 'SHORT' if v > 0 else 'LONG'; verso_r = 'LONG' if v > 0 else 'SHORT'
    # finta = la candela BUCA IL LIVELLO (tutta la zona, fino al bordo lontano) e richiude dentro
    bucata = estremo is not None and (estremo - lon) * v > lon * 0.0005
    # 2. finta (30M chiusa) e anticipo 1M
    finta30 = next((x for x in c30 if (x[2] - lon if v > 0 else lon - x[3]) > lon * 0.0005 and (vic - x[4]) * v > 0), None)
    if finta30 and 'finta' not in gia:
        gia.add('finta'); stop = p.get('stop_finta') or estremo * (1 + v * 0.0005)
        dz = debolezza(c5, c1, verso_f)
        msg.append(piano_msg('FINTA confermata (30M chiusa)', verso_f, sym, finta30[4], stop, p['target_finta'], p['nome_target_finta'], p['mezza_finta'] or bool(dz),
                             f"La 30M ha bucato {B.f(lon)} e ha richiuso a {B.f(finta30[4])}. Entra sul 3° tocco 1M o sulla chiusura 5M che rientra. "
                             f"Se torna oltre {B.f(lon)} non era finta: si pensa alla rottura.", S, dz))
    elif bucata and not finta30 and 'anticipo' not in gia and len(c1) >= 4:
        u = c1[-3:]
        if all((vic - x[4]) * v > 0 for x in u) and all((estremo - x[2 if v > 0 else 3]) * v > 0 for x in u):
            gia.add('anticipo'); stop = p.get('stop_finta') or estremo * (1 + v * 0.0005)
            msg.append(piano_msg('ANTICIPO 1M (finta in formazione)', verso_f, sym, u[-1][4], stop, p['target_finta'], p['nome_target_finta'], True,
                                 f"Ha bucato {B.f(lon)} e le ultime 3 candele 1M hanno richiuso dentro. La 30M non e' ancora chiusa: entrata anticipata, mezza size.",
                                 S, debolezza(c5, c1, verso_f)))
    # 3. rottura
    r5 = next((x for x in dopo if x[0] >= ta and (x[4] - lon) * v > 0), None)
    if S.get('nome', '').startswith('T2') and 'rottura' not in gia and len(c1) >= 5:
        c1t = next((x for x in c1 if x[0] >= ta and x[4] > lon * 1.001), None)        # T2: prima chiusura 1M sopra R +0,1%
        if c1t:
            gia.add('rottura')
            msg.append(piano_msg('T2 - rottura del 3° tocco sulla EMA60 daily', 'LONG', sym, c1t[4], lon * 0.998, p['target_rottura'], p['nome_target_rottura'],
                                 p['mezza_rottura'], f"Prima chiusura 1M sopra {B.f(lon * 1.001)}. Stop su CHIUSURA 1M sotto {B.f(lon * 0.998)} (gli spike non contano). "
                                 f"Gestione a scalini: sopra EMA223 1M esci se richiude sotto; da +1% esci sotto EMA60 1M; da +2,5% comanda EMA10 1M.",
                                 S, debolezza(c5, c1, 'LONG')))
    if r5 and 'rottura' not in gia and len(c1) >= 40:
        fz = forza_1m(c1, v, lon)
        if fz:
            gia.add('rottura')
            if abs(ora_prezzo / lon - 1) > 0.015:
                msg.append(f"🚀 <b>ROTTURA {B.h(sym)}</b> ma e' gia' scappato {B.pc((ora_prezzo / lon - 1) * 100)} oltre {B.f(lon)}.\n"
                           f"Niente FOMO: aspetta il retest della zona {B.f(min(p['zona']))} – {B.f(max(p['zona']))}.")
            else:
                testo = f"5M chiusa a {B.f(r5[4])} oltre {B.f(lon)} con candela di forza 1M."
                if 'finta' in gia or 'anticipo' in gia:
                    testo = 'La finta e\' saltata: ' + testo + ' Chiudi il trade della finta e inverti.'
                dz = debolezza(c5, c1, verso_r)
                msg.append(piano_msg('ROTTURA confermata' if 'finta' not in gia else 'INVERSIONE', verso_r, sym, ora_prezzo, p['stop_rottura'],
                                     p['target_rottura'], p['nome_target_rottura'], p['mezza_rottura'] or bool(dz), testo, S, dz))
    return msg, chiave, gia


_FONTE = {'nome': None}


def filtro(sym, verso):
    """filtro sugli ingressi dal backtest degli stop (120 trade): si salta se il viagra e' contro su D, 4H o 30M
       oppure se la candela daily di oggi e' del colore contrario al trade. Migliora in entrambe le meta' del periodo."""
    motivi = []; v = 1 if verso == 'LONG' else -1
    for tf in ('D', '4h', '30m'):
        try: c = candele(_FONTE['nome'], sym, tf, 400)
        except Exception: c = []
        if len(c) < 10: continue
        C = [x[4] for x in c]; e5 = B.A.ema_tv(C, 5); n = 0
        for i in range(len(C) - 1, max(4, len(C) - 30), -1):
            if e5[i] is not None and (C[i] - e5[i]) * v < 0: n += 1
            else: break
        if n >= 3: motivi.append(f"viagra {B.NOME_TF[tf]} contro ({n} candele)")
        if tf == 'D' and (c[-1][4] - c[-1][1]) * v < 0: motivi.append('candela daily di oggi di colore contrario')
    return motivi


def piano_msg(titolo, verso, sym, entra, stop, target, nome_t, mezza, spiega, S=None, deb=None):
    rk = abs(entra - stop) / entra * 100
    no = filtro(sym, verso) if _FONTE['nome'] else []
    if no:
        return (f"⛔ <b>NIENTE ENTRATA {verso} · {B.h(sym)}</b> — {B.h(titolo)}\n{B.h(spiega)}\n"
                f"Il filtro la scarta: {B.h(', '.join(no))}. Nel backtest questi ingressi finivano piu' spesso a stop pieno.")
    righe = [f"{'🟢' if verso == 'LONG' else '🔴'} <b>ENTRA {verso} · {B.h(sym)}</b> — {B.h(titolo)}", B.h(spiega),
             f"Entrata ~{B.f(entra)} · Stop {B.f(stop)} ({B.pc(-rk if verso == 'LONG' else rk)})"]
    if target:
        rw = abs(target - entra) / entra * 100
        righe.append(B.h(f"Target {B.f(target)} {nome_t} ({B.pc(rw if verso == 'LONG' else -rw)}) · R/R {str(round(rw / rk, 1)).replace('.', ',') if rk else '-'}"))
    if S:
        stelle = {'ALTA': '★★★', 'MEDIA': '★★', 'BASSA': '★'}.get(S.get('validita'), '')
        fav = S.get('fav'); tipo = 'finta' if 'FINTA' in titolo or 'ANTICIPO' in titolo else 'rottura'
        nota = '' if not fav else (' · e\' lo scenario favorito' if fav == tipo else f' · ATTENZIONE: lo scenario favorito era la {fav}')
        righe.append(B.h(f"Setup: {S.get('nome', '')} · validita' {stelle}{nota}"))
    for d_ in deb or []: righe.append(B.h(f"⚠️ debole: {d_}"))
    if rk <= 5 and _ZONA.get('p'):                         # trade su carta, con controllo dello spazio sul daily
        import zone_carta as ZC
        try: return ZC.entra(_ZONA['p'], sym, verso, titolo, entra, stop, target, nome_t, spiega, _ZONA['fonte'], candele)
        except Exception as e: print('carta zona', sym, e)
    size = 'MEZZA size' if mezza else 'size piena'
    if rk > 5: size = 'SALTA: stop oltre il 5%'
    elif rk > 2: size += ' ridotta: stop oltre il 2%'
    righe.append(B.h(f"{size} · BE a +1% · oltre +2,5% comanda la EMA10 30M"))
    return '\n'.join(righe)


def conferma_ora(sym, p, fonte):
    """livello non ancora confermato: se il prezzo e' entro il 3% rilegge 4H/1H/30M e cerca la corrispondenza.
       Ritorna (piano aggiornato o None, prezzo)"""
    c5 = chiuse(candele(fonte, sym, '5m', 50), 300)
    if not c5: return None, None
    x = c5[-1][4]
    if abs(p['livello'] / x - 1) > B.IMP['sentinella_distanza_pct'] / 100: return None, x
    cand = lambda b, tf: candele(fonte, b, tf, 1000)
    I = {tf: m for tf in B.PICCOLI if (m := B.leggi_tf(sym, cand, tf))}
    cf = B.conferme(p['livello'], I, escludi=p.get('tf'))
    if not cf: return None, x
    v = p['v']; ps = [p['livello']] + [c['prezzo'] for c in cf]; z0, z1 = min(ps), max(ps)
    vic, lon = (z0, z1) if v > 0 else (z1, z0)
    q = dict(p, confermato=True, zona=[z0, z1], bordo_vicino=vic, bordo_lontano=lon, alert=vic * (1 - v * 0.002),
             conferme=[f"{B.nome(c)} {B.f(c['prezzo'])}" for c in cf], stop_rottura=vic * (1 - v * 0.002), stop_finta=lon * (1 + v * 0.0005))
    return q, x


def catalogo(invia):
    """tecniche del catalogo (su carta): girano anche se non ci sono zone trigger"""
    u = carica('universo.json', None)
    if not u or not B.IMP.get('catalogo_attivo', True): return
    import tecniche_live as TL
    def manda(m):
        testo, png, kb = (tuple(m) + (None,) * 3)[:3] if isinstance(m, tuple) else (m, None, None)
        print(testo, '\n')
        if not invia: return
        if png:
            campi = {'chat_id': B.chat_id(), 'caption': testo[:1024], 'parse_mode': 'HTML'}
            if kb: campi['reply_markup'] = kb
            try: B.tg('sendPhoto', campi, {'photo': ('grafico.png', png)}); time.sleep(0.4); return
            except Exception as e: print('foto non mandata', e)
        B.tg('sendMessage', {'chat_id': B.chat_id(), 'text': testo, 'parse_mode': 'HTML'}); time.sleep(0.4)
    try: TL.giro(u['fonte'], candele, u.get('monete_tecniche') or u['monete'], manda)
    except Exception as e: print('catalogo: errore', e)


def ricorda_messaggio(r, tid):
    """numero del messaggio Telegram -> trade: cosi' una risposta a quel messaggio diventa il commento di quel trade"""
    try:
        mm = carica('messaggi.json', {}); mm[str(r['result']['message_id'])] = tid
        mm = dict(list(mm.items())[-500:]); ST.mkdir(exist_ok=True); (ST / 'messaggi.json').write_text(json.dumps(mm))
    except Exception as e: print('messaggio non ricordato', e)


SOLO_TECNICHE_BULL = True     # i trade li apre solo motore.py con le tecniche ricostruite dai trade di Bull


def main():
    if SOLO_TECNICHE_BULL:
        print('sentinella: niente avvisi di zone ne\' catalogo vecchio; operano solo le tecniche di Bull (motore.py)'); return
    if not B.IMP['sentinella_attiva']: print('sentinella spenta da impostazioni'); return
    try:
        if time.time() - int((ST / 'motore_vivo.txt').read_text().strip()) < 20 * 60:
            print('il motore a 1 minuto e\' acceso: la sentinella non apre trade'); return
    except Exception: pass
    catalogo('--no-send' not in sys.argv and bool(os.environ.get('TELEGRAM_TOKEN', '').strip()))
    st = carica('trigger.json', None)
    if not st: print('nessun trigger ancora: aspetto il primo giro del bot'); return
    if time.time() - st['ora'] > 6 * 3600: print('trigger vecchi (oltre 6 ore): aspetto il prossimo giro'); return
    fatti = carica('sentinella.json', {})
    _FONTE['nome'] = st['fonte']
    invia = '--no-send' not in sys.argv and bool(__import__('os').environ.get('TELEGRAM_TOKEN', '').strip())
    tutti = []; cambiato = False
    for z in st['trigger']:
        for lato, p in z['piani'].items():
            if not p: continue
            chiave = f"{z['sym']}|{lato}|{round(p['livello'], 8)}"
            if fatti.get(chiave + '#p'): p = fatti[chiave + '#p']          # gia' confermato in un giro precedente
            if not p.get('confermato', True):
                try: q, x = conferma_ora(z['sym'], p, st['fonte'])
                except Exception as e: print(z['sym'], lato, 'errore conferma', e); continue
                if not q:
                    gia = set(fatti.get(chiave, []))
                    if x and 'non_conf' not in gia and (x >= p['alert'] if p['v'] > 0 else x <= p['alert']):
                        gia.add('non_conf'); fatti[chiave] = sorted(gia); cambiato = True
                        tutti.append(f"🔔 <b>ALERT {B.h(z['sym'])}</b> {B.f(p['alert'])} suonato, ma il livello {B.f(p['livello'])} "
                                     f"({B.h(p['nome'])}) NON trova conferma su 4H/1H/30M: niente entrata, solo osservazione.")
                    continue
                p = q; fatti[chiave + '#p'] = q; cambiato = True
                tutti.append(f"🟡 <b>ZONA CONFERMATA {B.h(z['sym'])}</b> {B.f(min(q['zona']))} – {B.f(max(q['zona']))}\n"
                             f"Trigger: {B.h(q['nome'])}\nConferme: {B.h(', '.join(q['conferme']))}\n🔔 Alert {B.f(q['alert'])}: ti scrivo quando suona.")
            try:
                msg, chiave, gia = analizza_zona(z['sym'], lato, p, st['fonte'], st['ora'], fatti)
            except Exception as e:
                print(z['sym'], lato, 'errore', e); continue
            if sorted(gia) != sorted(fatti.get(chiave, [])):
                fatti[chiave] = sorted(gia); cambiato = True
            tutti += msg
    for m in tutti:
        testo, png, kb, tid = (tuple(m) + (None,) * 4)[:4] if isinstance(m, tuple) else (m, None, None, None)
        print(testo, '\n')
        if not invia: continue
        if png:                                             # un trade aperto: sempre, con il grafico daily + 5M e i link
            campi = {'chat_id': B.chat_id(), 'caption': testo[:1024], 'parse_mode': 'HTML'}
            if kb: campi['reply_markup'] = kb
            try:
                r = B.tg('sendPhoto', campi, {'photo': ('grafico.png', png)}); time.sleep(0.4)
                if tid: ricorda_messaggio(r, tid)
                continue
            except Exception as e: print('foto non mandata', e)
        if (png or kb) or B.IMP.get('zone_telegram'):       # gli alert e i ragionamenti restano interni
            B.tg('sendMessage', {'chat_id': B.chat_id(), 'text': testo, 'parse_mode': 'HTML', **({'reply_markup': kb} if kb else {})}); time.sleep(0.4)
    if cambiato:
        # tengo solo le zone dell'ultimo giro
        vive = {f"{z['sym']}|{l}|{round(p['livello'], 8)}" for z in st['trigger'] for l, p in z['piani'].items() if p}
        fatti = {k: v for k, v in fatti.items() if k.split('#')[0] in vive}
        ST.mkdir(exist_ok=True); (ST / 'sentinella.json').write_text(json.dumps(fatti, indent=1))
    print(f'{len(tutti)} messaggi')


if __name__ == '__main__':
    main()
