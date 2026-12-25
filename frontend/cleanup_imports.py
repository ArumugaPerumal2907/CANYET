from pathlib import Path
import re

path = Path("src/App.tsx")
content = path.read_text(encoding="utf-8-sig")

unused = [
    "ChevronDown",
    "MessageCircle",
    "Headphones",
    "Plus",
    "Menu",
    "X",
]

for name in unused:
    content = re.sub(
        rf'\b{name}\s*,\s*',
        '',
        content
    )

path.write_text(content, encoding="utf-8")

print("Unused imports cleaned successfully.")
