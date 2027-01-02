# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>


"""
AutoYacht-style hull with TaskPanel, AutoYacht import and end conditions (FreeCAD)
- Curve types: Q = cross section (x fixed, y/z editable), L = longitudinal profile/stem (y fixed, x/z editable),
               G = intermediate curve (x, y, z all editable), created when inserting in the stem region
- Order/degree of the cross-section curves: 1 = chine, 2 = quadratic, 3 = cubic (B-spline, points = control points)
- Longitudinal lines: cubic splines through the vertices, end condition curvature/slope (code 0..3)
- "Insert support curve" adds an extra support curve at an x value (or proportionally between two curves)
  whose points lie on the existing longitudinal lines -> the hull stays practically unchanged but can be
  edited more precisely afterwards. "Delete curve" removes it again.
- NEW: double-click a control point in the 3D view -> it becomes the active point and the panel jumps to
  its section and point so it can be edited right away.
- The hull object is called "hull" (older documents with "Rumpf" are still recognised)
- Internally mm (FreeCAD), the panel shows metres
- Starting again -> panel for the existing hull; REBUILD=True recreates everything

Translation note: German property/object names (Stuetzpunkte, Momente, Kontrollpunkte, Stuetzkurven,
Aktiv, Laengslinie) were migrated to English. add_props() migrates old property names transparently;
ensure() falls back to the old object names for existing documents.
"""
import math
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Vector

import hull_templates

try:
    from PySide import QtWidgets, QtCore
except ImportError:
    try:
        from PySide import QtGui as QtWidgets, QtCore
    except ImportError:
        from PySide6 import QtWidgets, QtCore

DEGREE = 2
              # 0 K/K, 1 slope front/curvature rear, 2 K/S, 3 S/S
REBUILD = False
UNIT = 1000.0            # mm per panel unit (metres)
SUBDIV = 4               # intermediate sections per section spacing
HULL_NAME = "hull"       # object name of the hull (old: "Rumpf")
MIN_GAP = 1.0            # mm, minimum distance of a new support curve to existing ones
PICK_RADIUS_PX = 12      # double-click pick radius around a control point (pixels)

# Demo: 12 m SY from the AutoYacht file, in metres, keel -> deck, end values 0
ENDCODE = 0              # 0 K/K, 1 slope first/curvature last, 2 K/S, 3 S/S

# Demo: 12 m SY, bow at +x (x ≈ 12.126 m), stern at 0, chined -> deck, end values 0
DEMO = [
    ("Q", [Vector(0.0,    0.0,    0.2000), Vector(0.0,    0.3230, 0.1990), Vector(0.0,    0.6540, 0.2300),
           Vector(0.0,    0.9364, 0.3700), Vector(0.0,    1.1268, 0.8000), Vector(0.0,    1.0697, 1.0000)]),
    ("Q", [Vector(4.128,  0.0,   -0.4645), Vector(4.128,  0.7260,-0.4345), Vector(4.128,  1.3625,-0.3344),
           Vector(4.128,  1.8291, 0.0683), Vector(4.128,  1.9498, 0.7000), Vector(4.128,  1.9720, 0.9500)]),
    ("Q", [Vector(5.676,  0.0,   -0.5698), Vector(5.676,  0.5837,-0.5278), Vector(5.676,  1.1778,-0.4356),
           Vector(5.676,  1.7685, 0.0),    Vector(5.676,  1.9079, 0.7158), Vector(5.676,  1.9348, 0.9748)]),
    ("Q", [Vector(9.546,  0.0,   -0.4566), Vector(9.546,  0.1506,-0.4533), Vector(9.546,  0.5218,-0.3168),
           Vector(9.546,  0.8150,-0.0043), Vector(9.546,  1.0155, 0.7683), Vector(9.546,  1.0387, 1.1898)]),
    ("L", [Vector(10.7965,0.0,   -0.3357), Vector(11.1005,0.0,   -0.2989), Vector(11.6810,0.0,   -0.2172),
           Vector(11.9609,0.0,    0.0),    Vector(12.0646,0.0671, 0.8000), Vector(12.1260,0.1032, 1.4500)]),
]

# colour, line width, point size, transparency
STYLE = {
    "hull":              ((0.55, 0.70, 0.90), 1, 1, 50),
    "SupportCurves":     ((0.10, 0.10, 0.10), 2, 8, 0),
    "ActiveCurve":       ((1.00, 0.10, 0.10), 5, 1, 0),
    "ActivePoint":       ((1.00, 0.80, 0.00), 1, 15, 0),
    "LongitudinalLine":  ((0.00, 0.60, 0.20), 3, 1, 0),
    "CurvatureComb":     ((0.00, 0.85, 0.00), 1, 1, 0),
    "Inflections":       ((0.90, 0.00, 0.90), 1, 12, 0),
}

# Legacy object names of earlier versions (checked as fallback in ensure()).
LEGACY_OBJ = {
    "SupportCurves":     "Stuetzkurven",
    "ActiveCurve":       "Aktiv",
    "LongitudinalLine":  "Laengslinie",
}

VIEWS = (("Body plan", "viewRight"), ("Profile", "viewFront"), ("Plan", "viewTop"))
VIEW_KEYS = ("Tab", "V", "F4")          # selectable key to cycle the views (Shift = backwards)
PARAM = "User parameter:BaseApp/Preferences/Mod/shipdesign"

HIGHLIGHT = "background-color: #ffd54f; color: #000000; font-weight: bold;"

# --- 1. Bei den Konstanten am Anfang von hull.py ergänzen ---
AFT_SIGN = -1            # -1: stern at -x / 0, bow at +x (Single Source of Truth)
_LOFT_CACHE = {}         # {obj_name: (fingerprint, (shape, note, shapes))}


# --- 2. loft_shape() durch diese gecachte Version ersetzen ---
def _hull_fingerprint(hull):
    """Erzeugt einen eindeutigen Fingerabdruck der Rumpf-Geometrieparameter."""
    return (
        int(hull.Degree),
        bool(getattr(hull, "ControlPoints", True)),
        int(hull.EndCode),
        tuple(hull.Types),
        tuple(hull.Counts),
        tuple((round(p.x, 4), round(p.y, 4), round(p.z, 4)) for p in hull.SupportPoints),
        tuple((round(m.x, 6), round(m.y, 6), round(m.z, 6)) for m in getattr(hull, "Moments", [])),
    )


def loft_shape(hull):
    """Full (untrimmed) hull loft (cached). Returns (shape, note, curve_shapes)."""
    key = hull.Name
    fp = _hull_fingerprint(hull)
    if key in _LOFT_CACHE and _LOFT_CACHE[key][0] == fp:
        shp, note, crvs = _LOFT_CACHE[key][1]
        # .copy() ist wichtig, damit In-Place-Operationen den Cache nicht verändern
        return shp.copy(), note, [c.copy() for c in crvs]

    curves = get_curves(hull)
    deg = int(hull.Degree)
    poles = bool(hull.ControlPoints)
    shapes = [curve_shape(p, deg, poles) for _, p, _m in curves]
    shape, note = build_hull_shape(curves, deg, poles, shapes, int(hull.EndCode))
    
    _LOFT_CACHE[key] = (fp, (shape.copy(), note, [c.copy() for c in shapes]))
    return shape, note, shapes


# --- 3. _step_heal() kollisionssicher mit NamedTemporaryFile ---
def _step_heal(shape):
    import os
    import tempfile
    if shape is None or shape.isNull():
        return None
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".step", delete=False) as tf:
            tmp_path = tf.name
        shape.exportStep(tmp_path)
        healed = Part.Shape()
        healed.read(tmp_path)
        if healed is not None and not healed.isNull() and healed.Faces:
            return healed
    except Exception as e:
        App.Console.PrintWarning("STEP heal failed: %s\n" % e)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return None


# ================= AutoYacht import =================
def _is_int(s, lo, hi):
    try:
        f = float(s)
        return f == int(f) and lo <= int(f) <= hi
    except ValueError:
        return False


def parse_autoyacht(path):
    """Reads name, curves (degree, points, end values) and the rest of the file ('tail') from an AutoYacht file.
    Layout derived from a sample file: line 4 = number of curves, from line 9 blocks
    [degree, number of points, points]; points have 3 values (x,y,z), in the first and last
    curve 5 values (x,y,z + 2 end values). The split is checked against the following block."""
    with open(path, encoding="latin-1") as f:
        lines = [l.strip() for l in f if l.strip()]
    name = lines[0].strip('"')
    n_sec = int(lines[3])
    if not 1 <= n_sec <= 100:
        raise ValueError("Number of curves in line 4 is implausible")
    i, out = 8, []
    for s in range(n_sec):
        degree, n = int(lines[i]), int(lines[i + 1])
        start = i + 2
        last = (s == n_sec - 1)
        order = (5, 3) if s in (0, n_sec - 1) else (3, 5)
        cands = []
        for per in order:
            j = start + n * per
            if j > len(lines):
                continue
            try:
                vals = [[float(t) for t in lines[start + k * per:start + (k + 1) * per]]
                        for k in range(n)]
            except ValueError:
                continue
            if last:
                valid = j >= len(lines) or _is_int(lines[j], 0, 99)
            else:
                valid = j + 1 < len(lines) and _is_int(lines[j], 1, 3) and _is_int(lines[j + 1], 2, 64)
            cands.append((vals, j, valid))
        pick = next((c for c in cands if c[2]), cands[0] if (cands and last) else None)
        if pick is None:
            raise ValueError(f"Curve {s + 1} not readable (file layout differs)")
        vals, i = pick[0], pick[1]
        pts = [Vector(v[0], v[1], v[2]) for v in vals]
        ends = [Vector(0.0, v[3], v[4]) if len(v) >= 5 else Vector() for v in vals]
        out.append((degree, pts, ends))
    return name, out, lines[i:i + 5]


def mean_x(pts):
    return sum(p.x for p in pts) / len(pts)


def import_autoyacht(path, f, flip_x):
    """f = mm per file unit. Returns (name, [(type, points mm, end values)], degree, end code, file tail).
    End code (GUESSED): bow/stern code from tail[2], [3]; 1 = slope, 0 = curvature."""
    name, raw, tail = parse_autoyacht(path)
    degs = [d for d, _, _ in raw]
    degree = max(1, min(3, max(set(degs), key=degs.count)))
    try:
        bow, stern = int(tail[2]), int(tail[3])
    except (IndexError, ValueError):
        bow, stern = 0, 0
    if bow not in (0, 1) or stern not in (0, 1):
        bow, stern = 0, 0

    n_raw = len(raw)
    curves = []
    for idx, (_, pts, ends) in enumerate(raw):
        slope = bow if idx == 0 else (stern if idx == n_raw - 1 else 0)
        if slope:                                   # slope: dimensionless, sign flips when mirroring x
            sg = -1.0 if flip_x else 1.0
            ends = [Vector(0.0, m.y * sg, m.z * sg) for m in ends]
        else:                                       # curvature 1/unit -> 1/mm
            ends = [Vector(0.0, m.y / f, m.z / f) for m in ends]
        pts = [Vector(p.x * f, p.y * f, p.z * f) for p in pts]
        if pts[0].z > pts[-1].z:                    # uniformly keel -> deck
            pts.reverse()
            ends.reverse()
        curves.append((pts, ends))
    if flip_x:
        L = max(v.x for c, _ in curves for v in c)
        curves = [([Vector(L - v.x, v.y, v.z) for v in c], m) for c, m in curves]
    first_flag, last_flag = (stern, bow) if flip_x else (bow, stern)
    code = first_flag + 2 * last_flag

    out = []
    for pts, ends in curves:

        xs = [v.x for v in pts]
        if max(xs) - min(xs) <= 2.0:        # all x equal (<= 2 mm) -> cross section
            m = sum(xs) / len(xs)
            pts = [Vector(m, v.y, v.z) for v in pts]
            t = "Q"
        elif max(abs(v.y) for v in pts) <= 0.5:   # lies in the centre plane -> stem / profile
            t = "L"
        else:                                      # twisted intermediate curve, x/y/z free
            t = "G"
        pts = [Vector(*[0.0 if abs(c) < 0.5 else c for c in (v.x, v.y, v.z)]) for v in pts]
        out.append((t, pts, ends))
    out.sort(key=lambda c: mean_x(c[1]))
    return name, out, degree, code, tail


# ================= Geometry =================
def curve_shape(pts, degree, poles=True):
    pts = [Vector(p) for p in pts]
    n = len(pts)
    d = max(1, min(degree, n - 1))
    if d == 1:
        return Part.makePolygon(pts)
    bs = Part.BSplineCurve()
    if poles:                                # vertices = control points, open uniform B-spline
        mults = [d + 1] + [1] * (n - d - 1) + [d + 1]
        knots = [float(k) for k in range(n - d + 1)]
        bs.buildFromPolesMultsKnots(pts, mults, knots, False, d)
    elif d == 2:
        bs.approximate(Points=pts, DegMin=2, DegMax=2, Tolerance=0.01, Continuity="C1")
    else:
        bs.interpolate(pts)
    return bs.toShape()


def cubic_M(u, v, e0, slope0, e1, slope1):
    """Second derivatives of a cubic spline through (u, v).
    e0/e1 = boundary value at start/end; slope0/slope1 True: slope, False: curvature."""
    n = len(u)
    h = [u[i + 1] - u[i] for i in range(n - 1)]
    sub, diag, sup, rhs = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    if slope0:
        diag[0], sup[0], rhs[0] = 2.0 * h[0], h[0], 6.0 * ((v[1] - v[0]) / h[0] - e0)
    else:
        diag[0], sup[0], rhs[0] = 1.0, 0.0, e0
    for i in range(1, n - 1):
        sub[i], diag[i], sup[i] = h[i - 1], 2.0 * (h[i - 1] + h[i]), h[i]
        rhs[i] = 6.0 * ((v[i + 1] - v[i]) / h[i] - (v[i] - v[i - 1]) / h[i - 1])
    if slope1:
        sub[n - 1], diag[n - 1] = h[n - 2], 2.0 * h[n - 2]
        rhs[n - 1] = 6.0 * (e1 - (v[n - 1] - v[n - 2]) / h[n - 2])
    else:
        sub[n - 1], diag[n - 1], rhs[n - 1] = 0.0, 1.0, e1
    for i in range(1, n):                    # Thomas algorithm
        w = sub[i] / diag[i - 1]
        diag[i] -= w * sup[i - 1]
        rhs[i] -= w * rhs[i - 1]
    M = [0.0] * n
    M[-1] = rhs[-1] / diag[-1]
    for i in range(n - 2, -1, -1):
        M[i] = (rhs[i] - sup[i] * M[i + 1]) / diag[i]
    return M


class Slopes(list):
    """Marks a column that holds slopes (shape preserving) instead of second derivatives."""


def cubic_eval(u, v, M, t):
    if isinstance(M, Slopes):
        return hermite_eval(u, v, M, t)
    n = len(u)
    i = n - 2
    for j in range(n - 1):
        if t <= u[j + 1]:
            i = j
            break
    h = u[i + 1] - u[i]
    a = (u[i + 1] - t) / h
    b = (t - u[i]) / h
    return a * v[i] + b * v[i + 1] + ((a ** 3 - a) * M[i] + (b ** 3 - b) * M[i + 1]) * h * h / 6.0


def pchip_slopes(u, v):
    """Monotone cubic (Fritsch-Carlson) slopes through (u, v). Used for the x columns:
    x is strictly ascending over the stations, a natural cubic spline overshoots at the ends
    (stem/aft curves sit at u = mean_x, far from their own x) and folds the keel line."""
    n = len(u)
    h = [u[i + 1] - u[i] for i in range(n - 1)]
    s = [(v[i + 1] - v[i]) / h[i] for i in range(n - 1)]
    if n == 2:
        return [s[0], s[0]]
    d = [0.0] * n
    for i in range(1, n - 1):
        if s[i - 1] * s[i] > 0.0:
            w1, w2 = 2.0 * h[i] + h[i - 1], h[i] + 2.0 * h[i - 1]
            d[i] = (w1 + w2) / (w1 / s[i - 1] + w2 / s[i])
    for i, j, k in ((0, 0, 1), (n - 1, n - 2, n - 3)):
        hh0, hh1 = h[j], h[k]
        d[i] = ((2.0 * hh0 + hh1) * s[j] - hh0 * s[k]) / (hh0 + hh1)
        if d[i] * s[j] <= 0.0:
            d[i] = 0.0
        elif s[j] * s[k] <= 0.0 and abs(d[i]) > 3.0 * abs(s[j]):
            d[i] = 3.0 * s[j]
    return d


def hermite_eval(u, v, d, t):
    n = len(u)
    i = n - 2
    for j in range(n - 1):
        if t <= u[j + 1]:
            i = j
            break
    h = u[i + 1] - u[i]
    s = (t - u[i]) / h
    h00 = (1 + 2 * s) * (1 - s) ** 2
    h10 = s * (1 - s) ** 2
    h01 = s * s * (3 - 2 * s)
    h11 = s * s * (s - 1)
    return h00 * v[i] + h10 * h * d[i] + h01 * v[i + 1] + h11 * h * d[i + 1]


def make_columns(curves, code):
    """One longitudinal line (over x) per point index k for x, y and z: y/z cubic spline (second
    derivatives My/Mz), x monotone cubic (PCHIP, Mx = slopes -> use hermite_eval for x).
    Returns (u, [(xs, ys, zs, Mx, My, Mz)]); precondition: same number of points, x ascending."""
    u = [mean_x(p) for _, p, _m in curves]
    n_pt = len(curves[0][1])
    e_first, e_last = curves[0][2], curves[-1][2]
    s0, s1 = bool(code & 1), bool(code & 2)
    fair = bool(code & 4)          # shape preserving: no ripples next to a parallel midbody
    cols = []
    for k in range(n_pt):
        xs = [c[1][k].x for c in curves]
        ys = [c[1][k].y for c in curves]
        zs = [c[1][k].z for c in curves]
        cols.append((xs, ys, zs,
                     pchip_slopes(u, xs),                       # x: monotone, no overshoot/fold
                     Slopes(pchip_slopes(u, ys)) if fair else
                     cubic_M(u, ys, e_first[k].y, s0, e_last[k].y, s1),
                     Slopes(pchip_slopes(u, zs)) if fair else
                     cubic_M(u, zs, e_first[k].z, s0, e_last[k].z, s1)))
    return u, cols


def build_hull_shape(curves, deg, poles, secs, code):
    """Returns (shape, note)."""
    def plain(note):
        if deg == 1:
            return Part.makeLoft(secs, False, True, False), note
        return Part.makeLoft(secs, False, False, False, deg), note

    counts = {len(p) for _, p, _m in curves}
    u = [mean_x(p) for _, p, _m in curves]
    if len(counts) != 1 or len(curves) < 3:
        return plain("Note: inconsistent number of points or < 3 curves")
    if any(u[i + 1] <= u[i] for i in range(len(u) - 1)):
        return plain("Note: curves not ascending in x")

    u, cols = make_columns(curves, code)
    ts = []
    for s in range(len(u) - 1):
        for j in range(SUBDIV):
            ts.append(u[s] + (u[s + 1] - u[s]) * j / SUBDIV)
    ts.append(u[-1])

    sections = []
    for t in ts:
        pts = [Vector(hermite_eval(u, xs, Mx, t),
                      cubic_eval(u, ys, My, t),
                      cubic_eval(u, zs, Mz, t))
               for xs, ys, zs, Mx, My, Mz in cols]
        sections.append(curve_shape(pts, deg, poles))

    # NEW: loft in chunks, then sew. A single 160-m BSpline is numerically unstable
    # at the bilge curves (self-intersection); all OCC booleans (cut/common/section) fail there.
    CHUNK = 6                                   # ~6 sections per face
    patches = []
    for start in range(0, len(sections) - 1, CHUNK):
        end = min(start + CHUNK + 1, len(sections))
        chunk = sections[start:end]
        if len(chunk) < 2:
            break
        try:
            p = Part.makeLoft(chunk, False, False, False, deg)
            if p is not None and not p.isNull() and p.Faces:
                patches.append(p)
        except Exception as e:
            App.Console.PrintError("Loft chunk %d failed: %s\n" % (start, e))

    if not patches:
        return plain("Loft chunks all failed, fell back to single loft")

    if len(patches) == 1:
        return patches[0], ""

    # Sew with fuzzy 0.01 mm -- the chunks share their boundary curves
    try:
        shp = Part.makeShell([f for p in patches for f in p.Faces])
        for tol in (0.001, 0.01, 0.05):
            try:
                shp.sewShape(tol)
                if shp.isClosed() or len(shp.Faces) == sum(len(p.Faces) for p in patches):
                    note = "Split loft: %d patches, sewn at %.3f mm" % (len(patches), tol)
                    return shp, note
            except Exception:
                continue
        note = "Split loft: %d patches (sew fell short)" % len(patches)
        return shp, note
    except Exception as e:
        return Part.makeCompound(patches), "Compound fallback: %s" % e


def insert_curve(curves, code, x):
    """Inserts a support curve at x (mm) into the list 'curves' and returns its index.
    The points are computed from the existing longitudinal lines (same end conditions), so the hull
    practically does not change. Type Q if all x are equal, otherwise G (x/y/z free)."""
    if len(curves) < 3:
        raise ValueError("At least 3 support curves are required")
    if len({len(p) for _, p, _m in curves}) != 1:
        raise ValueError("Insertion is only possible if all curves have the same number of points")
    u = [mean_x(p) for _, p, _m in curves]
    if any(u[i + 1] <= u[i] for i in range(len(u) - 1)):
        raise ValueError("Curves are not sorted ascending in x")
    if not (u[0] < x < u[-1]):
        raise ValueError("x must lie between the first and the last support curve")
    i = max(j for j in range(len(u)) if u[j] < x)
    if x - u[i] < MIN_GAP or u[i + 1] - x < MIN_GAP:
        raise ValueError("Too close to an existing support curve")
    u, cols = make_columns(curves, code)
    pts = [Vector(hermite_eval(u, xs, Mx, x), cubic_eval(u, ys, My, x), cubic_eval(u, zs, Mz, x))
           for xs, ys, zs, Mx, My, Mz in cols]
    spread = max(p.x for p in pts) - min(p.x for p in pts)
    if spread < 0.01:
        typ = "Q"
        pts = [Vector(x, p.y, p.z) for p in pts]
    else:
        typ = "G"
    curves.insert(i + 1, (typ, pts, [Vector() for _ in pts]))
    return i + 1


def _check_point_counts(curves):
    if len({len(p) for _, p, _m in curves}) != 1:
        raise ValueError("All curves need the same number of points")


def insert_point(curves, k):
    """Inserts a point halfway between point k and k+1 (indices from 0) into EVERY support curve.
    Returns the index of the new point."""
    _check_point_counts(curves)
    if not 0 <= k < len(curves[0][1]) - 1:
        raise ValueError("No point can be inserted after the last point")
    for _t, pts, moms in curves:
        pts.insert(k + 1, (pts[k] + pts[k + 1]) * 0.5)
        moms.insert(k + 1, (moms[k] + moms[k + 1]) * 0.5)      # end values: mean of the neighbours
    return k + 1


def delete_point(curves, k):
    """Removes point k from EVERY support curve. Returns the index of the point to select next."""
    _check_point_counts(curves)
    n = len(curves[0][1])
    if n <= 2:
        raise ValueError("At least 2 points per curve must remain")
    if not 0 <= k < n:
        raise ValueError("Invalid point")
    for _t, pts, moms in curves:
        del pts[k]
        del moms[k]
    return min(k, n - 2)


def get_curves(h):
    pts = list(h.SupportPoints)
    mom = list(h.Moments)
    if len(mom) < len(pts):
        mom += [Vector()] * (len(pts) - len(mom))
    out, i = [], 0
    for t, n in zip(h.Types, h.Counts):
        out.append((t, [Vector(p) for p in pts[i:i + n]], [Vector(m) for m in mom[i:i + n]]))
        i += n
    return out


def set_points(h, curves):
    h.SupportPoints = [Vector(v) for _, p, _m in curves for v in p]


def set_moms(h, curves):
    h.Moments = [Vector(v) for _, _p, m in curves for v in m]


def set_curves(h, curves):
    h.Types = [t for t, _, _ in curves]
    h.Counts = [len(p) for _, p, _ in curves]
    set_points(h, curves)
    set_moms(h, curves)


def ensure(doc, name):
    o = doc.getObject(name)
    if o is None and name in LEGACY_OBJ:       # fallback to old German object names
        o = doc.getObject(LEGACY_OBJ[name])
    if o is None:
        o = doc.addObject("Part::Feature", name)
        vo = o.ViewObject
        if vo is not None:
            col, lw, ps, tr = STYLE[name]
            vo.ShapeColor = col
            vo.LineColor = col
            vo.PointColor = col
            vo.LineWidth = lw
            vo.PointSize = ps
            vo.Transparency = tr
            vo.Visibility = True
    return o


def longitudinal_points(curves, code, k, sub=16):
    """Points along the longitudinal line through point k of all support curves (same spline as the hull
    uses). Falls back to the straight connection if no spline is possible."""
    base = [p[k] for _t, p, _m in curves if k < len(p)]
    u = [mean_x(p) for _t, p, _m in curves]
    if (len(curves) < 3 or len({len(p) for _t, p, _m in curves}) != 1
            or any(u[i + 1] <= u[i] for i in range(len(u) - 1))):
        return base
    u, cols = make_columns(curves, code)
    xs, ys, zs, Mx, My, Mz = cols[k]
    ts = [u[i] + (u[i + 1] - u[i]) * j / sub for i in range(len(u) - 1) for j in range(sub)] + [u[-1]]
    return [Vector(hermite_eval(u, xs, Mx, t), cubic_eval(u, ys, My, t), cubic_eval(u, zs, Mz, t))
            for t in ts]


# ================= Curvature comb =================
def curvature_2d(pts, plane):
    """Signed curvature (1/mm) and tangent angle (deg) at every point of a dense polyline,
    measured in the projection plane=(i, j), indices into (x, y, z)."""
    i, j = plane
    q = [((p.x, p.y, p.z)[i], (p.x, p.y, p.z)[j]) for p in pts]
    n = len(q)
    kap, ang = [0.0] * n, [0.0] * n
    for m in range(1, n - 1):
        (ax, ay), (bx, by), (cx, cy) = q[m - 1], q[m], q[m + 1]
        d = math.hypot(bx - ax, by - ay) * math.hypot(cx - bx, cy - by) * math.hypot(cx - ax, cy - ay)
        if d > 1e-9:
            kap[m] = 2.0 * ((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) / d
    if n > 2:
        kap[0], kap[-1] = kap[1], kap[-2]
    for m in range(n):
        (ax, ay), (bx, by) = q[max(0, m - 1)], q[min(n - 1, m + 1)]
        ang[m] = math.degrees(math.atan2(by - ay, bx - ax))
    return kap, ang


def inflection_indices(kap, rel=0.02):
    """Indices where the curvature changes sign. Values below rel * max are treated as
    straight, so that numerical noise on flat parts is not reported."""
    limit = rel * max((abs(k) for k in kap), default=0.0)
    out, last, last_i = [], 0, 0
    for i, k in enumerate(kap):
        if abs(k) <= limit or k == 0.0:
            continue
        sign = 1 if k > 0 else -1
        if last and sign != last:
            out.append((last_i + i) // 2)
        last, last_i = sign, i
    return out


def comb_geometry(pts, plane, size):
    """Returns (teeth [(foot, tip)], inflection points, kappa, tangent angles).
    size = length of a typical longest tooth as a fraction of the curve length."""
    kap, ang = curvature_2d(pts, plane)
    i, j = plane
    length = sum((pts[m + 1] - pts[m]).Length for m in range(len(pts) - 1))
    ref = sorted(abs(k) for k in kap)[int(0.95 * (len(kap) - 1))]     # ignore single spikes
    teeth = []
    if ref > 1e-12:
        scale = size * length / ref
        for p, k, a in zip(pts, kap, ang):
            h = max(-2.0 * size * length, min(2.0 * size * length, k * scale))
            off = [0.0, 0.0, 0.0]
            off[i] = math.sin(math.radians(a)) * h       # away from the centre of curvature
            off[j] = -math.cos(math.radians(a)) * h
            teeth.append((p, p + Vector(*off)))
    return teeth, [pts[m] for m in inflection_indices(kap)], kap, ang


def set_marker(doc, vec):
    """Shows the active control point as a large marker in the 3D view."""
    mk = ensure(doc, "ActivePoint")
    mk.Shape = Part.Vertex(Vector(vec))
    if mk.ViewObject:
        mk.ViewObject.Visibility = True


def hide_helpers(doc):
    for name in ("ActiveCurve", "ActivePoint", "LongitudinalLine", "CurvatureComb", "Inflections"):
        o = doc.getObject(name)
        if o is None and name in LEGACY_OBJ:
            o = doc.getObject(LEGACY_OBJ[name])
        if o is not None and o.ViewObject:
            o.ViewObject.Visibility = False


def trim_aft(hull, shape):
    """If a transom exists, cut the hull plating off aft of it (additional_structure/transom.py)."""
    try:
        from additional_structure import transom
    except ImportError:
        return shape, ""
    return transom.trim_shape(hull.Document, hull, shape)


def rebuild(hull, active=None, point=None):
    """active = index of the active curve or None, point = index of the active point or None.
    Returns a note/error text or ''."""
    doc = hull.Document
    curves = get_curves(hull)
    deg = int(hull.Degree)
    poles = bool(hull.ControlPoints)
    msg = ""
    shapes = []
    # table from scratch: a curve with all y = z = 0 has not been filled in yet
    empty = [all(abs(v.y) < 1e-9 and abs(v.z) < 1e-9 for v in p) for _, p, _m in curves]
    try:
        if any(empty):
            hull.Shape = Part.Shape()
            shapes = [Part.Shape() if e else curve_shape(p, deg, poles)
                      for (_, p, _m), e in zip(curves, empty)]
            raise ValueError(f"{sum(empty)} curve(s) still empty, enter y / z values")
        shapes = [curve_shape(p, deg, poles) for _, p, _m in curves]
        shape, note = build_hull_shape(curves, deg, poles, shapes, int(hull.EndCode))
        shape, tnote = trim_aft(hull, shape)

        # ── STEP heal: eliminate BOPAlgo_InvalidCurveOnSurface ──────────────
        # The trim cut (and the loft itself) can produce edges with tolerance
        # > 1 mm whose curve parameterization is not BOP-compatible.
        # STEP roundtrip normalizes the parameter -> tolerance drops
        # to < 0.05 mm, all subsequent booleans run stably.
        try:
            max_tol = max((e.Tolerance for e in shape.Edges), default=0.0)
            if max_tol > 0.05:
                healed = _step_heal(shape)
                if healed is not None:
                    hmax = max((e.Tolerance for e in healed.Edges), default=0.0)
                    if hmax < max_tol:
                        shape = healed
                        tnote = (tnote + " | STEP heal (%.4f → %.4f mm)"
                                 % (max_tol, hmax)).strip(" |")
                        App.Console.PrintMessage(
                            "  STEP heal: max Tol %.4f → %.4f mm\n"
                            % (max_tol, hmax))
                    else:
                        App.Console.PrintWarning(
                            "  STEP heal did not reduce tolerance "
                            "(%.4f → %.4f mm)\n" % (max_tol, hmax))
                else:
                    App.Console.PrintWarning(
                        "  STEP heal failed — max Tol %.4f mm remains\n"
                        % max_tol)
        except Exception as he:
            App.Console.PrintWarning("  STEP heal raised: %s\n" % he)
        # ────────────────────────────────────────────────────────────────────

        hull.Shape = shape
        msg = note or tnote
    except Exception as e:
        msg = str(e) if any(empty) else f"Loft failed: {e}"
        if not any(empty):
            App.Console.PrintError(msg + "\n")
    try:
        items = [c for c in shapes if not c.isNull()] + [Part.Vertex(v) for _, p, _m in curves for v in p]
        ensure(doc, "SupportCurves").Shape = Part.makeCompound(items)
        act = ensure(doc, "ActiveCurve")
        if active is not None and 0 <= active < len(shapes):
            act.Shape = shapes[active]
            if act.ViewObject:
                act.ViewObject.Visibility = True
            if point is not None and 0 <= point < len(curves[active][1]):
                set_marker(doc, curves[active][1][point])
    except Exception as e:
        msg = (msg + " | " if msg else "") + f"Curves: {e}"
        App.Console.PrintError(msg + "\n")
    return msg


def add_props(hull):
    """Adds missing properties (also for hulls from earlier versions).
    Migrates legacy German property names (Stuetzpunkte/Momente/Kontrollpunkte) to English."""
    # ── one-time property migration (German -> English) ───────────────────
    if hasattr(hull, "Stuetzpunkte") and not hasattr(hull, "SupportPoints"):
        pts = list(hull.Stuetzpunkte)
        hull.addProperty("App::PropertyVectorList", "SupportPoints", "Hull",
                         "All support points, curve by curve (mm)")
        hull.SupportPoints = pts
        hull.removeProperty("Stuetzpunkte")
    if hasattr(hull, "Momente") and not hasattr(hull, "Moments"):
        moms = list(hull.Momente)
        hull.addProperty("App::PropertyVectorList", "Moments", "Hull",
                         "End values (0, y, z) per point: slope or 1/mm curvature")
        hull.Moments = moms
        hull.removeProperty("Momente")
    if hasattr(hull, "Kontrollpunkte") and not hasattr(hull, "ControlPoints"):
        val = bool(hull.Kontrollpunkte)
        hull.addProperty("App::PropertyBool", "ControlPoints", "Hull",
                         "Vertices are control points (AutoYacht B-spline)")
        hull.ControlPoints = val
        hull.removeProperty("Kontrollpunkte")
    # ── normal fill-in for missing props ──────────────────────────────────
    if not hasattr(hull, "Moments"):
        hull.addProperty("App::PropertyVectorList", "Moments", "Hull",
                         "End values (0, y, z) per point: slope or 1/mm curvature")
        hull.Moments = [Vector() for _ in hull.SupportPoints]
    if not hasattr(hull, "EndCode"):
        hull.addProperty("App::PropertyInteger", "EndCode", "Hull",
                         "0 K/K, 1 S/K, 2 K/S, 3 S/S (first/last curve)")
        hull.EndCode = ENDCODE


def find_hull(doc):
    """Find the hull object: 'hull', in older documents 'Rumpf'."""
    for name in (HULL_NAME, "Rumpf"):
        o = doc.getObject(name)
        if o is not None:
            return o
    return None


def create_hull(doc, curves, degree, code=ENDCODE):
    for name in (HULL_NAME, "Rumpf", "SupportCurves", "ActiveCurve",
                 "ActivePoint", "LongitudinalLine", "CurvatureComb", "Inflections",
                 "Stuetzkurven", "Aktiv", "Laengslinie"):
        if doc.getObject(name):
            doc.removeObject(name)
    for o in list(doc.Objects):                      # leftovers of the first macro
        if o.Label.startswith("P_"):
            doc.removeObject(o.Name)
    hull = ensure(doc, HULL_NAME)
    hull.addProperty("App::PropertyInteger", "Degree", "Hull", "1=chine, 2=quadratic, 3=cubic")
    hull.addProperty("App::PropertyBool", "ControlPoints", "Hull", "Vertices are control points (AutoYacht B-spline)")
    hull.addProperty("App::PropertyStringList", "Types", "Hull", "Q=cross section, L=longitudinal profile, G=intermediate curve")
    hull.addProperty("App::PropertyIntegerList", "Counts", "Hull", "Points per curve")
    hull.addProperty("App::PropertyVectorList", "SupportPoints", "Hull", "All support points, curve by curve (mm)")
    add_props(hull)
    hull.Degree = degree
    hull.ControlPoints = True
    hull.EndCode = code
    set_curves(hull, curves)
    return hull


def demo_curves():
    return [(t, [Vector(v.x * UNIT, v.y * UNIT, v.z * UNIT) for v in p], [Vector() for _ in p])
            for t, p in DEMO]


def _dpr():
    try:
        return float(Gui.getMainWindow().devicePixelRatioF())
    except Exception:
        return 1.0


# ================= Dialog: insert support curve =================
class InsertDialog(QtWidgets.QDialog):
    """Choose the x position directly (m) or proportionally between two support curves (%); both are coupled."""

    def __init__(self, parent, us, pair):
        super().__init__(parent)
        self.setWindowTitle("Insert support curve")
        self.us = us                       # x of the curves in m, ascending
        self.x_mm = None

        self.pairBox = QtWidgets.QComboBox()
        for i in range(len(us) - 1):
            self.pairBox.addItem(f"Curve {i + 1} – Curve {i + 2}   (x = {us[i]:.3f} … {us[i + 1]:.3f} m)")
        self.pct = QtWidgets.QDoubleSpinBox()
        self.pct.setRange(0.0, 100.0)
        self.pct.setDecimals(1)
        self.pct.setSingleStep(5.0)
        self.pct.setSuffix(" %")
        self.pct.setKeyboardTracking(False)
        self.xs = QtWidgets.QDoubleSpinBox()
        self.xs.setRange(us[0], us[-1])
        self.xs.setDecimals(3)
        self.xs.setSingleStep(0.05)
        self.xs.setSuffix(" m")
        self.xs.setKeyboardTracking(False)
        self.info = QtWidgets.QLabel("The new curve lies on the existing longitudinal lines, "
                                     "so the hull stays practically unchanged.")
        self.info.setWordWrap(True)
        self.warn = QtWidgets.QLabel("")
        self.warn.setStyleSheet("color: #b00020;")
        self.warn.setWordWrap(True)

        form = QtWidgets.QFormLayout(self)
        form.addRow("Between:", self.pairBox)
        form.addRow("Fraction:", self.pct)
        form.addRow("or x =", self.xs)
        form.addRow(self.info)
        form.addRow(self.warn)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

        self.pairBox.setCurrentIndex(max(0, min(pair, len(us) - 2)))
        self.pct.setValue(50.0)
        self._from_pair()
        self.pairBox.currentIndexChanged.connect(self._from_pair)
        self.pct.valueChanged.connect(self._from_pair)
        self.xs.valueChanged.connect(self._from_x)

    def _from_pair(self, _v=0):
        i = self.pairBox.currentIndex()
        x = self.us[i] + self.pct.value() / 100.0 * (self.us[i + 1] - self.us[i])
        self.xs.blockSignals(True)
        self.xs.setValue(x)
        self.xs.blockSignals(False)

    def _from_x(self, _v=0):
        x = self.xs.value()
        i = max(j for j in range(len(self.us) - 1) if self.us[j] <= x)
        pct = (x - self.us[i]) / (self.us[i + 1] - self.us[i]) * 100.0
        self.pairBox.blockSignals(True)
        self.pct.blockSignals(True)
        self.pairBox.setCurrentIndex(i)
        self.pct.setValue(pct)
        self.pairBox.blockSignals(False)
        self.pct.blockSignals(False)

    def accept(self):
        x = self.xs.value()
        if min(abs(x - u) for u in self.us) * UNIT < MIN_GAP:
            self.warn.setText("Too close to an existing support curve, please choose another value.")
            return
        self.x_mm = x * UNIT
        super().accept()


class ViewKeyFilter(QtCore.QObject):
    """Catches the view key while the 3D view or the hull panel has the keyboard focus."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    def eventFilter(self, obj, ev):
        try:
            kind = ev.type()
            if kind not in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride):
                return False
            name = VIEW_KEYS[self.panel.keyBox.currentIndex()]
            keys = [getattr(QtCore.Qt, "Key_" + name)]
            if name == "Tab":
                keys.append(QtCore.Qt.Key_Backtab)           # Shift+Tab
            if ev.key() not in keys:
                return False
            if ev.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier):
                return False
            if not self.panel.wants_key():
                return False
            if kind == QtCore.QEvent.KeyPress:
                back = bool(ev.modifiers() & QtCore.Qt.ShiftModifier)
                self.panel.cycle_view(-1 if back else 1)
            ev.accept()
            return True
        except Exception:
            return False


# ================= TaskPanel =================
class HullPanel:
    def __init__(self, hull):
        self.hull = hull
        self.curves = get_curves(hull)
        self.xcells = []
        self.rowlabels = []          # buttons "P1", "P2", ... of the current editor
        self.rowspins = {}           # k -> first editable spin box of the row
        self.sel_pt = 0              # index of the active point within the active curve
        self.on_pick = None          # optional hook, called after a double-click pick (e.g. to show this tab)
        self._closed = False
        self._view = None
        self._cb = None
        self._last_click = None
        self._pick_error_shown = False
        self.view_idx = 0            # index into VIEWS
        self.view_locked = False     # True once a view was chosen: changing curves keeps it

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Hull – Support points")
        lay = QtWidgets.QVBoxLayout(self.form)

        b_new = QtWidgets.QPushButton("New hull from concept …")
        b_new.clicked.connect(self.on_concept)
        lay.addWidget(b_new)

        b_scratch = QtWidgets.QPushButton("Design from scratch …")
        b_scratch.clicked.connect(self.on_scratch)
        lay.addWidget(b_scratch)

        btn = QtWidgets.QPushButton("Import AutoYacht file …")
        btn.clicked.connect(self.on_import)
        lay.addWidget(btn)

        r0 = QtWidgets.QHBoxLayout()
        b_ins = QtWidgets.QPushButton("Insert support curve …")
        b_ins.clicked.connect(self.on_insert)
        r0.addWidget(b_ins)
        b_del = QtWidgets.QPushButton("Delete curve")
        b_del.clicked.connect(self.on_delete)
        r0.addWidget(b_del)
        lay.addLayout(r0)

        rp = QtWidgets.QHBoxLayout()
        b_pins = QtWidgets.QPushButton("Insert point (all curves)")
        b_pins.setToolTip("New point halfway between the active point and the next one")
        b_pins.clicked.connect(self.on_insert_point)
        rp.addWidget(b_pins)
        b_pdel = QtWidgets.QPushButton("Delete point (all curves)")
        b_pdel.setToolTip("Removes the active point number from every support curve")
        b_pdel.clicked.connect(self.on_delete_point)
        rp.addWidget(b_pdel)
        lay.addLayout(rp)

        rv = QtWidgets.QHBoxLayout()
        for i, (title, _m) in enumerate(VIEWS):
            b = QtWidgets.QPushButton(title)
            b.clicked.connect(lambda _c=False, i=i: self.set_view(i))
            rv.addWidget(b)
        rv.addWidget(QtWidgets.QLabel("Key:"))
        self.keyBox = QtWidgets.QComboBox()
        self.keyBox.addItems(list(VIEW_KEYS))
        saved = App.ParamGet(PARAM).GetString("ViewKey", VIEW_KEYS[0])
        self.keyBox.setCurrentIndex(VIEW_KEYS.index(saved) if saved in VIEW_KEYS else 0)
        self.keyBox.currentIndexChanged.connect(
            lambda i: App.ParamGet(PARAM).SetString("ViewKey", VIEW_KEYS[i]))
        rv.addWidget(self.keyBox)
        lay.addLayout(rv)

        r1 = QtWidgets.QHBoxLayout()
        r1.addWidget(QtWidgets.QLabel("Order:"))
        self.degBox = QtWidgets.QComboBox()
        self.degBox.addItems(["1 – Chine (linear)", "2 – Quadratic", "3 – Cubic"])
        self.degBox.setCurrentIndex(max(0, min(2, int(hull.Degree) - 1)))
        self.degBox.currentIndexChanged.connect(self.on_degree)
        r1.addWidget(self.degBox)
        lay.addLayout(r1)

        self.ctrl = QtWidgets.QCheckBox("Vertices are control points (B-spline like AutoYacht)")
        self.ctrl.setChecked(bool(hull.ControlPoints))
        self.ctrl.toggled.connect(self.on_ctrl)
        lay.addWidget(self.ctrl)

        code = int(hull.EndCode)
        r3 = QtWidgets.QHBoxLayout()
        r3.addWidget(QtWidgets.QLabel("End, first curve:"))
        self.endA = QtWidgets.QComboBox()
        self.endA.addItems(["Curvature", "Slope"])
        self.endA.setCurrentIndex(code & 1)
        self.endA.currentIndexChanged.connect(self.on_end)
        r3.addWidget(self.endA)
        r3.addWidget(QtWidgets.QLabel("last:"))
        self.endB = QtWidgets.QComboBox()
        self.endB.addItems(["Curvature", "Slope"])
        self.endB.setCurrentIndex((code >> 1) & 1)
        self.endB.currentIndexChanged.connect(self.on_end)
        r3.addWidget(self.endB)
        lay.addLayout(r3)

        r2 = QtWidgets.QHBoxLayout()
        r2.addWidget(QtWidgets.QLabel("Curve:"))
        self.curveBox = QtWidgets.QComboBox()
        self.curveBox.currentIndexChanged.connect(self.on_curve)
        r2.addWidget(self.curveBox, 1)
        r2.addWidget(QtWidgets.QLabel("Point:"))
        self.ptBox = QtWidgets.QComboBox()
        self.ptBox.currentIndexChanged.connect(self.on_pt_box)
        r2.addWidget(self.ptBox)
        lay.addLayout(r2)

        rc = QtWidgets.QHBoxLayout()
        self.combBox = QtWidgets.QCheckBox("Curvature comb")
        self.combBox.setChecked(App.ParamGet(PARAM).GetBool("Comb", True))
        self.combBox.toggled.connect(self.on_comb)
        rc.addWidget(self.combBox)
        rc.addWidget(QtWidgets.QLabel("Size:"))
        self.combSize = QtWidgets.QDoubleSpinBox()
        self.combSize.setRange(1.0, 100.0)
        self.combSize.setSuffix(" %")
        self.combSize.setSingleStep(2.0)
        self.combSize.setValue(App.ParamGet(PARAM).GetFloat("CombSize", 10.0))
        self.combSize.valueChanged.connect(self.on_comb)
        rc.addWidget(self.combSize)
        lay.addLayout(rc)
        self.combInfo = QtWidgets.QLabel("")
        self.combInfo.setWordWrap(True)
        lay.addWidget(self.combInfo)

        self.holder = QtWidgets.QVBoxLayout()
        lay.addLayout(self.holder)

        self.note = QtWidgets.QLabel(self.HINT)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color: #b00020;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        lay.addStretch(1)

        self.fill_curves(0)

        # focus in a row activates that point (marker in the 3D view)
        try:
            QtWidgets.QApplication.instance().focusChanged.connect(self._on_focus)
        except Exception:
            pass
        self._install_pick()
        self._keys = ViewKeyFilter(self)
        QtWidgets.QApplication.instance().installEventFilter(self._keys)

    HINT = "Dimensions in m. Tip: double-click a control point in the 3D view to edit it here."

    # ---- helpers ----
    def label(self, i):
        t, p, _m = self.curves[i]
        if t == "Q":
            return f"Section {i+1}  (cross section, x = {mean_x(p)/UNIT:.3f} m)"
        if t == "G":
            return f"Curve {i+1}  (intermediate curve, x ≈ {mean_x(p)/UNIT:.3f} m, x/y/z free)"
        return f"Curve {i+1}  (longitudinal profile/stem, y fixed)"

    def active(self):
        return max(0, self.curveBox.currentIndex())

    def end_flags(self):
        code = int(self.hull.EndCode)
        return bool(code & 1), bool(code & 2)

    def fill_curves(self, select=0):
        self.curveBox.blockSignals(True)
        self.curveBox.clear()
        for i in range(len(self.curves)):
            self.curveBox.addItem(self.label(i))
        self.curveBox.setCurrentIndex(min(select, len(self.curves) - 1))
        self.curveBox.blockSignals(False)
        self.build_editor()

    def spin(self, value, editable, decimals=3, step=0.05, lim=1e5):
        sp = QtWidgets.QDoubleSpinBox()
        sp.setRange(-lim, lim)
        sp.setDecimals(decimals)
        sp.setSingleStep(step)
        sp.setKeyboardTracking(False)
        sp.setValue(value)
        sp.setEnabled(editable)
        return sp

    def build_editor(self, fit_view=True):
        while self.holder.count():
            it = self.holder.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.xcells = []
        self.rowlabels = []
        self.rowspins = {}
        ci = self.active()
        t, pts, moms = self.curves[ci]
        self.sel_pt = max(0, min(self.sel_pt, len(pts) - 1))
        ends = ci in (0, len(self.curves) - 1)
        slope, scale = False, UNIT
        if ends:
            fa, fb = self.end_flags()
            slope = fa if ci == 0 else fb
            scale = 1.0 if slope else UNIT

        box = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(box)
        row = 0
        if t == "Q":
            g.addWidget(QtWidgets.QLabel("x position"), row, 0)
            st = self.spin(mean_x(pts) / UNIT, True)
            st.valueChanged.connect(self.on_station)
            g.addWidget(st, row, 1)
            row += 1
        hdr = ["", "x", "y", "z"]
        if ends:
            hdr += ["y'", "z'"] if slope else ["y''", "z''"]
        for c, tx in enumerate(hdr):
            g.addWidget(QtWidgets.QLabel(tx), row, c)
        row += 1
        for k, p in enumerate(pts):
            b = QtWidgets.QPushButton(f"P{k+1}")
            b.setFlat(True)
            b.setToolTip("Make this point active (shown as a large marker in the 3D view)")
            b.clicked.connect(lambda _c=False, k=k: self.set_active_point(k, focus=True))
            self.rowlabels.append(b)
            g.addWidget(b, row, 0)
            for ax in range(3):
                if t == "Q":
                    editable = ax in (1, 2)      # x fixed: station position is set above
                else:
                    editable = True              # L and G: x, y, z free
                sp = self.spin(getattr(p, "xyz"[ax]) / UNIT, editable)
                sp.setProperty("pt", k)
                if editable:
                    self.rowspins.setdefault(k, sp)
                    sp.valueChanged.connect(lambda v, k=k, ax=ax: self.on_value(k, ax, v))
                elif ax == 0:
                    self.xcells.append((k, sp))
                g.addWidget(sp, row, ax + 1)
            if ends:
                for j, comp in enumerate(("y", "z")):
                    sp = self.spin(getattr(moms[k], comp) * scale, True, decimals=4, step=0.01, lim=1e4)
                    sp.setProperty("pt", k)
                    sp.valueChanged.connect(
                        lambda v, k=k, comp=comp, sc=scale: self.on_mom(k, comp, v / sc))
                    g.addWidget(sp, row, 4 + j)
            row += 1
        if ends:
            txt = ("End values of the longitudinal lines: slope dy/dx, dz/dx (dimensionless)" if slope else
                   "End values of the longitudinal lines: curvature d²y/dx², d²z/dx² in 1/m")
            info = QtWidgets.QLabel(txt)
            info.setWordWrap(True)
            g.addWidget(info, row, 0, 1, 6)
        self.holder.addWidget(box)

        self.ptBox.blockSignals(True)
        self.ptBox.clear()
        self.ptBox.addItems([f"P{k+1}" for k in range(len(pts))])
        self.ptBox.setCurrentIndex(self.sel_pt)
        self.ptBox.blockSignals(False)
        self._highlight()

        self.status.setText(rebuild(self.hull, ci, self.sel_pt))
        if fit_view and not self.view_locked:
            self.set_view(0 if t == "Q" else 1, lock=False)          # YZ or XZ

    # ---- views ----
    def set_view(self, i, lock=True):
        self.view_idx = i
        if lock:
            self.view_locked = True
        try:
            view = Gui.ActiveDocument.ActiveView
            getattr(view, VIEWS[i][1])()
            self.update_line()
            Gui.SendMsgToActiveView("ViewFit")
        except Exception:
            pass

    def cycle_view(self, step):
        self.set_view((self.view_idx + step) % len(VIEWS))

    def wants_key(self):
        app = QtWidgets.QApplication
        if self._closed or app.activeModalWidget() or app.activePopupWidget():
            return False
        w = app.focusWidget()
        if w is None:
            return False
        if w is self.form or self.form.isAncestorOf(w):
            return True
        while w is not None:
            if "View3DInventor" in w.metaObject().className():
                return True
            w = w.parentWidget()
        return False

    def update_line(self):
        """Longitudinal line through the active point: shown in profile and plan, hidden in body plan."""
        try:
            pts = longitudinal_points(self.curves, int(self.hull.EndCode), self.sel_pt)
            obj = ensure(self.hull.Document, "LongitudinalLine")
            if len(pts) > 1:
                obj.Shape = Part.makePolygon(pts)
            if obj.ViewObject:
                obj.ViewObject.Visibility = len(pts) > 1 and self.view_idx != 0
        except Exception as e:
            App.Console.PrintError(f"Longitudinal line: {e}\n")
        self.update_comb()

    # ---- curvature comb ----
    def on_comb(self, _v=None):
        App.ParamGet(PARAM).SetBool("Comb", self.combBox.isChecked())
        App.ParamGet(PARAM).SetFloat("CombSize", self.combSize.value())
        self.update_comb()

    def _comb_source(self):
        """(dense points, projection plane, description) matching the current view.
        Body plan: active curve. Profile/plan: longitudinal line through the active point
        (profile view with the stem curve active: the stem itself)."""
        ci = self.active()
        t, pts, _m = self.curves[ci]
        if self.view_idx == 0 or (t == "L" and self.view_idx == 1):
            if int(self.hull.Degree) < 2 or len(pts) < 3:
                return None, None, "chine / straight lines have no curvature"
            edge = curve_shape(pts, int(self.hull.Degree), bool(self.hull.ControlPoints))
            plane = (0, 2) if t == "L" else (1, 2)
            return edge.discretize(Number=160), plane, f"curve {ci + 1}"
        line = longitudinal_points(self.curves, int(self.hull.EndCode), self.sel_pt, sub=40)
        plane = (0, 2) if self.view_idx == 1 else (0, 1)
        return line, plane, f"longitudinal line P{self.sel_pt + 1}"

    def update_comb(self):
        try:
            doc = self.hull.Document
            comb = ensure(doc, "CurvatureComb")
            marks = ensure(doc, "Inflections")
            teeth, infl, text = [], [], ""
            if self.combBox.isChecked():
                pts, plane, what = self._comb_source()
                if pts is None or len(pts) < 5:
                    text = what or "Too few points for a curvature comb."
                else:
                    teeth, infl, kap, ang = comb_geometry(pts, plane, self.combSize.value() / 100.0)
                    p = self.curves[self.active()][1][self.sel_pt]
                    m = min(range(len(pts)), key=lambda n: (pts[n] - p).Length)
                    radius = (f"{1.0 / abs(kap[m]) / UNIT:.2f} m" if abs(kap[m]) > 1e-9 else "straight")
                    slope = (ang[m] + 90.0) % 180.0 - 90.0
                    text = (f"Comb: {what}. Inflection points: {len(infl)}. "
                            f"Near P{self.sel_pt + 1}: slope {slope:.1f}°, radius {radius}.")
            lines = [Part.makeLine(a, b) for a, b in teeth[::4] if (a - b).Length > 1e-3]
            lines += [Part.makeLine(a[1], b[1]) for a, b in zip(teeth, teeth[1:])
                      if (a[1] - b[1]).Length > 1e-3]
            comb.Shape = Part.makeCompound(lines)
            marks.Shape = Part.makeCompound([Part.Vertex(v) for v in infl])
            for o in (comb, marks):
                if o.ViewObject:
                    o.ViewObject.Visibility = self.combBox.isChecked()
            self.combInfo.setText(text)
        except Exception as e:
            App.Console.PrintError(f"Curvature comb: {e}\n")

    # ---- active point ----
    def _highlight(self):
        self.update_line()
        for kk, b in enumerate(self.rowlabels):
            try:
                b.setStyleSheet(HIGHLIGHT if kk == self.sel_pt else "")
            except RuntimeError:
                pass

    def set_active_point(self, k, focus=False):
        ci = self.active()
        pts = self.curves[ci][1]
        k = max(0, min(int(k), len(pts) - 1))
        self.sel_pt = k
        self.ptBox.blockSignals(True)
        self.ptBox.setCurrentIndex(k)
        self.ptBox.blockSignals(False)
        self._highlight()
        try:
            set_marker(self.hull.Document, pts[k])
        except Exception as e:
            App.Console.PrintError(f"Marker: {e}\n")
        if focus:
            sp = self.rowspins.get(k)
            if sp is not None:
                def _f(sp=sp):
                    try:
                        sp.setFocus()
                        sp.selectAll()
                    except RuntimeError:
                        pass
                QtCore.QTimer.singleShot(0, _f)

    def on_pt_box(self, i):
        if i >= 0:
            self.set_active_point(i, focus=True)

    def _on_focus(self, _old, new):
        if self._closed:
            return
        w = new
        while w is not None:
            try:
                k = w.property("pt")
                if k is not None:
                    if int(k) != self.sel_pt:
                        self.set_active_point(int(k))
                    return
                w = w.parentWidget()
            except RuntimeError:
                return

    def goto_point(self, ci, k):
        """Make curve ci / point k active: select the section, show the row, focus its first input."""
        self.curveBox.blockSignals(True)
        self.curveBox.setCurrentIndex(ci)
        self.curveBox.blockSignals(False)
        self.sel_pt = k
        self.build_editor(fit_view=False)          # keep the user's 3D view
        self.set_active_point(k, focus=True)
        self.note.setText(f"Selected: {self.label(ci)}, point P{k+1}.\n" + self.HINT)
        if callable(self.on_pick):
            try:
                self.on_pick()
            except Exception:
                pass

    # ---- picking in the 3D view (double-click) ----
    def _install_pick(self):
        try:
            self._view = Gui.ActiveDocument.ActiveView
            self._cb = self._view.addEventCallback("SoMouseButtonEvent", self._on_mouse)
        except Exception as e:
            self._view = None
            self._cb = None
            App.Console.PrintWarning(f"Double-click picking not available: {e}\n")

    def _remove_pick(self):
        if self._view is not None and self._cb is not None:
            try:
                self._view.removeEventCallback("SoMouseButtonEvent", self._cb)
            except Exception:
                pass
        self._view = None
        self._cb = None

    def _on_mouse(self, info):
        try:
            if info.get("Button") != "BUTTON1" or info.get("State") != "DOWN":
                return
            if info.get("ShiftDown") or info.get("CtrlDown") or info.get("AltDown"):
                self._last_click = None
                return
            if self._closed or Gui.ActiveDocument is None or Gui.ActiveDocument.Document != self.hull.Document:
                return
            pos = info["Position"]
            now = time.time()
            last, self._last_click = self._last_click, (now, pos)
            interval = QtWidgets.QApplication.doubleClickInterval() / 1000.0
            if last is None or now - last[0] > interval:
                return
            if math.hypot(pos[0] - last[1][0], pos[1] - last[1][1]) > 6 * _dpr():
                return
            self._last_click = None
            hit = self.pick_point(pos)
            if hit is not None:
                ci, k = hit
                QtCore.QTimer.singleShot(0, lambda: self._goto_safe(ci, k))
        except Exception:
            if not self._pick_error_shown:
                self._pick_error_shown = True
                App.Console.PrintError("Hull double-click pick failed:\n" + traceback.format_exc() + "\n")

    def _goto_safe(self, ci, k):
        try:
            if not self._closed and ci < len(self.curves) and k < len(self.curves[ci][1]):
                self.goto_point(ci, k)
        except Exception:
            App.Console.PrintError("Hull goto point failed:\n" + traceback.format_exc() + "\n")

    def pick_point(self, pos):
        """Finds the control point nearest to the click (screen distance). Returns (curve, point) or None."""
        view = self._view
        sx, sy = float(pos[0]), float(pos[1])
        dpr = _dpr()
        tol = PICK_RADIUS_PX * dpr
        cands = [(ci, k, p) for ci, (_t, pts, _m) in enumerate(self.curves) for k, p in enumerate(pts)]

        # 1) project all points to the screen. The mapping between click coordinates and projected
        #    coordinates is calibrated with two reference points, so y direction and HiDPI scaling
        #    do not matter.
        proj = getattr(view, "getPointOnViewport", None) or getattr(view, "getPointOnScreen", None)
        if proj is not None:
            try:
                pa = proj(view.getPoint(int(sx), int(sy)))
                pb = proj(view.getPoint(int(sx) + 100, int(sy) + 100))
                dx, dy = float(pb[0] - pa[0]), float(pb[1] - pa[1])
                if abs(dx) > 1.0 and abs(dy) > 1.0:
                    kx, ky = 100.0 / dx, 100.0 / dy
                    hits = []
                    for ci, k, p in cands:
                        q = proj(Vector(p))
                        hits.append((math.hypot((q[0] - pa[0]) * kx, (q[1] - pa[1]) * ky), ci, k))
                    hits.sort()
                    if hits[0][0] > tol:
                        return None
                    # points of the active curve win if they are about as close as the best one
                    ca = self.active()
                    own = [h for h in hits if h[1] == ca]
                    if own and own[0][0] <= min(tol, hits[0][0] + 3 * dpr):
                        return own[0][1], own[0][2]
                    return hits[0][1], hits[0][2]
            except Exception:
                pass

        # 2) fallback: what is picked under the cursor
        try:
            info = view.getObjectInfo((int(sx), int(sy)))
            if info and "x" in info:
                p = Vector(info["x"], info["y"], info["z"])
                limit = max(MIN_GAP, 0.01 * self.hull.Shape.BoundBox.DiagonalLength)
                best = min(cands, key=lambda c: (c[2] - p).Length)
                if (best[2] - p).Length <= limit:
                    return best[0], best[1]
        except Exception:
            pass
        return None

    # ---- events ----
    def on_degree(self, i):
        self.hull.Degree = i + 1
        self.status.setText(rebuild(self.hull, self.active(), self.sel_pt))
        self.update_comb()

    def on_ctrl(self, on):
        self.hull.ControlPoints = bool(on)
        self.status.setText(rebuild(self.hull, self.active(), self.sel_pt))
        self.update_comb()

    def on_end(self, _i=0):
        self.hull.EndCode = (self.endA.currentIndex() + 2 * self.endB.currentIndex()
                             + (int(self.hull.EndCode) & 4))
        self.build_editor()

    def on_curve(self, _i=0):
        self.build_editor()

    def on_value(self, k, ax, v):
        ci = self.active()
        t, pts, _m = self.curves[ci]
        vec = Vector(pts[k])
        setattr(vec, "xyz"[ax], v * UNIT)
        pts[k] = vec
        self.sel_pt = k
        set_points(self.hull, self.curves)
        self.status.setText(rebuild(self.hull, ci, k))
        self._highlight()
        self.ptBox.blockSignals(True)
        self.ptBox.setCurrentIndex(k)
        self.ptBox.blockSignals(False)

    def on_mom(self, k, comp, val):
        ci = self.active()
        _t, _p, moms = self.curves[ci]
        m = Vector(moms[k])
        setattr(m, comp, val)
        moms[k] = m
        self.sel_pt = k
        set_moms(self.hull, self.curves)
        self.status.setText(rebuild(self.hull, ci, k))
        self._highlight()

    def on_station(self, v):
        ci = self.active()
        t, pts, moms = self.curves[ci]
        delta = v * UNIT - mean_x(pts)
        self.curves[ci] = (t, [Vector(p.x + delta, p.y, p.z) for p in pts], moms)
        set_points(self.hull, self.curves)
        self.curveBox.setItemText(ci, self.label(ci))
        for k, sp in self.xcells:
            sp.setValue(self.curves[ci][1][k].x / UNIT)
        self.update_line()
        self.status.setText(rebuild(self.hull, ci, self.sel_pt))

    def on_insert(self):
        us = [mean_x(p) / UNIT for _t, p, _m in self.curves]
        if len(us) < 3 or any(us[i + 1] <= us[i] for i in range(len(us) - 1)):
            self.status.setText("Insertion needs at least 3 curves, ascending in x.")
            return
        dlg = InsertDialog(self.form, us, self.active())
        ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
        if not ok or dlg.x_mm is None:
            return
        try:
            idx = insert_curve(self.curves, int(self.hull.EndCode), dlg.x_mm)
        except Exception as e:
            self.status.setText(f"Insertion failed: {e}")
            return
        set_curves(self.hull, self.curves)
        self.fill_curves(idx)
        self.note.setText(f"Support curve {idx + 1} inserted at x = {mean_x(self.curves[idx][1]) / UNIT:.3f} m "
                          f"({self.curves[idx][0]}), hull practically unchanged. (Dimensions in m)")

    def on_delete(self):
        ci = self.active()
        if ci in (0, len(self.curves) - 1):
            self.status.setText("The first and the last curve cannot be deleted.")
            return
        if len(self.curves) <= 3:
            self.status.setText("At least 3 support curves must remain.")
            return
        if QtWidgets.QMessageBox.question(
                self.form, "Delete curve", f"{self.label(ci)}\nreally delete?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        del self.curves[ci]
        set_curves(self.hull, self.curves)
        self.fill_curves(ci - 1)
        self.note.setText("Support curve deleted. (Dimensions in m)")

    def _points_changed(self, k, text):
        set_curves(self.hull, self.curves)
        self.sel_pt = k
        for i in range(len(self.curves)):                # mean x of L/G curves may have moved
            self.curveBox.setItemText(i, self.label(i))
        self.build_editor(fit_view=False)                # keep the user's 3D view
        self.note.setText(text)

    def on_insert_point(self):
        k = self.sel_pt
        try:
            new = insert_point(self.curves, k)
        except ValueError as e:
            self.status.setText(f"Insertion failed: {e}")
            return
        self._points_changed(new, f"Point P{new + 1} inserted between the former P{k + 1} and P{k + 2} "
                                  f"in all {len(self.curves)} curves.")

    def on_delete_point(self):
        k = self.sel_pt
        hint = "\nThis is the first point (keel): the hull may then be open at the centre plane." if k == 0 else ""
        if QtWidgets.QMessageBox.question(
                self.form, "Delete point", f"Delete P{k + 1} from all {len(self.curves)} curves?{hint}",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        try:
            new = delete_point(self.curves, k)
        except ValueError as e:
            self.status.setText(f"Deletion failed: {e}")
            return
        self._points_changed(new, f"Point P{k + 1} deleted from all curves.")

    def on_concept(self):
        res = hull_templates.ask(self.form, QtWidgets)
        if res is None:
            return
        key, L, B, T, D, R, pmb = res
        if key == "sy":
            raw, code = hull_templates.scale_demo(DEMO, L, B, T, D)
        else:
            raw, code = hull_templates.generate(key, L, B, T, D, R, pmb)
        curves = [(t, [Vector(x * UNIT, y * UNIT, z * UNIT) for x, y, z in pts], [Vector() for _ in pts])
                  for t, pts in raw]
        self._load_curves(curves, DEGREE, code)
        self.set_view(1, lock=False)
        self.note.setText(f"New hull: {len(curves)} curves, {len(curves[0][1])} points each. (Dimensions in m)")

    def on_scratch(self):
        res = hull_templates.ask_scratch(self.form, QtWidgets)
        if res is None:
            return
        raw, code = res
        curves = [(t, [Vector(x * UNIT, y * UNIT, z * UNIT) for x, y, z in pts], [Vector() for _ in pts])
                  for t, pts in raw]
        self._load_curves(curves, DEGREE, code)
        self.note.setText(f"Empty table: {len(curves)} curves, {len(curves[0][1])} points each. "
                          "P1 = keel, last point = deck. (Dimensions in m)")

    def _load_curves(self, curves, degree, code):
        """Replace all support curves of the hull and refresh the panel."""
        set_curves(self.hull, curves)
        self.hull.Degree = degree
        self.hull.ControlPoints = True
        self.hull.EndCode = code
        self.curves = get_curves(self.hull)
        for w, val in ((self.degBox, degree - 1), (self.endA, code & 1), (self.endB, (code >> 1) & 1)):
            w.blockSignals(True)
            w.setCurrentIndex(val)
            w.blockSignals(False)
        self.ctrl.blockSignals(True)
        self.ctrl.setChecked(True)
        self.ctrl.blockSignals(False)
        self.sel_pt = 0
        self.fill_curves(0)

    def on_import(self):
        res = QtWidgets.QFileDialog.getOpenFileName(
            self.form, "Select AutoYacht file", "", "All files (*)")
        path = res[0] if isinstance(res, (tuple, list)) else res
        if not path:
            return
        unit, ok = QtWidgets.QInputDialog.getItem(
            self.form, "Unit", "Dimensions in the file:", ["Metres", "Feet", "Millimetres"], 0, False)
        if not ok:
            return
        f = {"Metres": 1000.0, "Feet": 304.8, "Millimetres": 1.0}[unit]
        flip = QtWidgets.QMessageBox.question(
            self.form, "x axis",
            "AutoYacht puts the bow at x=0 and the stern at +x.\nMirror x so that the bow is at +x?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes
        try:
            name, curves, degree, code, tail = import_autoyacht(path, f, flip)
        except Exception as e:
            self.status.setText(f"Import failed: {e}")
            return
        self._load_curves(curves, degree, code)
        self.note.setText(
            f"Imported: {name}, {len(curves)} curves, order {degree}. Edge codes from the file tail "
            f"'{' '.join(tail)}' GUESSED (positions 3/4): please compare with AutoYacht. (Dimensions in m)")

    def _close(self):
        if not self._closed:
            self._closed = True
            self._remove_pick()
            QtWidgets.QApplication.instance().removeEventFilter(self._keys)
            try:
                QtWidgets.QApplication.instance().focusChanged.disconnect(self._on_focus)
            except Exception:
                pass
        try:
            doc = self.hull.Document
        except (ReferenceError, AttributeError):
            return True
        hide_helpers(doc)
        
        try:                                        # let an existing deck / transom follow the edited hull
            from additional_structure import refresh_all
            refresh_all(doc)
        except ImportError:
            pass
        except Exception:                           # a failing refresh must not block closing the panel
            App.Console.PrintError("additional_structure refresh failed:\n"
                                   + traceback.format_exc() + "\n")
        doc.recompute()
        return True

    def accept(self):
        return self._close()

    def reject(self):
        return self._close()


# ================= Start (now controlled by the workbench) =================

def ensure_hull(doc=None):
    """Get the hull or create the demo. Returns the hull object."""
    if doc is None:
        doc = App.ActiveDocument
    if doc is None:
        doc = App.newDocument("AutoYacht")
    h = find_hull(doc)
    if REBUILD or h is None or not hasattr(h, "Types"):
        h = create_hull(doc, demo_curves(), DEGREE)
    else:
        add_props(h)                                   # migrates old German prop names
    msg = rebuild(h)
    App.Console.PrintMessage(h.Name + ": " + ("OK" if not msg else msg) + "\n")
    return h
