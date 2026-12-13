"""Strict final manifest gate; never run until the parent explicitly authorizes sealing."""
import argparse
import json
from pathlib import Path
from products import seal_manifest

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir",type=Path,required=True)
    parser.add_argument("--confirm-independent-audit",action="store_true",
        help="Explicit human confirmation; matching audit.json is still mandatory.")
    args=parser.parse_args()
    result=seal_manifest(args.run_dir,independent_audit_confirmed=args.confirm_independent_audit)
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__": main()
