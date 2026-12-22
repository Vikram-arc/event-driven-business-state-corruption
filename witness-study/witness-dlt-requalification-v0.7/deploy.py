#!/usr/bin/env python3
"""Corrected witness smoke deployment CLI."""
from deployment_base import *

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("prepare")
    for name in ("app","integration","run"): a.add_argument("--"+name,required=True)
    a.set_defaults(func=prepare)
    a=sub.add_parser("deploy"); a.add_argument("--run",required=True); a.add_argument("--authorize-deploy",action="store_true");a.set_defaults(func=deploy)
    a=sub.add_parser("check"); a.add_argument("--run",required=True);a.set_defaults(func=preflight)
    a=sub.add_parser("smoke"); a.add_argument("--run",required=True);a.add_argument("--authorize-smoke",action="store_true");a.set_defaults(func=smoke)
    args=p.parse_args()
    try:
        verify_sums(KIT)
        args.func(args)
    except Exception as e:
        print("PAUSED:",str(e),file=sys.stderr)
        raise SystemExit(1)

if __name__=="__main__": main()
