"""Compile the actual adapter and exercise it against the real Python HTTP/SQLite authority."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from witness.ledger import Ledger, verify_snapshot
from witness.server import make_handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--application-root", type=Path, required=True)
    args = p.parse_args()
    client = args.application_root / "common-messaging/src/main/java/dev/argontechs/ordersaga/messaging/WitnessHttpClient.java"
    java = shutil.which("java")
    if not java:
        raise RuntimeError("Java 21 required")
    javac = shutil.which("javac")
    compiler = [javac] if javac else [java, "-m", "jdk.compiler/com.sun.tools.javac.Main"]
    token = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="witness-wire-") as directory:
        root = Path(directory)
        subprocess.run(compiler + ["-source", "21", "-target", "21", "-d", directory, str(client), str(ROOT / "tests/WitnessWireCheck.java")], check=True)
        for policy in ("SUCCEED", "FAIL"):
            ident = "wire-" + policy
            ledger = Ledger.create(root / (ident + ".sqlite"), ident, {"P100": 10}, policy)
            with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ledger, token)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    subprocess.run([java, "-cp", directory, "WitnessWireCheck",
                                    f"http://127.0.0.1:{server.server_port}", ident, policy],
                                   env={**os.environ,"WITNESS_TEST_TOKEN":token}, check=True, timeout=120)
                finally:
                    server.shutdown()
                    thread.join()
            snap = ledger.snapshot()
            state = verify_snapshot(snap)
            assert state["stock"]["P100"] == 10, state
            effects = Counter((r["command"]["kind"], r["effect"]["decision"]) for r in snap["entries"])
            expected = Counter({("AUTHORIZE","APPLIED"):1, ("RESERVE","APPLIED"):1,
                                ("RESERVE","REJECTED"):2, ("SHIP","APPLIED"):1,
                                ("REFUND","APPLIED"):1, ("RELEASE","APPLIED"):1})
            if policy == "FAIL":
                expected[("REFUND","REJECTED")] = 1
            assert effects == expected, (effects, expected)
            order = "12345678-1234-1234-1234-123456789abc"
            assert state["auth"][order] == 0
            assert state["net_reserved"][(order, "P100")] == 0
            print("Ledger effect counts verified:", policy, len(snap["entries"]))
        class InvalidReceipt(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        with ThreadingHTTPServer(("127.0.0.1", 0), InvalidReceipt) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port
            try:
                reject = [java, "-cp", directory, "WitnessWireCheck",
                          f"http://127.0.0.1:{port}", "bad-receipt", "REJECT"]
                subprocess.run(reject, env={**os.environ,"WITNESS_TEST_TOKEN":token}, check=True, timeout=30)
            finally:
                server.shutdown()
                thread.join()
        # Same socket is now closed; client must not invent a successful result.
        subprocess.run(reject, env={**os.environ,"WITNESS_TEST_TOKEN":token}, check=True, timeout=30)
    print("CROSS-LANGUAGE WIRE AND LEDGER TESTS: PASS")


if __name__ == "__main__":
    main()
