# CANYET Semantica integration patch

## Files included
- `backend/app/services/sarvam_graph.py`
- `backend/tests/test_sarvam_graph_policy.py`

## What changes
- Keeps Sarvam as the only semantic inference provider.
- Performs a local typed-object Semantica GraphBuilder preflight before any paid Sarvam request.
- Converts only CANYET-validated Sarvam candidates into Semantica `Entity` and `Relation` objects.
- Uses `GraphBuilder` with entity merging and conflict resolution disabled. Text extractors are explicitly disabled on every build call.
- Preserves CANYET literal source matching, same-source relationship evidence validation, offsets, source provenance, SQLite persistence, and Blackboard reference protection.
- Adds sanitized diagnostics for candidate counts, accepted counts, rejection reasons, request ID, finish reason, token usage, and Semantica graph counts. Raw document text and raw model responses are not added to diagnostics.

## Apply
Extract this ZIP at the repository root (`E:\sarvam`) and allow the two backend files to overwrite their existing counterparts. Back up those two files first.

The backend environment must have `semantica==0.7.0` installed. The preflight uses only synthetic typed objects and does not call Sarvam or another inference provider.

## Verify offline
From `E:\sarvam\backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

To run only the real Semantica typed-object preflight without spending API credits:

```powershell
@'
from semantica import __version__
from app.services.sarvam_graph import _create_semantica_components

Entity, Relation, builder = _create_semantica_components()
print("Semantica version:", __version__)
print("Entity type:", Entity)
print("Relation type:", Relation)
print("GraphBuilder type:", type(builder))
print("Preflight passed. No Sarvam request was made.")
'@ | .\.venv\Scripts\python.exe -
```

Do not run another paid graph extraction until the offline tests and preflight pass. Keep `CANYET_GRAPH_MAX_SOURCES=1` for the first retest.
