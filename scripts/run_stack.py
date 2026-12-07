"""Start seven gRPC processes, three Kafka consumer groups and the GraphQL gateway."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from app.bootstrap import ClientRuntime
from app.common.config import Settings
from app.events.kafka import ensure_topics
from app.transport.registry import SERVICES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--migrate", action="store_true", help="Apply existing database migrations after RPC startup"
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Reset all seven databases to demo data; only for explicit initialisation/reset",
    )
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    settings = Settings()
    ensure_topics(settings)
    logs = Path(".tmp/stack")
    logs.mkdir(parents=True, exist_ok=True)
    processes = []
    streams = []

    def launch(label, command):
        stream = (logs / (label + ".log")).open("w", encoding="utf-8")
        streams.append(stream)
        process = subprocess.Popen(
            [sys.executable, *command],
            cwd=Path.cwd(),
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        processes.append((label, process))

    runtime = ClientRuntime(settings)
    try:
        for name in SERVICES:
            launch("grpc-" + name, ["-m", "scripts.run_service", name])
        deadline = time.monotonic() + 40
        while True:
            try:
                with runtime.clients() as clients:
                    for name in SERVICES:
                        getattr(clients, name).ping()
                break
            except Exception:
                if any(p.poll() is not None for _, p in processes) or time.monotonic() > deadline:
                    raise RuntimeError("gRPC startup failed; inspect .tmp/stack logs")
                time.sleep(0.3)
        if args.migrate:
            subprocess.run([sys.executable, "-m", "scripts.migrate"], check=True)
        if args.seed:
            subprocess.run([sys.executable, "-m", "scripts.seed"], check=True)
        for name in ("portfolio", "analytics", "notifications"):
            launch("kafka-" + name, ["-m", "scripts.run_consumer", name])
        launch(
            "graphql",
            [
                "-m",
                "uvicorn",
                "app.gateway.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(args.port),
                "--workers",
                "1",
            ],
        )
        print(
            f"LR7 stack started. GraphQL: http://127.0.0.1:{args.port}/graphql; logs: {logs.resolve()}",
            flush=True,
        )
        while True:
            for label, process in processes:
                if process.poll() is not None:
                    raise RuntimeError(label + " stopped; inspect " + str(logs / (label + ".log")))
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for _, process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for _, process in processes:
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for stream in streams:
            stream.close()
        runtime.dispose()


if __name__ == "__main__":
    main()
