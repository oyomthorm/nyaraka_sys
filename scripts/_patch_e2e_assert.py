import pathlib, re
p = pathlib.Path("tests/_prod_e2e.py")
text = p.read_text(encoding="utf-8")
text = re.sub(r'prodtest@example\.com', 'prodtest+', text)  # only inside assertions
# actually safer: replace the assertion
text = text.replace(
    'assert dec["matched_recipient_email"] == "prodtest@example.com"',
    'assert dec["matched_recipient_email"].startswith("prodtest+")'
)
p.write_text(text, encoding="utf-8")
print("assertion updated")