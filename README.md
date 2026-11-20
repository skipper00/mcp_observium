# MCP Observium

Server MCP Streamable HTTP read-only basato sulle API Observium v0. Espone ricerca device, dettaglio device, porte per device e ricerca porte per alias. I campi che possono contenere credenziali vengono filtrati.

Configurare `.env` partendo da `.env.example`, quindi avviare con `docker compose up -d --build`. Endpoint: `http://127.0.0.1:8011/mcp`. Il server non autentica i client: la porta è vincolata a localhost; per accesso remoto predisporre autenticazione e TLS a monte.

La verifica TLS verso Observium è attiva. Se serve una CA aziendale occorre aggiungerla al trust store del container. I dati sono quelli disponibili nell'API; il codice non legge i file RRD locali.
