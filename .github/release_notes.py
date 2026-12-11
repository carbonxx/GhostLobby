"""Prints the CHANGELOG.md section for one version: python .github/release_notes.py 1.2.1"""
import re
import sys

text = open("CHANGELOG.md", encoding="utf-8").read()
version = sys.argv[1].lstrip("v")
m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M)
if not m:
    sys.exit(f"No section for {version} in CHANGELOG.md")
body = m.group(1).strip()
body += ("\n\n### Download\n\nDownload `GhostLobby.exe` below and run it. To make sure the file is genuine, "
         "run `Get-FileHash GhostLobby.exe` in PowerShell and compare the result with `GhostLobby.exe.sha256`."
         "\nFull instructions are in the [README](https://github.com/carbonxx/GhostLobby#readme).\n")
sys.stdout.write(body)
