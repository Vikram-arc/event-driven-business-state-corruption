"""Test-only wrapper around the unchanged witness server and ledger."""
import argparse,hashlib,json,os,threading
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

class Gate:
    def __init__(self,ledger,kind,mode,log,validate,canonical):
        self.ledger=ledger;self.kind=kind;self.mode=mode;self.log=Path(log)
        self.validate=validate;self.canonical=canonical;self.lock=threading.Lock()
    def snapshot(self):return self.ledger.snapshot()
    def execute(self,command):
        self.validate(command)
        if command["kind"]!=self.kind:return self.ledger.execute(command)
        with self.lock:
            # Persistent 503: every retry sees the same test failure.
            receipt=self.ledger.execute(command) if self.mode=="AFTER_COMMIT" else None
            record={"recorded_at":datetime.now(timezone.utc).isoformat(),"mode":self.mode,
                    "command":command,"command_sha256":hashlib.sha256(self.canonical(command)).hexdigest(),
                    "committed_receipt_sha256":receipt["receipt_sha256"] if receipt else None,
                    "committed_sequence":receipt["sequence"] if receipt else None}
            with self.log.open("a") as f:
                f.write(json.dumps(record,sort_keys=True)+"\n");f.flush();os.fsync(f.fileno())
            # Original make_handler maps technical exceptions to HTTP 503, not domain failure.
            raise RuntimeError("Injected boundary failure")

def main():
    from witness.ledger import Ledger,validate_command,canonical
    from witness.server import make_handler
    p=argparse.ArgumentParser()
    p.add_argument("--db",required=True);p.add_argument("--log",required=True)
    p.add_argument("--kind",choices=["AUTHORIZE","RESERVE","SHIP","REFUND","RELEASE"],required=True)
    p.add_argument("--mode",choices=["BEFORE_COMMIT","AFTER_COMMIT"],required=True)
    a=p.parse_args();token=os.environ["WITNESS_APP_TOKEN"]
    if len(token)<24:raise ValueError("Missing private token")
    gate=Gate(Ledger(a.db),a.kind,a.mode,a.log,validate_command,canonical)
    with ThreadingHTTPServer(("0.0.0.0",8765),make_handler(gate,token)) as server:
        print("Test-only boundary gate ready",flush=True);server.serve_forever()
if __name__=="__main__":main()
