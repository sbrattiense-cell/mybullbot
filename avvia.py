# -*- coding: utf-8 -*-
"""
MyBullBot sul TELEFONO (Termux) o sul PC: un ciclo che non si ferma mai.
  • ogni 3 secondi legge Telegram (comandi e file nuovi: risposta quasi immediata, come lo Sbrattabot)
  • ogni minuto la sentinella (tecniche su carta, entrate, uscite)
  • ogni 4 ore l'analisi dei livelli (o subito con /giro)
Il token del bot sta in token.txt nella stessa cartella (non va mai mandato in chat).
Avvio:   python avvia.py
"""
import os, sys, time, json, subprocess, urllib.request, urllib.parse
from pathlib import Path

QUI = Path(__file__).resolve().parent
ST = QUI / 'stato'; ST.mkdir(exist_ok=True)
OGNI_SENTINELLA = 60          # secondi
OGNI_ANALISI = 4 * 3600


def log(*a):
    riga = time.strftime('%d/%m %H:%M:%S ') + ' '.join(str(x) for x in a)
    print(riga, flush=True)
    try:
        f = QUI / 'log.txt'
        if f.exists() and f.stat().st_size > 2_000_000: f.replace(QUI / 'log_vecchio.txt')
        with open(f, 'a', encoding='utf-8') as fo: fo.write(riga + '\n')
    except Exception: pass


def token():
    f = QUI / 'token.txt'
    if not f.exists(): sys.exit('Manca token.txt: crealo con il token di BotFather (vedi istruzioni).')
    return f.read_text().strip()


def impara_chat(tok):
    """la prima volta: aspetta un messaggio al bot per sapere a chi scrivere"""
    fp = QUI / 'chat_id.txt'
    if fp.exists() and fp.read_text().strip(): return
    log('Scrivi /start al bot su Telegram: aspetto il messaggio...')
    while True:
        try:
            with urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/getUpdates?timeout=25', timeout=40) as r:
                j = json.loads(r.read().decode())
            ids = [u.get('message', {}).get('chat', {}).get('id') for u in j.get('result', [])]
            ids = [i for i in ids if i]
            if ids:
                fp.write_text(str(ids[-1])); log('chat salvata:', ids[-1])
                urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage', data=urllib.parse.urlencode(
                    {'chat_id': ids[-1], 'text': '🤖 MyBullBot acceso su questo dispositivo. Scrivi /aiuto per i comandi.'}).encode(), timeout=30)
                return
        except Exception as e: log('attesa chat:', e); time.sleep(5)


def main():
    tok = token(); env = dict(os.environ, TELEGRAM_TOKEN=tok, PYTHONIOENCODING='utf-8')
    env.pop('GITHUB_REPOSITORY', None); env.pop('GITHUB_TOKEN', None)
    impara_chat(tok)
    log('MyBullBot avviato in', QUI)
    sent = analisi = None; t_sent = 0; t_analisi = 0
    if not (ST / 'livelli.json').exists(): t_analisi = 0
    else: t_analisi = (ST / 'livelli.json').stat().st_mtime
    while True:
        try:
            ora = time.time()
            # 1) Telegram: comandi e file
            try: subprocess.run([sys.executable, 'aggiorna.py'], cwd=QUI, env=env, timeout=120, capture_output=True)
            except Exception as e: log('aggiorna:', e)
            # 2) riavvio chiesto (avvia.py nuovo)
            if (ST / 'riavvia').exists():
                (ST / 'riavvia').unlink(); log('riavvio con la versione nuova')
                os.execv(sys.executable, [sys.executable, str(QUI / 'avvia.py')])
            # 3) analisi dei livelli ogni 4 ore o con /giro
            if analisi is None or analisi.poll() is not None:
                if analisi is not None and analisi.returncode: log('analisi finita con errore', analisi.returncode)
                analisi = None
                if (ST / 'giro_subito').exists() or ora - t_analisi >= OGNI_ANALISI:
                    try: (ST / 'giro_subito').unlink()
                    except FileNotFoundError: pass
                    t_analisi = ora; log('analisi dei livelli...')
                    analisi = subprocess.Popen([sys.executable, 'bullbot.py'], cwd=QUI, env=env, stdout=open(QUI / 'log_analisi.txt', 'w'), stderr=subprocess.STDOUT)
            # 4) sentinella ogni minuto (mai due insieme)
            if sent is not None and sent.poll() is not None:
                if sent.returncode: log('sentinella finita con errore', sent.returncode, '(vedi log_sentinella.txt)')
                sent = None
            if sent is None and ora - t_sent >= OGNI_SENTINELLA:
                t_sent = ora
                sent = subprocess.Popen([sys.executable, 'sentinella.py'], cwd=QUI, env=env, stdout=open(QUI / 'log_sentinella.txt', 'w'), stderr=subprocess.STDOUT)
            elif sent is not None and ora - t_sent > 600:
                sent.kill(); log('sentinella bloccata da 10 minuti: fermata')
        except Exception as e:
            log('errore nel ciclo:', e)
        time.sleep(3)


if __name__ == '__main__':
    main()
