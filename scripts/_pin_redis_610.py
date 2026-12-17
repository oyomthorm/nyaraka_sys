import pathlib, re
for f in ("requirements.txt", "pyproject.toml"):
    p = pathlib.Path(f)
    text = p.read_text(encoding="utf-8")
    text = re.sub(r'redis>=6\.1\.0', 'redis==6.1.0', text)
    p.write_text(text, encoding="utf-8")
    print(f"{f}: redis==6.1.0")