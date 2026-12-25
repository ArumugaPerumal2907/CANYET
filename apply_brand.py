from pathlib import Path
import re

root = Path(".")
frontend = root / "frontend"

# Browser title and metadata
html = frontend / "index.html"
if html.exists():
    content = html.read_text(encoding="utf-8-sig")
    content = re.sub(
        r"<title>.*?</title>",
        "<title>CANYET — You still can.</title>",
        content,
        flags=re.I
    )
    if 'name="description"' not in content:
        content = content.replace(
            "</head>",
            '<meta name="description" content="CANYET — You still can. Read, question, connect and discover.">\n</head>'
        )
    html.write_text(content, encoding="utf-8")

# Official brand identity document
brand = """# CANYET

## You still can.

CANYET is a standalone product name. It is not an acronym.

### Brand philosophy
Learning has no finish line. Every book opens another possibility.
Every question can lead to a new discovery.

### Product promise
A digital space to read, question, connect ideas and keep learning.

### Brand language
- Primary tagline: You still can.
- Supporting line: Read. Question. Connect. Discover.

### Product principles
1. Curiosity should be encouraged.
2. Knowledge should be accessible.
3. Reading should be interactive.
4. Ideas should connect across books and subjects.
5. Learning should remain continuous.
"""
(root / "BRAND.md").write_text(brand, encoding="utf-8")

# Add brand identity to README without overwriting existing project documentation
readme = root / "README.md"
if not readme.exists():
    readme = frontend / "README.md"

if readme.exists():
    content = readme.read_text(encoding="utf-8-sig")
    if "## Brand identity" not in content:
        content += "\n\n## Brand identity\n\n**CANYET — You still can.**\n\nCANYET is a standalone name built around possibility, curiosity and continuous learning. It is a digital space to read, question, connect ideas and discover.\n"
        readme.write_text(content, encoding="utf-8")

print("CANYET brand identity applied.")
print("Updated browser title and metadata where available.")
print("Created BRAND.md.")
print("Updated README without replacing existing documentation.")
