"""One description, three surfaces.

A map is described once as nodes and edges. From that come a Mermaid block for
an Obsidian note, and a self-contained interactive page that works both inline
in a bb thread and as a file opened from the vault. Charts work the same way:
an SVG file a note can embed, and a page for the thread.

Pages carry no external scripts, set no background, and use fixed pixel
heights, so they render the same offline, in a thread and in a browser.
"""

from __future__ import annotations

import html
import json
import re
import textwrap

NODE_W, NODE_H, GAP_X, GAP_Y, PAD = 168, 46, 64, 18, 16
# Mid-tone colours that stay legible on light and dark backgrounds when an SVG
# is embedded as an image and cannot see the host's theme.
PALETTE = ["#4f8fd8", "#d8873f", "#55a868", "#b86fc6", "#c9a227", "#d65f5f"]


def _layers(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Longest-path layering; an edge that would close a cycle is ignored."""
    ids = [n["id"] for n in nodes]
    outgoing = {i: [e["to"] for e in edges if e["from"] == i and e["to"] in ids] for i in ids}
    state: dict[str, int] = {}
    forward: list[tuple[str, str]] = []

    def visit(node: str) -> None:
        state[node] = 1
        for nxt in outgoing[node]:
            if state.get(nxt) == 1:
                continue  # back edge
            forward.append((node, nxt))
            if nxt not in state:
                visit(nxt)
        state[node] = 2

    for i in ids:
        if i not in state:
            visit(i)
    layer = {i: 0 for i in ids}
    for _ in ids:  # relax until stable; bounded by the number of nodes
        changed = False
        for a, b in forward:
            if layer[b] < layer[a] + 1:
                layer[b], changed = layer[a] + 1, True
        if not changed:
            break
    return layer


def layout(nodes: list[dict], edges: list[dict]) -> tuple[dict[str, tuple[int, int]], int, int]:
    """Left-to-right positions for each node, and the canvas size."""
    layer = _layers(nodes, edges)
    columns: dict[int, list[str]] = {}
    for node in nodes:
        columns.setdefault(layer[node["id"]], []).append(node["id"])
    row: dict[str, float] = {}
    for index in sorted(columns):
        def weight(node_id: str) -> float:
            before = [row[e["from"]] for e in edges if e["to"] == node_id and e["from"] in row]
            return sum(before) / len(before) if before else len(row)
        columns[index].sort(key=weight)
        for position, node_id in enumerate(columns[index]):
            row[node_id] = position
    tallest = max(len(c) for c in columns.values())
    height = PAD * 2 + tallest * NODE_H + (tallest - 1) * GAP_Y
    width = PAD * 2 + len(columns) * NODE_W + (len(columns) - 1) * GAP_X
    positions = {}
    for index, column in columns.items():
        offset = (tallest - len(column)) * (NODE_H + GAP_Y) / 2
        for position, node_id in enumerate(column):
            positions[node_id] = (PAD + index * (NODE_W + GAP_X), int(PAD + offset + position * (NODE_H + GAP_Y)))
    return positions, width, height


def _colour(index: int, themed: bool) -> str:
    fixed = PALETTE[index % len(PALETTE)]
    return f"var(--chart-{index % 6 + 1}, {fixed})" if themed else fixed


def _ink(themed: bool) -> str:
    return "var(--foreground, CanvasText)" if themed else "#8a8f98"


def map_svg(spec: dict, themed: bool = True) -> str:
    nodes, edges = spec["nodes"], spec.get("edges", [])
    positions, width, height = layout(nodes, edges)
    groups = sorted({n.get("group", "") for n in nodes})
    ink = _ink(themed)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
             f'font-family="system-ui, sans-serif" font-size="12">',
             f'<defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
             f'<path d="M0 0L8 4L0 8z" fill="{ink}"/></marker></defs>']
    for edge in edges:
        if edge["from"] not in positions or edge["to"] not in positions:
            continue
        (x1, y1), (x2, y2) = positions[edge["from"]], positions[edge["to"]]
        forward = x2 > x1
        sx, sy = (x1 + NODE_W, y1 + NODE_H / 2) if forward else (x1 + NODE_W / 2, y1 + NODE_H)
        tx, ty = (x2, y2 + NODE_H / 2) if forward else (x2 + NODE_W / 2, y2 + NODE_H)
        bend = (tx - sx) / 2 if forward else 0
        drop = 0 if forward else 34
        path = f"M{sx} {sy} C{sx + bend} {sy + drop}, {tx - bend} {ty + drop}, {tx} {ty}"
        parts.append(f'<path class="edge" data-from="{html.escape(edge["from"])}" data-to="{html.escape(edge["to"])}" '
                     f'd="{path}" fill="none" stroke="{ink}" stroke-opacity=".55" stroke-width="1.3" marker-end="url(#tip)"/>')
        if edge.get("label"):
            parts.append(f'<text x="{(sx + tx) / 2}" y="{(sy + ty) / 2 + drop * .75 - 4}" text-anchor="middle" '
                         f'font-size="10" fill="{ink}" opacity=".8">{html.escape(edge["label"])}</text>')
    for node in nodes:
        x, y = positions[node["id"]]
        colour = _colour(groups.index(node.get("group", "")), themed)
        lines = textwrap.wrap(node["label"], 24)[:2] or [""]
        parts.append(f'<g class="node" data-id="{html.escape(node["id"])}" tabindex="0" style="cursor:pointer">'
                     f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="7" fill="{colour}" fill-opacity=".16" '
                     f'stroke="{colour}" stroke-width="1.4"/>')
        first = y + NODE_H / 2 + 4 - (len(lines) - 1) * 7
        for offset, line in enumerate(lines):
            parts.append(f'<text x="{x + NODE_W / 2}" y="{first + offset * 14}" text-anchor="middle" fill="{ink}">{html.escape(line)}</text>')
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


_PAGE = """<div style="font-family:system-ui,sans-serif;color:var(--foreground,CanvasText);color-scheme:light dark">
<div style="font-weight:600;margin:0 0 6px">__TITLE__</div>
<div style="overflow-x:auto;height:__HEIGHT__px">__SVG__</div>
__EXTRA__
</div>"""

_DETAIL = """<div id="legend" style="font-size:12px;opacity:.8;margin:6px 0">__LEGEND__</div>
<div id="detail" style="font-size:13px;line-height:1.45;height:92px;overflow-y:auto;border-top:1px solid var(--border,#8884);padding-top:6px">Select a box.</div>
<script>
(function(){const info=__DATA__;const detail=document.getElementById('detail');
const esc=s=>String(s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function pick(id){const n=info[id];if(!n)return;
detail.innerHTML='<b>'+esc(n.label)+'</b>'+(n.ref?' <code>'+esc(n.ref)+'</code>':'')+'<br>'+esc(n.detail);
document.querySelectorAll('.edge').forEach(e=>{const on=e.dataset.from===id||e.dataset.to===id;
e.setAttribute('stroke-opacity',on?'1':'.2');e.setAttribute('stroke-width',on?'2.2':'1.3');});}
document.querySelectorAll('.node').forEach(g=>{g.addEventListener('click',()=>pick(g.dataset.id));
g.addEventListener('keydown',e=>{if(e.key==='Enter')pick(g.dataset.id);});});})();
</script>"""


def map_page(spec: dict) -> str:
    """Interactive page: select a box to see what it is and which edges touch it."""
    svg = map_svg(spec, themed=True)
    height = int(re.search(r'height="(\d+)"', svg).group(1))
    groups = sorted({n.get("group", "") for n in spec["nodes"]})
    legend = " &nbsp; ".join(
        f'<span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:{_colour(i, True)}"></span> {html.escape(g)}'
        for i, g in enumerate(groups) if g)
    data = {n["id"]: {"label": n["label"], "detail": n.get("detail", ""), "ref": n.get("ref", "")} for n in spec["nodes"]}
    extra = _DETAIL.replace("__LEGEND__", legend).replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    return (_PAGE.replace("__TITLE__", html.escape(spec.get("title", "Map"))).replace("__HEIGHT__", str(height + 8))
            .replace("__SVG__", svg).replace("__EXTRA__", extra))


def map_mermaid(spec: dict) -> str:
    """The same map as a Mermaid block, which Obsidian renders natively."""
    clean = lambda text: text.replace('"', "'")
    lines = ["```mermaid", "flowchart LR"]
    groups: dict[str, list[dict]] = {}
    for node in spec["nodes"]:
        groups.setdefault(node.get("group", ""), []).append(node)
    for group, members in groups.items():
        if group:
            lines.append(f'  subgraph {re.sub(r"[^A-Za-z0-9]", "_", group)}["{clean(group)}"]')
        for node in members:
            lines.append(f'    {node["id"]}["{clean(node["label"])}"]')
        if group:
            lines.append("  end")
    for edge in spec.get("edges", []):
        label = f'|"{clean(edge["label"])}"|' if edge.get("label") else ""
        lines.append(f'  {edge["from"]} -->{label} {edge["to"]}')
    lines.append("```")
    return "\n".join(lines)


def bars_svg(title: str, labels: list[str], series: dict[str, list[float]], unit: str = "", themed: bool = True) -> str:
    """Grouped horizontal bars: one row per label, one bar per series."""
    names = list(series)
    row_h, bar_h, left, width = 22 * len(names) + 14, 16, 170, 620
    top = 34
    height = top + row_h * len(labels) + 8
    peak = max((v for values in series.values() for v in values if v is not None), default=1) or 1
    scale = (width - left - 70) / peak
    ink = _ink(themed)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
             f'font-family="system-ui, sans-serif" font-size="12">',
             f'<text x="0" y="14" font-weight="600" fill="{ink}">{html.escape(title)}</text>']
    cursor = width
    for index in reversed(range(len(names))):
        label = names[index]
        cursor -= 8 * len(label) + 26
        parts.append(f'<rect x="{cursor}" y="5" width="10" height="10" rx="2" fill="{_colour(index, themed)}"/>'
                     f'<text x="{cursor + 14}" y="14" fill="{ink}">{html.escape(label)}</text>')
    for r, label in enumerate(labels):
        y = top + r * row_h
        parts.append(f'<text x="{left - 8}" y="{y + row_h / 2}" text-anchor="end" fill="{ink}">{html.escape(label)}</text>')
        for s, name in enumerate(names):
            value = series[name][r]
            if value is None:
                continue
            by = y + s * 22
            shown = f"{value:,.0f}" if abs(value) >= 100 else f"{value:g}"
            parts.append(f'<rect x="{left}" y="{by}" width="{max(value * scale, 1):.1f}" height="{bar_h}" rx="3" fill="{_colour(s, themed)}"/>'
                         f'<text x="{left + value * scale + 6:.1f}" y="{by + 12}" fill="{ink}">{shown}{html.escape(unit)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def chart_page(title: str, svg: str, note: str = "") -> str:
    height = int(re.search(r'height="(\d+)"', svg).group(1))
    extra = f'<div style="font-size:12px;opacity:.75;margin-top:4px">{html.escape(note)}</div>' if note else ""
    return (_PAGE.replace("__TITLE__", html.escape(title)).replace("__HEIGHT__", str(height + 8))
            .replace("__SVG__", svg).replace("__EXTRA__", extra))
