# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
frames_to_rep.py - turn frame / stem polylines into an AutoYacht-style REP file
that hull.py can import (Import button in the Hull tab).

Pure Python, no FreeCAD needed. Works from the command line, as a module, or as a
FreeCAD macro (file dialogs).

INPUT (CSV / text, one point per line, grouped by curve name):
    curve, x, y, z [, key]
    * Frames (cross sections): same x on every line of the curve, y/z free.
    * Stems / transom / longitudinal profiles: x varies (y usually 0).
    * Order of points along a curve is free (keel -> deck or reverse), curves in any order.
    * key = 1 marks a feature point (chine, waterline ...). Every curve needs the SAME
      number of key points; they end up at the same pole index in every curve.
    * Separator "," or ";" or tab/blank. With ";" a decimal comma ("1,25") is accepted.
    * Lines starting with "#" and a header line are ignored.
    Example:
        stem_bow, 1.3295, 0, -0.3357
        stem_bow, 0.4450, 0, -0.2172, 1
        stem_bow, 0.0000, 0.1032, 1.4500
        F3, 6.45, 0.0, -0.5698
        F3, 6.45, 1.7685, 0.0, 1
        F3, 6.45, 1.9348, 0.9748

DXF INPUT (same convention as the StowMind hull importer):
    * Frame = 2D polyline (LWPOLYLINE / POLYLINE) with ELEVATION = station x and vertices
      (half breadth, height). 3D polylines (file Z = station) work too. Frames drawn with
      LINE / ARC / SPLINE pieces are joined automatically; bulges are resolved.
    * Stem / profile curves: put them on layers whose name contains "stem", "steven", "bug",
      "heck", "bow", "stern" or "profil" (or pass --stem-layers) and draw them in the profile
      view (vertices = x, height).
    * No elevation: the last number in the layer name is the station x ("F_6450").
    * Full or port-side frames are folded to the starboard half automatically.
    * python frames_to_rep.py ship.dxf --list-layers   shows what is in the file;
      --layers / --skip-layers select layers; --frame-axes / --stem-axes change the axis
      mapping (file axes for ship x, y, z); --chine-angle 30 turns corners into key points.
    * Not read: TEXT, DIMENSION, INSERT/blocks, ELLIPSE, 3D solids (listed in the report).

STEMS (second DXF, --stems steven.dxf):
    * Drawn in the profile view: file X = ship x, file Y = ship z (change with --stem-axes).
    * They are checked against the frames (distance of every frame's centre-line point from the
      stem, and the connection stem end <-> lowest point of the end frame) and reported.
    * --stem-end bow: the bow stem becomes the end curve. The last frame whose centre-line point
      lies on the stem (--stem-tol) is kept; the frames beyond it are dropped and the stem part
      beyond it starts at the first stem vertex at least --stem-gap (default 4 % of the stem length)
      beyond that frame's centre-line point. Too small a gap makes the keel line loop or cross the
      stem foot (invalid midship lid in the watertight check).
    * Both stems are authoritative (--stem-snap, default 200 mm): the keel point of every frame
      inside a stem's x-range is moved in z onto the stem line, so the transom frame's lowest
      point becomes the top of the aft stem. Flat keel (both within 60 mm of the baseline) is skipped.
    * An aft stem is NOT used as a support curve: hull.py orders curves by their mean x, so a stem
      that spans several frame spacings lands between the frames (section area collapses there).
      With a transom stern the transom frame has to stay the end curve anyway.

OUTPUT: REP file, N poles per curve, degree 1/2/3 (poles = control points, as hull.py
expects: 'Kontrollpunkte' is switched on by the importer). Choose the same unit in the
import dialog as in the CSV. Bow = smallest x (AutoYacht convention); use
bow_high_x=True if your bow has the LARGEST x, the REP is written mirrored then.

Method: every polyline is smoothed through its points (centripetal Catmull-Rom, never
across key points), parametrised so that the key points sit at the same parameter in
all curves, and N control points of a clamped uniform B-spline are fitted by least
squares (end points exact). Degree 1 reproduces the resampled points exactly.

The REP layout is derived from hull.py's parse_autoyacht() only (no original file
at hand): header lines 2, 3, 5-8 are filler, which hull.py ignores.
"""
import math
import os
import sys


# ------------------------------------------------------------------ input
def _num(s):
    return float(s.strip().replace(",", "."))


def load_csv(path):
    """Returns {name: {"pts": [(x,y,z)], "keys": [index, ...]}} in file order."""
    curves = {}
    with open(path, encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if ";" in line:
                parts = [p for p in line.split(";")]
            elif "," in line:
                parts = line.split(",")
            else:
                parts = line.split()
            parts = [p.strip() for p in parts]
            if len(parts) < 4:
                continue
            try:
                x, y, z = _num(parts[1]), _num(parts[2]), _num(parts[3])
            except ValueError:
                continue                                   # header line
            key = len(parts) > 4 and parts[4] not in ("", "0")
            c = curves.setdefault(parts[0], {"pts": [], "keys": []})
            if key:
                c["keys"].append(len(c["pts"]))
            c["pts"].append((x, y, z))
    if len(curves) < 3:
        raise ValueError("At least 3 curves (e.g. bow stem, one frame, stern) are required.")
    for name, c in curves.items():
        if len(c["pts"]) < 2:
            raise ValueError("Curve '%s' has fewer than 2 points." % name)
    return curves


# ------------------------------------------------------------------ DXF input
# Convention (same as the StowMind hull importer):
#   * Frame (cross section) = polyline whose ELEVATION (code 38 / 30) is the station x;
#     vertices are (half breadth, height).  3D polylines, LINE / ARC / SPLINE chains work too.
#   * Stem / profile curves are recognised by their LAYER NAME (contains "stem", "steven",
#     "bug", "heck", "bow", "stern", "profil") and are drawn in the profile view:
#     vertices = (x, height), y = 0 (or the file Z value).
#   * Station without elevation: the last number in the layer name is used as x ("F_6450").
# Everything else (title block, grid, waterlines ...) is reported and skipped; use
# layers / skip_layers (or the layer list) to select what belongs to the hull.
import re

_STEM_WORDS = ("stem", "steven", "bug", "heck", "bow", "stern", "profil")


def _f(v):
    return float(v.replace(",", "."))


def _read_entities(path):
    with open(path, encoding="latin-1", errors="replace") as fh:
        text = fh.read()
    if text.startswith("AutoCAD Binary DXF"):
        raise ValueError("Binary DXF is not supported - save as ASCII DXF (e.g. R12 / 2000).")
    lines = [l.strip() for l in text.splitlines()]
    pairs = []
    i = 0
    while i + 1 < len(lines):
        try:
            pairs.append((int(lines[i]), lines[i + 1]))
            i += 2
        except ValueError:
            i += 1
    ents, inside, cur = [], False, None
    for k, (c, v) in enumerate(pairs):
        if c == 0 and v == "SECTION" and k + 1 < len(pairs) and pairs[k + 1] == (2, "ENTITIES"):
            inside, cur = True, None
            continue
        if c == 0 and v == "ENDSEC":
            inside, cur = False, None
            continue
        if inside:
            if c == 0:
                cur = [v.upper(), []]
                ents.append(cur)
            elif cur is not None:
                cur[1].append((c, v))
    if not ents:                                        # DXF without SECTION structure
        for c, v in pairs:
            if c == 0:
                cur = [v.upper(), []]
                ents.append(cur)
            elif cur is not None:
                cur[1].append((c, v))
    return ents


def _arc_from_bulge(p0, p1, b):
    th = 4.0 * math.atan(b)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    c = math.hypot(dx, dy)
    if c == 0:
        return []
    d = (c / 2.0) * (1.0 - b * b) / (2.0 * b)
    cx = (p0[0] + p1[0]) / 2.0 - dy / c * d
    cy = (p0[1] + p1[1]) / 2.0 + dx / c * d
    r = math.hypot(p0[0] - cx, p0[1] - cy)
    a0 = math.atan2(p0[1] - cy, p0[0] - cx)
    steps = max(2, int(abs(th) / math.radians(8.0)))
    return [(cx + r * math.cos(a0 + th * k / steps), cy + r * math.sin(a0 + th * k / steps))
            for k in range(1, steps)]


def _with_bulges(vs, closed):
    """vs = [(x, y, z, bulge)] -> [(x, y, z)] with arc segments sampled."""
    out, m = [], len(vs)
    for i in range(m):
        x0, y0, z0, b = vs[i]
        out.append((x0, y0, z0))
        if b and (i < m - 1 or closed):
            x1, y1 = vs[(i + 1) % m][:2]
            out += [(x, y, z0) for x, y in _arc_from_bulge((x0, y0), (x1, y1), b)]
    return out


def _lwpolyline(data):
    layer, elev, flags, vs = "0", 0.0, 0, []
    for c, v in data:
        if c == 8:
            layer = v
        elif c == 38:
            elev = _f(v)
        elif c == 70:
            flags = int(_f(v))
        elif c == 10:
            vs.append([_f(v), 0.0, 0.0, 0.0])
        elif c == 20 and vs:
            vs[-1][1] = _f(v)
        elif c == 42 and vs:
            vs[-1][3] = _f(v)
    vs = [(x, y, elev, b) for x, y, _z, b in vs]
    return layer, _with_bulges(vs, bool(flags & 1)), bool(flags & 1)


def _polyline(header, vdata):
    layer, elev, flags = "0", 0.0, 0
    for c, v in header:
        if c == 8:
            layer = v
        elif c == 30:
            elev = _f(v)
        elif c == 70:
            flags = int(_f(v))
    if flags & (16 | 64):
        return layer, [], False                         # mesh / polyface
    vs = []
    for vd in vdata:
        x = y = z = None
        b, vf = 0.0, 0
        for c, v in vd:
            if c == 10:
                x = _f(v)
            elif c == 20:
                y = _f(v)
            elif c == 30:
                z = _f(v)
            elif c == 42:
                b = _f(v)
            elif c == 70:
                vf = int(_f(v))
        if x is None or y is None or vf & 16:          # 16 = spline frame control point
            continue
        vs.append((x, y, elev if z is None else z, 0.0 if flags & 8 else b))
    return layer, _with_bulges(vs, bool(flags & 1)), bool(flags & 1)


def _line(data):
    layer, a, b = "0", [0.0] * 3, [0.0] * 3
    for c, v in data:
        if c == 8:
            layer = v
        elif c in (10, 20, 30):
            a[(c - 10) // 10] = _f(v)
        elif c in (11, 21, 31):
            b[(c - 11) // 10] = _f(v)
    return layer, [tuple(a), tuple(b)], False


def _arc(data):
    layer, ctr, r, a0, a1 = "0", [0.0] * 3, 0.0, 0.0, 360.0
    for c, v in data:
        if c == 8:
            layer = v
        elif c in (10, 20, 30):
            ctr[(c - 10) // 10] = _f(v)
        elif c == 40:
            r = _f(v)
        elif c == 50:
            a0 = _f(v)
        elif c == 51:
            a1 = _f(v)
    if r <= 0:
        return layer, [], False
    if a1 <= a0:
        a1 += 360.0
    steps = max(2, int((a1 - a0) / 8.0))
    pts = [(ctr[0] + r * math.cos(math.radians(a0 + (a1 - a0) * k / steps)),
            ctr[1] + r * math.sin(math.radians(a0 + (a1 - a0) * k / steps)), ctr[2])
           for k in range(steps + 1)]
    return layer, pts, False


def _spline(data):
    layer, deg, knots, ctrl, fit = "0", 3, [], [], []
    for c, v in data:
        if c == 8:
            layer = v
        elif c == 71:
            deg = int(_f(v))
        elif c == 40:
            knots.append(_f(v))
        elif c == 10:
            ctrl.append([_f(v), 0.0, 0.0])
        elif c in (20, 30) and ctrl:
            ctrl[-1][(c - 10) // 10] = _f(v)
        elif c == 11:
            fit.append([_f(v), 0.0, 0.0])
        elif c in (21, 31) and fit:
            fit[-1][(c - 11) // 10] = _f(v)
    if len(fit) >= 2:
        return layer, [tuple(p) for p in fit], False    # fit points lie ON the curve
    if len(ctrl) > deg and len(knots) == len(ctrl) + deg + 1:
        lo, hi = knots[deg], knots[-deg - 1]
        pts = []
        for k in range(max(24, 6 * len(ctrl)) + 1):
            t = lo + (hi - lo) * k / float(max(24, 6 * len(ctrl)))
            if t >= hi:
                row = [0.0] * (len(ctrl) - 1) + [1.0]
            else:
                row = [_basis(i, deg, knots, t) for i in range(len(ctrl))]
            pts.append(tuple(sum(row[i] * ctrl[i][c] for i in range(len(ctrl))) for c in range(3)))
        return layer, pts, False
    return layer, [tuple(p) for p in ctrl], False       # fallback: control polygon


def _dxf_pieces(path):
    """-> (pieces [{layer, pts, closed}], skipped {entity type: count}, layer_stats)"""
    ents = _read_entities(path)
    pieces, skipped, stats = [], {}, {}
    i = 0
    while i < len(ents):
        kind, data = ents[i]
        res = None
        if kind == "LWPOLYLINE":
            res = _lwpolyline(data)
        elif kind == "POLYLINE":
            vdata = []
            j = i + 1
            while j < len(ents) and ents[j][0] == "VERTEX":
                vdata.append(ents[j][1])
                j += 1
            res = _polyline(data, vdata)
            i = j - 1
            if i + 1 < len(ents) and ents[i + 1][0] == "SEQEND":
                i += 1
        elif kind == "LINE":
            res = _line(data)
        elif kind == "ARC":
            res = _arc(data)
        elif kind == "SPLINE":
            res = _spline(data)
        elif kind not in ("VERTEX", "SEQEND"):
            skipped[kind] = skipped.get(kind, 0) + 1
        if res is not None:
            layer, pts, closed = res
            st = stats.setdefault(layer, {})
            st[kind] = st.get(kind, 0) + 1
            if len(pts) >= 2:
                pieces.append({"layer": layer, "pts": pts, "closed": closed})
        i += 1
    return pieces, skipped, stats


def list_layers(path):
    """Text lines: layer name and entity counts - to choose layers / skip_layers."""
    _p, skipped, stats = _dxf_pieces(path)
    out = ["%-24s %s" % (ly, ", ".join("%s x%d" % kv for kv in sorted(st.items())))
           for ly, st in sorted(stats.items())]
    if skipped:
        out.append("not read: " + ", ".join("%s x%d" % kv for kv in sorted(skipped.items())))
    return out


def _chain(pieces, tol):
    """Join open pieces of the same layer whose end points meet (LINE/ARC chains)."""
    keep = [p for p in pieces if p["closed"]]
    todo = [dict(p) for p in pieces if not p["closed"]]
    out = []
    while todo:
        cur = todo.pop(0)
        pts = list(cur["pts"])
        grown = True
        while grown:
            grown = False
            for q in todo:
                if q["layer"] != cur["layer"]:
                    continue
                a, b = q["pts"][0], q["pts"][-1]
                if _dist(pts[-1], a) <= tol:
                    pts += q["pts"][1:]
                elif _dist(pts[-1], b) <= tol:
                    pts += q["pts"][::-1][1:]
                elif _dist(pts[0], b) <= tol:
                    pts = q["pts"][:-1] + pts
                elif _dist(pts[0], a) <= tol:
                    pts = q["pts"][::-1][:-1] + pts
                else:
                    continue
                todo.remove(q)
                grown = True
                break
        cur["pts"] = pts
        out.append(cur)
    return out + keep


def _fold_half(pts, tol):
    """Full (both sides) or port-side frame -> starboard half with y >= 0."""
    ys = [p[1] for p in pts]
    if min(ys) >= -tol:
        return pts
    if max(ys) <= tol:
        return [(x, -y, z) for x, y, z in pts]
    runs, cur, prev = [], [], None
    for p in pts:
        if prev is not None and (prev[1] >= 0) != (p[1] >= 0):
            t = prev[1] / (prev[1] - p[1])
            q = (prev[0] + (p[0] - prev[0]) * t, 0.0, prev[2] + (p[2] - prev[2]) * t)
            if prev[1] >= 0:
                cur.append(q)
                runs.append(cur)
                cur = []
            else:
                cur = [q]
        if p[1] >= 0:
            cur.append(p)
        prev = p
    if cur:
        runs.append(cur)
    best = max(runs, key=lambda r: _arclen(r)[-1] if len(r) > 1 else 0.0)
    out = [best[0]]
    for p in best[1:]:
        if _dist(p, out[-1]) > 1e-9:
            out.append(p)
    return out


def _corner_keys(pts, angle):
    keys = []
    for i in range(1, len(pts) - 1):
        a = [pts[i][c] - pts[i - 1][c] for c in range(3)]
        b = [pts[i + 1][c] - pts[i][c] for c in range(3)]
        na, nb = math.sqrt(sum(v * v for v in a)), math.sqrt(sum(v * v for v in b))
        if na < 1e-12 or nb < 1e-12:
            continue
        cosv = max(-1.0, min(1.0, sum(a[c] * b[c] for c in range(3)) / (na * nb)))
        if math.degrees(math.acos(cosv)) > angle:
            keys.append(i)
    return keys


def load_dxf(path, stem_words=_STEM_WORDS, frame_axes="ZXY", stem_axes="XZY",
             layers=None, skip_layers=None, chine_angle=None, tol=None):
    """DXF -> {name: {"pts": [(x,y,z)], "keys": [...]}} in ship coordinates (x length,
    y half breadth, z height). frame_axes / stem_axes give the FILE axis for ship x, y, z
    (default frames: file Z = station, X = breadth, Y = height; stems: X = length, Y = height).
    layers / skip_layers: lists of case-insensitive layer-name fragments."""
    pieces, skipped, _stats = _dxf_pieces(path)
    info = []

    def wanted(layer):
        low = layer.lower()
        if layers and not any(w.lower() in low for w in layers):
            return False
        if skip_layers and any(w.lower() in low for w in skip_layers):
            return False
        return True

    pieces = [p for p in pieces if wanted(p["layer"])]
    if not pieces:
        raise ValueError("No usable polylines found in the DXF (layer filter?).")
    allp = [q for p in pieces for q in p["pts"]]
    diag = math.sqrt(sum((max(q[c] for q in allp) - min(q[c] for q in allp)) ** 2 for c in range(3)))
    tol = tol if tol is not None else max(diag * 1e-4, 1e-9)
    pieces = _chain(pieces, tol)

    idx = {"X": 0, "Y": 1, "Z": 2}
    curves, dropped, counter = {}, {}, {}
    q_by_x = {}
    for p in pieces:
        if p["closed"]:
            dropped[p["layer"]] = dropped.get(p["layer"], 0) + 1
            continue
        low = p["layer"].lower()
        stem = any(w.lower() in low for w in stem_words)
        axes = stem_axes if stem else frame_axes
        pts = [tuple(q[idx[a]] for a in axes) for q in p["pts"]]
        if stem:
            nm = p["layer"]
            counter[nm] = counter.get(nm, 0) + 1
            if counter[nm] > 1:
                nm += "_%d" % counter[nm]
            curves[nm] = {"pts": pts, "keys": []}
            continue
        xs = [q[0] for q in pts]
        if max(xs) - min(xs) > tol * 10 + 0.002 * max(abs(v) for v in xs):
            dropped[p["layer"]] = dropped.get(p["layer"], 0) + 1       # not a frame, not a stem
            continue
        x = sum(xs) / len(xs)
        if abs(x) < tol:                                               # no elevation: layer number
            m = re.findall(r"-?\d+(?:[.,]\d+)?", p["layer"])
            if m:
                x = _f(m[-1])
            else:
                dropped[p["layer"]] = dropped.get(p["layer"], 0) + 1
                continue
        q_by_x.setdefault((p["layer"], round(x / max(tol, 1e-9))), []).append(
            (x, [(x, q[1], q[2]) for q in pts]))
    for (layer, _k), group in q_by_x.items():
        x = group[0][0]
        group.sort(key=lambda g: sum(q[2] for q in g[1]) / len(g[1]))      # keel part first
        pts = []
        for _x, g in group:
            pts += g
        if len(group) > 1:
            info.append("x=%.3f (%s): %d pieces concatenated by height (gap?)" % (x, layer, len(group)))
        pts = _fold_half(pts, tol)
        nm = "%s_%g" % (layer, round(x, 3))
        curves[nm] = {"pts": pts, "keys": []}
    if dropped:
        info.append("skipped (closed / no station / not a frame): " +
                    ", ".join("%s x%d" % kv for kv in sorted(dropped.items())))
    if skipped:
        info.append("entity types not read: " + ", ".join("%s x%d" % kv for kv in sorted(skipped.items())))
    if chine_angle:
        for c in curves.values():
            c["pts"] = list(c["pts"])
            c["keys"] = _corner_keys(c["pts"], chine_angle)
    mx = max(abs(q[c]) for cv in curves.values() for q in cv["pts"] for c in range(3))
    info.append("coordinates up to %.1f -> unit probably %s (choose it in the hull.py import dialog)"
                % (mx, "mm" if mx > 500 else "m"))
    load_curves.info = info
    if len(curves) < 3:
        raise ValueError("Only %d curve(s) recognised (need >= 3). Layers: %s\n%s" % (
            len(curves), ", ".join(sorted({p['layer'] for p in pieces})), "\n".join(info)))
    return curves


def load_curves(path, **dxf_opts):
    """CSV or DXF (by extension). Notes about a DXF read are left in load_curves.info."""
    load_curves.info = []
    if os.path.splitext(path)[1].lower() == ".dxf":
        return load_dxf(path, **dxf_opts)
    return load_csv(path)



# ------------------------------------------------------------------ stems (second DXF)
def load_stems(path, stem_axes="XZY", layers=None, tol=None):
    """Stem / profile polylines from a DXF drawn in the profile view (default: file X = ship x,
    file Y = ship z, file Z = ship y). Returns {layer: [(x, y, z), ...]}."""
    pieces, _skipped, _stats = _dxf_pieces(path)
    pieces = [p for p in pieces if not layers or any(w.lower() in p["layer"].lower() for w in layers)]
    if not pieces:
        raise ValueError("No polylines found in the stem DXF.")
    allp = [q for p in pieces for q in p["pts"]]
    diag = math.sqrt(sum((max(q[c] for q in allp) - min(q[c] for q in allp)) ** 2 for c in range(3)))
    pieces = _chain(pieces, tol if tol is not None else max(diag * 1e-4, 1e-9))
    idx = {"X": 0, "Y": 1, "Z": 2}
    out = {}
    for p in pieces:
        if p["closed"]:
            continue
        nm, k = p["layer"], 1
        while nm in out:
            k += 1
            nm = "%s_%d" % (p["layer"], k)
        out[nm] = [tuple(q[idx[a]] for a in stem_axes) for q in p["pts"]]
    return out


def _project_xz(pt, poly):
    """Nearest point of the polyline (x-z plane). Returns (dist, segment index, point)."""
    best = (1e30, 0, poly[0])
    for i, (a, b) in enumerate(zip(poly[:-1], poly[1:])):
        ab = (b[0] - a[0], b[2] - a[2])
        L2 = ab[0] ** 2 + ab[1] ** 2
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pt[0] - a[0]) * ab[0] + (pt[2] - a[2]) * ab[1]) / L2))
        q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
        d = math.hypot(pt[0] - q[0], pt[2] - q[2])
        if d < best[0]:
            best = (d, i, q)
    return best


def _stem_z_at(poly, x):
    """All z values where the stem polyline crosses the vertical line at station x."""
    zs = []
    for a, b in zip(poly[:-1], poly[1:]):
        if (a[0] - x) * (b[0] - x) <= 0 and a[0] != b[0]:
            t = (x - a[0]) / (b[0] - a[0])
            zs.append(a[2] + (b[2] - a[2]) * t)
    return zs


def _snap_keels_to_stems(curves, stems, snap_tol, flat_z=60.0):
    """Stem is authoritative: the keel (lowest) point of every frame inside a stem's x-range is
    moved in z onto the stem polyline (branch nearest to the frame's own keel point, at most
    snap_tol away). Flat keel (frame and stem both within flat_z of the baseline) is left alone,
    there the offset is only a drawing offset. Returns info lines."""
    info, moved = [], []
    for sn, poly in stems.items():
        xlo, xhi = min(p[0] for p in poly), max(p[0] for p in poly)
        for nm, c in curves.items():
            pts = c["pts"]
            xs = [p[0] for p in pts]
            if max(xs) - min(xs) > 0.002 * max(1.0, max(abs(v) for v in xs)):
                continue                                    # not a frame
            x = sum(xs) / len(xs)
            if not (xlo - 1e-6 <= x <= xhi + 1e-6):
                continue
            i0 = 0 if pts[0][2] <= pts[-1][2] else len(pts) - 1
            z0 = pts[i0][2]
            cand = _stem_z_at(poly, x)
            if not cand:
                continue
            zs = min(cand, key=lambda z: abs(z - z0))
            if abs(zs - z0) > snap_tol or abs(zs - z0) < 1e-9:
                continue
            if abs(z0) <= flat_z and abs(zs) <= flat_z:
                continue
            p = list(pts)
            p[i0] = (p[i0][0], p[i0][1], zs)
            c["pts"] = p
            moved.append((x, zs - z0))
    if moved:
        moved.sort()
        info.append("stems authoritative: keel point moved onto the stem line on %d frames "
                    "(largest move %.0f mm at x=%.0f)" % (len(moved), max(abs(d) for _x, d in moved),
                                                         max(moved, key=lambda m: abs(m[1]))[0]))
    return info


def apply_stems(curves, stems, bow_high_x=False, stem_end=None, tol=50.0, snap_tol=200.0, gap=None):
    """Check the stems against the frames and (stem_end="bow") use the bow stem as the end curve.

    hull.py orders support curves by their MEAN x. A stem that spans several frame spacings can
    therefore only be an end curve if all frames lie on one side of it. For the bow this works:
    the last frame that still lies on the stem (centre-line point within tol) is kept, the frames
    beyond it are replaced by the part of the stem beyond that frame (first stem vertex at least
    4 % of the stem length beyond the frame's centre-line point). At a transom stern the stem must NOT be an end curve (it
    would drop the transom width), it only gets checked here.
    Returns (curves, info lines)."""
    info = []
    curves = {nm: dict(c) for nm, c in curves.items()}
    if snap_tol:
        info += _snap_keels_to_stems(curves, stems, snap_tol)
    prep = {nm: _prepare(c, bow_high_x) for nm, c in curves.items()}
    fr = []                                            # (x, keel point, name)
    for nm, (pts, _k) in prep.items():
        xs = [p[0] for p in pts]
        if max(xs) - min(xs) <= 0.002 * max(1.0, max(abs(v) for v in xs)):
            fr.append((sum(xs) / len(xs), pts[0], nm))
    fr.sort()
    xmid = 0.5 * (fr[0][0] + fr[-1][0])
    stem_x = {nm: sum(p[0] for p in pts) / len(pts) for nm, pts in stems.items()}
    ends = {}
    for nm, mx in stem_x.items():
        high = mx > xmid
        ends[nm] = "bow" if high == bool(bow_high_x) else "aft"
    for nm, pts in stems.items():
        pts_sorted = sorted(pts, key=lambda p: p[2])
        info.append("stem '%s' (%s): %d points, x %.0f .. %.0f, z %.0f .. %.0f" % (
            nm, ends[nm], len(pts), min(p[0] for p in pts), max(p[0] for p in pts),
            pts_sorted[0][2], pts_sorted[-1][2]))
        xlo, xhi = min(p[0] for p in pts), max(p[0] for p in pts)
        worst = (0.0, None)
        for x, kp, fnm in fr:
            if xlo <= x <= xhi:
                d = _project_xz(kp, pts)[0]
                if d > worst[0]:
                    worst = (d, x)
        if worst[1] is not None:
            info.append("   frame centre-line points vs stem inside its x-range: worst %.0f mm at x=%.0f" % worst)
        # connection frame <-> stem end (nearest stem end point to a frame keel point)
        cand = [(math.hypot(kp[0] - e[0], kp[2] - e[2]), x, kp, e)
                for x, kp, _n in fr for e in (pts_sorted[0], pts_sorted[-1])]
        d, x, kp, e = min(cand, key=lambda c: c[0])
        info.append("   stem end (%.1f, %.1f) <-> lowest point of frame x=%.0f (%.1f, %.1f): dx=%.1f dz=%.1f mm" % (
            e[0], e[2], x, kp[0], kp[2], e[0] - kp[0], e[2] - kp[2]))
        if ends[nm] == "aft":
            info.append("   aft stem is not used as a support curve (it would drop the transom width); "
                        "the transom frame stays the end curve")
    if stem_end in ("bow", "both"):
        bow = [nm for nm, e in ends.items() if e == "bow"]
        if not bow:
            raise ValueError("No bow stem found (stem x ranges: %s)" % stem_x)
        sp = sorted(stems[bow[0]], key=lambda p: p[2])             # keel -> top
        sgn = 1.0 if bow_high_x else -1.0
        inner_to_outer = sorted(fr, key=lambda f: sgn * f[0])
        xlo, xhi = min(p[0] for p in sp), max(p[0] for p in sp)
        last = None
        for x, kp, nm in inner_to_outer:
            if xlo <= x <= xhi:
                if _project_xz(kp, sp)[0] <= tol:
                    last = (x, kp, nm)
                else:
                    break
        if last is None:
            raise ValueError("No frame lies on the bow stem within %.0f mm (--stem-tol)" % tol)
        d, i, q = _project_xz(last[1], sp)
        # The stem must NOT start on the frame's centre-line point: both curves would then share
        # pole 0, the keel line between them has zero length and the cubic spline makes a loop
        # there (invalid midship lid). Start at the first stem vertex at least `gap` beyond it.
        gap = gap if gap is not None else max(0.04 * _arclen(sp)[-1], tol)
        tail = [p for p in sp[i + 1:] if math.hypot(p[0] - last[1][0], p[2] - last[1][2]) >= gap]
        if len(tail) < 2:
            raise ValueError("Bow stem part beyond the last frame has fewer than 2 points")
        tail = [(p[0], 0.0, p[2]) for p in tail]
        dropped = [nm for x, _kp, nm in fr if sgn * x > sgn * last[0] + 1e-6]
        curves = {k: v for k, v in curves.items() if k not in dropped}
        curves["stem_bow"] = {"pts": tail, "keys": []}
        mx = sum(p[0] for p in tail) / len(tail)
        if sgn * mx <= sgn * last[0]:
            raise ValueError("Stem tail mean x does not lie beyond the last frame")
        info.append("bow stem used as end curve: starts %.0f mm beyond the centre-line point of frame x=%.0f, "
                    "%d points; frames beyond it dropped: %s" % (
                        math.hypot(tail[0][0] - last[1][0], tail[0][2] - last[1][2]), last[0], len(tail),
                        ", ".join(dropped) or "none"))
    return curves, info


# ------------------------------------------------------------------ geometry helpers
def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _catmull(p0, p1, p2, p3, t):
    """Centripetal Catmull-Rom (Barry-Goldman), t in 0..1 between p1 and p2."""
    def knot(ti, a, b):
        return ti + max(_dist(a, b), 1e-12) ** 0.5
    t0 = 0.0
    t1 = knot(t0, p0, p1)
    t2 = knot(t1, p1, p2)
    t3 = knot(t2, p2, p3)
    tt = t1 + (t2 - t1) * t

    def mix(a, b, ta, tb):
        w = (tt - ta) / (tb - ta)
        return _lerp(a, b, w)
    a1 = mix(p0, p1, t0, t1)
    a2 = mix(p1, p2, t1, t2)
    a3 = mix(p2, p3, t2, t3)
    b1 = mix(a1, a2, t0, t2)
    b2 = mix(a2, a3, t1, t3)
    return mix(b1, b2, t1, t2)


def _smooth_segment(P, sub):
    """Dense polyline through the points P (one segment between key points)."""
    if len(P) == 2:
        return [_lerp(P[0], P[1], k / float(sub)) for k in range(sub)] + [P[1]]
    ext = [tuple(2 * P[0][i] - P[1][i] for i in range(3))] + list(P) + \
          [tuple(2 * P[-1][i] - P[-2][i] for i in range(3))]
    out = []
    for i in range(len(P) - 1):
        for k in range(sub):
            out.append(_catmull(ext[i], ext[i + 1], ext[i + 2], ext[i + 3], k / float(sub)))
    out.append(P[-1])
    return out


def _seg_dist(q, a, b):
    ab = [b[i] - a[i] for i in range(3)]
    L2 = sum(v * v for v in ab)
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, sum((q[i] - a[i]) * ab[i] for i in range(3)) / L2))
    return math.sqrt(sum((q[i] - a[i] - t * ab[i]) ** 2 for i in range(3)))


def _bend_fraction(P, s):
    """0..1 cumulative share of the turning angle along the dense polyline P (arc length s),
    with the turning spread over +-6 % of the length so that a sharp corner does not leave
    whole knot spans without data."""
    m = len(P)
    d = [0.0] * m
    for i in range(1, m - 1):
        a = [P[i][c] - P[i - 1][c] for c in range(3)]
        b = [P[i + 1][c] - P[i][c] for c in range(3)]
        na, nb = math.sqrt(sum(v * v for v in a)), math.sqrt(sum(v * v for v in b))
        if na > 1e-12 and nb > 1e-12:
            d[i] = math.acos(max(-1.0, min(1.0, sum(a[c] * b[c] for c in range(3)) / (na * nb))))
    tot = sum(d)
    L = s[-1]
    if tot < 1e-6 or L <= 0:
        return [si / L if L > 0 else 0.0 for si in s]
    h = 0.06 * L
    js = [j for j in range(m) if d[j] > 0]
    rho = [sum(d[j] * max(0.0, 1.0 - abs(si - s[j]) / h) for j in js) for si in s]
    cum = [0.0]
    for i in range(1, m):
        cum.append(cum[-1] + 0.5 * (rho[i] + rho[i - 1]) * (s[i] - s[i - 1]))
    return [c / cum[-1] if cum[-1] > 0 else si / L for c, si in zip(cum, s)]


def _arclen(P):
    s = [0.0]
    for a, b in zip(P[:-1], P[1:]):
        s.append(s[-1] + _dist(a, b))
    return s


# ------------------------------------------------------------------ B-spline fit
def _knots(n, d):
    return [0.0] * (d + 1) + [float(k) for k in range(1, n - d)] + [float(n - d)] * (d + 1)


def _basis(i, p, K, t):
    if p == 0:
        if K[i] <= t < K[i + 1]:
            return 1.0
        return 0.0
    r = 0.0
    d1, d2 = K[i + p] - K[i], K[i + p + 1] - K[i + 1]
    if d1 > 0:
        r += (t - K[i]) / d1 * _basis(i, p - 1, K, t)
    if d2 > 0:
        r += (K[i + p + 1] - t) / d2 * _basis(i + 1, p - 1, K, t)
    return r


def _basis_row(n, d, K, t):
    if t >= K[-1]:
        return [0.0] * (n - 1) + [1.0]
    return [_basis(i, d, K, t) for i in range(n)]


def _solve(A, B):
    """Gauss elimination, A (m x m), B (m x c)."""
    m = len(A)
    M = [A[i][:] + B[i][:] for i in range(m)]
    for c in range(m):
        piv = max(range(c, m), key=lambda r: abs(M[r][c]))
        if abs(M[piv][c]) < 1e-14:
            raise ValueError("Fit is singular - too few distinct points for N poles.")
        M[c], M[piv] = M[piv], M[c]
        for r in range(c + 1, m):
            w = M[r][c] / M[c][c]
            if w:
                for k in range(c, len(M[r])):
                    M[r][k] -= w * M[c][k]
    X = [None] * m
    for r in range(m - 1, -1, -1):
        row = M[r][m:]
        for k in range(r + 1, m):
            row = [row[j] - M[r][k] * X[k][j] for j in range(len(row))]
        X[r] = [v / M[r][r] for v in row]
    return X


def fit_poles(dense, params, n, d):
    """Least squares: n poles (3D), first/last point exact. params in 0..1."""
    K = _knots(n, d)
    rows = [_basis_row(n, d, K, t * K[-1]) for t in params]
    P0, P1 = dense[0], dense[-1]
    if n == 2:
        return [P0, P1], K, rows
    A = [[0.0] * (n - 2) for _ in range(n - 2)]
    B = [[0.0] * 3 for _ in range(n - 2)]
    for row, p in zip(rows[1:-1], dense[1:-1]):
        rhs = [p[c] - row[0] * P0[c] - row[-1] * P1[c] for c in range(3)]
        mid = row[1:-1]
        for i in range(n - 2):
            if mid[i] == 0.0:
                continue
            for j in range(n - 2):
                A[i][j] += mid[i] * mid[j]
            for c in range(3):
                B[i][c] += mid[i] * rhs[c]
    X = _solve(A, B)
    return [P0] + [tuple(x) for x in X] + [P1], K, rows


def _eval(poles, K, d, t):
    n = len(poles)
    row = _basis_row(n, d, K, t * K[-1])
    return tuple(sum(row[i] * poles[i][c] for i in range(n)) for c in range(3))


def _correct_params(dense, params, poles, K, n, d, counts, section, xs, iters=4):
    """Parameter correction (Hoschek): move every data parameter to the nearest point of the
    current curve, then refit. Key-point parameters stay pinned, and a parameter never leaves
    its key segment, so pole index k keeps meaning the same feature in all curves."""
    kp = [0.0]
    for c in counts:
        kp.append(kp[-1] + c / float(n - 1))
    kp[-1] = 1.0
    grid = [i / 600.0 for i in range(601)]
    for _ in range(iters):
        table = [_eval(poles, K, d, t) for t in grid]
        newp = []
        for p, t0 in zip(dense, params):
            if any(abs(t0 - k) < 1e-12 for k in kp):
                newp.append(t0)
                continue
            i = max(j for j in range(len(kp) - 1) if kp[j] <= t0 + 1e-12)
            lo, hi = kp[i], kp[i + 1]
            best_t, best_d = t0, 1e30
            for t, q in zip(grid, table):
                if lo <= t <= hi:
                    dd = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2
                    if dd < best_d:
                        best_d, best_t = dd, t
            newp.append(best_t)
        for j in range(1, len(newp)):                      # keep monotonic
            if newp[j] < newp[j - 1]:
                newp[j] = newp[j - 1]
        poles, K, _rows = fit_poles(dense, newp, n, d)
        params = newp
    return poles, K



# ------------------------------------------------------------------ per-curve processing
def _prepare(c, bow_flip_x, keel_snap=0.01):
    scale = max(abs(v) for p in c["pts"] for v in p) or 1.0
    pts, keys, remap = [], list(c["keys"]), {}
    for i, p in enumerate(c["pts"]):                   # drop consecutive duplicate points
        if pts and _dist(pts[-1], p) <= 1e-7 * scale:
            remap[i] = len(pts) - 1
            continue
        remap[i] = len(pts)
        pts.append(p)
    keys = sorted({remap[k] for k in keys if 0 < remap[k] < len(pts) - 1})
    if pts[0][2] > pts[-1][2]:                         # uniformly keel -> deck
        pts.reverse()
        keys = [len(pts) - 1 - k for k in keys][::-1]
    xs = [p[0] for p in pts]
    is_frame = (max(xs) - min(xs)) <= 0.002 * max(1.0, max(abs(v) for v in xs))
    if keel_snap and is_frame and pts[0][1] != 0.0:    # keel point must lie ON the centre line,
        ymax = max(abs(p[1]) for p in pts) or 1.0      # otherwise port/starboard halves leave a gap
        if abs(pts[0][1]) <= keel_snap * ymax:
            pts[0] = (pts[0][0], 0.0, pts[0][2])
        else:
            pts.insert(0, (pts[0][0], 0.0, pts[0][2]))
            keys = [k + 1 for k in keys]
    return pts, keys


def _segments(pts, keys):
    cuts = sorted(set([0, len(pts) - 1] + keys))
    return [pts[a:b + 1] for a, b in zip(cuts[:-1], cuts[1:])]


def _dense_with_params(segs, counts, n, curv=0.5):
    """Dense smooth polyline + parameter 0..1 (key points at cum/(n-1))."""
    dense, params = [], []
    cum = 0
    for seg, cnt in zip(segs, counts):
        sub = max(12, int(math.ceil(8.0 * n / max(1, len(seg) - 1) / max(1, len(segs)))))
        sm = _smooth_segment(seg, sub)
        s = _arclen(sm)
        FT = _bend_fraction(sm, s)
        for p, si, ft in zip(sm, s, FT):
            fa = si / s[-1] if s[-1] > 0 else 0.0
            frac = (1.0 - curv) * fa + curv * ft       # poles gather where the curve bends
            dense.append(p)
            params.append((cum + frac * cnt) / float(n - 1))
        cum += cnt
        if seg is not segs[-1]:
            dense.pop()                                # joint point appears in next segment
            params.pop()
    return dense, params


def _counts(all_segs, n):
    """Pole intervals per segment, from the mean arc-length share; sum = n-1."""
    ns = len(all_segs[0])
    shares = [0.0] * ns
    for segs in all_segs:
        tot = sum(_arclen(s)[-1] for s in segs) or 1.0
        for i, s in enumerate(segs):
            shares[i] += _arclen(s)[-1] / tot
    shares = [v / len(all_segs) for v in shares]
    tot = n - 1
    if tot < ns:
        raise ValueError("N poles too small for %d key segments (need >= %d)." % (ns, ns + 1))
    cnt = [max(1, int(v * tot)) for v in shares]
    while sum(cnt) > tot:
        cnt[max(range(ns), key=lambda i: cnt[i])] -= 1
    while sum(cnt) < tot:
        cnt[max(range(ns), key=lambda i: shares[i] * tot - cnt[i])] += 1
    return cnt


# ------------------------------------------------------------------ main conversion
def _densify_along_stems(out, stems, dz):
    """Extra frames where the keel line would be under-resolved: between two neighbouring frames
    inside a stem's x-range, where the stem is a single-valued function of x and the keel height
    differs by more than dz, blended frames (linear blend of the neighbours' poles) are inserted
    and their keel point is put onto the stem. Returns (extra curves, info lines)."""
    frames = sorted([c for c in out if c["kind"] == "Q"], key=lambda c: c["x"])
    extra, info = [], []
    for poly in stems.values():
        xlo, xhi = min(p[0] for p in poly), max(p[0] for p in poly)
        for a, b in zip(frames[:-1], frames[1:]):
            if not (xlo <= a["x"] and b["x"] <= xhi):
                continue
            xs = [a["x"] + (b["x"] - a["x"]) * i / 8.0 for i in range(9)]
            if any(len(_stem_z_at(poly, x)) != 1 for x in xs):
                continue                                         # stem folds back here
            za, zb = a["poles"][0][2], b["poles"][0][2]
            m = int(abs(zb - za) // dz)
            for i in range(1, m + 1):
                w = i / float(m + 1)
                x = a["x"] + w * (b["x"] - a["x"])
                poles = [tuple((1 - w) * pa[c] + w * pb[c] for c in range(3))
                         for pa, pb in zip(a["poles"], b["poles"])]
                poles = [(x, p[1], p[2]) for p in poles]
                poles[0] = (x, 0.0, _stem_z_at(poly, x)[0])
                extra.append({"name": "G_%d" % round(x), "kind": "Q", "poles": poles, "x": x, "dev": 0.0})
    if extra:
        info.append("stem frames inserted (keel line along the stem): " +
                    ", ".join("x=%.0f" % c["x"] for c in extra))
    return extra, info


def build(curves, n=8, degree=2, bow_high_x=False, curv=0.5, keel_snap=0.01, stem_dense=None):
    """curves = load_curves() result. Returns list of dicts (name, kind, poles, err)."""
    if not 2 <= degree <= 3 and degree != 1:
        raise ValueError("degree must be 1, 2 or 3")
    if not degree < n <= 64:
        raise ValueError("N must satisfy degree < N <= 64")
    prepared = {name: _prepare(c, bow_high_x, keel_snap) for name, c in curves.items()}
    nkeys = {len(k) for _p, k in prepared.values()}
    if len(nkeys) != 1:
        raise ValueError("All curves need the same number of key points, found: %s" % {
            nm: len(k) for nm, (_p, k) in prepared.items()})
    all_segs = {nm: _segments(p, k) for nm, (p, k) in prepared.items()}
    counts = _counts(list(all_segs.values()), n)

    out = []
    build.info = []
    for nm, (pts, keys) in prepared.items():
        segs = all_segs[nm]
        dense, params = _dense_with_params(segs, counts, n, curv)
        xs = [p[0] for p in pts]
        section = (max(xs) - min(xs)) <= 0.002 * max(1.0, max(abs(v) for v in xs))
        if section:
            xm = sum(xs) / len(xs)
            dense = [(xm, p[1], p[2]) for p in dense]
        poles, K, rows = fit_poles(dense, params, n, degree)
        if degree > 1 and n > 2:
            poles, K = _correct_params(dense, params, poles, K, n, degree, counts, section, xs)
        if section:
            poles = [(xm, p[1], p[2]) for p in poles]
        # deviation fitted curve <-> smoothed input (distance to the dense polyline segments)
        dev = 0.0
        for t in [i / 300.0 for i in range(301)]:
            q = _eval(poles, K, degree, t)
            dev = max(dev, min(_seg_dist(q, a, b) for a, b in zip(dense[:-1], dense[1:])))
        mean_x = sum(p[0] for p in poles) / len(poles)
        out.append({"name": nm, "kind": "Q" if section else "L", "poles": poles,
                    "x": mean_x, "dev": dev})
    if stem_dense:
        extra, dense_info = _densify_along_stems(out, stem_dense[0], stem_dense[1])
        out += extra
        build.info = dense_info
    if bow_high_x:
        xmax = max(p[0] for c in out for p in c["poles"])
        for c in out:                                   # mirror: bow (largest x) -> x = 0
            c["poles"] = [(xmax - p[0], p[1], p[2]) for p in c["poles"]]
            c["x"] = xmax - c["x"]
    out.sort(key=lambda c: c["x"])
    return out


def write_rep(path, curves, name, degree, bow_code=0, stern_code=0):
    """Layout read by hull.parse_autoyacht(): name, 2 filler lines, N curves, 4 filler lines,
    then per curve: degree, number of points, one number per line (x y z; first and last
    curve additionally two end values), finally 5 tail lines (bow / stern code at 3 / 4)."""
    lines = ['"%s"' % name, "0", "0", str(len(curves)), "0", "0", "0", "0"]
    last = len(curves) - 1
    for i, c in enumerate(curves):
        lines += [str(degree), str(len(c["poles"]))]
        for p in c["poles"]:
            vals = [p[0], p[1], p[2]] + ([0.0, 0.0] if i in (0, last) else [])
            lines += ["%.5f" % v for v in vals]
    lines += ["0", "0", str(bow_code), str(stern_code), "0"]
    with open(path, "w", encoding="latin-1", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


def convert(csv_path, rep_path=None, n=8, degree=2, bow_high_x=False,
            bow_code=0, stern_code=0, curv=0.5, keel_snap=0.01, stems_path=None,
            stem_end=None, stem_tol=50.0, stem_axes="XZY", stem_snap=200.0, stem_dz=150.0, stem_gap=None, **dxf_opts):
    if csv_path.lower().endswith(".dxf"):
        dxf_opts.setdefault("stem_axes", stem_axes)
    curves = load_curves(csv_path, **dxf_opts)
    stem_info = []
    if stems_path:
        curves, stem_info = apply_stems(curves, load_stems(stems_path, stem_axes), bow_high_x,
                                        stem_end, stem_tol, stem_snap, stem_gap)
    stem_dense = (load_stems(stems_path, stem_axes), stem_dz) if (stems_path and stem_dz) else None
    res = build(curves, n, degree, bow_high_x, curv, keel_snap, stem_dense)
    rep_path = rep_path or os.path.splitext(csv_path)[0] + ".rep"
    write_rep(rep_path, res, os.path.splitext(os.path.basename(csv_path))[0],
              degree, bow_code, stern_code)
    report = list(getattr(load_curves, "info", [])) + stem_info + list(getattr(build, "info", []))
    report += ["%-16s %s  x=%8.3f  max deviation %.4f" % (c["name"], c["kind"], c["x"], c["dev"])
               for c in res]
    return rep_path, report


# ------------------------------------------------------------------ entry points
def run_dialog():
    """FreeCAD macro entry: file dialogs (not needed for command line use)."""
    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide6 import QtWidgets
    res = QtWidgets.QFileDialog.getOpenFileName(None, "Frames / stems (CSV or DXF)", "", "CSV / DXF (*.csv *.txt *.dxf);;All (*)")
    path = res[0] if isinstance(res, (tuple, list)) else res
    if not path:
        return
    n, ok = QtWidgets.QInputDialog.getInt(None, "Poles", "Control points per curve:", 8, 3, 64)
    if not ok:
        return
    deg, ok = QtWidgets.QInputDialog.getItem(None, "Degree", "1 = chine, 2 = quadratic, 3 = cubic:",
                                             ["1", "2", "3"], 1, False)
    if not ok:
        return
    flip = QtWidgets.QMessageBox.question(
        None, "Bow", "Is the bow at the LARGEST x in your file?",
        QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes
    try:
        rep, report = convert(path, None, n, int(deg), flip)
    except Exception as e:                                 # shown to the user
        QtWidgets.QMessageBox.critical(None, "frames_to_rep", str(e))
        return
    QtWidgets.QMessageBox.information(None, "frames_to_rep", "Written: %s\n\n%s" % (rep, "\n".join(report)))


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Frame/stem polylines (CSV or DXF) -> AutoYacht REP for hull.py")
    ap.add_argument("csv", metavar="input", help="CSV or DXF file")
    ap.add_argument("rep", nargs="?")
    ap.add_argument("-n", type=int, default=8, help="control points per curve (default 8)")
    ap.add_argument("-d", "--degree", type=int, default=2, choices=(1, 2, 3))
    ap.add_argument("--bow-high-x", action="store_true", help="bow has the largest x in the input (output: bow at x = 0)")
    ap.add_argument("--curv", type=float, default=0.5, help="0..1: how strongly poles gather at bends (default 0.5, 0 = by arc length)")
    ap.add_argument("--keel-snap", type=float, default=0.01, help="frames: lowest point closer to the centre line than this fraction of the half breadth is moved onto y = 0, farther away a centre line point is added (0 = off, default 0.01)")
    ap.add_argument("--stems", help="second DXF with stem profiles (file X = x, file Y = z); checked against the frames")
    ap.add_argument("--stem-end", choices=("bow", "none"), default="bow", help="bow (default with --stems): the bow stem becomes the end curve, frames beyond the last frame on the stem are dropped; none: stems only move the keel points")
    ap.add_argument("--stem-snap", type=float, default=200.0, help="stems authoritative: keel points of frames within this distance (mm, in z) are moved onto the stem line; 0 = off (default 200)")
    ap.add_argument("--stem-tol", type=float, default=50.0, help="max distance of a frame centre-line point from the stem to count as 'on the stem' (default 50)")
    ap.add_argument("--stem-dz", type=float, default=150.0, help="with --stems: insert blended frames along the stem where the keel height between two frames changes by more than this (mm); 0 = off (default 150)")
    ap.add_argument("--stem-gap", type=float, default=None, help="bow stem end curve: its first point must lie at least this far (mm) beyond the centre-line point of the last frame (default 4 % of the stem length)")
    ap.add_argument("--list-layers", action="store_true", help="DXF: show layers and entity counts, then stop")
    ap.add_argument("--stem-layers", help="DXF: comma separated layer-name fragments for stem/profile curves")
    ap.add_argument("--layers", help="DXF: only layers containing one of these fragments")
    ap.add_argument("--skip-layers", help="DXF: ignore layers containing one of these fragments")
    ap.add_argument("--frame-axes", default="ZXY", help="DXF: file axes for ship x,y,z of frames (default ZXY)")
    ap.add_argument("--stem-axes", default="XZY", help="DXF: file axes for ship x,y,z of stems (default XZY)")
    ap.add_argument("--chine-angle", type=float, help="DXF: vertices with a turn larger than this (deg) become key points")
    ap.add_argument("--tol", type=float, help="DXF: end point tolerance for joining LINE/ARC pieces")
    a = ap.parse_args(argv)
    if a.list_layers:
        print("\n".join(list_layers(a.csv)))
        return
    split = lambda t: [w.strip() for w in t.split(",") if w.strip()] if t else None
    opts = {}
    if a.csv.lower().endswith(".dxf"):
        opts = dict(stem_words=split(a.stem_layers) or _STEM_WORDS, layers=split(a.layers),
                    skip_layers=split(a.skip_layers), frame_axes=a.frame_axes.upper(),
                    chine_angle=a.chine_angle, tol=a.tol)
    rep, report = convert(a.csv, a.rep, a.n, a.degree, a.bow_high_x, curv=a.curv, keel_snap=a.keel_snap,
                         stems_path=a.stems, stem_end=None if a.stem_end == 'none' else a.stem_end,
                         stem_tol=a.stem_tol, stem_axes=a.stem_axes.upper(), stem_snap=a.stem_snap, stem_dz=a.stem_dz, stem_gap=a.stem_gap, **opts)
    print("Written:", rep)
    print("\n".join(report))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(sys.argv[1:])
    else:
        run_dialog()
