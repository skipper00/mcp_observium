# MCP Observium

Server MCP Streamable HTTP read-only basato sulle API Observium v0. Espone ricerca device, dettaglio device, porte per device e ricerca porte per alias. I campi che possono contenere credenziali vengono filtrati.

Configurare `.env` partendo da `.env.example`, quindi avviare con `docker compose up -d --build`. Endpoint: `http://127.0.0.1:8011/mcp`. Il server non autentica i client: la porta è vincolata a localhost; per accesso remoto predisporre autenticazione e TLS a monte.

La verifica TLS verso Observium è attiva. Se serve una CA aziendale occorre aggiungerla al trust store del container. I dati sono quelli disponibili nell'API; il codice non legge i file RRD locali.

## Grafici di traffico

`get_port_graph(port_id, period_seconds?, start?, end?)` restituisce un PNG come contenuto immagine MCP e metadati della porta. Default ultime 24 ore; in alternativa durata positiva oppure coppia di timestamp Unix UTC, fino a 366 giorni. Usa il port_id restituito dalle API, non ifIndex.

Il tool interroga in sola lettura `/graph.php` con HTTP Basic e le credenziali `.env` esistenti, verifica TLS e PNG, limita la risposta a 5 MiB. Il modello può interpretare visivamente picchi, variazioni e gap. Non vengono forniti campioni storici: medie, percentili e durata sopra soglia non possono essere calcolati esattamente dall'immagine. Il client MCP deve supportare contenuti immagine.

I PNG trasparenti vengono composti su sfondo bianco e restituiti in RGB per preservare la leggibilità di assi e legenda anche nei client scuri. I valori stampati da Observium nella legenda possono essere riportati come tali, distinguendoli dalle stime visive.

L'accesso a Observium è esclusivamente via API e web. Non sono disponibili accesso OS, installazioni sul server, DB o file RRD diretti.
