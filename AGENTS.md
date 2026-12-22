# Specifiche progetto

Server MCP Observium in Python, trasporto Streamable HTTP, esclusivamente in lettura. Le funzioni interrogano le API Observium e restituiscono dati strutturati; non esporre credenziali nelle risposte.

- Configurazione e token devono risiedere in `.env`, mai versionato o incluso nell'immagine Docker. Non inserire segreti in codice, log, test o documentazione.
- Mantenere TLS verificato, timeout e gestione esplicita degli errori. Limitare l'accesso al server; il trasporto non implementa autenticazione.
- Modifiche alle operazioni di scrittura richiedono una decisione esplicita del proprietario.
- Aggiornare README e test quando cambiano funzioni o configurazione.
- Non avviare il container senza una richiesta esplicita del proprietario.
- Non è disponibile accesso OS al server Observium. Usare esclusivamente API HTTP e pagine web: non proporre installazioni sul server, accesso diretto a DB o file RRD, mount o agenti locali su Observium.
- I grafici consentono valutazioni visive approssimate. Non presentare stime da immagini come statistiche numeriche esatte; distinguere dati mancanti da zero.
- Per le metriche, "ultimo mese" significa ultimi 30 giorni. Esplicitare intervallo UTC, risoluzione effettiva, copertura e metodo. I percentili degli export consolidati non equivalgono al Traffic Accounting; non mediare percentili giornalieri. Credenziali sempre solo in `.env` non versionato.
- Ogni processo interroga una sola sorgente fissa. Non accettare URL o credenziali come parametri dei tool. Conservare i nomi dei sette tool e lasciare al gateway i prefissi.
- Senza nome istanza preservare il contratto V0.4. Con istanze multiple tenere sempre insieme identificativo e provenienza. Nomi e descrizioni sono pubblici per i client autorizzati e devono essere privi di segreti.
