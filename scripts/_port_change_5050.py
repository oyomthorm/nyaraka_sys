import pathlib

# Prod configs — replace 5000 with 5050 everywhere
for f in ("deploy/gunicorn.conf.py",
          "deploy/nginx.conf",
          "docker-compose.prod.yml",
          "Dockerfile"):
    p = pathlib.Path(f)
    if not p.exists():
        print(f"MISSING: {f}")
        continue
    text = p.read_text(encoding="utf-8")
    n = text.count("5000")
    if n == 0:
        print(f"{f}: no 5000 refs")
        continue
    p.write_text(text.replace("5000", "5050"), encoding="utf-8")
    print(f"{f}: {n} refs -> 5050")

# Dev — FLASK_RUN_PORT for `flask run`
p = pathlib.Path("dev-env.ps1")
text = p.read_text(encoding="utf-8")
if "FLASK_RUN_PORT" not in text:
    anchor = '$env:FLASK_APP = "nyaraka"'
    if anchor in text:
        text = text.replace(anchor, anchor + '\n$env:FLASK_RUN_PORT = "5050"')
        p.write_text(text, encoding="utf-8")
        print("dev-env.ps1: added FLASK_RUN_PORT=5050")
    else:
        print("dev-env.ps1: anchor not found - manual")
else:
    print("dev-env.ps1: FLASK_RUN_PORT already set")

# Docs — localhost:5000 -> localhost:5050
for f in ("docs/getting-started.md",
          "docs/api-reference.md",
          "docs/deployment.md"):
    p = pathlib.Path(f)
    if not p.exists():
        continue
    text = p.read_text(encoding="utf-8")
    n = text.count(":5000")
    if n:
        p.write_text(text.replace(":5000", ":5050"), encoding="utf-8")
        print(f"{f}: {n} :5000 refs -> :5050")