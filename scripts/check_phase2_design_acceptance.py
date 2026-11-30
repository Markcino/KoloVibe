"""Evaluate recorded Phase 2 design acceptance; integrity is checked separately.

A nonzero result is intentional until the owner gives actual visual approval for
#306 / P2-E12. Never relabel a failed visual/layout check as an integrity pass or
an owner approval. The current record is the 30 November 2026 P2-E12 repair
read-back; the pre-repair FAIL record stays in docs/evidence/phase2-2026-11-30/.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
evidence = json.loads((ROOT / 'docs/evidence/phase2-2026-11-30-p2e12-repair/figma-readback.json').read_text())
print(f"Phase 2 design: {evidence['status']}; roots={evidence['checked_roots']}; "
      f"horizontal overflow={evidence['horizontal_overflow']}; "
      f"vertical clipping={evidence['vertical_clipping_non_scroll']}; overlap={evidence['sibling_overlap']}; "
      f"owner approval={evidence['owner_approval']}; issue #{evidence['issue']}")
layout_ok = (evidence['horizontal_overflow'] == 0 and evidence['vertical_clipping_non_scroll'] == 0
             and evidence['sibling_overlap'] == 0 and evidence['text_truncation'] == 0 and not evidence['missing_roots'])
if not layout_ok:
    print('FAIL: layout defects remain in the recorded read-back')
for limit in evidence['known_limitations']:
    print(f'LIMIT: {limit}')
if evidence['owner_approval'] == 'Pending':
    print('BLOCKED: actual owner visual approval is pending')
raise SystemExit(0 if layout_ok and evidence['owner_approval'] not in ('Pending', None, '') else 1)
