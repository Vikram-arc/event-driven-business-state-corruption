"""Local readiness endpoint. Not production/payment software.

The only HTTP operation executes an effect; no endpoint reads expected intent,
reference verdicts or raw journal. Keep admin snapshot file outside application access.
"""
import argparse
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .ledger import Ledger, canonical


def make_handler(ledger, token):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, data):
            raw = canonical(data)
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            if self.path == "/health":
                self._send(200,{"status":"UP"})
            else:
                self._send(404,{"error":"NOT_FOUND"})
        def do_POST(self):
            if self.path != "/effects":
                self._send(404,{"error":"NOT_FOUND"}); return
            supplied = self.headers.get("Authorization","")
            if not hmac.compare_digest(supplied, "Bearer "+token):
                self._send(401,{"error":"UNAUTHORIZED"});return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 8192: raise ValueError("Invalid body length")
                command=json.loads(self.rfile.read(length))
                self._send(200, ledger.execute(command))
            except (ValueError,TypeError,KeyError) as e:
                self._send(400,{"error":str(e)})
            except Exception:
                # Do not mask uncertain commit outcomes as successful; consumers must reconcile
                # using the same stable operation ID, not automatically generate a new ID.
                self._send(503,{"error":"LEDGER_UNAVAILABLE_OR_OUTCOME_UNKNOWN"})
    return Handler


def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="action",required=True)
    init=sub.add_parser("init"); init.add_argument("--db",type=Path,required=True)
    init.add_argument("--ledger-id",required=True); init.add_argument("--stock",required=True)
    init.add_argument("--carrier",choices=["SUCCEED","FAIL"],required=True)
    serve=sub.add_parser("serve"); serve.add_argument("--db",type=Path,required=True)
    serve.add_argument("--host",default="127.0.0.1");serve.add_argument("--port",type=int,default=8765)
    snap=sub.add_parser("snapshot");snap.add_argument("--db",type=Path,required=True);snap.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.action=="init":
        Ledger.create(args.db,args.ledger_id,json.loads(args.stock),args.carrier)
        print("INITIALIZED NEW WITNESS LEDGER")
    elif args.action=="snapshot":
        data=Ledger(args.db).snapshot()
        with args.output.open("x") as f: json.dump(data,f,indent=2);f.write("\n")
        print("VERIFIED SNAPSHOT:",data["snapshot_sha256"])
    else:
        token=os.environ.get("WITNESS_APP_TOKEN","")
        if len(token)<24: parser.error("Set a private WITNESS_APP_TOKEN of at least 24 characters")
        ledger=Ledger(args.db)
        ledger.snapshot()
        with ThreadingHTTPServer((args.host,args.port),make_handler(ledger,token)) as server:
            print(f"Readiness witness listening on {args.host}:{args.port}",flush=True)
            server.serve_forever()

if __name__ == "__main__":
    main()
