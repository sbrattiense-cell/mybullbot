# -*- coding: utf-8 -*-
"""
Aggiornamenti da Telegram, senza toccare GitHub (come lo Sbrattabot).
Gira ogni 5 minuti insieme alla sentinella e legge i messaggi che hai mandato al bot:

  • mandi un FILE (bullbot.py, sentinella.py, analisi_bull.py, impostazioni.json)
        -> lo controlla, salva la versione vecchia in backup/ e lo mette al suo posto
  • /impostazioni                 -> ti mostra le impostazioni di ricerca
  • /imposta chiave valore        -> cambia un'impostazione   (es. /imposta monete 80)
  • /escludi PEPE  · /includi PEPE
  • /giro                         -> lancia subito un giro di analisi
  • /conto                        -> saldo del conto simulato, trade aperti e ultimi chiusi
  • /grafico ADA [4h]             -> grafico della moneta con i trigger evidenziati (e il trade aperto, se c'e')
  • /ripristina bullbot.py        -> rimette la versione precedente
  • /aiuto

Accetta comandi SOLO dalla tua chat (chat_id.txt o segreto TELEGRAM_CHAT_ID).
"""
import ast, json, os, shutil, time, urllib.request, urllib.parse
from pathlib import Path

QUI = Path(__file__).resolve().parent
ST = QUI / 'stato'; BK = QUI / 'backup'
FILE_OK = {'bullbot.py', 'sentinella.py', 'analisi_bull.py', 'aggiorna.py', 'tecniche_live.py', 'grafico_live.py', 'avvia.py', 'alto_basso.py', 'zone_carta.py', 'bull_stile.py', 'modello_stile.json', 'impostazioni.json', 'motore.py', 'conformazioni.py', 'tecniche_bull.py'}
TOK = os.environ.get('TELEGRAM_TOKEN', '').strip()

# copia dei valori di partenza: aggiorna.py non importa il bot, cosi' /ripristina funziona anche se un file nuovo e' rotto
DEFAULT = dict(monete=60, classifica=30, seconda_passata=24, distanza_max_trigger_pct=15, validita_minima='BASSA',
               escludi=[], sentinella_attiva=True, sentinella_distanza_pct=3, catalogo_attivo=True,
               conto_usdt=1000.0, rischio_pct=1.0, rischio_short_pct=1.0, rischio_bomba_pct=0.25, leva_max=5.0,
               max_aperti=10, tecniche_da=1, tecniche_a=150,
               classifica_telegram=False, zone_telegram=False, messaggi_bomba=False,
               modo='zone', rr_minimo=2.0, pulizia_minima=0.0, stile_minimo=0.0, solo_trigger_daily=True, escludi_ieri=True, salta_movimento_24h_pct=25.0, daily_richiesti='lv,conf,ema,spa', tecniche_ab='ATTPL,ATTPS,AMDIL,AMDIS,AT60L,AT60S,ABUDL,ABADS')


def impostazioni():
    d = dict(DEFAULT)
    try: d.update(json.load(open(QUI / 'impostazioni.json', encoding='utf-8')))
    except Exception: pass
    return d


def tg(metodo, campi=None):
    req = urllib.request.Request(f'https://api.telegram.org/bot{TOK}/{metodo}', data=urllib.parse.urlencode(campi or {}).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def scarica(file_id):
    p = tg('getFile', {'file_id': file_id})['result']['file_path']
    for prova in range(3):                                 # a volte il download da Telegram si interrompe: riprovo
        try:
            with urllib.request.urlopen(f'https://api.telegram.org/file/bot{TOK}/{p}', timeout=90) as r:
                return r.read()
        except Exception:
            if prova == 2: raise
            time.sleep(3)


def mia_chat():
    if os.environ.get('TELEGRAM_CHAT_ID', '').strip(): return os.environ['TELEGRAM_CHAT_ID'].strip()
    fp = QUI / 'chat_id.txt'
    return fp.read_text().strip() if fp.exists() else ''


def valido(nome, dati):
    testo = dati.decode('utf-8')
    if nome.endswith('.py'): ast.parse(testo)          # errore di sintassi -> non lo installa
    else:
        d = json.loads(testo)
        if not isinstance(d, dict): raise ValueError('il file deve essere un oggetto {...}')
    return testo


def installa_zip(dati):
    """lo zip del bot (mybullbot_github.zip): installa tutti i .py e .json che contiene, controllati uno per uno.
    Restano come sono: le tue impostazioni, lo stato (conto, trade), i backup e i file di GitHub."""
    import zipfile, io
    fatti, saltati = [], []
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        for info in z.infolist():
            nome = info.filename.split('/')[-1]
            if info.is_dir() or not nome or not nome.endswith(('.py', '.json')): continue
            if any(x in info.filename for x in ('stato/', 'backup/', '.github/', '__pycache__')) or nome in ('impostazioni.json',): continue
            try:
                testo = valido(nome, z.read(info)); vecchio = (QUI / nome).read_text(encoding='utf-8') if (QUI / nome).exists() else None
                if testo == vecchio: continue
                installa(nome, testo); fatti.append(nome)
                if nome == 'avvia.py': ST.mkdir(exist_ok=True); (ST / 'riavvia').write_text('1')
            except Exception as e: saltati.append(f'{nome} ({str(e)[:60]})')
    r = f"📦 Pacchetto installato: {', '.join(fatti) if fatti else 'niente di nuovo, era già tutto aggiornato'}."
    if saltati: r += f"\n⚠️ Non installati: {', '.join(saltati)}"
    return r + '\nLe versioni vecchie sono in backup. Vale dal prossimo giro.'


def installa(nome, testo):
    BK.mkdir(exist_ok=True); dst = QUI / nome
    if dst.exists(): shutil.copy(dst, BK / nome)
    dst.write_text(testo, encoding='utf-8')


def converti(v, vecchio):
    if isinstance(vecchio, bool): return v.lower() in ('1', 'si', 'sì', 'true', 'on', 'acceso')
    if isinstance(vecchio, int): return int(float(v.replace(',', '.')))
    if isinstance(vecchio, float): return float(v.replace(',', '.'))
    if isinstance(vecchio, list): return [x.strip().upper() for x in v.replace(',', ' ').split() if x.strip()]
    return v.upper() if v.upper() in ('BASSA', 'MEDIA', 'ALTA') else v


def salva_imp(d):
    installa('impostazioni.json', json.dumps(d, indent=2, ensure_ascii=False) + '\n')


def lancia_giro():
    repo = os.environ.get('GITHUB_REPOSITORY'); gh = os.environ.get('GITHUB_TOKEN')
    if not (repo and gh):                                  # sul telefono (avvia.py): un segnale che il ciclo legge subito
        ST.mkdir(exist_ok=True); (ST / 'giro_subito').write_text('1'); return True
    req = urllib.request.Request(f'https://api.github.com/repos/{repo}/actions/workflows/bullbot.yml/dispatches',
                                 data=json.dumps({'ref': os.environ.get('GITHUB_REF_NAME', 'main')}).encode(),
                                 headers={'Authorization': f'Bearer {gh}', 'Accept': 'application/vnd.github+json'})
    urllib.request.urlopen(req, timeout=30); return True


def grafico(arg):
    """(didascalia, png): candele del TF scelto, EMA10/60/223, trigger dei TF grandi (fintati in oro) e trade aperto"""
    import sentinella as S, grafico_live as G
    sym = arg[0].upper().replace('USDT', '').replace('/', ''); tf = (arg[1].lower() if len(arg) > 1 else '1h').replace('1d', 'D').replace('d', 'D')
    if tf not in ('5m', '30m', '1h', '4h', 'D'): tf = '1h'
    try: fonte = json.loads((ST / 'universo.json').read_text())['fonte']
    except Exception: fonte = 'Bitget'
    c = S.candele(fonte, sym, tf, 300)
    if len(c) < 20: raise ValueError(f'non trovo le candele di {sym}')
    liv, righe = [], []
    try: L = json.loads((ST / 'livelli.json').read_text()).get('livelli', {}).get(sym, [])
    except Exception: L = []
    for x in L:
        liv.append((x['livello'], ('TRIGGER FINTATO' if x.get('fintato') else 'trigger') + (' sopra' if x['lato'] == 'sopra' else ' sotto'), '#d4a017' if x.get('fintato') else '#f1c40f', False))
        righe.append(f"• trigger {x['lato']} {x['livello']:.6g}" + (' (FINTATO)' if x.get('fintato') else '') + f" – {x.get('tipo', '')}")
    entrata, zone = None, []
    try: ap = [t for t in json.loads((ST / 'carta.json').read_text()).get('aperti', []) if t['sym'] == sym]
    except Exception: ap = []
    for t in ap:
        liv += [(t['entrata'], 'entrata ' + t['tec'], '#14171c', True), (t['stop'], 'stop', '#d64545', True)]
        entrata = (t['t_entrata'], t['entrata'], t['v'])
        righe.append(f"• trade aperto {t['tec']} {'LONG' if t['v'] > 0 else 'SHORT'}: entrata {t['entrata']:.6g}, stop {t['stop']:.6g}" + (' (a pareggio)' if t.get('pareggio') else ''))
    for x in L[:2]: zone.append((x['livello'] * 0.997, x['livello'] * 1.003, '#f1c40f'))
    png = G.disegna(c, f'{sym} · {tf.upper()} · {fonte}', liv, entrata, zone, mostra=100)
    cap = f"📈 <b>{sym}</b> {tf.upper()}\n" + ('\n'.join(righe) if righe else 'Nessun trigger dei TF grandi per questa moneta nell\'ultimo giro (solo le prime monete della classifica li hanno).')
    return cap[:1024], png, bottoni_tf(sym)


def manda_foto(cid, cap, png, kb=None):
    import uuid
    b = uuid.uuid4().hex; body = b''
    for k, v in (('chat_id', cid), ('caption', cap), ('parse_mode', 'HTML')) + ((('reply_markup', kb),) if kb else ()):
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="grafico.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + png + f'\r\n--{b}--\r\n'.encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{TOK}/sendPhoto', data=body, headers={'Content-Type': f'multipart/form-data; boundary={b}'})
    urllib.request.urlopen(req, timeout=60).read()


def stato_bot():
    """il bot e' vivo? ultimo giro della sentinella e dell'analisi, trade aperti"""
    def eta(f):
        try: return f'{int((time.time() - (ST / f).stat().st_mtime) / 60)} min fa'
        except Exception: return 'mai'
    try: st = json.loads((ST / 'carta.json').read_text()); ap = len(st.get('aperti', [])); sal = st.get('saldo')
    except Exception: ap, sal = 0, None
    return (f"🤖 <b>MyBullBot acceso</b>\nUltimo controllo tecniche: {eta('carta.json')}\nUltima analisi dei livelli: {eta('livelli.json')}\n"
            f"Trade aperti: {ap}" + (f" · conto {sal:.2f} USDT" if sal is not None else ''))


def carica_json(nome, vuoto):
    try: return json.loads((ST / nome).read_text())
    except Exception: return vuoto


def salva_feedback(tid, **k):
    fb = carica_json('feedback.json', {}); x = fb.setdefault(tid, {'quando': int(time.time())})
    if 'commento' in k and x.get('commento'): k['commento'] = x['commento'] + ' | ' + k['commento']
    x.update(k); ST.mkdir(exist_ok=True); (ST / 'feedback.json').write_text(json.dumps(fb, ensure_ascii=False))


def esporta_feedback(fb):
    """il tuo giudizio + tutto quello che il bot aveva visto (livello, conferme, spazio, entrata, stop, target, risultato)"""
    st = carica_json('carta.json', {}); tr = {t.get('id'): t for t in st.get('aperti', []) + st.get('chiusi', []) if t.get('id')}
    out = []
    for tid, x in fb.items():
        t = tr.get(tid, {})
        out.append(dict(trade=tid, voto=x.get('voto'), commento=x.get('commento'), **{k: t.get(k) for k in (
            'sym', 'v', 'titolo', 'nome_livello', 'livello', 'zona', 'conferme', 'motivo_5m', 'entrata', 'stop_iniziale', 'target', 'nome_target',
            'spazio', 'rr', 'pulizia', 'stile', 't_entrata', 'uscita', 't_uscita', 'pnl', 'motivo')}))
    return out


def manda_file(cid, nome, dati, cap):
    import uuid
    b = uuid.uuid4().hex; body = b''
    for k, v in (('chat_id', cid), ('caption', cap)):
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{nome}"\r\nContent-Type: application/json\r\n\r\n'.encode() + dati + f'\r\n--{b}--\r\n'.encode()
    urllib.request.urlopen(urllib.request.Request(f'https://api.telegram.org/bot{TOK}/sendDocument', data=body,
                                                  headers={'Content-Type': f'multipart/form-data; boundary={b}'}), timeout=60).read()


def conto_motore():
    try: s = json.loads((ST / 'motore.json').read_text())
    except Exception: return None
    p = s.get('partenza', 1000.0); ch = s.get('chiusi', []); vinti = sum(1 for t in ch if t['pnl'] > 0)
    r = [f"💰 <b>Conto simulato – Motore Bull</b>: {s['saldo']:.2f} USDT ({(s['saldo'] / p - 1) * 100:+.2f}% da {p:.0f})",
         f"Trade chiusi: {len(ch)} · vinti {vinti} · totale {sum(t['pnl_usdt'] for t in ch):+.2f} USDT"]
    ap = s.get('aperti', [])
    r.append(f"\n<b>Aperti ({len(ap)})</b>" if ap else '\nNessun trade aperto')
    for t in ap: r.append(f"• {t['conf']} {'LONG' if t['lato'] == 'long' else 'SHORT'} {t['sym']} entrata {t['entrata']:.6g} stop {t['stop']:.6g}")
    if ch:
        r.append('\n<b>Ultimi chiusi</b>')
        for t in ch[-10:]: r.append(f"• {t['sym']} {t['conf']} {t['pnl']:+.2f}% = {t['pnl_usdt']:+.2f} USDT ({t['motivo_uscita']})")
    return '\n'.join(r)


def conto():
    if (ST / 'motore.json').exists():
        x = conto_motore()
        if x: return x
    try: st = json.loads((ST / 'carta.json').read_text())
    except Exception: return 'Il conto simulato parte al primo giro della sentinella.'
    if 'saldo' not in st: return 'Il conto simulato parte al primo giro della sentinella.'
    p = st.get('partenza', 1000.0); s = st['saldo']; ch = [t for t in st.get('chiusi', []) if 'pnl_usdt' in t]
    vinti = sum(1 for t in ch if t['pnl'] > 0.05)
    r = [f"💰 <b>Conto simulato</b>: {s:.2f} USDT ({(s / p - 1) * 100:+.2f}% da {p:.0f})",
         f"Trade chiusi: {len(ch)} · vinti {vinti} · totale {sum(t['pnl_usdt'] for t in ch):+.2f} USDT"]
    ap = st.get('aperti', [])
    r.append(f"\n<b>Aperti ({len(ap)})</b>" if ap else '\nNessun trade aperto')
    for t in ap: r.append(f"• {t['tec']} {t['sym']} entrata {t['entrata']:.6g} stop {t['stop']:.6g} · size {t.get('size', 0):.0f} USDT{' · a pareggio' if t.get('pareggio') else ''}")
    if ch:
        r.append('\n<b>Ultimi chiusi</b>')
        for t in ch[-8:]: r.append(f"• {t['tec']} {t['sym']} {t['pnl']:+.2f}% = {t['pnl_usdt']:+.2f} USDT")
    return '\n'.join(r)


# ---- MENU: tastiera fissa in basso + comandi nel tasto "/" di Telegram
MENU = json.dumps({'keyboard': [[{'text': '📊 Conto'}, {'text': '📂 Aperti'}, {'text': '🤖 Stato'}],
                                [{'text': '📉 Grafico'}, {'text': '🔄 Analisi'}, {'text': '⚙️ Impostazioni'}], [{'text': '❓ Aiuto'}]],
                   'resize_keyboard': True, 'is_persistent': True})
TASTI = {'📊 Conto': '/conto', '📂 Aperti': '/aperti', '🤖 Stato': '/stato', '📉 Grafico': '/grafico', '🔄 Analisi': '/giro',
         '⚙️ Impostazioni': '/impostazioni', '❓ Aiuto': '/aiuto'}
COMANDI = [('feedback', 'il file con i tuoi giudizi sui trade, da mandare a Claude'), ('conto', 'saldo del conto simulato e ultimi trade'), ('aperti', 'trade aperti, con i grafici'), ('stato', 'il bot è acceso?'),
           ('grafico', 'grafico di una moneta: /grafico ADA 4h'), ('giro', 'analisi dei livelli subito'), ('impostazioni', 'impostazioni'),
           ('menu', 'mostra i tasti'), ('aiuto', 'tutti i comandi')]


def bottoni_tf(sym, tf=None):
    """link che funzionano sempre: TradingView 5M / 1H / daily e il future su Bitget"""
    tv = lambda iv: f'https://www.tradingview.com/chart/?symbol=BITGET:{sym}USDT.P&interval={iv}'
    return json.dumps({'inline_keyboard': [[{'text': '📈 TV 5M', 'url': tv('5')}, {'text': '📈 TV 1H', 'url': tv('60')}, {'text': '📈 TV D', 'url': tv('D')}],
                                           [{'text': '💱 Bitget', 'url': f'https://www.bitget.com/futures/usdt/{sym}USDT'}]]})


def aperti():
    if (ST / 'motore.json').exists():
        try: am = json.loads((ST / 'motore.json').read_text()).get('aperti', [])
        except Exception: am = []
        if not am: return ['Nessun trade aperto in questo momento.']
        return [dict(text=f"{'🟢 LONG' if t['lato'] == 'long' else '🔴 SHORT'} <b>{t['sym']}</b> · {t['conf']}\nEntrata {t['entrata']:.6g} · stop {t['stop']:.6g}"
                          + (f" · target {t['target']:.6g}" if t.get('target') else '') + f" · size {t.get('size', 0):.0f} USDT", kb=bottoni_tf(t['sym'])) for t in am]
    try: ap = json.loads((ST / 'carta.json').read_text()).get('aperti', [])
    except Exception: ap = []
    if not ap: return ['Nessun trade aperto in questo momento.']
    out = []
    for t in ap:
        tf = {'BUD': '4h', 'BAD': '4h'}.get(t['tec'][:3], '1h') if t['tec'] not in ('BOM5',) else '5m'
        tf = t.get('tf', tf)
        nome = {'ZONA': 'zona trigger daily', 'ATTP': 'terzo tocco plus 1H', 'AMDI': 'massimo/minimo di ieri 1H', 'AT60': 'terzo tocco EMA60 1H', 'ABUD': 'BUD 4H', 'ABAD': 'BAD 4H'}.get(t['tec'][:4], t['tec'])
        out.append(dict(text=f"{'🟢 LONG' if t['v'] > 0 else '🔴 SHORT'} <b>{t['sym']}</b> · {nome}\nEntrata {t['entrata']:.6g} · stop {t['stop']:.6g}"
                             + (' (a pareggio)' if t.get('pareggio') else '') + f" · size {t.get('size', 0):.0f} USDT", kb=bottoni_tf(t['sym'], tf)))
    return out


AIUTO = ('<b>Comandi MyBullBot</b>\n'
         '/impostazioni – mostra le impostazioni di ricerca\n'
         '/imposta chiave valore – es. <code>/imposta monete 80</code>, <code>/imposta validita_minima MEDIA</code>\n'
         '/escludi PEPE · /includi PEPE\n'
         '/giro – analisi subito · /stato – il bot è acceso? ultimo giro\n'
         '/conto – saldo del conto simulato (1000 USDT di partenza), trade aperti e ultimi chiusi\n'
         '/grafico ADA – grafico 1H con i trigger evidenziati · <code>/grafico ADA 4h</code> (anche 5m, 30m, D)\n'
         '<code>/imposta rischio_pct 1</code> (long) · <code>/imposta rischio_short_pct 1</code> · <code>/imposta max_aperti 10</code> · con 0 una tecnica si spegne\n'
         '<code>/imposta daily_richiesti lv,conf,ema,spa</code> – controlli del daily (livello, conformazione, EMA, spazio)\n'
         '<code>/imposta modo vecchio</code> – torna alle tecniche di prima (short con volume) · <code>/imposta modo alto_basso</code>\n'
         '/azzera – fa ripartire il conto simulato da 1000 USDT\n'
         '<b>Il tuo giudizio</b>: 👍/👎 sotto ogni trade, oppure rispondi al messaggio del trade con come la vedi. /feedback ti manda il file da girare a Claude\n'
         '<code>/imposta rr_minimo 2</code> – spazio minimo sul daily (spazio/rischio) per entrare\n'
         '/ripristina bullbot.py – torna alla versione prima\n'
         '📦 <b>Aggiornamenti</b>: mandami lo zip <code>mybullbot_github.zip</code> e installo tutto in una volta (le impostazioni e il conto restano).\n'
         '<i>Usa i tasti qui sotto. Per un grafico scrivi solo il nome della moneta (es. ADA, oppure ADA 4h).</i>')


def motore_vivo():
    try: return time.time() - int((ST / 'motore_vivo.txt').read_text().strip()) < 20 * 60
    except Exception: return False


def sincronizza_git():
    """Su GitHub Actions: dopo un pacchetto installato la copia di lavoro risulta modificata (backup/ e file nuovi) e il salvataggio
    del motore (git pull --rebase) si rifiuta di andare avanti. Qui salvo tutto e rimetto in pari il repository."""
    if not os.environ.get('GITHUB_ACTIONS'): return
    import subprocess
    try:
        sporco = subprocess.run('git status --porcelain -- backup "*.py" "*.json"', shell=True, cwd=QUI, capture_output=True, text=True, timeout=30).stdout.strip()
        if not sporco: return
        subprocess.run('git add -A backup 2>/dev/null; git add -A stato 2>/dev/null; git add -A -- "*.py" "*.json" 2>/dev/null; git diff --cached --quiet || git commit -q -m "pacchetto installato"; '
                       'git pull -q --rebase --autostash -X theirs && git push -q', shell=True, cwd=QUI, timeout=90)
    except Exception as e:
        print('sincronizza_git', e)


def main():
    sincronizza_git()
    if not TOK: print('niente TELEGRAM_TOKEN: salto gli aggiornamenti'); return
    if os.environ.get('MOTORE') != '1' and motore_vivo():
        print('il motore a 1 minuto e\' acceso e legge lui i comandi'); return
    cid = mia_chat()
    if not cid: print('chat non ancora nota: la impara il primo giro del bot'); return
    ST.mkdir(exist_ok=True); fo = ST / 'aggiorna.json'
    off = json.loads(fo.read_text()).get('offset', 0) if fo.exists() else 0
    if not (ST / 'comandi_ok2').exists():                    # una volta sola: i comandi nel tasto "/" di Telegram
        try: tg('setMyCommands', {'commands': json.dumps([{'command': a, 'description': b} for a, b in COMANDI])}); (ST / 'comandi_ok2').write_text('1')
        except Exception as e: print('setMyCommands', e)
    up = tg('getUpdates', {'offset': off, 'timeout': 0}).get('result', [])
    if not up: return
    risposte = []
    for u in up:
        off = max(off, u['update_id'] + 1)
        cq = u.get('callback_query')
        if cq and cq.get('data', '').startswith('f|'):       # 👍 / 👎 sotto un trade
            if str(cq.get('message', {}).get('chat', {}).get('id')) != str(cid): continue
            _, tid, voto = cq['data'].split('|')
            salva_feedback(tid, voto=voto)
            try: tg('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': 'Registrato 👍' if voto == 'ok' else 'Registrato 👎'})
            except Exception: pass
            risposte.append(f"📝 {tid.split('-')[0]}: {'👍 giusto' if voto == 'ok' else '👎 sbagliato'} registrato. "
                            "Se vuoi spiegarmi perché, <b>rispondi al messaggio del trade</b> (tieni premuto → Rispondi) e scrivi come la vedi.")
            continue
        if cq:                                              # bottone sotto un trade: grafico di quel TF
            try: tg('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': 'Preparo il grafico…'})
            except Exception: pass
            if str(cq.get('message', {}).get('chat', {}).get('id')) != str(cid): continue
            try:
                _, sym, tf = cq.get('data', '').split('|'); risposte.append(grafico([sym, tf]))
            except Exception as e: risposte.append(f'❌ grafico non fatto: {str(e)[:150]}')
            continue
        m = u.get('message') or {}
        if str(m.get('chat', {}).get('id')) != str(cid): continue          # solo tu
        try:
            doc = m.get('document')
            if doc and doc.get('file_name', '').lower().endswith('.zip'):     # pacchetto: installa tutto in una volta
                risposte.append(installa_zip(scarica(doc['file_id']))); continue
            if doc:
                nome = doc.get('file_name', '')
                if nome not in FILE_OK: risposte.append(f'⚠️ {nome}: non è un file del bot, lo ignoro'); continue
                testo = valido(nome, scarica(doc['file_id'])); installa(nome, testo)
                if nome == 'avvia.py': ST.mkdir(exist_ok=True); (ST / 'riavvia').write_text('1')
                risposte.append(f'✅ <b>{nome}</b> installato (la versione vecchia è in backup). Vale dal prossimo giro.'); continue
            t = (m.get('text') or '').strip()
            rif = (m.get('reply_to_message') or {}).get('message_id')
            if rif and t and not t.startswith('/'):           # risposta al messaggio di un trade = il tuo commento
                tid = carica_json('messaggi.json', {}).get(str(rif))
                if tid:
                    salva_feedback(tid, commento=t); risposte.append(f"📝 Commento salvato per {tid.split('-')[0]}. Lo uso per correggere il modo di entrare."); continue
            t = TASTI.get(t, t)
            if t == '/grafico': risposte.append('Scrivi il nome della moneta, per esempio <code>ADA</code> oppure <code>ADA 4h</code> (anche 5m, 1h, D).'); continue
            parti = t.split()
            if not t.startswith('/') and 1 <= len(parti) <= 2 and parti[0].isalnum() and len(parti[0]) <= 15 and \
                    (len(parti) == 1 or parti[1].lower() in ('5m', '30m', '1h', '4h', 'd', '1d')):
                t = '/grafico ' + t                          # "ADA" o "ADA 4h" = grafico
            if not t.startswith('/'): continue
            cmd, *arg = t.split(maxsplit=2); cmd = cmd.split('@')[0].lower()
            imp = impostazioni()
            if cmd in ('/aiuto', '/start', '/help', '/menu'): risposte.append(dict(text=AIUTO, kb=MENU))
            elif cmd == '/aperti': risposte += aperti()
            elif cmd == '/feedback':
                fb = carica_json('feedback.json', {})
                if not fb: risposte.append('Nessun feedback ancora: usa 👍/👎 sotto i trade o rispondi ai loro messaggi.'); continue
                try: manda_file(cid, 'feedback_mybullbot.json', json.dumps(esporta_feedback(fb), indent=1, ensure_ascii=False).encode(),
                                f'📝 {len(fb)} trade con il tuo giudizio. Inoltra questo file a Claude in chat: lo uso per correggere le regole di entrata.')
                except Exception as e: risposte.append(f'❌ file non mandato: {str(e)[:150]}')
            elif cmd == '/azzera':
                if arg[:1] != ['si']: risposte.append('Riparte il conto simulato da zero (1000 USDT, nessun trade). Per confermare scrivi <code>/azzera si</code>'); continue
                cs = ST / 'carta.json'
                try: st = json.loads(cs.read_text())
                except Exception: st = {}
                st.update(saldo=float(imp.get('conto_usdt', 1000)), partenza=float(imp.get('conto_usdt', 1000)), dal=int(time.time()), aperti=[], attesa=[], chiusi=[], saltati=0)
                cs.write_text(json.dumps(st)); risposte.append('🔄 Conto simulato ripartito da zero.')
            elif cmd == '/impostazioni':
                risposte.append('<b>Impostazioni di ricerca</b>\n' + '\n'.join(f'• {k}: <code>{json.dumps(v, ensure_ascii=False)}</code>' for k, v in imp.items()))
            elif cmd == '/imposta':
                if len(arg) < 2 or arg[0] not in DEFAULT: risposte.append('Uso: /imposta chiave valore. Chiavi: ' + ', '.join(DEFAULT)); continue
                imp[arg[0]] = converti(arg[1], DEFAULT[arg[0]]); salva_imp(imp)
                risposte.append(f'✅ {arg[0]} = <code>{json.dumps(imp[arg[0]], ensure_ascii=False)}</code> (dal prossimo giro)')
            elif cmd in ('/escludi', '/includi') and arg:
                s = set(imp['escludi']); x = {a.upper().replace('USDT', '') for a in ' '.join(arg).replace(',', ' ').split()}
                s = s | x if cmd == '/escludi' else s - x; imp['escludi'] = sorted(s); salva_imp(imp)
                risposte.append(f"✅ escluse: {', '.join(imp['escludi']) or 'nessuna'}")
            elif cmd == '/conto': risposte.append(conto())
            elif cmd == '/grafico':
                if not arg: risposte.append('Uso: /grafico ADA  oppure  /grafico ADA 4h'); continue
                risposte.append(grafico(' '.join(arg).split()))
            elif cmd == '/stato': risposte.append(stato_bot())
            elif cmd == '/giro':
                risposte.append('🚀 giro lanciato: tra 3–5 minuti arriva la classifica' if lancia_giro() else '⚠️ non riesco a lanciarlo: usa Actions → MyBullBot → Run workflow')
            elif cmd == '/ripristina' and arg:
                nome = arg[0]
                if nome in FILE_OK and (BK / nome).exists():
                    installa_vecchio = (BK / nome).read_text(encoding='utf-8'); (QUI / nome).write_text(installa_vecchio, encoding='utf-8')
                    risposte.append(f'↩️ {nome} riportato alla versione precedente')
                else: risposte.append(f'⚠️ nessun backup di {nome}')
        except Exception as e:
            import html, traceback
            try: ST.mkdir(exist_ok=True); (ST / 'ultimo_errore.txt').write_text(time.strftime('%d/%m %H:%M ') + traceback.format_exc())
            except Exception: pass
            risposte.append(f'❌ non fatto: {html.escape(str(e)[:200])}')
    fo.write_text(json.dumps({'offset': off}))
    for r in risposte:
        if isinstance(r, tuple):
            try: manda_foto(cid, *r); time.sleep(0.3); continue
            except Exception as e: r = f'❌ grafico non mandato: {str(e)[:150]}'
        if isinstance(r, dict):
            tg('sendMessage', {'chat_id': cid, 'text': r['text'], 'parse_mode': 'HTML', 'reply_markup': r['kb']}); time.sleep(0.3); continue
        try: tg('sendMessage', {'chat_id': cid, 'text': r, 'parse_mode': 'HTML'})
        except Exception:                                  # se l'HTML non piace a Telegram, lo mando come testo semplice
            try: tg('sendMessage', {'chat_id': cid, 'text': r})
            except Exception as e: print('risposta non mandata', e)
        time.sleep(0.3)


if __name__ == '__main__':
    main()
