"""Evaluate recorded Phase 2 design acceptance; integrity is checked separately.

A nonzero result means layout defects remain or no recorded owner decision approves
#306 / P2-E12 (DEC-P2-16 recorded the approval on 30 November 2026). Never relabel a failed visual/layout check as an integrity pass or
an owner approval. The current record is the 30 November 2026 P2-E12 repair
read-back; the pre-repair FAIL record stays in docs/evidence/phase2-2026-11-30/.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
evidence = json.loads((ROOT / 'docs/evidence/phase2-2026-11-30-p2e12-repair/figma-readback.json').read_text())
raw_approval = evidence['owner_approval']
# Only a recorded owner decision counts; a bare string such as 'Pending' never does.
approved = isinstance(raw_approval, dict) and raw_approval.get('decision', '').startswith('DEC-') and raw_approval.get('value', '').startswith('Approved')
approval = raw_approval['value'] if isinstance(raw_approval, dict) else raw_approval
print(f"Phase 2 design: {evidence['status']}; roots={evidence['checked_roots']}; "
      f"horizontal overflow={evidence['horizontal_overflow']}; "
      f"vertical clipping={evidence['vertical_clipping_non_scroll']}; overlap={evidence['sibling_overlap']}; "
      f"owner approval={approval}; issue #{evidence['issue']}")
layout_ok = (evidence['horizontal_overflow'] == 0 and evidence['vertical_clipping_non_scroll'] == 0
             and evidence['sibling_overlap'] == 0 and evidence['text_truncation'] == 0 and not evidence['missing_roots'])
if not layout_ok:
    print('FAIL: layout defects remain in the recorded read-back')
for limit in evidence['known_limitations']:
    print(f'LIMIT: {limit}')
for later in evidence.get('mandatory_later_gate_checks', []):
    print(f'LATER GATE (mandatory, not waived): {later}')
if not approved:
    print('BLOCKED: actual owner visual approval is pending')
raise SystemExit(0 if layout_ok and approved else 1)
