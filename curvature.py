# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Longitudinal Fairness Analysis
FreeCAD 1.1.3

Source object: hull ('hull' / 'Rumpf')
Geometry: existing hull surface (no solid required)

Generates longitudinal isoparameter curves directly on the surface.
For hulls lofted in chunks (hull.py: CHUNK=6) ALL hull faces are
evaluated — not only the largest one. Tiny faces (< 1 % of the
largest) are skipped (trim artifacts, holes).

Colour coding by signed normal curvature:
Concave:  Yellow -> Red
Flat:     Green
Convex:   Blue -> Violet

No sections, no frames.
"""

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Vector
import math


# ==================================================
# PARAMETERS
# ==================================================

N_DIVISIONS = 100       # 12 intervals = 13 longitudinals
N_SAMPLES = 300         # sample points per longitudinal

N_COLOR_CLASSES = 16    # colour classes

AUTO_SCALE = True       # determine curvature scale automatically
KMAX = 0.002            # only if AUTO_SCALE = False (1/mm)

FLAT_LIMIT = 0.08       # green zone
LINE_WIDTH = 3.0

GROUP_NAME = "FairLong_Group"
OBJECT_PREFIX = "FairLongSeg_"

# Faces smaller than MIN_AREA_FRAC * (largest face) are skipped
# (trim artifacts, holes, tiny leftover patches). 1 % is a good default.
MIN_AREA_FRAC = 0.01


# ==================================================
# HELPERS
# ==================================================

def remove_old(doc):

    for obj in list(doc.Objects):
        if obj.Name.startswith(OBJECT_PREFIX):
            doc.removeObject(obj.Name)

    old_group = doc.getObject(GROUP_NAME)

    if old_group:
        doc.removeObject(old_group.Name)


def curve_points(curve, first, last):

    try:
        edge = curve.toShape(first, last)
        return edge.discretize(Number=N_SAMPLES)
    except Exception:
        return []


def curve_x_range(curve, first, last):

    pts = curve_points(curve, first, last)

    if len(pts) < 2:
        return 0.0

    return max(p.x for p in pts) - min(p.x for p in pts)


# ==================================================
# DETECT PARAMETER DIRECTION
# ==================================================

def determine_direction(face, log=None):

    surface = face.Surface

    u0, u1, v0, v1 = face.ParameterRange

    score_u = []
    score_v = []

    # Curves with constant U, varying V
    for i in range(1, 6):

        u = u0 + (u1 - u0) * i / 6.0

        try:
            c = surface.uIso(u)
            score_u.append(curve_x_range(c, v0, v1))
        except Exception:
            pass

    # Curves with constant V, varying U
    for i in range(1, 6):

        v = v0 + (v1 - v0) * i / 6.0

        try:
            c = surface.vIso(v)
            score_v.append(curve_x_range(c, u0, u1))
        except Exception:
            pass

    su = sum(score_u) / len(score_u) if score_u else 0
    sv = sum(score_v) / len(score_v) if score_v else 0

    if log is not None:
        log("    X-extent const. U: {:.2f}  const. V: {:.2f}"
            .format(su, sv))

    if max(su, sv) < 1e-6:
        raise Exception(
            "No longitudinal parameter direction found."
        )

    if su >= sv:
        return "U", u0, u1, v0, v1

    return "V", v0, v1, u0, u1


# ==================================================
# CURVATURE
# ==================================================

def curvature_values(pts, face, mode, fixed, start, end):

    result = []

    n = len(pts)

    for i in range(1, n - 1):

        p0 = pts[i - 1]
        p1 = pts[i]
        p2 = pts[i + 1]

        d1 = p1.sub(p0)
        d2 = p2.sub(p1)

        l1 = d1.Length
        l2 = d2.Length

        if min(l1, l2) < 1e-8:
            result.append(0.0)
            continue

        t1 = d1.normalize()
        t2 = d2.normalize()

        ds = (l1 + l2) * 0.5

        # curvature vector
        kv = t2.sub(t1)
        kv = kv.multiply(1.0 / ds)

        # corresponding surface parameter
        param = start + (end - start) * i / (n - 1)

        try:

            if mode == "U":
                normal = face.normalAt(fixed, param)
            else:
                normal = face.normalAt(param, fixed)

            k = kv.dot(normal)

        except Exception:
            k = 0.0

        result.append(k)

    return result


# ==================================================
# COLOUR CLASSES
# ==================================================

def lerp(a, b, t):

    return tuple(
        a[i] + (b[i] - a[i]) * t
        for i in range(3)
    )


def color_for(k, scale):

    if scale <= 1e-15:
        return (0.0, 0.7, 0.1)

    m = min(1.0, abs(k) / scale)

    if m < FLAT_LIMIT:
        return (0.0, 0.7, 0.1)

    m = (m - FLAT_LIMIT) / (1.0 - FLAT_LIMIT)

    if k < 0:
        return lerp(
            (1.0, 1.0, 0.0),
            (1.0, 0.0, 0.0),
            m
        )

    if m < 0.5:
        return lerp(
            (0.0, 0.7, 0.1),
            (0.0, 0.0, 1.0),
            m * 2.0
        )

    return lerp(
        (0.0, 0.0, 1.0),
        (0.7, 0.0, 0.8),
        (m - 0.5) * 2.0
    )


def color_class(k, scale):

    if scale <= 1e-15:
        return 0

    m = abs(k) / scale

    if m < FLAT_LIMIT:
        return 0

    level = int(
        (m - FLAT_LIMIT)
        / (1.0 - FLAT_LIMIT)
        * (N_COLOR_CLASSES - 1)
    )

    level = max(
        0,
        min(N_COLOR_CLASSES - 1, level)
    )

    return -(level + 1) if k < 0 else level + 1


# ==================================================
# CREATE COLOUR SEGMENTS
# ==================================================

def create_segment(doc, group, pts, cls, scale, counter):

    if len(pts) < 2:
        return counter

    obj = doc.addObject(
        "Part::Feature",
        OBJECT_PREFIX + "{:05d}".format(counter)
    )

    obj.Label = "Longitudinal"

    obj.Shape = Part.makePolygon(pts)

    col = color_for(
        cls * scale / N_COLOR_CLASSES,
        scale
    ) if cls != 0 else (0.0, 0.7, 0.1)

    obj.ViewObject.LineColor = col
    obj.ViewObject.ShapeColor = col
    obj.ViewObject.LineWidth = LINE_WIDTH

    group.addObject(obj)

    return counter + 1


def process_longitudinal(
    doc, group, pts, curvatures, scale, counter
):

    if len(pts) < 3:
        return counter

    if len(curvatures) != len(pts) - 2:
        return counter

    classes = [
        color_class(k, scale)
        for k in curvatures
    ]

    current_class = classes[0]

    current_points = [pts[0], pts[1]]

    for i in range(1, len(classes)):

        point = pts[i + 1]

        if classes[i] == current_class:

            current_points.append(point)

        else:

            current_points.append(point)

            counter = create_segment(
                doc, group,
                current_points,
                current_class,
                scale,
                counter
            )

            current_class = classes[i]

            current_points = [
                pts[i + 1],
                pts[i + 1]
            ]

    current_points.append(pts[-1])

    counter = create_segment(
        doc, group,
        current_points,
        current_class,
        scale,
        counter
    )

    return counter


# ==================================================
# MAIN PROGRAM  (delegates to run_analysis)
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


# ================= PANEL =================
try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets


class CurvaturePanel:
    def __init__(self, doc=None):
        self.doc = doc
        self.form = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.form)

        info = QtWidgets.QLabel(
            "Longitudinal fairness analysis on the hull surface.\n"
            "Yellow→Red = concave, Green = flat, Blue→Violet = convex.\n"
            "All hull faces are evaluated; tiny faces "
            "(< 1 % of the largest) are skipped."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        f = QtWidgets.QFormLayout()
        self.ndiv = QtWidgets.QSpinBox(); self.ndiv.setRange(1, 500)
        self.ndiv.setValue(N_DIVISIONS)
        f.addRow("Number of longitudinals − 1:", self.ndiv)

        self.nsamp = QtWidgets.QSpinBox(); self.nsamp.setRange(20, 5000)
        self.nsamp.setValue(N_SAMPLES)
        f.addRow("Sample points per longitudinal:", self.nsamp)

        self.ncol = QtWidgets.QSpinBox(); self.ncol.setRange(2, 128)
        self.ncol.setValue(N_COLOR_CLASSES)
        f.addRow("Colour classes:", self.ncol)

        self.autoscale = QtWidgets.QCheckBox(
            "Auto scale (95 % quantile)")
        self.autoscale.setChecked(AUTO_SCALE)
        f.addRow(self.autoscale)

        self.kmax = QtWidgets.QDoubleSpinBox()
        self.kmax.setDecimals(6); self.kmax.setRange(0.0, 1.0)
        self.kmax.setSingleStep(0.0001); self.kmax.setValue(KMAX)
        f.addRow("Kmax (1/mm):", self.kmax)

        self.flat = QtWidgets.QDoubleSpinBox()
        self.flat.setDecimals(3); self.flat.setRange(0.0, 0.99)
        self.flat.setSingleStep(0.01); self.flat.setValue(FLAT_LIMIT)
        f.addRow("Flat limit:", self.flat)

        self.lw = QtWidgets.QDoubleSpinBox()
        self.lw.setRange(0.1, 20.0); self.lw.setSingleStep(0.5)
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

    def accept(self): return True
    def reject(self): return True


# ==================================================
# CORE
# ==================================================

def run_analysis(doc, n_divisions, n_samples, n_color_classes,
                 auto_scale, kmax, flat_limit, line_width, log=print):
    global N_DIVISIONS, N_SAMPLES, N_COLOR_CLASSES, AUTO_SCALE, KMAX, FLAT_LIMIT, LINE_WIDTH
    N_DIVISIONS, N_SAMPLES, N_COLOR_CLASSES = n_divisions, n_samples, n_color_classes
    AUTO_SCALE, KMAX, FLAT_LIMIT, LINE_WIDTH = auto_scale, kmax, flat_limit, line_width

    if doc is None:
        doc = App.ActiveDocument
    if doc is None:
        log("No document!"); return

    hull = doc.getObject("hull") or doc.getObject("Rumpf")
    if hull is None or hull.Shape.isNull():
        log("Hull not found ('hull' / 'Rumpf')."); return

    faces = hull.Shape.Faces
    if not faces:
        log("Hull contains no faces!"); return

    # ---- Evaluate ALL relevant faces ---------------------------------
    # Hulls lofted in chunks (hull.py: CHUNK=6) consist of several
    # faces. Taking only the largest one (old logic) showed only a
    # portion of the hull.
    faces_sorted = sorted(faces, key=lambda f: -f.Area)
    largest = faces_sorted[0].Area
    faces_to_process = [
        f for f in faces_sorted if f.Area >= largest * MIN_AREA_FRAC
    ]

    log("Hull has {} face(s); processing {} (>= {:.0f} % of the largest)."
        .format(len(faces), len(faces_to_process), MIN_AREA_FRAC * 100))

    remove_old(doc)
    group = doc.addObject("App::DocumentObjectGroup", GROUP_NAME)

    lines = []
    faces_ok = 0
    for fi, face in enumerate(faces_to_process):
        try:
            mode, a0, a1, b0, b1 = determine_direction(face, log=log)
        except Exception as e:
            log("  Face {}/{} (A={:.2f} m²): {}"
                .format(fi + 1, len(faces_to_process),
                        face.Area / 1e6, e))
            continue
        faces_ok += 1
        log("  Face {}/{}: A={:.2f} m², mode={}"
            .format(fi + 1, len(faces_to_process),
                    face.Area / 1e6, mode))

        for i in range(N_DIVISIONS + 1):
            fixed = a0 + (a1 - a0) * i / N_DIVISIONS
            try:
                if mode == "U":
                    curve = face.Surface.uIso(fixed)
                else:
                    curve = face.Surface.vIso(fixed)
                pts = curve_points(curve, b0, b1)
            except Exception:
                continue
            if len(pts) < 3:
                continue
            curv = curvature_values(pts, face, mode, fixed, b0, b1)
            if curv:
                lines.append((pts, curv))

    log("  {} face(s) evaluated successfully, {} longitudinal(s)."
        .format(faces_ok, len(lines)))

    if not lines:
        log("No longitudinals generated.")
        doc.removeObject(group.Name); return

    # ---- Curvature scale --------------------------------------------
    all_values = sorted(
        abs(k) for _p, vs in lines for k in vs if abs(k) > 1e-12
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

    # ---- Create segments --------------------------------------------
    counter = 0
    for pts, curv in lines:
        counter = process_longitudinal(
            doc, group, pts, curv, scale, counter
        )

    doc.recompute()
    if hull.ViewObject:
        hull.ViewObject.Visibility = False
    try:
        Gui.activeDocument().activeView().fitAll()
    except Exception:
        pass

    log("Done: {} longitudinal(s), {} segment(s)."
        .format(len(lines), counter))
