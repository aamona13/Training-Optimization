"""Repair .env when a whole curl example was pasted instead of just the Anthropic key.

Finds the sk-ant-... key, makes ANTHROPIC_API_KEY=<key> a single line, and removes the
leftover curl lines. Never prints the key. Saves a backup to data/.env.backup first.
Run from the project folder: .venv/bin/python scripts/fix_env_key.py
"""
import os
import re
import shutil
from pathlib import Path

env = Path(".env")
text = env.read_text()
m = re.search(r"sk-ant-[A-Za-z0-9_-]+", text)
if not m:
    raise SystemExit("No sk-ant- key found in .env. Paste your key after ANTHROPIC_API_KEY= and save.")
key = m.group(0)

Path("data").mkdir(exist_ok=True)
shutil.copy(env, "data/.env.backup")
os.chmod("data/.env.backup", 0o600)

out, skipping = [], False
for line in text.split("\n"):
    if line.startswith("ANTHROPIC_API_KEY="):
        out.append(f"ANTHROPIC_API_KEY={key}")
        skipping = line.rstrip().endswith("\\")  # drop the curl continuation lines that follow
        continue
    if skipping:
        if line.strip() == "" or line.lstrip().startswith("#") or re.match(r"^[A-Z_]+=", line):
            skipping = False
        else:
            continue
    out.append(line)

env.write_text("\n".join(out))
os.chmod(env, 0o600)
print(f"Fixed: ANTHROPIC_API_KEY is now one line ({len(key)}-character key). Backup in data/.env.backup.")
