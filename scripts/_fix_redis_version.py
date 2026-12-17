import pathlib, re

# requirements.txt
p = pathlib.Path("requirements.txt")
text = p.read_text(encoding="utf-8")
text = re.sub(r'^redis==[0-9.]+$', 'redis==6.1.0', text, flags=re.M)
p.write_text(text, encoding="utf-8")
print("requirements.txt: redis==6.1.0")

# pyproject.toml
p = pathlib.Path("pyproject.toml")
text = p.read_text(encoding="utf-8")
text = re.sub(r'"redis==[0-9.]+"', '"redis==6.1.0"', text)
p.write_text(text, encoding="utf-8")
print("pyproject.toml: redis==6.1.0")