"""Check complete mobile design coverage, local assets and navigation references."""
import hashlib
import json
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'apps/mobile'

def walk(node):
    yield node
    for child in node.get('children', []):
        yield from walk(child)

screens = [screen for path in sorted((APP / 'assets/design').glob('*.json'))
           for screen in json.loads(path.read_text())]
assert sorted(screen['number'] for screen in screens) == list(range(1, 109)), 'Incomplete or duplicate design IDs'
used = set()
for screen in screens:
    assert screen['node'] and screen['name']
    for node in walk(screen['root']):
        assert 'source' not in node, 'Temporary design URL must not ship'
        if node['kind'] == 'image':
            path = node['asset']
            assert path.startswith('assets/images/') and '..' not in path
            assert (APP / path).is_file() and (APP / path).stat().st_size > 0, path
            used.add(path)
        action = node.get('action', '')
        if action.startswith('go:'):
            assert 1 <= int(action[3:]) <= 108, action
# DEC-P2-32 (Figma D-8): one brand mark, the owner's K logo, in every emblem slot.
BRAND_MARK = 'assets/images/logo.png'
for screen in screens:
    for node in walk(screen['root']):
        if node.get('name') == 'Brand emblem':
            images = [n for n in walk(node) if n['kind'] == 'image']
            assert images and all(n['asset'] == BRAND_MARK for n in images), screen['number']
assert BRAND_MARK in (APP / 'lib/shared/widgets/kolo_components.dart').read_text()
manifest = json.loads((ROOT / 'docs/design/mobile/asset-manifest.json').read_text())
assert {entry['asset'] for entry in manifest} == used
for entry in manifest:
    assert hashlib.sha256((APP / entry['asset']).read_bytes()).hexdigest() == entry['sha256']
    assert all(slot['node'] for slot in entry['slots']), 'Every asset needs a design slot'
entry = (APP / 'lib/main.dart').read_text()
assert 'demo/' not in entry and 'main_demo' not in entry
assert not (APP / 'lib/main_demo.dart').exists()
assert not (APP / 'lib/demo/demo_repository.dart').exists()
exports = {int(str(path.relative_to(ROOT / 'docs/design/mobile/figma-exports')).split('M-')[1][:3])
           for path in (ROOT / 'docs/design/mobile/figma-exports').rglob('*.png')}
assert exports == set(range(1, 109)), 'Local screenshot archive incomplete'
print(f'Mobile design integrity OK: {len(screens)} entries, {len(used)} local assets, valid routes and source slots')

# Phase 2 frames are a separate design review inventory, never an extension of
# the approved 108-screen shipped catalogue or proof of live Figma acceptance.
frame_register = ROOT / 'docs/design/PHASE-02_Figma_Frame_Register.csv'
frames = list(csv.DictReader(frame_register.open()))
assert len({f['screen_id'] for f in frames}) == len(frames), 'Duplicate Phase 2 screen id'
aliases = {'M-422': 'M-086', 'M-447': 'M-155', 'M-448': 'M-156',
           'M-452': 'M-311', 'M-453': 'M-312'}
by_screen = {f['screen_id']: f for f in frames}
by_canonical = {}
for frame in frames:
    canonical = aliases.get(frame['screen_id'], frame['screen_id'])
    assert frame['canonical_screen_id'] == canonical
    if canonical in by_canonical:
        assert by_canonical[canonical] == frame['node_id'], 'Conflicting alias destination'
    by_canonical[canonical] = frame['node_id']
assert len(set(by_canonical.values())) == len(by_canonical), 'Unexplained duplicate canonical node'
assert {f'M-{i}' for i in range(109, 145)} <= {f['screen_id'] for f in frames}, 'Business design inventory incomplete'
APPROVED = 'Approved DEC-P2-16 2026-11-30'
for frame in frames:
    assert frame['file_key'] == 'ANaV0jnwjZ0LEcByTc98HP'
    assert re.fullmatch(r'\d+:\d+', frame['node_id']), frame
    assert frame['requirement'] and frame['design_status']
    # Approval needs a dated owner decision reference; DEC-P2-16 is the only one recorded.
    assert frame['owner_approval'] in ('Pending', APPROVED), 'Owner approval requires a dated decision reference and gate review'
readback = json.loads((ROOT / 'docs/evidence/phase2-2026-11-27/figma-readback.json').read_text())
assert readback['frame_count'] == len(frames), 'Register differs from recorded Figma read-back'
assert not readback['unexpected_fonts'] and not readback['root_child_overflow']
assert len({f['historical_node_id'] for f in frames}) == len(frames), 'Historical roots lost'
current = json.loads((ROOT / 'docs/evidence/phase2-2026-11-30/figma-readback.json').read_text())
assert current['frame_count'] == len(frames)
assert current['canonical_screen_concepts'] + len(current['architecture_frames']) == len(by_canonical)
assert current['checked_roots'] == 612 and not current['unexpected_fonts']
assert current['image_filled_nodes'] == 0, 'Flattened design must not replace editable nodes'
assert current['owner_approval'] == 'Pending'
repair = json.loads((ROOT / 'docs/evidence/phase2-2026-11-30-p2e12-repair/figma-readback.json').read_text())
assert repair['checked_roots'] == current['checked_roots'] and repair['image_filled_nodes'] == 0
assert repair['owner_approval']['value'] == APPROVED and repair['owner_approval']['decision'] == 'DEC-P2-16'
assert {f['owner_approval'] for f in frames} == {APPROVED}, 'Approval must cover the whole recorded design baseline'
print(f'Phase 2 register integrity OK: {len(frames)} requirements / {len(by_canonical)} canonical nodes; '
      f'design acceptance {repair["status"]} (pre-repair {current["status"]}), tracked separately on #306')
