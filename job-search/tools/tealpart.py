"""tealpart.py <tag>: screen what teal.py has read so far (offline; copies the raw file so the running read is not disturbed)."""
import os, re, shutil, subprocess, sys
SC = "/tmp/claude-0/s/909031606041/scratchpad"; tag = sys.argv[1]; H = SC + "/harvest"; P = "/home/user/goExchange/job-search/pipeline"; E = {**os.environ, "GATES_NO_CAP": "1"}
shutil.copy(f"{H}/tl_{tag}_raw.json", f"{H}/tl_p{tag}_raw.json"); o = subprocess.run([sys.executable, "teal.py", "p" + tag, "7", "screen"], cwd=P, env=E, capture_output=True, text=True, timeout=600); t = o.stdout + o.stderr
print(([l for l in t.splitlines() if l.startswith("harvest")] or [t[-1500:]])[-1][:1500]); print(subprocess.run([sys.executable, SC + "/tools/newkept.py", f"{H}/tls_p{tag}.json"], cwd=P, env=E, capture_output=True, text=True).stdout[-12000:])
