import pathlib

p = pathlib.Path("Dockerfile")
text = p.read_text(encoding="utf-8")

# Find the chown line and prepend mkdir for storage subdirs
old = "RUN useradd -m -u 1001 nyaraka && chown -R nyaraka:nyaraka /app"
new = (
    "RUN mkdir -p /app/storage/masters /app/storage/distributed /app/storage/evidence \\\n"
    "    && useradd -m -u 1001 nyaraka \\\n"
    "    && chown -R nyaraka:nyaraka /app /app/storage"
)

if old in text:
    text = text.replace(old, new)
    p.write_text(text, encoding="utf-8")
    print("Dockerfile patched: pre-create storage dirs before chown")
elif "mkdir -p /app/storage" in text:
    print("Dockerfile already has storage mkdir")
else:
    print("PATTERN NOT FOUND — show the chown line")