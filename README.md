# Industrial IoT Anomaly Detection

This project replays experimental pump measurements from the
[Skoltech Anomaly Benchmark (SKAB)](https://doi.org/10.34740/KAGGLE/DSV/1693952)
through Kafka. Isolation Forest scores completed windows and opens anomaly
tickets. Qwen 3.5 4B uses sensor evidence, detector output, synthetic
maintenance history, and retrieved summaries of published sources to generate explanations.

## Run the full stack

First [train and export the SKAB artifacts](#train-the-isolation-forest).
Start Docker Desktop and Ollama on the host. The Compose worker reaches Ollama
through `host.docker.internal:11434` on Docker Desktop. Prepare the model, then
build and start all seven containers from the repository root:

```bash
ollama pull qwen3.5:4b
ollama pull all-minilm:22m
docker compose -f deployment/compose.yaml up -d --build
docker compose -f deployment/compose.yaml run --rm --no-deps llm-explainer python src/ingest.py
```

Open the [Live Monitor](http://localhost:8080). The simulator loops through the
held-out SKAB recordings at the original rate. The **Stop streaming** button
pauses publishing at the simulator. **Resume streaming** continues at the next
sample. Each event has a live timestamp and event ID. Its `source_timestamp`
preserves the original timestamp without assigning a source time zone. The UI
keeps the latest 100 events. Each alert displays the ID of
its corresponding sensor reading. Hover over the short ID to see the full value.
An alert appears immediately and adds an unread badge to the notification bell.
Select the notification to open its ticket. The detail view shows
**LLM explanation in progress** and updates when the result arrives. The bell opens
the ticket list. The UI builds its ticket list from live events in the open
browser session. PostgreSQL stores incidents and explanation results.
Open **View LLM evidence** on a completed ticket to inspect its saved sensor
reading, detector context, machine records, maintenance history, and retrieved
documents. Tickets explained before this feature have no evidence snapshot.

For an existing PostgreSQL volume from the earlier demo, stop the explainer
and apply the SKAB migration before rebuilding and starting the stack. Then
refresh the RAG corpus using the ingestion command above.

```bash
docker compose -f deployment/compose.yaml stop llm-explainer
docker compose -f deployment/compose.yaml exec -T postgres psql -X -v ON_ERROR_STOP=1 \
  -U iot_demo -d industrial_iot -f /docker-entrypoint-initdb.d/05-skab.sql
```

## Statistics

The Statistics tab shows sensor log volume, alerts over time by alert type, the
alert distribution, and alerts by machine. Select the last 15 minutes, 24 hours,
or seven days. Expand **View interval counts** for the exact counts and the
number of distinct alert types per UTC interval.

The current detector emits a generic anomaly category. Statistics count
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

Set `SAMPLE_INTERVAL_SECONDS` to scale the delay between original SKAB readings.
For example, replay at around 20 times the original rate for a short demonstration:

```bash
SAMPLE_INTERVAL_SECONDS=0.05 docker compose -f deployment/compose.yaml up -d --no-deps machine-simulator
```

Restore the original replay timing:

```bash
docker compose -f deployment/compose.yaml up -d --no-deps machine-simulator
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
2. The IoT Processor reads `telemetry` and applies the notebook's Isolation
   Forest and alert rule. It publishes `anomaly.detected` with the originating
   `sensor_event_id`, score, threshold, and window evidence.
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
initialize the database on the first start with an empty volume.
[The SKAB migration](postgres/init/05-skab.sql) adds the `PUMP-01` asset,
circulation testbed, and synthetic maintenance history while preserving older
incidents. The explainer looks up each machine by `machine_id` and includes up to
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

The [raw corpus](llm-explainer/rag/raw/) contains English summaries of
published pump and motor guidance and an external case study. Each `.txt`
file is indexed as one complete chunk. The [manifest](llm-explainer/rag/manifest.json)
records the source URL, publication details, and routing metadata for each chunk.
These documents are routed to the SKAB replay asset `PUMP-01`.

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
filters SKAB documents by the replay asset and uses observed window changes to
rank up to three sources by pgvector cosine distance. The model receives the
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

The notebook downloads a [pinned SKAB revision](https://github.com/waico/SKAB/tree/b2c0d46c2971dcbfe71e26087b6d231998bb91c2/data)
once into `notebooks/data/skab-source/`. It fits on the anomaly-free recording,
calibrates on six complete valve experiments, and evaluates on fourteen
held-out experiments. Each replay uses 90 seconds of unlabeled reference data.
Windows and delay are measured on the source timeline, independently of replay speed.

The notebook saves the offline baseline to `notebooks/artifacts/skab_baseline.joblib`,
initializes `iot-processor/model/skab.joblib` if it is missing, and exports
the 15,827-row replay fixture to `machine-simulator/data/skab_replay.json`.
Docker builds use these local generated artifacts. The original experiment names,
benchmark labels, and evaluation results stay under `notebooks/artifacts/`.

References: [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/),
[Docker Compose down](https://docs.docker.com/reference/cli/docker/compose/down/),
[Apache Kafka Quickstart](https://kafka.apache.org/quickstart/),
[aiokafka](https://aiokafka.readthedocs.io/en/stable/),
[FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/) and
[Vite](https://vite.dev/guide/).
See also [Qwen 3.5 4B in Ollama](https://ollama.com/library/qwen3.5:4b) and
[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs).

## Compare and deploy SKAB detectors with MLflow

For an existing checkout, preserve the original three-window bundle before its
first deployment:

```bash
mkdir -p notebooks/artifacts
test -e notebooks/artifacts/skab_baseline.joblib ||
  cp -n iot-processor/model/skab.joblib notebooks/artifacts/skab_baseline.joblib
```

Start the local [MLflow UI](http://127.0.0.1:5050) and run the comparison from
the notebook Python environment:

```bash
docker compose -f deployment/compose.yaml up -d mlflow
python notebooks/compare_skab.py
```

On a fresh checkout, the training notebook generates the baseline. The
[comparison notebook](notebooks/compare_skab.ipynb) calls the same function as
the CLI. Both configurations use the original forest and threshold.
In the `skab-anomaly-detection` experiment, filter by the printed comparison ID.
Open each run's `val_recordings.json` for per-recording metrics and
`validation_decision.json` for the selection. Only the winner receives
`test_recordings.json` and `test_*` metrics. JSON `null` means delay is N/A.
The MLflow Docker volume holds the SQLite database and the logged artifacts.

Pause telemetry in the Monitor before changing versions. Deploy the winner by
alias or deploy a specific Registry version with the same command:

```bash
python notebooks/deploy_skab.py --alias champion
python notebooks/deploy_skab.py --version VERSION
docker compose -f deployment/compose.yaml logs --tail 20 iot-processor
```

Use a previous version number for rollback. The deploy command verifies the
startup log against the downloaded version and only recreates the IoT Processor.
The simulator's Stop/Resume control retains its current position. To test a
different detector from the start of the same recording, recreate the simulator
paused and resume only when the processor is ready:

```bash
SKAB_RECORDING_ID=SKAB-R11 SAMPLE_INTERVAL_SECONDS=0.02 STREAMING_START_PAUSED=true \
  docker compose -f deployment/compose.yaml up -d --force-recreate --no-deps machine-simulator
curl --retry 10 --retry-connrefused --retry-delay 1 -fsS -X PUT http://127.0.0.1:8080/api/streaming \
  -H 'Content-Type: application/json' -d '{"running":true}'
```

Open the new alert in **Ticket** and expand **Detector provenance**. The
Registry version and run ID belong to that alert. The saved ticket can be
opened directly after a refresh, and its provenance remains stable when another
version is active. The run's `source.json` contains the Git and SKAB revisions
and checksums for the evaluated source. The processor uses its local bundle and
can keep scoring with MLflow stopped.

### Change log

- 2026-12-02 — Added MLflow tracking, two registered SKAB detector versions,
  local deployment and rollback, and persistent ticket provenance. Validation
  selected three windows (Registry v1). Both rules detected 6/6 episodes.
  Compared with the two-window candidate, the selected rule reduced false
  alerts from 6 to 0 and duplicate alerts from 3 to 1. Its median delay was
  120 seconds versus 90 seconds. Held-out results matched the historical
  benchmark of 11/14 episodes detected, 3 false alerts, 6 duplicates and a
  median delay of 120 seconds. MLflow run IDs are
  `6b7e846d6b6c45ebb8d3342bd301db44` (v1) and
  `53b9b715762c43f8941fb309b22283f2` (v2).

## Offline LLM explanation benchmark

Run the benchmark from the repository root with Python on the host. The
[workbook](evaluation/llm/llm_explanation_benchmark_v1.xlsx) provides the baseline
prompt, case inputs, reference answers, and review rubric. By default, the
runner uses the current production prompt from the LLM Explainer. It sends
each case to the local Ollama server in a separate chat. Validation works
offline. Generation requires a running Ollama server and `qwen3.5:4b`.

```bash
python3.13 -m venv .venv-llm-benchmark
source .venv-llm-benchmark/bin/activate
python -m pip install openpyxl==3.1.5
python evaluation/llm/benchmark.py validate
python evaluation/llm/benchmark.py run --split test
```

The test split contains 14 SKAB replay cases and 6 synthetic fixtures.
Use `run --split dev` for the two development cases. The benchmark measures
explanation generation with preselected evidence. It does not need Docker,
Kafka, PostgreSQL, or a live retrieval service.

To compare the production prompt with the original workbook baseline on the
same cases and inference options, start a separate baseline run:

```bash
python evaluation/llm/benchmark.py run --split test --prompt-source workbook
```

Each run prints its directory under `evaluation/llm/runs/`. It contains:

- `manifest.json` with the selected cases, model tag and digest, inference
  options, prompt source, and workbook and prompt hashes.
- `results.jsonl` with one record per attempt, including the raw assistant
  response, parsed JSON, schema result, latency, and error status.
- `review.csv` with the response and matching Gold row. Use the workbook to
  check the source evidence, then enter 0 or 1 for `observation`, `cause`,
  `checks`, and `limits`. The rubric accepts equivalent wording and
  reasonable rounding. An allowed source ID must also support the claim
  or check it is cited for.

Pass the printed run directory to summarize or retry. For example, replace
`RUN_DIR` below with its path and `B03` with a failed or missing case ID:

```bash
python evaluation/llm/benchmark.py summarize RUN_DIR
python evaluation/llm/benchmark.py retry RUN_DIR --case B03 --timeout 180
```

A retry reads the prompt from the original source and checks its hash before
calling Ollama. Start a new run after changing the production prompt. A retry
appends to the attempt log and exports a new review CSV. Existing
review files keep their scores. Technical summaries use the latest attempt
and report median end-to-end request latency for completed Ollama calls.
Keep the workbook and model configuration fixed for the test split.

Open **Benchmark** in the Admin dashboard to select a saved run and inspect each
case. Expand a case ID to compare the generated explanation with the Gold
reference and view the raw response. Use **Refresh runs** after running or
retrying the CLI. Docker Compose mounts the local benchmark run directory
read-only in the Admin Backend.

### RAG and LLM explanation evaluation

[Workbook v3](evaluation/llm/llm_explanation_benchmark_v3.xlsx) uses the same two
development cases and twenty test cases as the
[v2 baseline](evaluation/llm/llm_explanation_benchmark_v2.xlsx), with relevance
judgments for the published-source corpus. The benchmark calls the streaming
retriever and Ollama client using the saved SKAB evidence. PostgreSQL must have
the current RAG corpus indexed and Ollama must have both configured models.
Codex authored the relevance gold, explanation references, and per-case review.
Review or edit those judgments in the workbook and CSV before citing the scores.

From the repo root, start with the development split. The one-off container
uses the LLM Explainer's dependencies and network settings. The command keeps
PostgreSQL transactions read-only and writes only the evaluation run output.

```bash
mkdir -p evaluation/llm/runs
run_rag_eval() {
  docker compose -f deployment/compose.yaml run --rm --no-deps -T \
    -w /workspace -v "$PWD:/workspace:ro" \
    -v "$PWD/evaluation/llm/runs:/workspace/evaluation/llm/runs" \
    -e 'PGOPTIONS=-c default_transaction_read_only=on' \
    llm-explainer sh -c 'python -m pip install -q openpyxl==3.1.5 &&
      python -B -u evaluation/llm/benchmark.py rag-run --split "$1"' sh "$1"
}
run_rag_eval dev
run_rag_eval test
```

Each run records the frozen workbook and prompt hashes and the indexed corpus
fingerprint in `manifest.json`. Read `results.jsonl` for the retrieved documents
and actual Qwen input and output. `summary.json` reports retrieval metrics on
successful queries with nonempty gold. Empty-gold cases and query errors are
reported separately. After reviewing the test cases in `review.csv`, update the
summary with `python evaluation/llm/benchmark.py rag-review RUN_DIR`.
