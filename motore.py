# -*- coding: utf-8 -*-
"""MOTORE BULL a 1 minuto.

Gira di continuo (su GitHub fino a ~5h45 per giro, poi riparte da solo; sul telefono/PC per sempre):
  • ogni 5 secondi legge i comandi Telegram (bot reattivo come lo Sbrattabot)
  • ogni 10 secondi controlla i prezzi: inneschi armati, stop e target dei trade aperti (come ordini veri)
  • ogni minuto, a candela 1M chiusa: riconosce le conformazioni di Bull (conformazioni.py) e gestisce i trade
    con le regole di QUELLA conformazione
Il conto e' simulato (carta): stato/motore.json. Ogni entrata e uscita arriva su Telegram con grafico e link.
"""
import json, os, re, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np

QUI = Path(__file__).resolve().parent
ST = QUI / 'stato'; ST.mkdir(exist_ok=True)
os.environ.setdefault('MPLBACKEND', 'Agg')
import bullbot as B
import conformazioni as C
import tecniche_bull as T

SU_GITHUB = bool(os.environ.get('GITHUB_ACTIONS'))
DURATA = int(os.environ.get('MOTORE_SECONDI', str(5 * 3600 + 40 * 60 if SU_GITHUB else 10 ** 9)))
FILE_STATO = ST / 'motore.json'
M1 = 60000

DEF = dict(motore_attivo=True, motore_monete=40, motore_rischio_pct=1.0, motore_max_aperti=5, motore_leva_max=5.0,
           motore_conto=1000.0, motore_spenti='')


def imp():
    d = dict(DEF)
    try: d.update(json.load(open(QUI / 'impostazioni.json', encoding='utf-8')))
    except Exception: pass
    return d


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


# ------------------------------------------------------------------ dati OKX
def okx(url):
    for prova in range(3):
        try:
            return B.get('https://www.okx.com/api/v5/market/' + url)['data']
        except Exception:
            if prova == 2: raise
            time.sleep(1.5)


def righe(d):
    """OKX -> array [t_ms, o, h, l, c, volume_usdt] solo candele chiuse, ordinate"""
    out = [[float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
           for r in d if len(r) < 9 or r[8] == '1']
    return np.array(sorted(out)) if out else np.zeros((0, 6))


def scarica(sym, bar, quante):
    out = []; dopo = ''
    while len(out) < quante:
        d = okx(f"candles?instId={sym}-USDT-SWAP&bar={bar}&limit=300{dopo}")
        if not d: break
        out += d
        dopo = f"&after={d[-1][0]}"
        if len(d) < 300: break
    return righe(out)


def unisci(vecchio, nuovo):
    if len(vecchio) == 0: return nuovo
    if len(nuovo) == 0: return vecchio
    tutto = np.vstack([vecchio[vecchio[:, 0] < nuovo[0, 0]], nuovo])
    return tutto


class Moneta:
    def __init__(self, sym):
        self.sym = sym
        self.kd = scarica(sym, '1Dutc', 300)
        self.k5 = scarica(sym, '5m', 1440)
        self.k1 = scarica(sym, '1m', 300)
        self.t_d = time.time(); self.liv = None; self.t_liv = 0; self.armati = {}

    def aggiorna(self):
        self.k1 = unisci(self.k1, scarica(self.sym, '1m', 5))[-2000:]
        if time.time() - self.t_d > 3600:
            self.kd = scarica(self.sym, '1Dutc', 300); self.t_d = time.time()
        if len(self.k1) and len(self.k5) and self.k1[-1, 0] - self.k5[-1, 0] > 6 * 3600 * 1000:
            self.k5 = scarica(self.sym, '5m', 1440)
        # i 5m si allungano con i 1m dentro costruisci(); ogni tanto li rinfresco per non perdere candele
        if len(self.k5) and int(time.time()) % 1800 < 70:
            self.k5 = unisci(self.k5, scarica(self.sym, '5m', 300))[-2000:]

    def K(self, t):
        K = C.costruisci(self.k1, self.k5, self.kd, t)
        K['sym'] = re.split(r'[-_]|USDT', self.sym)[0]
        return K


# ------------------------------------------------------------------ stato e conto simulato
def carica():
    try: s = json.loads(FILE_STATO.read_text())
    except Exception: s = {}
    I = imp()
    s.setdefault('saldo', I['motore_conto']); s.setdefault('partenza', I['motore_conto'])
    s.setdefault('aperti', []); s.setdefault('chiusi', []); s.setdefault('pausa', {})
    return s


def salva(s):
    s['chiusi'] = s['chiusi'][-2000:]
    FILE_STATO.write_text(json.dumps(s, indent=1, default=float))
    (ST / 'motore_vivo.txt').write_text(str(int(time.time())))


def universo():
    """monete da guardare a 1 minuto: zone trigger del bot + piu' scambiate + piu' calde (pump/dump) + BTC/ETH/SOL"""
    I = imp(); n = int(I['motore_monete'])
    try: tutte = B.uni_okx()
    except Exception as e: log('universo', e); return ['BTC', 'ETH', 'SOL']
    esc = set(I.get('escludi', []))
    vol = [s for s in tutte if B.VOL24.get(s, 0) >= 5e6 and s not in esc]
    calde = sorted([s for s in vol if abs(B.CHG24.get(s, 0)) >= 12], key=lambda s: -abs(B.CHG24.get(s, 0)))[:n // 3]
    zone = []
    try:
        z = json.loads((ST / 'trigger.json').read_text())
        zone = [x['sym'] for x in z.get('trigger', []) if x['sym'] in vol][:n // 3]
    except Exception: pass
    base = ['BTC', 'ETH', 'SOL']
    scelta = []
    for s in base + zone + calde + vol:
        if s not in scelta and s in set(tutte): scelta.append(s)
        if len(scelta) >= n: break
    return scelta


# ------------------------------------------------------------------ Telegram
NOMI = {'BTC21_HAMMER_30M_TIENE_EMA10': 'Tecnica BTC 21/09: hammer 30M che non rompe la EMA10, long limite sul massimo', 'H_CAPITOLAZIONE_5M_ROTTURA_MAX': 'Tecnica H 17/08: capitolazione -25%, rottura del massimo 5M, long', 'SOXL_BAD_SHORT_4H_RIMBALZO_SOTTO_EMA': 'Tecnica SOXL 01/09: bad short 4H, ritest EMA 5M, short', 'SPACEX_COMPRESSIONE_5M_ROTTURA_VOLUME': 'Tecnica SPACEX 05/08: compressione 5M, rottura con volume, short', 'MU13_FINTA_LIVELLO_SHORT_30M': 'Tecnica MU 13/07: finta sul livello a 2 tocchi 30M, ritest', 'ICNT_VIAGRA_5M_HAMMER_FALLITO': 'Tecnica ICNT 03/08: Viagra 5M, hammer fallito, short', 'SKHYNIX_VIAGRA_30M_MASSIMO_FALLITO': 'Tecnica SKHYNIX 31/07: mega Viagra 30M, massimo non rifatto', 'MU_3ROSSE_5M_TEST_EMA10': 'Tecnica MU 26/05: 3 rosse a 5M che testano la EMA10', 'ESPORTS2_FINTA_NUOVA_4H': 'Tecnica ESPORTS 01/11: finta del massimo sulla nuova 4H', 'SLX_ICO_3TOCCO_30M': 'Tecnica SLX 03/06: pavimento 30M a 3 tocchi verso il minimo ICO', 'VELVET_3TOCCO_30M_DAILY': 'Tecnica VELVET 14/07: ritest del 30M a 3 tocchi sotto il daily fintato', 'NASDAQ_VIAGRA_SHORT_MINIMO_FINTATO': 'Tecnica MU 16/07: minimo fintato rimangiato prima dell\'apertura Nasdaq', 'VIAGRA_PULLBACK': 'Viagra che tiene + BAD (come ALLO)', 'SHORT_VIAGRA_ESTESO': 'Short su Viagra esteso (come SKHYNIX / ICNT)',
        'FINTA_NUOVI_MASSIMI': 'Finta sui nuovi massimi a 30M (come ESPORTS / MON)', 'ROTTURA_CON_STRAPPO': 'Rottura del livello con candela di strappo (come BTC 05/06, SNXX)',
        'FINTA_E_RICOSTRUZIONE': 'Finta del livello e ricostruzione sopra EMA10 30M (come BTC 21/09, BEAT)', 'TOCCO_EMA60_30M': 'Tocco EMA60 a 30M in trend (come FLOCK)'}
GEST = {'tp_fisso_lungo': 'tengo fino al target fisso (max 8 ore), stop sotto la EMA10 30M', 'tenuta_4h_ema5': 'tengo finche\' la 4H non chiude oltre la EMA5 (stop di Bull), target a misura dello spike', 'minimi_crescenti_1m': 'dopo una lunga serie a favore esco quando il 1M fa tre minimi crescenti', 'strappo_rapido': 'strappo rapido: target vicino, esco se la 5M chiude sotto EMA10 dopo lo strappo',
        'stop_ema5_5m_target_ema': 'stop se la 5M chiude oltre EMA5, target prima dell\'EMA a 30M',
        'finta_30m': 'esco se la candela 30M della finta chiude dalla parte sbagliata; target l\'EMA sotto',
        'strappo_30m': 'esco alla chiusura della candela di strappo 30M, o se la 5M rientra oltre il livello',
        'ema10_30m_poi_inversione_5m': 'stop: chiusura 30M oltre EMA10; dopo lo strappo esco sulla 5M d\'inversione',
        'corri_fino_al_livello': 'lascio correre fino al livello, poi do una candela in piu\' per il nuovo massimo'}


def manda(testo, png=None, kb=None, tid=None):
    if not os.environ.get('TELEGRAM_TOKEN', '').strip(): log('TG>', testo[:200]); return
    try:
        cid = B.chat_id()
        if png:
            campi = {'chat_id': cid, 'caption': testo[:1024], 'parse_mode': 'HTML'}
            if kb: campi['reply_markup'] = kb
            r = B.tg('sendPhoto', campi, {'photo': ('grafico.png', png)})
        else:
            r = B.tg('sendMessage', {'chat_id': cid, 'text': testo, 'parse_mode': 'HTML', **({'reply_markup': kb} if kb else {})})
        if tid:
            mm = {}
            try: mm = json.loads((ST / 'messaggi.json').read_text())
            except Exception: pass
            mm[str(r['result']['message_id'])] = tid
            (ST / 'messaggi.json').write_text(json.dumps(dict(list(mm.items())[-500:])))
    except Exception as e:
        log('telegram', e)


def bottoni(sym, tid=None):
    tv = lambda iv: f'https://www.tradingview.com/chart/?symbol=BITGET:{sym}USDT.P&interval={iv}'
    kb = [[{'text': '📈 TV 1M', 'url': tv('1')}, {'text': '📈 TV 5M', 'url': tv('5')}, {'text': '📈 TV 30M', 'url': tv('30')}, {'text': '📈 TV D', 'url': tv('D')}],
          [{'text': '💱 Bitget', 'url': f'https://www.bitget.com/futures/usdt/{sym}USDT'}]]
    if tid: kb.append([{'text': '👍 giusto', 'callback_data': f'f|{tid}|ok'}, {'text': '👎 sbagliato', 'callback_data': f'f|{tid}|no'}])
    return json.dumps({'inline_keyboard': kb})


# Time frame da mostrare per ogni tecnica: dall'alto (contesto) al basso (entrata). Ogni tecnica ha il suo contesto.
TF_GRAFICI = {
    'SLX_ICO_3TOCCO_30M': ['1d', '30m', '5m'], 'VELVET_3TOCCO_30M_DAILY': ['1d', '30m', '5m'],
    'NASDAQ_VIAGRA_SHORT_MINIMO_FINTATO': ['1d', '1h', '30m', '5m'], 'BTC_3TOCCO_1H_ROTTURA_MINIMO_IERI': ['1d', '1h', '5m'],
    'BEAT_BAD_DAILY_RITEST_RIMANGIATO': ['1w', '1d', '30m', '5m'], 'ALLO_VIAGRA_30M_SOTTO_MASSIMO_IERI': ['1d', '30m', '5m'],
    'SNXX_STRAPPO_SOTTO_3TOCCO': ['1d', '30m', '5m'], 'MU_3ROSSE_5M_TEST_EMA10': ['1w', '1d', '30m', '5m'],
    'ESPORTS2_FINTA_NUOVA_4H': ['1d', '4h', '5m'], 'SKHYNIX_VIAGRA_30M_MASSIMO_FALLITO': ['1d', '4h', '30m'],
    'ICNT_VIAGRA_5M_HAMMER_FALLITO': ['1d', '30m', '5m'], 'MU13_FINTA_LIVELLO_SHORT_30M': ['1d', '1h', '30m'],
    'H_CAPITOLAZIONE_5M_ROTTURA_MAX': ['1d', '30m', '5m'], 'SOXL_BAD_SHORT_4H_RIMBALZO_SOTTO_EMA': ['1d', '4h', '30m', '5m'],
    'SPACEX_COMPRESSIONE_5M_ROTTURA_VOLUME': ['1d', '30m', '5m'], 'BTC21_HAMMER_30M_TIENE_EMA10': ['1d', '30m', '5m']}
NOME_TF = {'1w': 'SETTIMANALE', '1d': 'DAILY', '4h': '4 ORE', '1h': '1 ORA', '30m': '30 MINUTI', '5m': '5 MINUTI', '1m': '1 MINUTO'}
QUANTE = {'1w': 40, '1d': 90, '4h': 90, '1h': 96, '30m': 96, '5m': 96, '1m': 120}
FORMATO = {'1w': '%d/%m', '1d': '%d/%m', '4h': '%d/%m %H:%M', '1h': '%d/%m %H:%M', '30m': '%d/%m %H:%M', '5m': '%H:%M', '1m': '%H:%M'}


def grafico(m, tr, t, uscita=None):
    try:
        import grafico_live as G
        K = m.K(t)
        sec = lambda k: [[x[0] / 1000, x[1], x[2], x[3], x[4]] for x in k]
        v = 1 if tr['lato'] == 'long' else -1
        liv = [(tr['entrata'], 'Entrata', '#1f6fd8', False), (tr['stop'], 'Stop', '#d64545', True)]
        if tr.get('target'): liv.append((tr['target'], 'Target', '#1f9d6b', True))
        if tr.get('livello_p'): liv.append((tr['livello_p'], 'Livello', '#e08a00', False))
        if uscita: liv.append((uscita, 'Uscita', '#555555', False))
        titolo = f"{'LONG' if v > 0 else 'SHORT'} {m.sym} · {tr['conf']}"
        tfs = TF_GRAFICI.get(tr['conf'], ['1d', '30m', '1m'])
        pann = []
        for tf in tfs:
            c = K[tf]
            if tf not in ('1m', '1d', '1w'): c = chiusa_o_formazione(c)
            pann.append((sec(c[-(QUANTE[tf] + 230):]), f"{NOME_TF[tf]} · {tr['conf'].split('_')[0]}", QUANTE[tf], FORMATO[tf]))
        return G.disegna_multi(pann, titolo, liv, (tr['t_entrata'] / 1000, tr['entrata'], v))
    except Exception as e:
        log('grafico', e); return None


def chiusa_o_formazione(c):
    return c


# ------------------------------------------------------------------ esecuzione
def apri(s, m, st, prezzo, t):
    I = imp()
    if len(s['aperti']) >= I['motore_max_aperti'] or any(x['sym'] == m.sym for x in s['aperti']): return
    if st['conf'] in [x.strip() for x in str(I['motore_spenti']).split(',') if x.strip()]: return
    rischio = abs(prezzo / st['stop'] - 1)
    if rischio <= 0: return
    size = min(s['saldo'] * I['motore_rischio_pct'] / 100 / rischio, s['saldo'] * I['motore_leva_max'])
    tid = f"{m.sym}-{int(t / 1000)}"
    tr = dict(st, sym=m.sym, id=tid, entrata=float(prezzo), t_entrata=int(t), size=round(size, 2))
    tr.pop('_range', None)
    s['aperti'].append(tr)
    v = '🟢 LONG' if tr['lato'] == 'long' else '🔴 SHORT'
    tgt = f"\n🎯 Target {B.f(tr['target'])} ({(tr['target'] / prezzo - 1) * 100:+.2f}%)" if tr.get('target') else ''
    testo = (f"{v} <b>{m.sym}</b> · {B.h(NOMI.get(tr['conf'], tr['conf']))}\n"
             f"{B.h(tr['motivo'])}" + (f"\nLivello: {B.h(tr['livello'])}" if tr.get('livello') else '') +
             f"\n\n▶️ Entrata {B.f(prezzo)} · ⛔ Stop {B.f(tr['stop'])} ({-rischio * 100:.2f}%){tgt}"
             f"\nGestione: {B.h(GEST.get(tr['gestione'], tr['gestione']))}\nSize {size:.0f} USDT (rischio {I['motore_rischio_pct']}%)")
    manda(testo, grafico(m, tr, t + M1), bottoni(m.sym, tid), tid)
    log('APRO', m.sym, tr['conf'], tr['lato'], prezzo)


def chiudi(s, m, tr, prezzo, t, motivo):
    v = 1 if tr['lato'] == 'long' else -1
    pnl = (prezzo / tr['entrata'] - 1) * 100 * v - 0.04          # commissioni (Bull entra spesso nel book: fee basse)
    usdt = tr['size'] * pnl / 100
    s['saldo'] += usdt
    tr.update(uscita=float(prezzo), t_uscita=int(t), motivo_uscita=motivo, pnl=round(pnl, 3), pnl_usdt=round(usdt, 2))
    s['aperti'] = [x for x in s['aperti'] if x['id'] != tr['id']]
    s['chiusi'].append(tr)
    s['pausa'][m.sym + tr['conf']] = t + (60 if pnl <= 0 else 30) * M1     # niente rientri a raffica sulla stessa conformazione
    if pnl <= 0: s['pausa'][m.sym + tr['lato']] = t + 90 * M1
    durata = (t - tr['t_entrata']) / M1
    em = '✅' if pnl > 0 else '❌'
    testo = (f"{em} <b>USCITA {m.sym}</b> {'LONG' if v > 0 else 'SHORT'} · {B.h(NOMI.get(tr['conf'], tr['conf']))}\n"
             f"{B.f(tr['entrata'])} → {B.f(prezzo)} = <b>{pnl:+.2f}%</b> ({usdt:+.2f} USDT) in {durata:.0f} min\n"
             f"Motivo: {B.h(motivo)}\n💰 Conto {s['saldo']:.2f} USDT")
    manda(testo, grafico(m, tr, t, prezzo), bottoni(m.sym, tr['id']), tr['id'])
    log('CHIUDO', m.sym, tr['conf'], f'{pnl:+.2f}%', motivo)


def controlla_prezzi(s, monete):
    """ogni 10 secondi: inneschi armati (ordini stop) e stop/target dei trade aperti"""
    try: tick = {x['instId'].split('-')[0]: float(x['last']) for x in okx('tickers?instType=SWAP') if x['instId'].endswith('-USDT-SWAP')}
    except Exception as e: log('ticker', e); return
    t = time.time() * 1000
    for tr in list(s['aperti']):
        p = tick.get(tr['sym']); m = monete.get(tr['sym'])
        if p is None or m is None: continue
        v = 1 if tr['lato'] == 'long' else -1
        if (p - tr['stop']) * v <= 0: chiudi(s, m, tr, tr['stop'], t, 'stop'); continue
        if tr.get('target') and tr['gestione'] != 'corri_fino_al_livello' and (p - tr['target']) * v >= 0:
            chiudi(s, m, tr, tr['target'], t, 'target')
    for sym, m in monete.items():
        p = tick.get(sym)
        if p is None: continue
        for k, st in list(m.armati.items()):
            if st.get('vol_min'): continue                    # quelli col volume li controllo a candela chiusa
            if t > st['t_arm'] + st['scade']: del m.armati[k]; continue
            if (st['lato'] == 'long' and p >= st['trigger'] and p > st['stop']) or (st['lato'] == 'short' and p <= st['trigger'] and p < st['stop']):
                del m.armati[k]
                apri(s, m, st, st['trigger'], t)


def minuto(s, monete, t, quali=None):
    """a candela 1M chiusa: gestione con le regole della conformazione, inneschi col volume, nuove conformazioni.
    Ritorna le monete la cui candela non e' ancora arrivata (da riprovare tra qualche secondo)."""
    manca = []
    for sym, m in monete.items():
        if quali is not None and sym not in quali: continue
        try:
            m.aggiorna()
            if not len(m.k1) or m.k1[-1, 0] + M1 < t:
                manca.append(sym); continue
            K = m.K(t)
            if len(K['1m']) < 30 or len(K['30m']) < 70: continue
            for tr in [x for x in s['aperti'] if x['sym'] == sym]:
                ch, px, mot = C.gestisci(tr, K)
                if ch: chiudi(s, m, tr, px, t, mot)
            c1 = K['1m'][-1]; vx = C.vol_x(K['1m'])
            for k, st in list(m.armati.items()):
                if t > st['t_arm'] + st['scade']: del m.armati[k]; continue
                pe = C.innesco(st, c1, vx)
                if pe is not None:
                    del m.armati[k]
                    if st.get('vol_min') and (st.get('entra_a_chiusura') or st['conf'] not in {f.id for f in T.TECNICHE}): pe = c1[4]               # dal vivo: il volume lo so a candela chiusa, entro al prezzo di chiusura
                    apri(s, m, st, pe, t)
            if any(x['sym'] == sym for x in s['aperti']): continue
            if m.liv is None or t - m.t_liv >= 15 * M1: m.liv = C.livelli(K); m.t_liv = t
            ids_t = {f.id for f in T.TECNICHE}
            for st in T.cerca_tecniche(K, m.liv):   # SOLO le tecniche costruite sui trade di Bull (niente famiglie generiche)
                # le tecniche di Bull (una per trade) sono indipendenti: la pausa vale solo per la loro stessa tecnica
                if s['pausa'].get(sym + st['conf'], 0) > t: continue
                if st['conf'] not in ids_t and s['pausa'].get(sym + st['lato'], 0) > t: continue
                v = 1 if st['lato'] == 'long' else -1
                if (K['1m'][-1, 4] - st['trigger']) * v >= 0 and not st.get('limite'): continue     # il prezzo e' gia' oltre: l'ordine deve essere attraversato, non inseguito
                st['t_arm'] = t; st.pop('_range', None)
                m.armati[st['conf'] + st['lato']] = st
        except Exception as e:
            log(sym, 'errore', e)
    return manca


def comandi():
    try:
        import importlib, aggiorna
        importlib.reload(aggiorna)
        aggiorna.main()
    except Exception as e:
        log('aggiorna', e)


def salva_git(msg='motore: stato'):
    if not SU_GITHUB: return
    try:
        subprocess.run('git add -A stato backup chat_id.txt *.py *.json 2>/dev/null; git diff --cached --quiet || '
                       f'(git commit -q -m "{msg}" && git pull -q --rebase --autostash -X theirs && git push -q)', shell=True, cwd=QUI, timeout=60)
    except Exception as e:
        log('git', e)


def firme():
    return {p.name: p.stat().st_mtime for p in QUI.glob('*.py')}


def main():
    os.environ['MOTORE'] = '1'
    inizio = time.time()
    if not imp()['motore_attivo']:
        log('motore spento da impostazioni (motore_attivo)'); return
    s = carica(); salva(s)
    lista = universo(); log('monete', len(lista), lista[:12])
    monete = {}
    for sym in lista:
        try: monete[sym] = Moneta(sym)
        except Exception as e: log(sym, 'dati non scaricati', e)
        time.sleep(0.15)
    for tr in s['aperti']:
        if tr['sym'] not in monete:
            try: monete[tr['sym']] = Moneta(tr['sym'])
            except Exception: pass
    if '--saluta' in sys.argv:
        manda(f"🤖 Motore Bull acceso: guardo {len(monete)} monete a 1 minuto. Trade aperti: {len(s['aperti'])}.")
    f0 = firme(); attesa = []; ult_min = 0; ult_prezzi = 0; ult_cmd = 0; ult_git = time.time(); ult_uni = time.time()
    while time.time() - inizio < DURATA:
        ora = time.time()
        if ora - ult_cmd >= 5:
            comandi(); ult_cmd = ora
            if firme() != f0:                                    # e' arrivato un aggiornamento via zip: riparto con il codice nuovo
                salva(s); salva_git('motore: aggiornamento installato'); log('codice nuovo: riparto')
                os.execv(sys.executable, [sys.executable] + sys.argv)
        t_min = int(ora // 60) * 60 * 1000
        if t_min != ult_min and ora % 60 >= 4:
            attesa = minuto(s, monete, t_min); ult_min = t_min; salva(s)
        elif attesa and ora % 60 < 50 and ora - ult_prezzi >= 5:
            attesa = minuto(s, monete, t_min, set(attesa)); ult_prezzi = ora; salva(s)
        elif ora - ult_prezzi >= 10:
            controlla_prezzi(s, monete); ult_prezzi = ora; salva(s)
        if ora - ult_uni >= 1800:
            for sym in universo():
                if sym not in monete:
                    try: monete[sym] = Moneta(sym)
                    except Exception: pass
            ult_uni = ora
        if ora - ult_git >= 600:
            salva_git(); ult_git = ora
        time.sleep(1)
    salva(s); salva_git('motore: fine giro')
    log('fine giro')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        (ST / 'ultimo_errore.txt').write_text(time.strftime('%d/%m %H:%M motore\n') + traceback.format_exc())
        raise
