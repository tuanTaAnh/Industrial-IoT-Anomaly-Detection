# Industrial IoT Anomaly Detection

This demo streams simulated machine sensor readings through Kafka to a live
monitor. The IoT Processor generates simulated alerts with a configurable
probability of 1% per reading by default.

## Run the full stack

Start Docker Desktop and run these commands from the repository root. Build and
start all five services in the background:

```bash
docker compose -f deployment/compose.yaml up -d --build
```

Open the [Live Monitor](http://localhost:8080). The simulator loops through
`machine-simulator/data/sensor_readings.json` and publishes one reading per second
by default. The UI keeps the latest 100 events. Each alert displays the ID of
its corresponding sensor reading. Hover over the short ID to see the full value.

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

With Kafka running, set the IoT Processor's alert probability to 100% to check the
alert flow immediately:

```bash
ANOMALY_PROBABILITY=1 docker compose -f deployment/compose.yaml up -d --no-deps iot-processor
```

Restore the default 1% probability:

```bash
ANOMALY_PROBABILITY=0.01 docker compose -f deployment/compose.yaml up -d --no-deps iot-processor
```

Other settings are `SAMPLE_INTERVAL_SECONDS` (default `1`) and `UI_PORT` (default
`8080`). Run `up -d` for the affected service to apply a configuration change.

## Event flow

1. The Machine Simulator publishes readings to `telemetry`, each with a UUID
   and a UTC timestamp.
2. The IoT Processor reads `telemetry` and publishes simulated alerts to
   `anomaly.detected` with the originating `sensor_event_id`.
3. The Admin Backend consumes both topics in its own Kafka consumer group and
   forwards `{type, payload}` events over the `/ws` WebSocket.
4. The Admin Frontend displays sensor readings and highlights simulated alerts.

References: [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/),
[Docker Compose down](https://docs.docker.com/reference/cli/docker/compose/down/),
[Apache Kafka Quickstart](https://kafka.apache.org/quickstart/),
[aiokafka](https://aiokafka.readthedocs.io/en/stable/),
[FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/) and
[Vite](https://vite.dev/guide/).
