# MCP Observium

Server MCP Streamable HTTP in sola lettura per inventario, grafici e metriche di traffico. Interroga Observium tramite API v0 e `graph.php`. I campi sensibili noti vengono filtrati dalle risposte di inventario.

**[V0.5](CHANGELOG.md#v05)** consente di usare più istanze dietro LiteLLM. Ogni stack interroga un solo server Observium con credenziali dedicate. Per aggiornare un singolo stack da V0.4 si possono lasciare vuote le tre nuove variabili. Per aggiungere una seconda sorgente seguire la [procedura di migrazione](#due-istanze-con-dockhand-e-litellm).

## Tool disponibili

| Tool | Funzione |
|---|---|
| `search_devices` | Cerca per hostname. Senza filtro restituisce tutti i dispositivi accessibili. |
| `get_device` | Recupera un dispositivo tramite hostname esatto o ID Observium. |
| `get_device_ports` | Elenca le interfacce e il loro stato per ID dispositivo. |
| `search_ports_by_alias` | Cerca interfacce per descrizione (`ifAlias`). |
| `get_port_graph` | Restituisce il grafico PNG e i metadati della porta. Intervallo predefinito di 24 ore. |
| `get_port_traffic_history` | Restituisce campioni IN e OUT, risoluzione e copertura degli ultimi 30 giorni o di un intervallo scelto. |
| `calculate_port_traffic_percentile` | Calcola il percentile sui campioni validi. Il valore predefinito è il 95° in ingresso sugli ultimi 30 giorni. |

Per esempio, cercare il dispositivo con `search_devices`, passare il suo `device_id` a `get_device_ports` e usare il `port_id` restituito per grafici e metriche. Mantenere la stessa istanza per tutta la sequenza.

## Deploy con Dockhand

1. Creare uno stack Git dal tag `V0.5` con `docker-compose.yml` e abilitare **Build images on deploy**. Mantenere `compose.ports.yml` nello stesso checkout. Il nodo deve raggiungere il registry e Observium via HTTPS.
2. Impostare `OBSERVIUM_URL` (base API completa di `/api/v0`) e `OBSERVIUM_USER` (obbligatorio). Configurare `OBSERVIUM_TOKEN` come secret dello stack. Docker rende le variabili del container visibili agli amministratori. Proteggere anche i backup e non condividere output Compose contenenti segreti.
3. Verificare che la rete esterna esista con `docker network inspect proxy_net`. Collegare il reverse proxy alla stessa rete e impostare nello stack

```dotenv
DOCKER_NETWORK=proxy_net
MCP_HOST=0.0.0.0
MCP_PORT=8000
MCP_PATH=/mcp/
MCP_PUBLISH=false
```

Il proxy raggiunge `http://mcp-observium:8000/mcp/`. Adattare rete, porta e percorso alla configurazione effettiva. Senza override il listener usa `127.0.0.1` dentro il container, irraggiungibile dal proxy e dalle porte pubblicate. Il server MCP non autentica i client. Usare una rete fidata e proteggere il proxy con TLS e autenticazione.

## Due istanze con Dockhand e LiteLLM

Ogni processo usa una sola sorgente. Creare due stack dalla stessa revisione con credenziali distinte e di sola lettura. In entrambi usare `MCP_HOST=0.0.0.0`, `MCP_PUBLISH=false` e la rete raggiungibile dal gateway. Esempio con valori fittizi

| Impostazione | Stack A | Stack B |
|---|---|---|
| `MCP_INSTANCE_NAME` | `alpha` | `beta` |
| `MCP_INSTANCE_DESCRIPTION` | Inventario area A | Inventario area B |
| `MCP_NETWORK_ALIAS` | `mcp-observium-alpha` | `mcp-observium-beta` |
| Alias in LiteLLM | `obs_alpha` | `obs_beta` |
| URL Streamable HTTP in LiteLLM | `http://mcp-observium-alpha:8000/mcp/` | `http://mcp-observium-beta:8000/mcp/` |

**Ordine di migrazione**. Prima configurare un alias DNS univoco sullo stack esistente e aggiornare il suo URL in LiteLLM. Verificare l'accesso prima di aggiungere il secondo stack. Docker conserva anche il nome di servizio condiviso `mcp-observium`, che può risolvere verso entrambi i container. Evitare quel nome con due stack sulla stessa rete. Se si pubblicano porte sull'host, scegliere due porte libere diverse. Per isolare i domini limitare le reti e i permessi di ciascuna chiave LiteLLM. Il nome dell'istanza da solo non controlla gli accessi.

Il nome accetta da 1 a 63 caratteri ASCII alfanumerici, punto, trattino e underscore, con primo carattere alfanumerico. La descrizione opzionale richiede il nome e accetta fino a 256 caratteri stampabili. Entrambi sono visibili ai client. Evitare segreti e dati interni nelle descrizioni. L'alias Docker deve essere un nome DNS valido e univoco sulla rete.

Con un nome configurato, `initialize` identifica il server e le sette descrizioni iniziano con `Observium instance: alpha.` o l'equivalente della seconda istanza. Ogni risposta riuscita aggiunge `"mcp_instance": "alpha"` al livello principale del JSON. Per i PNG il campo si trova nel primo blocco di testo. I nomi e i parametri dei tool rimangono invariati. Conservare la coppia istanza e ID nelle chiamate successive. Se l'ambiente di un ID numerico è ambiguo, chiedere conferma prima di usarlo.

### Controllo del gateway dopo il deploy

LiteLLM aggiunge il prefisso di ogni server. Usare i nomi restituiti da `tools/list`. Per controllare il catalogo aggregato con una chiave autorizzata a entrambe le istanze, fornire `LITELLM_MCP_URL` (URL HTTPS completo di `/mcp`) e `LITELLM_API_KEY` tramite ambiente protetto al solo processo di verifica. Eseguire dal checkout con le dipendenze Python installate

```sh
python check_gateway.py obs_alpha=alpha obs_beta=beta
```

Il controllo verifica nomi e provenienza nelle descrizioni di 14 tool senza interrogare Observium. Per collaudare il routing, eseguire poi una lettura autorizzata di un dispositivo noto per ciascuna sorgente e verificare sia il dato sia `mcp_instance`.

### Compatibilità e ripristino

Con le tre nuove variabili assenti o vuote restano il nome `Observium`, i tool e le risposte V0.4. Per tornare a un singolo stack rimuovere prima dal gateway la seconda registrazione e scollegare il secondo stack dalla rete condivisa. Ripristinare quindi URL, variabili e revisione precedente del primo stack.

## Uso locale e migrazione

Per un nuovo ambiente copiare `.env.example` in `.env` e impostare le credenziali locali. Per aggiornare un ambiente esistente conservare il file e aggiungere le variabili di deploy. Git e Docker escludono `.env`. La rete esterna indicata in `DOCKER_NETWORK` deve esistere anche in locale.

La pubblicazione sull'host è disattivata per default. Per mantenere il precedente endpoint `http://127.0.0.1:8011/mcp` impostare

```dotenv
MCP_HOST=0.0.0.0
MCP_PORT=8000
MCP_PATH=/mcp
MCP_PUBLISH=true
MCP_BIND_ADDRESS=127.0.0.1
MCP_PUBLIC_PORT=8011
```

La porta di destinazione segue `MCP_PORT`. Per disattivare la pubblicazione usare `MCP_PUBLISH=false`. L'accesso via proxy è indipendente. Applicare le modifiche con un nuovo deploy solo su richiesta esplicita. In locale usare `docker compose up -d --build`.

Per verificare la configurazione senza avvio usare `docker compose --env-file .env.example config --quiet`. Per i test offline installare le dipendenze di `requirements.txt` ed eseguire `python -m unittest discover`.

La verifica TLS verso Observium è attiva. Se serve una CA aziendale occorre aggiungerla al trust store del container. I dati sono quelli disponibili nell'API; il codice non legge i file RRD locali.

## Grafici di traffico

`get_port_graph(port_id, period_seconds?, start?, end?)` restituisce un PNG come contenuto immagine MCP e metadati della porta. Default ultime 24 ore; in alternativa durata positiva oppure coppia di timestamp Unix UTC, fino a 366 giorni. Usa il port_id restituito dalle API, non ifIndex.

Il tool interroga in sola lettura `/graph.php` con HTTP Basic e le credenziali configurate nello stack o in `.env`, verifica TLS e PNG, limita la risposta a 5 MiB. Il modello può interpretare visivamente picchi, variazioni e gap. Non vengono forniti campioni storici: medie, percentili e durata sopra soglia non possono essere calcolati esattamente dall'immagine. Il client MCP deve supportare contenuti immagine.

I PNG trasparenti vengono composti su sfondo bianco e restituiti in RGB per preservare la leggibilità di assi e legenda anche nei client scuri. I valori stampati da Observium nella legenda possono essere riportati come tali, distinguendoli dalle stime visive.

L'accesso a Observium è esclusivamente via API e web. Non sono disponibili accesso OS, installazioni sul server, DB o file RRD diretti.

## Metriche numeriche

- `get_port_traffic_history(port_id, start?, end?)`: export JSON di graph.php, campioni IN/OUT in bit/s e statistiche Observium. Default ultimi 30 giorni; start/end Unix UTC opzionali, entrambi richiesti se specificati.
- `calculate_port_traffic_percentile(port_id, direction="in", start?, end?, percentile=95, minimum_coverage=0.95)`: nearest rank sui campioni validi nell'intervallo [start,end). Restituisce valore, risoluzione, copertura e confronto con il 95° della legenda dello stesso export. Sotto la copertura minima restituisce insufficient_data, senza un risultato numerico.

La policy export fissa width=3000: la risoluzione effettiva viene sempre letta dal JSON e può essere più grossolana dei polling originali. Le serie sono individuate dalle etichette IN/OUT; OUT negativo viene normalizzato positivo. Non si convertono i null in zero. I confini del grafico sono allineati da Observium, quelli selezionati dal MCP sono [start,end): entrambi vengono esposti. La copertura è relativa alla risoluzione esportata, non garantisce l'assenza di buchi nei polling originali. La legenda contiene statistiche arrotondate e può usare un diverso metodo o archivio; non si impone uguaglianza con il calcolo locale. Non usare il risultato come percentile contrattuale di accounting.
