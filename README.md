# MCP Observium

Server MCP Streamable HTTP read-only basato sulle API Observium v0. Espone ricerca device, dettaglio device, porte per device e ricerca porte per alias. I campi che possono contenere credenziali vengono filtrati.

Configurare `.env` partendo da `.env.example`, quindi avviare con `docker compose up -d --build`. Endpoint: `http://127.0.0.1:8011/mcp`. Il server non autentica i client: la porta è vincolata a localhost; per accesso remoto predisporre autenticazione e TLS a monte.

La verifica TLS verso Observium è attiva. Se serve una CA aziendale occorre aggiungerla al trust store del container. I dati sono quelli disponibili nell'API; il codice non legge i file RRD locali.

## Grafici di traffico

`get_port_graph(port_id, period_seconds?, start?, end?)` restituisce un PNG come contenuto immagine MCP e metadati della porta. Default ultime 24 ore; in alternativa durata positiva oppure coppia di timestamp Unix UTC, fino a 366 giorni. Usa il port_id restituito dalle API, non ifIndex.

Il tool interroga in sola lettura `/graph.php` con HTTP Basic e le credenziali `.env` esistenti, verifica TLS e PNG, limita la risposta a 5 MiB. Il modello può interpretare visivamente picchi, variazioni e gap. Non vengono forniti campioni storici: medie, percentili e durata sopra soglia non possono essere calcolati esattamente dall'immagine. Il client MCP deve supportare contenuti immagine.

I PNG trasparenti vengono composti su sfondo bianco e restituiti in RGB per preservare la leggibilità di assi e legenda anche nei client scuri. I valori stampati da Observium nella legenda possono essere riportati come tali, distinguendoli dalle stime visive.

L'accesso a Observium è esclusivamente via API e web. Non sono disponibili accesso OS, installazioni sul server, DB o file RRD diretti.

## Metriche numeriche

- `get_port_traffic_history(port_id, start?, end?)`: export JSON di graph.php, campioni IN/OUT in bit/s e statistiche Observium. Default ultimi 30 giorni; start/end Unix UTC opzionali, entrambi richiesti se specificati.
- `calculate_port_traffic_percentile(port_id, direction="in", start?, end?, percentile=95, minimum_coverage=0.95)`: nearest rank sui campioni validi nell'intervallo [start,end). Restituisce valore, risoluzione, copertura e confronto con il 95° della legenda dello stesso export. Sotto la copertura minima restituisce insufficient_data, senza un risultato numerico.

La policy export fissa width=3000: la risoluzione effettiva viene sempre letta dal JSON e può essere più grossolana dei polling originali. Le serie sono individuate dalle etichette IN/OUT; OUT negativo viene normalizzato positivo. Non si convertono i null in zero. I confini del grafico sono allineati da Observium, quelli selezionati dal MCP sono [start,end): entrambi vengono esposti. La copertura è relativa alla risoluzione esportata, non garantisce l'assenza di buchi nei polling originali. La legenda contiene statistiche arrotondate e può usare un diverso metodo o archivio; non si impone uguaglianza con il calcolo locale. Non usare il risultato come percentile contrattuale di accounting.
