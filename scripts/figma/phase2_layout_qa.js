// Phase 2 P2-E12 structural layout QA for the KoloVibe Figma file (run through the
// Figma Plugin API, e.g. the use_figma MCP tool). Read-only: it never mutates nodes.
// Replace __ROOTS__ with the JSON array of root ids (docs/evidence/.../figma-layout-qa-roots.json).
// Checks, for every visible descendant of each root:
//   H  horizontal overflow: child box outside its frame/instance/component parent (0.5 px tolerance)
//   V  vertical clipping: child box outside a clipping parent that is not a declared scroll viewport
//   O  overlap: two visible TEXT/INSTANCE/FRAME siblings in a non-auto-layout parent intersect (>1 px)
//   TRUNC  text truncation or max-lines set
// Declared vertical scroll viewports (overflowDirection VERTICAL/BOTH) are counted separately.
const ROOTS = __ROOTS__;
const FR = new Set(['FRAME', 'COMPONENT', 'INSTANCE', 'COMPONENT_SET']);
const OV = new Set(['TEXT', 'INSTANCE', 'FRAME']);
const T = 0.5;
let visits = 0; const issues = []; const missing = []; const scroll = {}; const perRoot = [];
for (const rid of ROOTS) {
  const r = await figma.getNodeByIdAsync(rid);
  if (!r) { missing.push(rid); continue; }
  const c0 = { id: rid, n: 0, H: 0, V: 0, O: 0, TRUNC: 0 };
  const walk = (node) => {
    if (!('children' in node)) return;
    const vis = node.children.filter((c) => c.visible !== false);
    for (const c of vis) {
      visits++; c0.n++;
      if (FR.has(node.type)) {
        if (c.x < -T || c.x + c.width > node.width + T) { c0.H++; issues.push({ root: rid, id: c.id, k: 'H', name: c.name }); }
        if (node.clipsContent && (c.y < -T || c.y + c.height > node.height + T)) {
          if (node.overflowDirection === 'VERTICAL' || node.overflowDirection === 'BOTH') scroll[c.name] = (scroll[c.name] || 0) + 1;
          else { c0.V++; issues.push({ root: rid, id: c.id, k: 'V', name: c.name }); }
        }
      }
      if (c.type === 'TEXT' && (c.textTruncation === 'ENDING' || (c.maxLines && c.maxLines > 0))) { c0.TRUNC++; issues.push({ root: rid, id: c.id, k: 'TRUNC', name: c.name }); }
    }
    const free = vis.filter((c) => OV.has(c.type) && (node.layoutMode === 'NONE' || node.layoutMode === undefined || c.layoutPositioning === 'ABSOLUTE'));
    for (let i = 0; i < free.length; i++) for (let j = i + 1; j < free.length; j++) {
      const a = free[i], b = free[j];
      const ix = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
      const iy = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
      if (ix > 1 && iy > 1) { c0.O++; issues.push({ root: rid, id: a.id + '|' + b.id, k: 'O', name: a.name + ' ∩ ' + b.name }); }
    }
    for (const c of vis) walk(c);
  };
  walk(r);
  perRoot.push(c0);
}
const count = (k) => issues.filter((i) => i.k === k).length;
const groups = {};
for (const i of issues) { const key = i.k + '|' + i.name; groups[key] = (groups[key] || 0) + 1; }
return { roots: ROOTS.length - missing.length, missing, visits, H: count('H'), V: count('V'), O: count('O'), TRUNC: count('TRUNC'), scrollViewportOverflowExcluded: scroll, groups, issues: issues.slice(0, 80), perRoot };
