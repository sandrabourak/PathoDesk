"""Run the FHIR end-to-end fixture against an isolated, loopback Keycloak realm.

Supply the disposable PostgreSQL test environment described in docs/database-runtime.md.
The Keycloak installation supplied on the command line is copied without its data.
"""

import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import httpx2 as httpx


def local_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def fixture_realm(subject: str, secret: str, introspection_secret: str, peer_subject: str, peer_secret: str) -> dict:
    resource = "pathodesk-fhir-api"
    sender = "pathodesk-fhir-sender"
    confidential = {"protocol": "openid-connect", "enabled": True, "publicClient": False,
                    "standardFlowEnabled": False, "directAccessGrantsEnabled": False}
    return {
        "realm": "pathodesk-fhir-test", "enabled": True, "sslRequired": "external", "accessTokenLifespan": 240,
        "clientScopes": [{
            "name": "pathodesk-fhir", "protocol": "openid-connect", "attributes": {"include.in.token.scope": "true"},
            "protocolMappers": [{"name": "FHIR audience", "protocol": "openid-connect",
                                 "protocolMapper": "oidc-audience-mapper",
                                 "config": {"included.client.audience": resource, "access.token.claim": "true",
                                            "introspection.token.claim": "true", "id.token.claim": "false"}}],
        }],
        "clients": [
            {**confidential, "clientId": sender, "secret": secret, "serviceAccountsEnabled": True,
             "defaultClientScopes": ["pathodesk-fhir"]},
            {**confidential, "clientId": "pathodesk-fhir-peer", "secret": peer_secret, "serviceAccountsEnabled": True,
             "defaultClientScopes": ["pathodesk-fhir"]},
            {**confidential, "clientId": resource, "secret": introspection_secret, "serviceAccountsEnabled": False},
        ],
        "users": [{"id": subject, "username": "service-account-" + sender, "enabled": True,
                   "serviceAccountClientId": sender},
                  {"id": peer_subject, "username": "service-account-pathodesk-fhir-peer", "enabled": True,
                   "serviceAccountClientId": "pathodesk-fhir-peer"}],
    }


def wait_until_ready(client, issuer, process):
    deadline = monotonic() + 90
    while monotonic() < deadline and process.poll() is None:
        try:
            if client.get(issuer + "/.well-known/openid-configuration").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        sleep(0.5)
    raise RuntimeError("The isolated Keycloak process did not become ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution", type=Path)
    args = parser.parse_args()
    if not os.environ.get("PATHODESK_TEST_DATABASE_URL") or not os.environ.get("PATHODESK_TEST_RUNTIME_PASSWORD"):
        parser.error("Configure the disposable database test environment first")
    root = Path("local-data")
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="fhir-keycloak-", dir=root) as work:
        folder = Path(work).resolve()
        installation = folder / "keycloak"
        shutil.copytree(args.distribution, installation, ignore=shutil.ignore_patterns("data"))
        http, management = local_port(), local_port()
        issuer = f"http://127.0.0.1:{http}/realms/pathodesk-fhir-test"
        secret, introspection_secret = secrets.token_hex(32), secrets.token_hex(32)
        subject, peer_subject, peer_secret = str(uuid4()), str(uuid4()), secrets.token_hex(32)
        imported = installation / "data/import"
        imported.mkdir(parents=True)
        (imported / "phase124.json").write_text(json.dumps(fixture_realm(
            subject, secret, introspection_secret, peer_subject, peer_secret)),
                                               encoding="utf-8")
        configuration = folder / "test-keycloak.conf"
        configuration.touch()
        command = [f"--config-file={configuration}", "start-dev", "--db=dev-file",
                   "--http-host=127.0.0.1", f"--http-port={http}",
                   f"--http-management-port={management}", "--import-realm"]
        executable = installation / "bin" / ("kc.bat" if os.name == "nt" else "kc.sh")
        start = ["cmd.exe", "/d", "/c", str(executable)] if os.name == "nt" else [str(executable)]
        with (folder / "keycloak.log").open("w", encoding="utf-8") as log:
            keycloak_env = {key: value for key, value in os.environ.items()
                            if not key.upper().startswith(("KC_", "KEYCLOAK_", "QUARKUS_"))}
            process = subprocess.Popen([*start, *command], stdout=log, stderr=subprocess.STDOUT, env=keycloak_env,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            try:
                with httpx.Client(timeout=3, trust_env=False) as client:
                    wait_until_ready(client, issuer, process)
                    def client_token(client_id, client_secret):
                        response = client.post(issuer + "/protocol/openid-connect/token",
                                               auth=(client_id, client_secret),
                                               data={"grant_type": "client_credentials"})
                        if response.status_code != 200:
                            raise RuntimeError("Synthetic client credentials were rejected")
                        return response.json()["access_token"]

                    token = client_token("pathodesk-fhir-sender", secret)
                    peer_token = client_token("pathodesk-fhir-peer", peer_secret)
                env = {**os.environ, "PATHODESK_TEST_FHIR_ISSUER": issuer, "PATHODESK_TEST_FHIR_SUBJECT": subject,
                       "PATHODESK_TEST_FHIR_TOKEN": token,
                       "PATHODESK_TEST_FHIR_INTROSPECTION_SECRET": introspection_secret,
                       "PATHODESK_TEST_FHIR_PEER_SUBJECT": peer_subject, "PATHODESK_TEST_FHIR_PEER_TOKEN": peer_token}
                scenarios = ["-k", "test_live_clinical_access_and_handover"]
                if env.get("PATHODESK_TEST_FHIR_JAVA_JAR"):
                    scenarios += ["-k", "test_fhir_report_pages_are_bounded_and_recheck_grants"]
                completed = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                                            *scenarios, "-v"], env=env)
                return completed.returncode
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                    else:
                        process.terminate()
                    process.wait(timeout=20)


if __name__ == "__main__":
    raise SystemExit(main())
