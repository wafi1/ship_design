# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Longitudinal Fairness Analysis
FreeCAD 1.1.3

Source object: hull ('hull' / 'Rumpf')
Evaluates continuous longitudinal lines from aft to bow directly from the
hull's spline definition (ignoring CHUNK=6 loft patch boundaries).

Colour coding by signed normal curvature:
Concave:  Yellow -> Red
Flat:     Green
Convex:   Blue -> Violet
"""

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Vector

try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets


# ==================================================
# PARAMETERS
# ==================================================

N_DIVISIONS = 14        # 14 intervals = 15 continuous longitudinals
N_SAMPLES = 400         # sample points per longitudinal
N_COLOR_CLASSES = 16    # colour classes

AUTO_SCALE = True       # determine curvature scale automatically
KMAX = 0.002            # only if AUTO_SCALE = False (1/mm)

FLAT_LIMIT = 0.08       # green zone
LINE_WIDTH = 3.0

GROUP_NAME = "FairLong_Group"
OBJECT_PREFIX = "Longitudinal_"


# ==================================================
# HELPERS
# ==================================================

def remove_old(doc):
    for obj in list(doc.Objects):
        if obj.Name.startswith(OBJECT_PREFIX) or obj.Name.startswith("FairLongSeg_"):
            doc.removeObject(obj.Name)

    old_group = doc.getObject(GROUP_NAME)
    if old_group:
        doc.removeObject(old_group.Name)


def _mean_x(pts):
    return sum(p.x for p in pts) / len(pts)


def _cubic_M(u, v, e0, slope0, e1, slope1):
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
    for i in range(1, n):
        w = sub[i] / diag[i - 1]
        diag[i] -= w * sup[i - 1]
        rhs[i] -= w * rhs[i - 1]
    M = [0.0] * n
    M[-1] = rhs[-1] / diag[-1]
    for i in range(n - 2, -1, -1):
        M[i] = (rhs[i] - sup[i] * M[i + 1]) / diag[i]
    return M


def _cubic_eval(u, v, M, t):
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


def _pchip_slopes(u, v):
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


def _hermite_eval(u, v, d, t):
    n = len(u)
    i = n - 2
    for j in range(n - 1):
        if t <= u[j + 1]:
            i = j
            break
    h = u[i + 1] - u[i]
    s = (t - u[i]) / h
    return ((1 + 2 * s) * (1 - s) ** 2 * v[i] +
            s * (1 - s) ** 2 * h * d[i] +
            s * s * (3 - 2 * s) * v[i + 1] +
            s * s * (s - 1) * h * d[i + 1])


def _section_curve(pts, degree, poles):
    n = len(pts)
    d = max(1, min(degree, n - 1))
    if d == 1:
        return Part.makePolygon(pts).Edges[0].Curve
    bs = Part.BSplineCurve()
    if poles:
        mults = [d + 1] + [1] * (n - d - 1) + [d + 1]
        knots = [float(k) for k in range(n - d + 1)]
        bs.buildFromPolesMultsKnots(pts, mults, knots, False, d)
    elif d == 2:
        bs.approximate(Points=pts, DegMin=2, DegMax=2, Tolerance=0.01, Continuity="C1")
    else:
        bs.interpolate(pts)
    return bs


def generate_continuous_longitudinals(hull, n_divisions, n_samples):
    """Generates continuous longitudinal point lists from aft to bow."""
    n_long = n_divisions + 1
    pts_all = list(hull.SupportPoints)
    mom_all = list(getattr(hull, "Moments", []))
    if len(mom_all) < len(pts_all):
        mom_all += [Vector()] * (len(pts_all) - len(mom_all))

    curves = []
    idx = 0
    for t, cnt in zip(hull.Types, hull.Counts):
        curves.append((t, pts_all[idx:idx + cnt], mom_all[idx:idx + cnt]))
        idx += cnt

    u = [_mean_x(p) for _, p, _ in curves]
    n_pt = len(curves[0][1])
    code = int(hull.EndCode)
    s0, s1 = bool(code & 1), bool(code & 2)
    e_first, e_last = curves[0][2], curves[-1][2]

    cols = []
    for k in range(n_pt):
        xs = [c[1][k].x for c in curves]
        ys = [c[1][k].y for c in curves]
        zs = [c[1][k].z for c in curves]
        cols.append((
            xs, ys, zs,
            _pchip_slopes(u, xs),
            _cubic_M(u, ys, e_first[k].y, s0, e_last[k].y, s1),
            _cubic_M(u, zs, e_first[k].z, s0, e_last[k].z, s1),
        ))

    bb = hull.Shape.BoundBox
    xmin_trim, xmax_trim = bb.XMin - 1.0, bb.XMax + 1.0

    deg = int(hull.Degree)
    poles = bool(getattr(hull, "ControlPoints", True))

    ts = [u[0] + (u[-1] - u[0]) * i / max(1, n_samples - 1) for i in range(n_samples)]
    long_lines = [[] for _ in range(n_long)]

    for t in ts:
        sec_pts = [
            Vector(_hermite_eval(u, xs, Mx, t),
                   _cubic_eval(u, ys, My, t),
                   _cubic_eval(u, zs, Mz, t))
            for xs, ys, zs, Mx, My, Mz in cols
        ]
        crv = _section_curve(sec_pts, deg, poles)
        p0, p1 = crv.FirstParameter, crv.LastParameter
        for j in range(n_long):
            v = p0 + (p1 - p0) * j / max(1, n_long - 1)
            pt = crv.value(v)
            if xmin_trim <= pt.x <= xmax_trim:
                long_lines[j].append(pt)

    return [pts for pts in long_lines if len(pts) >= 5]


# ==================================================
# CURVATURE & COLOURS
# ==================================================

def compute_curvatures(pts):
    """Signed normal curvature along a continuous longitudinal."""
    n = len(pts)
    raw_k = [0.0] * n
    for i in range(1, n - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        d1 = p1.sub(p0)
        d2 = p2.sub(p1)
        l1, l2 = d1.Length, d2.Length
        if min(l1, l2) < 1e-8:
            continue
        t1, t2 = d1.normalize(), d2.normalize()
        ds = 0.5 * (l1 + l2)
        kv = (t2.sub(t1)).multiply(1.0 / ds)

        outward = Vector(0.0, 1.0, -0.3).normalize()
        raw_k[i] = kv.dot(outward)

    raw_k[0] = raw_k[1]
    raw_k[-1] = raw_k[-2]

    smooth_k = list(raw_k)
    for i in range(1, n - 1):
        smooth_k[i] = 0.25 * raw_k[i - 1] + 0.5 * raw_k[i] + 0.25 * raw_k[i + 1]
    return smooth_k


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def color_for(k, scale):
    if scale <= 1e-15:
        return (0.0, 0.7, 0.1)

    m = min(1.0, abs(k) / scale)
    if m < FLAT_LIMIT:
        return (0.0, 0.7, 0.1)

    m = (m - FLAT_LIMIT) / (1.0 - FLAT_LIMIT)

    if k < 0:
        return lerp((1.0, 1.0, 0.0), (1.0, 0.0, 0.0), m)

    if m < 0.5:
        return lerp((0.0, 0.7, 0.1), (0.0, 0.0, 1.0), m * 2.0)

    return lerp((0.0, 0.0, 1.0), (0.7, 0.0, 0.8), (m - 0.5) * 2.0)


def create_colored_longitudinal(doc, group, pts, curvatures, scale, idx):
    """Creates ONE continuous object per longitudinal with per-edge colours."""
    edges = []
    colors = []
    for i in range(len(pts) - 1):
        if (pts[i + 1] - pts[i]).Length < 1e-6:
            continue
        edges.append(Part.makeLine(pts[i], pts[i + 1]))
        k_mid = 0.5 * (curvatures[i] + curvatures[i + 1])
        colors.append(color_for(k_mid, scale))

    if not edges:
        return

    obj = doc.addObject("Part::Feature", f"{OBJECT_PREFIX}{idx:03d}")
    obj.Label = f"Longitudinal_{idx:03d}"
    obj.Shape = Part.Compound(edges)
    if obj.ViewObject:
        obj.ViewObject.LineWidth = LINE_WIDTH
        obj.ViewObject.LineColorArray = colors
        obj.ViewObject.DisplayMode = "Wireframe"
    group.addObject(obj)


# ==================================================
# MAIN PROGRAM & PANEL
# ==================================================

def main():
    doc = App.ActiveDocument
    if doc is None:
        App.Console.PrintError("No document!\n")
        return

    run_analysis(
        doc,
        n_divisions=N_DIVISIONS,
        n_samples=N_SAMPLES,
        n_color_classes=N_COLOR_CLASSES,
        auto_scale=AUTO_SCALE,
        kmax=KMAX,
        flat_limit=FLAT_LIMIT,
        line_width=LINE_WIDTH,
        log=App.Console.PrintMessage,
    )


class CurvaturePanel:
    def __init__(self, doc=None):
        self.doc = doc
        self.form = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.form)

        info = QtWidgets.QLabel(
            "Continuous longitudinal fairness analysis from aft to bow.\n"
            "Yellow -> Red = concave, Green = flat, Blue -> Violet = convex."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        f = QtWidgets.QFormLayout()
        self.ndiv = QtWidgets.QSpinBox()
        self.ndiv.setRange(1, 500)
        self.ndiv.setValue(N_DIVISIONS)
        f.addRow("Number of longitudinals - 1:", self.ndiv)

        self.nsamp = QtWidgets.QSpinBox()
        self.nsamp.setRange(20, 5000)
        self.nsamp.setValue(N_SAMPLES)
        f.addRow("Sample points per longitudinal:", self.nsamp)

        self.ncol = QtWidgets.QSpinBox()
        self.ncol.setRange(2, 128)
        self.ncol.setValue(N_COLOR_CLASSES)
        f.addRow("Colour classes:", self.ncol)

        self.autoscale = QtWidgets.QCheckBox("Auto scale (95 % quantile)")
        self.autoscale.setChecked(AUTO_SCALE)
        f.addRow(self.autoscale)

        self.kmax = QtWidgets.QDoubleSpinBox()
        self.kmax.setDecimals(6)
        self.kmax.setRange(0.0, 1.0)
        self.kmax.setSingleStep(0.0001)
        self.kmax.setValue(KMAX)
        f.addRow("Kmax (1/mm):", self.kmax)

        self.flat = QtWidgets.QDoubleSpinBox()
        self.flat.setDecimals(3)
        self.flat.setRange(0.0, 0.99)
        self.flat.setSingleStep(0.01)
        self.flat.setValue(FLAT_LIMIT)
        f.addRow("Flat limit:", self.flat)

        self.lw = QtWidgets.QDoubleSpinBox()
        self.lw.setRange(0.1, 20.0)
        self.lw.setSingleStep(0.5)
        self.lw.setValue(LINE_WIDTH)
        f.addRow("Line width:", self.lw)

        layout.addLayout(f)

        run = QtWidgets.QPushButton("Run curvature analysis")
        run.clicked.connect(self._run)
        layout.addWidget(run)

        self.log = QtWidgets.QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        layout.addWidget(self.log)

    def _run(self):
        try:
            run_analysis(
                self.doc,
                n_divisions=self.ndiv.value(),
                n_samples=self.nsamp.value(),
                n_color_classes=self.ncol.value(),
                auto_scale=self.autoscale.isChecked(),
                kmax=self.kmax.value(),
                flat_limit=self.flat.value(),
                line_width=self.lw.value(),
                log=self.log.append,
            )
        except Exception as e:
            self.log.append("Error: {}".format(e))

    def accept(self):
        return True

    def reject(self):
        return True


def run_analysis(doc, n_divisions, n_samples, n_color_classes,
                 auto_scale, kmax, flat_limit, line_width, log=print):
    global N_DIVISIONS, N_SAMPLES, N_COLOR_CLASSES, AUTO_SCALE, KMAX, FLAT_LIMIT, LINE_WIDTH
    N_DIVISIONS, N_SAMPLES, N_COLOR_CLASSES = n_divisions, n_samples, n_color_classes
    AUTO_SCALE, KMAX, FLAT_LIMIT, LINE_WIDTH = auto_scale, kmax, flat_limit, line_width

    if doc is None:
        doc = App.ActiveDocument
    if doc is None:
        log("No document!")
        return

    hull = doc.getObject("hull") or doc.getObject("Rumpf")
    if hull is None or hull.Shape.isNull():
        log("Hull not found ('hull' / 'Rumpf').")
        return

    if not hasattr(hull, "SupportPoints"):
        log("Hull has no SupportPoints property.")
        return

    remove_old(doc)
    group = doc.addObject("App::DocumentObjectGroup", GROUP_NAME)

    lines = generate_continuous_longitudinals(hull, N_DIVISIONS, N_SAMPLES)
    if not lines:
        log("No longitudinals generated.")
        doc.removeObject(group.Name)
        return

    curvs = [compute_curvatures(pts) for pts in lines]

    all_values = sorted(
        abs(k) for ks in curvs for k in ks if abs(k) > 1e-12
    )
    if AUTO_SCALE and all_values:
        scale = all_values[
            min(len(all_values) - 1, int(0.95 * (len(all_values) - 1)))
        ]
    else:
        scale = KMAX
    if scale < 1e-12:
        scale = KMAX

    log("Curvature scale: {:.8f} 1/mm".format(scale))

    for idx, (pts, ks) in enumerate(zip(lines, curvs), start=1):
        create_colored_longitudinal(doc, group, pts, ks, scale, idx)

    doc.recompute()
    if hull.ViewObject:
        hull.ViewObject.Visibility = False
    try:
        Gui.activeDocument().activeView().fitAll()
    except Exception:
        pass

    log("Done: {} continuous longitudinal(s) created.".format(len(lines)))
