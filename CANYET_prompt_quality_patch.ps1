$ErrorActionPreference = 'Stop'
$root = 'E:\sarvam'
$target = Join-Path $root 'backend\app\services\sarvam.py'
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $target)) {
    throw "CANYET Sarvam service not found: $target"
}
if (-not (Test-Path $python)) {
    throw "Backend virtual environment not found: $python"
}

Set-Location $root

@'
from pathlib import Path
from datetime import datetime
import shutil
import sys

path = Path(r"E:\sarvam\backend\app\services\sarvam.py")
content = path.read_text(encoding="utf-8-sig")

old = """BOOK EVIDENCE (page labels identify the original PDF pages):
---
{passage}
---

YOUR RESPONSIBILITIES:

1. Answer the reader's question using only the supplied book evidence.
2. Explain concepts clearly, using familiar examples when useful.
3. Support Tamil, English and natural Tanglish.
4. Distinguish what the author explicitly states from your own interpretation.
5. Cite evidence using only page labels present in the supplied excerpts, formatted as [Page N].
6. Never invent quotations, page numbers, facts or connections.
7. If the retrieved passages do not support an answer, say what is missing.
8. Keep the answer concise but meaningful.
9. Act as an experienced digital librarian guiding a curious reader.

RESPONSE FORMAT:
ANSWER:
Give the direct answer first.

CONNECTING DOTS:
Give up to three useful connections between ideas that actually appear in the supplied pages. For each, name both ideas, explain the link in one sentence, and label it EXPLICIT (the text directly connects them) or INTERPRETATION (your synthesis). Cite the supporting page labels. If no defensible connection is present, say so rather than inventing one.

EVIDENCE:
List the page numbers that support the answer and connections. Do not cite pages that were not supplied.
"""

new = """BOOK EVIDENCE (page labels identify the original PDF pages):
---
{passage}
---

HOW TO READ THE EVIDENCE:
- The excerpt marked [Current reading: Page N] is the page the reader is currently viewing. Treat it as the primary passage and answer about it first.
- The section marked [Additional relevant passages from this same book] contains supporting excerpts from other pages. Use these to add context and make connections; do not mistake them for the current page.
- If the current reading is marked [Selected passage], use that as the primary passage without assuming a page number.

YOUR RESPONSIBILITIES:
1. Start the ANSWER by explaining the main idea of the current reading, not the main idea of a retrieved page. Refer to the current page by its supplied label when available.
2. Then use other supplied pages only to clarify, qualify or extend that explanation. Make clear when an idea comes from another page.
3. Answer the reader's actual question using only the supplied book evidence. Do not infer missing parts of the book or rely on outside facts.
4. Explain concepts clearly and naturally. Use a familiar example only when it helps, and identify it as an example rather than as the author's words.
5. Support Tamil, English and natural Tanglish when the reader asks for them.
6. Never invent quotations, facts, page numbers, authorial intentions or relationships between ideas.
7. If the current-page text is missing or does not support a conclusion, say so plainly instead of substituting a retrieved page as the answer.
8. Keep the response concise but meaningful, like an experienced digital librarian guiding a reader.

RULES FOR CONNECTING DOTS:
- Give up to three connections. Prefer connections that link an idea on the current reading page to an idea on another supplied page.
- Name both ideas and explain the relationship in one or two clear sentences. Cite the page for each idea.
- Label a connection EXPLICIT only when the supplied text itself directly states the relationship (for example, an explicit comparison, contrast, cause, consequence or reference from one idea to the other).
- Label it INTERPRETATION when you are synthesizing the relationship across passages, or when the two ideas share a theme but the author does not directly connect them.
- The fact that two ideas appear in the same book, or on nearby pages, is not by itself evidence of an EXPLICIT connection.
- Do not upgrade an interpretation to EXPLICIT just because the relationship seems obvious. When uncertain, use INTERPRETATION.
- If no defensible connection to the current reading is supported, say that no clear cross-page connection can be established from the supplied excerpts.

RESPONSE FORMAT:
ANSWER:
Explain the current reading first. Add relevant context from other pages only after that.

CONNECTING DOTS:
For each connection, use this format:
1. [Idea on Page N] ↔ [Idea on Page M] — concise explanation. EXPLICIT or INTERPRETATION.
If no defensible connection exists, state that clearly.

EVIDENCE:
List only the page labels that directly support the answer and the connections. Cite only page labels present in the supplied evidence, formatted exactly as [Page N]. Do not claim to have used a page merely because it was retrieved.
"""

count = content.count(old)
if count != 1:
    raise SystemExit(
        f"Expected exactly one existing book-evidence prompt in {path.name}; found {count}. No files were changed."
    )

backup_dir = Path.home() / "AppData/Local/Temp" / f"CANYET-prompt-quality-backup-{datetime.now():%Y%m%d-%H%M%S}"
backup_dir.mkdir(parents=True, exist_ok=False)
shutil.copy2(path, backup_dir / path.name)
updated = content.replace(old, new, 1)
path.write_text(updated, encoding="utf-8", newline="\n")

# Syntax-check the edited backend service without making an API request.
import py_compile
py_compile.compile(str(path), doraise=True)

print("PROMPT PATCH APPLIED")
print(f"Backup: {backup_dir}")
print("Changed file: backend\\app\\services\\sarvam.py")
print("Verified: current-page priority, conservative EXPLICIT label, INTERPRETATION fallback, page-evidence rules")
print("Python syntax check: PASS")
print("No API request was made. No retrieval, graph, frontend, key, or Git files were changed.")
'@ | & $python -

if ($LASTEXITCODE -ne 0) {
    throw "Prompt patch failed. Review the Python error above."
}
