import pathlib
p = pathlib.Path("pyproject.toml")
text = p.read_text(encoding="utf-8")
if "redis==" in text:
    print("redis already in pyproject.toml")
else:
    old = '    "flower==2.0.1",'
    new = '    "flower==2.0.1",\n    "redis==5.2.1",'
    if old not in text:
        print("PATTERN NOT FOUND - manual edit needed")
    else:
        p.write_text(text.replace(old, new), encoding="utf-8")
        print("redis added to pyproject.toml")