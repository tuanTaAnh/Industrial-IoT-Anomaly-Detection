# Industrial IoT Anomaly Detection

This demo streams simulated machine sensor readings through Kafka to a live
monitor. The IoT Processor generates simulated alerts with a configurable
probability of 1% per reading by default. A separate worker uses Qwen 3.5 4B in
local Ollama to generate an explanation asynchronously.

## Run the full stack

Start Docker Desktop and Ollama on the host. The Compose worker reaches Ollama
through `host.docker.internal:11434` on Docker Desktop. Prepare the model, then
build and start all six containers from the repository root:

```bash
ollama pull qwen3.5:4b
docker compose -f deployment/compose.yaml up -d --build
```

Open the [Live Monitor](http://localhost:8080). The simulator loops through
`machine-simulator/data/sensor_readings.json` and publishes one reading per second
by default. The UI keeps the latest 100 events. Each alert displays the ID of
its corresponding sensor reading. Hover over the short ID to see the full value.
An alert appears immediately and adds an unread badge to the notification bell.
Select the notification to open its ticket. The detail view shows
**LLM explanation in progress** and updates when the result arrives. The bell opens
the ticket list. This demo keeps tickets and explanations in the open browser
session.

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
   sends one sensor reading and demo context to Ollama, and publishes
   `explanation.ready` or `explanation.failed` with the original alert ID.
5. The backend forwards the result and the UI attaches it to that alert.

## Replace the demo context

`llm-explainer/src/evidence.py` contains the hard-coded context marked
`TODO(DB/RAG)`. Replace it with machine records and retrieved documents when
database and RAG support is added. Update the result's `context_source` and the
demo detector note when their real data sources are available. This stage uses
one sensor sample per alert and does not calculate historical error frequency.

References: [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/),
[Docker Compose down](https://docs.docker.com/reference/cli/docker/compose/down/),
[Apache Kafka Quickstart](https://kafka.apache.org/quickstart/),
[aiokafka](https://aiokafka.readthedocs.io/en/stable/),
[FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/) and
[Vite](https://vite.dev/guide/).
See also [Qwen 3.5 4B in Ollama](https://ollama.com/library/qwen3.5:4b) and
[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs).
