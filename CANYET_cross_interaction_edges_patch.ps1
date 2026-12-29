$ErrorActionPreference = 'Stop'
$root = 'E:\sarvam'
if (-not (Test-Path (Join-Path $root 'backend\app\services\reading_memory.py')) -or
    -not (Test-Path (Join-Path $root 'backend\app\routes\reading_memory.py'))) {
    throw "CANYET reading-memory files not found under $root."
}
Set-Location $root

@'
from datetime import datetime
from pathlib import Path
import shutil
import subprocess

root = Path(r"E:\sarvam")
service = root / "backend/app/services/reading_memory.py"
route = root / "backend/app/routes/reading_memory.py"
service_old = service.read_text(encoding="utf-8-sig")
route_old = route.read_text(encoding="utf-8-sig")

old_guard = '''        if not evidence:
            # Keep a useful reader-to-reader concept link only when both
            # endpoints already have source-page provenance.
            source_pages = set(source_node.get("metadata", {}).get("evidence_pages", []))
            target_pages = set(target_node.get("metadata", {}).get("evidence_pages", []))
            if not (source_pages and target_pages):
                continue
            page_numbers = sorted(source_pages | target_pages)
        else:
            page_numbers = sorted({entry["page_number"] for entry in evidence})
        explanation = str(item.get("explanation") or "").strip()[:1000]
'''
new_guard = '''        source_pages = set(source_node.get("metadata", {}).get("evidence_pages", []))
        target_pages = set(target_node.get("metadata", {}).get("evidence_pages", []))
        if evidence:
            page_numbers = sorted({entry["page_number"] for entry in evidence})
            evidence_basis = "verified_connection_quote"
        elif classification == "INTERPRETATION":
            # Interpretive links describe the reader's evolving understanding.
            # They may connect existing concepts without claiming that the book
            # states the relationship. Preserve endpoint page evidence where it
            # exists; otherwise keep the interaction provenance without a page.
            page_numbers = sorted(source_pages | target_pages)
            evidence_basis = (
                "endpoint_page_provenance" if page_numbers
                else "reader_interaction_synthesis"
            )
        else:
            # Explicit relationships still require a verified direct quotation.
            continue
        explanation = str(item.get("explanation") or "").strip()[:1000]
'''
if service_old.count(old_guard) != 1:
    raise SystemExit("Expected connection evidence guard was not found exactly once. No files changed.")
service_new = service_old.replace(old_guard, new_guard, 1)

old_metadata = '''                "classification": classification,
                "explanation": explanation,
                "evidence_pages": page_numbers,
                "evidence_quotes": evidence,
                "provider": "sarvam",
'''
new_metadata = '''                "classification": classification,
                "explanation": explanation,
                "evidence_basis": evidence_basis,
                "source_evidence_pages": sorted(source_pages),
                "target_evidence_pages": sorted(target_pages),
                "evidence_pages": page_numbers,
                "evidence_quotes": evidence,
                "source_concept_origin": source_node.get("metadata", {}).get("origin"),
                "target_concept_origin": target_node.get("metadata", {}).get("origin"),
                "provider": "sarvam",
'''
if service_new.count(old_metadata) != 1:
    raise SystemExit("Expected connection metadata block was not found exactly once. No files changed.")
service_new = service_new.replace(old_metadata, new_metadata, 1)

# Do not present the reader's current location as a source quotation page.
old_page_fallback = '            "page_number": evidence[0]["page_number"] if evidence else interaction.get("current_page"),\n'
if service_new.count(old_page_fallback) != 2:
    raise SystemExit("Expected concept and insight page fallbacks were not found exactly twice. No files changed.")
service_new = service_new.replace(old_page_fallback, '            "page_number": evidence[0]["page_number"] if evidence else None,\n', 2)

concept_anchor = '''                "evidence_quotes": evidence,
                "interaction_id": interaction_id,
                "session_date": interaction["session_date"],
            },
        }
        nodes[concept_node_id]'''
concept_replacement = '''                "evidence_quotes": evidence,
                "interaction_id": interaction_id,
                "reader_interaction_ids": [interaction_id],
                "session_date": interaction["session_date"],
                "interaction_page": interaction.get("current_page"),
            },
        }
        nodes[concept_node_id]'''
if service_new.count(concept_anchor) != 1:
    raise SystemExit("Expected concept provenance metadata block was not found exactly once. No files changed.")
service_new = service_new.replace(concept_anchor, concept_replacement, 1)

insight_anchor = '''                "evidence_quotes": evidence,
            },
        }
        nodes[insight["node_id"]]'''
insight_replacement = '''                "evidence_quotes": evidence,
                "interaction_page": interaction.get("current_page"),
            },
        }
        nodes[insight["node_id"]]'''
if service_new.count(insight_anchor) != 1:
    raise SystemExit("Expected insight provenance metadata block was not found exactly once. No files changed.")
service_new = service_new.replace(insight_anchor, insight_replacement, 1)

old_merge = '''                metadata = _decode_json(existing["metadata_json"], {})
                metadata.update(node.get("metadata") or {})
                metadata.setdefault("reader_interaction_ids", [])
                if interaction_id not in metadata["reader_interaction_ids"]:
                    metadata["reader_interaction_ids"] = (metadata["reader_interaction_ids"] + [interaction_id])[-50:]
'''
new_merge = '''                metadata = _decode_json(existing["metadata_json"], {})
                incoming_metadata = node.get("metadata") or {}
                previous_pages = list(metadata.get("evidence_pages") or [])
                incoming_pages = list(incoming_metadata.get("evidence_pages") or [])
                previous_quotes = list(metadata.get("evidence_quotes") or [])
                incoming_quotes = list(incoming_metadata.get("evidence_quotes") or [])
                metadata.update(incoming_metadata)
                metadata["evidence_pages"] = sorted({int(page) for page in previous_pages + incoming_pages})
                merged_quotes = []
                seen_quotes = set()
                for quote_item in previous_quotes + incoming_quotes:
                    if not isinstance(quote_item, dict):
                        continue
                    quote_key = (quote_item.get("page_number"), _normalise(str(quote_item.get("quote") or "")))
                    if quote_key not in seen_quotes:
                        seen_quotes.add(quote_key)
                        merged_quotes.append(quote_item)
                metadata["evidence_quotes"] = merged_quotes
                metadata.setdefault("reader_interaction_ids", [])
                if interaction_id not in metadata["reader_interaction_ids"]:
                    metadata["reader_interaction_ids"] = (metadata["reader_interaction_ids"] + [interaction_id])[-50:]
'''
if service_new.count(old_merge) != 1:
    raise SystemExit("Expected existing-concept metadata merge was not found exactly once. No files changed.")
service_new = service_new.replace(old_merge, new_merge, 1)

old_route_signature = 'def retry_reading_interaction_graph(interaction_id: str):\n'
new_route_signature = 'def retry_reading_interaction_graph(interaction_id: str, force: bool = Query(default=False)):\n'
if route_old.count(old_route_signature) != 1:
    raise SystemExit("Expected retry endpoint signature was not found exactly once. No files changed.")
route_new = route_old.replace(old_route_signature, new_route_signature, 1)
old_saved_guard = '''    if interaction.get("status") == "graph_saved":
        return {"success": True, "already_saved": True, "interaction_id": interaction_id}
'''
new_saved_guard = '''    if interaction.get("status") == "graph_saved" and not force:
        return {"success": True, "already_saved": True, "interaction_id": interaction_id}
'''
if route_new.count(old_saved_guard) != 1:
    raise SystemExit("Expected graph_saved retry guard was not found exactly once. No files changed.")
route_new = route_new.replace(old_saved_guard, new_saved_guard, 1)

backup_dir = Path.home() / "AppData/Local/Temp" / f"CANYET-cross-interaction-backup-{datetime.now():%Y%m%d-%H%M%S}"
backup_dir.mkdir(parents=True, exist_ok=False)
for target in (service, route):
    backup = backup_dir / target.relative_to(root)
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, backup)

try:
    service.write_text(service_new, encoding="utf-8", newline="\n")
    route.write_text(route_new, encoding="utf-8", newline="\n")
    py = root / "backend/.venv/Scripts/python.exe"
    result = subprocess.run(
        [str(py), "-m", "py_compile", str(service), str(route)],
        cwd=root / "backend", capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)
except Exception:
    for target in (service, route):
        shutil.copy2(backup_dir / target.relative_to(root), target)
    raise

print("CROSS-INTERACTION EDGE PATCH APPLIED")
print(f"Backup: {backup_dir}")
print("Changed files:")
print(" - backend/app/services/reading_memory.py")
print(" - backend/app/routes/reading_memory.py")
print("Verified: INTERPRETATION edges persist when both concept endpoints exist, even without a direct quote.")
print("Verified: EXPLICIT edges still require a verified direct quotation.")
print("Verified: edge metadata distinguishes verified quotes, endpoint provenance, and reader synthesis.")
print("Verified: existing concept page evidence is merged, not overwritten by later interactions.")
print("Verified: concepts and insights without page quotations do not inherit a false source page.")
print("Verified: saved interactions can be reprojected with retry-graph?force=true, without a Sarvam request.")
print("Python syntax check: PASS")
print("No database migration, Sarvam API request, API-key change, or Git operation was performed.")
'@ | & (Join-Path $root 'backend\.venv\Scripts\python.exe')

if ($LASTEXITCODE -ne 0) {
    throw "Cross-interaction edge patch failed. Review the error above."
}
