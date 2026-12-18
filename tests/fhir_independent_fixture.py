"""Run the independent Java consumer against the disposable fixture's actual HTTP API."""

import hashlib
import os
from pathlib import Path
import socket
import subprocess
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

import uvicorn

VALIDATOR_SHA256 = "3a63b27b228c64aca670d57bcbf11f92440f4a51dbcb8ed27320241bdfde143e"


def verify_independent_exchange(app, config, token, peer_token, *scenario):
    jar = Path(os.environ["PATHODESK_TEST_FHIR_JAVA_JAR"]).resolve(strict=True)
    with jar.open("rb") as artifact:
        if hashlib.file_digest(artifact, "sha256").hexdigest() != VALIDATOR_SHA256:
            raise RuntimeError("Unexpected HL7 Java verification artifact")
    if not token or not peer_token:
        raise RuntimeError("Independent verification requires two real disposable Keycloak accounts")
    fixtures = Path("local-data/fhir-validation/independent")
    fixtures.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with patch.dict(os.environ, {**config, "PATHODESK_FHIR_BASE_URL": origin + "/fhir/R4"}):
            thread.start()
            try:
                deadline = monotonic() + 10
                while thread.is_alive() and not server.started and monotonic() < deadline:
                    sleep(0.05)
                if not server.started:
                    raise RuntimeError("Disposable FHIR listener did not start")
                subprocess.run(
                    ["java", "-cp", str(jar), "scripts/VerifyFhirR4.java", origin + "/fhir/R4/",
                     str(fixtures), *scenario],
                    env={key: value for key, value in os.environ.items()
                         if not key.upper().startswith(("PATHODESK_", "PG"))},
                    input=f"{token}\n{peer_token}\n", text=True, timeout=110, check=True,
                )
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                if thread.is_alive():
                    raise RuntimeError("Disposable FHIR listener did not stop")
