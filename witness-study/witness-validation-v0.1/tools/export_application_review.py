#!/usr/bin/env python3
"""Read-only export of tracked source at the original campaign application revision.

Review source for embedded credentials/redistribution rights before sharing.
No application resources, .env, Git history, runtime evidence or database volumes.
"""
import argparse, hashlib, io, json, subprocess, zipfile
from pathlib import Path

REVISION="7898bd4e876ac85178de749de82da6489106a6dc"
MODULES={"order-service","payment-service","inventory-service","shipping-service",
         "order-view-service","common-events","common-messaging"}
REQUIRED={"OrderService.java","PaymentListener.java","InventoryService.java","InventoryListener.java"}

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-root",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    root=args.application_root.resolve()
    if git(root,"rev-parse",REVISION).decode().strip()!=REVISION:
        raise SystemExit("Incorrect historical application revision")
    all_paths=git(root,"ls-tree","-r","--name-only","-z",REVISION).decode().split("\0")
    selected=[]
    for path in all_paths:
        p=Path(path)
        if path=="pom.xml" or (p.parts and p.parts[0] in MODULES and
             ((p.suffix==".java" and len(p.parts)>=4 and p.parts[1:3] in (("src","main"),("src","test")))
              or p.name in {"pom.xml","Dockerfile"})):
            selected.append(path)
    if not REQUIRED.issubset({Path(p).name for p in selected}):
        raise SystemExit("Expected application boundary source missing; inspect manually")
    raw=git(root,"archive","--format=zip",REVISION,"--",*selected)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        actual={n for n in z.namelist() if not n.endswith("/")}
        if z.testzip() is not None or actual!=set(selected):
            raise SystemExit("Unexpected archive contents")
    with args.output.open("xb") as out:
        out.write(raw)
    print(json.dumps({"revision":REVISION,"selected_files":len(selected),
                      "sha256":hashlib.sha256(raw).hexdigest(),"output":str(args.output),
                      "contains_runtime_evidence":False,
                      "publication_clearance_established":False},indent=2))
    print("SOURCE REVIEW EXPORT: PASS — inspect locally before sharing")

if __name__=="__main__":main()
