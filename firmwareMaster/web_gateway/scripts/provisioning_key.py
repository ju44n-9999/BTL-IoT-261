"""Generate/check the host-local firmware provisioning key. Never prints it."""
import argparse,json,re,secrets
from pathlib import Path
root=Path(__file__).resolve().parents[3]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check",action="store_true")
args=parser.parse_args()
env=root/".env"
text=env.read_text(encoding="utf-8") if env.exists() else ""
match=re.search(r"^PROVISIONING_SECRET=(.*)$",text,re.M)
key=match.group(1).strip().strip('"').strip("'") if match else ""
header=root/"firmwareMaster/web_gateway/inc/provisioning_secret.h"
if args.check:
    if len(key)<32 or not header.exists() or json.dumps(key) not in header.read_text():
        raise SystemExit("Provisioning key missing or mismatched. Run this script on the backend host before building.")
    print("Provisioning key matches host .env; value not displayed.")
else:
    if not key:
        key=secrets.token_hex(32)
        if match:text=text[:match.start()]+"PROVISIONING_SECRET="+key+text[match.end():]
        else:text+="\nPROVISIONING_SECRET="+key+"\n"
        env.write_text(text,encoding="utf-8")
    if len(key)<32:raise SystemExit("Provisioning key must have at least 32 characters")
    header.write_text("#pragma once\n#define PROVISIONING_SECRET "+json.dumps(key)+"\n",encoding="utf-8")
    print("Provisioning key ready. Rebuild backend and firmware to apply; no secret displayed.")
