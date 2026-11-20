# Specifiche progetto

Server MCP Observium in Python, trasporto Streamable HTTP, esclusivamente in lettura. Le funzioni interrogano le API Observium e restituiscono dati strutturati; non esporre credenziali nelle risposte.

- Configurazione e token devono risiedere in `.env`, mai versionato o incluso nell'immagine Docker. Non inserire segreti in codice, log, test o documentazione.
- Mantenere TLS verificato, timeout e gestione esplicita degli errori. Limitare l'accesso al server; il trasporto non implementa autenticazione.
- Modifiche alle operazioni di scrittura richiedono una decisione esplicita del proprietario.
- Aggiornare README e test quando cambiano funzioni o configurazione.
- Non avviare il container senza una richiesta esplicita del proprietario.
