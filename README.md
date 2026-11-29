# Industrial IoT Anomaly Detection

This demo streams simulated machine sensor readings through Kafka to a live
monitor. The IoT Processor generates simulated alerts with a configurable
probability of 1% per reading by default. A separate worker uses Qwen 3.5 4B in
local Ollama to generate an explanation asynchronously.

## Run the full stack

Start Docker Desktop and Ollama on the host. The Compose worker reaches Ollama
through `host.docker.internal:11434` on Docker Desktop. Prepare the model, then
build and start all seven containers from the repository root:

```bash
ollama pull qwen3.5:4b
ollama pull all-minilm:22m
docker compose -f deployment/compose.yaml up -d --build
docker compose -f deployment/compose.yaml run --rm --no-deps llm-explainer python src/ingest.py
```

Open the [Live Monitor](http://localhost:8080). The simulator loops through
`machine-simulator/data/test_stream.json` and publishes one reading per second
by default. The full 14,400-reading replay takes roughly four hours per loop.
Each event gets a live timestamp and event ID. Its `source_timestamp` identifies
the original test row. The UI keeps the latest 100 events. Each alert displays the ID of
its corresponding sensor reading. Hover over the short ID to see the full value.
An alert appears immediately and adds an unread badge to the notification bell.
Select the notification to open its ticket. The detail view shows
**LLM explanation in progress** and updates when the result arrives. The bell opens
the ticket list. The UI builds its ticket list from live events in the open
browser session. PostgreSQL stores incidents and explanation results.
Open **View LLM evidence** on a completed ticket to inspect its saved sensor
reading, detector context, machine records, maintenance history, and retrieved
documents. Tickets explained before this feature have no evidence snapshot.

For an existing PostgreSQL volume, apply the evidence schema before rebuilding
the stack:

```bash
docker compose -f deployment/compose.yaml exec -T postgres psql -X -v ON_ERROR_STOP=1 \
  -U iot_demo -d industrial_iot -f /docker-entrypoint-initdb.d/04-llm-evidence.sql
```

## Statistics

The Statistics tab shows sensor log volume, alerts over time by fault type, the
fault distribution, and alerts by machine. Select the last 15 minutes, 24 hours,
or seven days. Expand **View interval counts** for the exact counts and the
number of distinct fault types per UTC interval.

The IoT Processor assigns a random simulated fault category when it emits an
alert. Categories describe the demo scenario, not a diagnosis. Statistics count
incoming Kafka events independently of the browser's live log. The Admin Backend
keeps the counts in memory and resets them when it restarts.

To stop and remove the stack's containers and Compose network:

```bash
docker compose -f deployment/compose.yaml down
```

Run `docker compose -f deployment/compose.yaml up -d` to bring the stack back up.
Add `--build` after changing application code.

## Run or remove individual services

Use `up -d` to start a service in the background, or `up` to start it and stream
its logs in the terminal. Pressing `Ctrl+C` during an attached `up` stops the
services it is attached to. Use `down <service>` to stop and remove the selected
container. Docker keeps the image by default.

| Service | Run in background | Run with live logs | Stop and remove |
|---|---|---|---|
| Kafka | `docker compose -f deployment/compose.yaml up -d kafka` | `docker compose -f deployment/compose.yaml up kafka` | `docker compose -f deployment/compose.yaml down kafka` |
| PostgreSQL | `docker compose -f deployment/compose.yaml up -d postgres` | `docker compose -f deployment/compose.yaml up postgres` | `docker compose -f deployment/compose.yaml down postgres` |
| Machine Simulator | `docker compose -f deployment/compose.yaml up -d machine-simulator` | `docker compose -f deployment/compose.yaml up machine-simulator` | `docker compose -f deployment/compose.yaml down machine-simulator` |
| IoT Processor | `docker compose -f deployment/compose.yaml up -d iot-processor` | `docker compose -f deployment/compose.yaml up iot-processor` | `docker compose -f deployment/compose.yaml down iot-processor` |
| Admin Backend | `docker compose -f deployment/compose.yaml up -d admin-backend` | `docker compose -f deployment/compose.yaml up admin-backend` | `docker compose -f deployment/compose.yaml down admin-backend` |
| LLM Explainer | `docker compose -f deployment/compose.yaml up -d llm-explainer` | `docker compose -f deployment/compose.yaml up llm-explainer` | `docker compose -f deployment/compose.yaml down llm-explainer` |
| Admin Frontend | `docker compose -f deployment/compose.yaml up -d admin-frontend` | `docker compose -f deployment/compose.yaml up admin-frontend` | `docker compose -f deployment/compose.yaml down admin-frontend` |

Compose starts required dependencies when you run `up`. Add `--no-deps` when
dependencies are already running and you want to start or rebuild one service
by itself. For example:

```bash
docker compose -f deployment/compose.yaml up -d --build --no-deps admin-frontend
```

Removing Kafka interrupts both the sensor and alert streams. The demo has no
named Kafka data volume, so treat broker data as temporary when removing its
container.

## Check status and logs

```bash
docker compose -f deployment/compose.yaml ps -a
docker compose -f deployment/compose.yaml logs --tail=50 -f iot-processor
```

Replace `iot-processor` with any service name in the table. Pressing `Ctrl+C`
during `logs -f` exits the log viewer and leaves the service running.

## Configure the demo

With Kafka running, set the IoT Processor's alert probability to 100% briefly to
check the alert flow. This produces one inference request per reading. Restore
1% promptly to avoid a backlog in the explainer:

```bash
ANOMALY_PROBABILITY=1 docker compose -f deployment/compose.yaml up -d --no-deps iot-processor
```

Restore the default 1% probability:

```bash
ANOMALY_PROBABILITY=0.01 docker compose -f deployment/compose.yaml up -d --no-deps iot-processor
```

Other settings are `SAMPLE_INTERVAL_SECONDS` (default `1`) and `UI_PORT` (default
`8080`). Run `up -d` for the affected service to apply a configuration change.
The worker also accepts `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, and
`OLLAMA_TIMEOUT_SECONDS` (default `120`). Check worker messages with
`docker compose -f deployment/compose.yaml logs --tail=50 -f llm-explainer`.
The worker waits for the configured model to appear in Ollama before subscribing.
On its first start, it handles new alerts once both the model and Kafka are ready.

## Event flow

1. The Machine Simulator publishes readings to `telemetry`, each with a UUID
   and a UTC timestamp.
2. The IoT Processor reads `telemetry` and publishes simulated alerts to
   `anomaly.detected` with the originating `sensor_event_id`.
3. The Admin Backend forwards sensor readings and alerts over the `/ws` WebSocket.
4. The LLM Explainer consumes the same alert in its own Kafka consumer group,
   stores the incident, and loads its sensor snapshot, machine, production line,
   and maintenance history from PostgreSQL. It retrieves relevant full-text
   documents and sends them with the incident evidence to Ollama,
   saves the outcome, and publishes `explanation.ready` or `explanation.failed`
   with the original alert ID.
5. The backend forwards the result and the UI attaches it to that alert.

## Edit the explanation prompt

Edit [alert_explanation.txt](llm-explainer/prompt/alert_explanation.txt) to change
the system prompt. The worker reads it at startup. Apply changes to Docker by
rebuilding the worker:

```bash
docker compose -f deployment/compose.yaml up -d --build --no-deps llm-explainer
```

## PostgreSQL evidence

[Schema](postgres/init/01-schema.sql) and [seed data](postgres/init/02-seed.sql)
initialize the database on the first start with an empty volume. The demo seed
includes `P-07`, `P-08`, their production line, and synthetic maintenance
tickets. The explainer looks up each machine by `machine_id` and includes up to
three resolved tickets for that machine. The alert event ID doubles as the
incident ID in PostgreSQL.

PostgreSQL is available on the Compose network. The `postgres-data` volume
persists across `docker compose down`. Set `POSTGRES_PASSWORD` before the first
startup to override the local demo default. To inspect stored incidents:

```bash
docker compose -f deployment/compose.yaml exec postgres psql -U iot_demo -d industrial_iot -c \
  'SELECT incident_id, machine_id, explanation_status FROM incidents ORDER BY detected_at DESC LIMIT 10;'
```

## RAG corpus

The [raw corpus](llm-explainer/rag/raw/) contains fictional English documents
in `manuals`, `guidances`, and `tickets`. Each `.txt` file is indexed as one
complete chunk. The [manifest](llm-explainer/rag/manifest.json) lists each file's
date, fault type, and applicable machine or model. Dates are included as source
metadata.

For an existing PostgreSQL volume, apply the RAG schema once after starting the
updated PostgreSQL service. This adds the vector extension and corpus table to
the existing database:

```bash
docker compose -f deployment/compose.yaml up -d --wait postgres
docker compose -f deployment/compose.yaml exec -T postgres psql -X -v ON_ERROR_STOP=1 \
  -U iot_demo -d industrial_iot -f /docker-entrypoint-initdb.d/03-rag.sql
```

Edit the text files and manifest, then refresh the indexed corpus:

```bash
docker compose -f deployment/compose.yaml run --rm --no-deps llm-explainer python src/ingest.py
```

The refresh replaces the previous corpus in a single transaction. The worker
filters documents by machine or model and alert fault category, then uses
pgvector cosine distance to select up to three sources. The model receives the
full text and source metadata, and can cite a document by its filename stem.
The default embedding model is `all-minilm:22m`. Set `OLLAMA_EMBED_MODEL` to
use another 384-dimensional model and re-ingest the corpus. If RAG retrieval
is unavailable, the worker logs the error and uses the incident and database
evidence for the explanation.

## Train the Isolation Forest

Run [the training notebook](notebooks/train_isolation_forest.ipynb) from the
repository root with Python 3.13:

```bash
python3.13 -m venv /tmp/industrial-iot-training
source /tmp/industrial-iot-training/bin/activate
python -m pip install -r notebooks/requirements.txt
jupyter execute --inplace --timeout=120 notebooks/train_isolation_forest.ipynb
```

The notebook fits one model per machine on normal 30-second windows, selects
thresholds on a separate validation period, and reports held-out window and
event metrics. It writes the generated CSV splits to `notebooks/data/` and
exports the replay JSON to `machine-simulator/data/test_stream.json`.
The replay JSON keeps the original timestamps and omits
ground-truth labels. Scheduled missing readings use JSON nulls.

The fitted bundle, model metadata, and test results are written to
`notebooks/artifacts/`. Both output folders are regenerated by the notebook.
The simulator streams the held-out test readings. The Docker detector still
generates randomized alerts. The model bundle is available for later integration.

References: [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/),
[Docker Compose down](https://docs.docker.com/reference/cli/docker/compose/down/),
[Apache Kafka Quickstart](https://kafka.apache.org/quickstart/),
[aiokafka](https://aiokafka.readthedocs.io/en/stable/),
[FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/) and
[Vite](https://vite.dev/guide/).
See also [Qwen 3.5 4B in Ollama](https://ollama.com/library/qwen3.5:4b) and
[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs).
