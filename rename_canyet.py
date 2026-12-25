from pathlib import Path
import json
import re

root = Path(".")
extensions = {".tsx", ".ts", ".css", ".html", ".py", ".md", ".json", ".txt"}

updated = []

for path in root.rglob("*"):
    if not path.is_file():
        continue
    if ".git" in path.parts or "node_modules" in path.parts or ".venv" in path.parts:
        continue
    if path.suffix.lower() not in extensions:
        continue

    try:
        content = path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError):
        continue

    original = content
    content = re.sub(r"\bCONNECT\b", "CANYET", content, flags=re.IGNORECASE)

    if content != original:
        path.write_text(content, encoding="utf-8")
        updated.append(str(path))

# Rename the frontend package
package_path = root / "frontend" / "package.json"
if package_path.exists():
    package = json.loads(package_path.read_text(encoding="utf-8-sig"))
    package["name"] = "canyet-frontend"
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

# Update the browser title
html_path = root / "frontend" / "index.html"
if html_path.exists():
    html = html_path.read_text(encoding="utf-8-sig")
    html = re.sub(r"<title>.*?</title>", "<title>CANYET | Your Digital Library</title>", html, flags=re.I)
    html_path.write_text(html, encoding="utf-8")

print("\nCANYET branding updated.")
print("\nModified files:")
for item in updated:
    print(" -", item)
print("\nNext: run npm install and npm run build.")
