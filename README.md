# MyBullBot

Il nostro "Bull bot", con la logica di Scalping The Bull: **TF grande → conferma sui TF stretti → entrata a 5M/1M**.

- **Ogni 4 ore** (`bullbot.py`):
  1. legge mensile, settimanale e daily delle 60 monete con più volume sui futures USDT;
  2. cerca i livelli trigger e verifica che trovino corrispondenza su 4H, 1H e 30M;
  3. riconosce i setup studiati (T1, T2, terzo tocco ravvicinato) e i rischi (viagra, target già preso), poi dà un voto di validità;
  4. manda su Telegram la classifica, i 9 grafici e una scheda per moneta con zona, alert e piano di entrata.
- **Ogni 5 minuti** (`sentinella.py`): quando il prezzo entra in una zona, legge 30M, 5M e 1M e scrive ALERT, FINTA, ANTICIPO 1M, ROTTURA o INVERSIONE, con entrata, stop, target e size.

Il segreto richiesto è `TELEGRAM_TOKEN` (Settings → Secrets and variables → Actions).
Per lanciarlo a mano: tab **Actions** → *MyBullBot* oppure *Sentinella* → **Run workflow**.

## Modifiche da Telegram (senza toccare GitHub)
Scrivi al bot `/aiuto`. Puoi cambiare le impostazioni di ricerca (`/imposta monete 80`, `/imposta validita_minima MEDIA`, `/escludi PEPE`),
lanciare un giro subito (`/giro`), oppure mandargli un file nuovo (bullbot.py, sentinella.py, analisi_bull.py, impostazioni.json):
lo controlla, salva il vecchio in `backup/` e lo installa. `/ripristina bullbot.py` torna indietro. Risponde entro 5–15 minuti.

## Arsenale su carta
`tecniche_live.py` gira con la sentinella ogni 5 minuti ed esegue SU CARTA, sulle prime 150 monete per volume, dall'alto verso il basso:
- LONG: BUD 4H e terzo tocco plus 1H e rottura del massimo di ieri 1H (moneta in discesa sul daily, 1:00-14:00),
  BUD 4H con daily in salita ritirato almeno del 10% (in prova), bomba 5M (scalping, 3 posti suoi).
- SHORT dopo esplosione di volume (volume 24h rispetto alla media di 7 giorni, volume di ieri >= 5M), daily misto:
  BAD 4H (volume >= 2,5x), terzo tocco plus 1H short (>= 1,5x, 14:00-1:00), terzo tocco sotto la EMA60 1H short (>= 2,5x, 14:00-1:00).
Uscita: chiusura del TF oltre la EMA10 dopo il pareggio a +1R. Massimo 10 trade aperti (piu' 3 bombe).
**Conto simulato da 1000 USDT**: ogni trade rischia l'1% del saldo (la bomba 5M lo 0,25%), size = rischio / distanza dello stop,
esposizione totale massima 5 volte il saldo. Scrivi `/conto` al bot per saldo, trade aperti e ultimi chiusi.
Si cambia con `/imposta rischio_pct 1` (long), `/imposta rischio_short_pct 1`, `/imposta rischio_bomba_pct 0.25`, `/imposta max_aperti 10`, `/imposta leva_max 5`. Con 0 una tecnica si spegne.
Messaggi: ENTRATA, USCITA con PNL % e USDT, e un riepilogo ogni mattina alle 8. Registro in `stato/carta.json`. Spegnere: `/imposta catalogo_attivo no`.
