"""Evaluate recorded Phase 2 design acceptance; integrity is checked separately.

A nonzero result is intentional while #306 remains defective. Never relabel a
failed visual/layout check as an integrity pass or an owner approval.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
evidence = json.loads((ROOT / 'docs/evidence/phase2-2026-11-30/figma-readback.json').read_text())
print(f"Phase 2 design: {evidence['status']}; horizontal overflow={evidence['horizontal_overflow']}; "
      f"owner approval={evidence['owner_approval']}; issue #306")
for failure in evidence['known_failures']:
    print(f'FAIL: {failure}')
raise SystemExit(0 if evidence['status'] == 'PASS' and evidence['owner_approval'] != 'Pending' else 1)
