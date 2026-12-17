import pathlib, re

p = pathlib.Path("docker-compose.prod.yml")
text = p.read_text(encoding="utf-8")

def add_volume(text, svc):
    pattern = rf'(?ms)^  {svc}:.*?(?=^  \S|\Z)'
    m = re.search(pattern, text)
    if not m:
        return text, f"{svc}: BLOCK NOT FOUND"
    block = m.group(0)
    if "nyaraka_storage" in block:
        return text, f"{svc}: already has storage volume"
    new_block = block.replace(
        "    build: .",
        "    build: .\n    volumes:\n      - nyaraka_storage:/app/storage",
        count=1,
    )
    return text.replace(block, new_block), f"{svc}: added storage volume"

for svc in ("nyaraka-web", "nyaraka-mark", "nyaraka-decode"):
    text, msg = add_volume(text, svc)
    print(msg)

# Add volume declaration to top-level volumes: section
if not re.search(r'^  nyaraka_storage:', text, re.M):
    # Anchor on nyaraka_redis_data: (unique to top-level volumes)
    if "  nyaraka_redis_data:" in text:
        text = text.replace(
            "  nyaraka_redis_data:",
            "  nyaraka_redis_data:\n  nyaraka_storage:",
            count=1,
        )
        print("volume declaration added")
    else:
        print("WARNING: nyaraka_redis_data anchor not found")

p.write_text(text, encoding="utf-8")
print("done")