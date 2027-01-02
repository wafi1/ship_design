# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>
"""Starting skeletons for hull.py. Pure geometry (metres); only the dialog needs Qt.
x = 0 stern, x = L bow (length over all), z = 0 design waterline, keel at z = -T.
Every curve of one concept has the same number of points, ordered keel -> deck."""

import json
import math
import os

# key, label, defaults (L, B, T, D, bilge radius, parallel midbody %)
CONCEPTS = (
    ("sy",     "Sailing yacht",                 (12.126, 3.944, 0.57, 1.545, 0.0, 0)),
    ("my",     "Motor yacht (hard chine)",      (14.0, 4.3, 0.9, 2.3, 0.0, 0)),
    ("bulb",   "Cargo, bulbous bow, prop boss", (163.48, 24.0, 9.0, 17.66, 3.0, 15)),
    ("nobulb", "Cargo, raked stem, prop boss",  (90.0, 14.0, 5.5, 8.0, 1.8, 30)),
    ("azipod", "Cargo, raked stem, azipod",     (90.0, 14.0, 5.5, 8.0, 1.8, 30)),
)

# ---- yachts: motor yacht as (x/L, [(y/(B/2), h)]), h < 0: fraction of T, h > 0: of freeboard
MY = [
    (0.00, [(0, -1.00), (.45, -.72), (.88, -.35), (.88, -.35), (.94, .40), (.95, .90)]),
    (0.30, [(0, -1.00), (.50, -.70), (.96, -.22), (.96, -.22), (.99, .45), (1.00, .95)]),
    (0.55, [(0, -0.97), (.47, -.64), (.93, -.08), (.93, -.08), (.99, .50), (1.00, 1.00)]),
    (0.75, [(0, -0.85), (.32, -.45), (.70, .12), (.70, .12), (.85, .60), (.92, 1.08)]),
    (0.88, [(0, -0.62), (.15, -.25), (.37, .28), (.37, .28), (.53, .68), (.65, 1.15)]),
]
MY_STEM = [(.930, -.35), (.945, -.05), (.955, .18), (.955, .18), (.975, .65), (1.0, 1.22)]

# ---- cargo: sections as [(y/(B/2), h)], h in units of T from the baseline;
#      ("f", a) = above the waterline: T + a * (D - T)
DK = ("f", 1.0)
TRANSOM = [(0, 1.04), (.12, 1.04), (.28, 1.05), (.45, 1.07), (.58, 1.10), (.66, ("f", .4)), (.74, DK)]
COUNTER = [(0, .80), (.05, .81), (.14, .83), (.28, .87), (.45, .93), (.62, ("f", .15)), (.86, DK)]
BOSS_AFT = [(0, .14), (.02, .16), (.055, .24), (.045, .37), (.012, .55), (.30, .98), (.88, DK)]
BOSS_FWD = [(0, .06), (.05, .08), (.09, .22), (.07, .40), (.05, .58), (.45, .95), (.92, DK)]
POD_AFT = [(0, .78), (.25, .78), (.52, .80), (.74, .86), (.84, .94), (.88, ("f", .25)), (.92, DK)]
POD_FWD = [(0, .28), (.22, .29), (.48, .34), (.72, .46), (.85, .68), (.92, 1.0), (.97, DK)]
AFT_SHOULDER = [(0, 0), (.30, 0), (.55, .04), (.82, .30), (.92, .62), (.96, 1.0), (.99, DK)]
FWD_SHOULDER = [(0, 0), (.42, 0), (.66, .02), (.82, .22), (.86, .55), (.90, 1.0), (.97, DK)]
FWD_PLAIN = [(0, 0), (.05, 0), (.11, .04), (.16, .25), (.19, .55), (.30, 1.0), (.55, DK)]
STEM_PLAIN = [(.955, 0), (.975, .03), (.980, .20), (.983, .45), (.987, .70), (.990, 1.0), (1.0, DK)]


def _bilge(R, b, D, mid_z):
    """25 midship points (y, height above baseline): flat, near-circular arc (5 quadratic segments), side."""
    n = 5
    step = math.pi / 2 / n
    d, rc = R * math.tan(step / 2), R / math.cos(step / 2)
    flat = b - R
    pts = [(0.0, 0.0), ((flat - d) / 2, 0.0), (flat - d, 0.0)]
    pts += [(flat + rc * math.sin((i + .5) * step), R - rc * math.cos((i + .5) * step)) for i in range(n)]
    pts.append((b, R + d))
    z0 = mid_z[8]
    pts += [(b, R + d + (h - z0) * (D - R - d) / (D - z0)) for h in mid_z[9:]]
    return pts


def bulb_hull(L, B, T, D, R, pmb):
    """Bulbous bow / shaft bossing hull from hull_bulb.json (reference 163.48 x 24.0 m, depth 17.66 m,
    draught 9.0 m), with adjustable main dimensions, bilge radius and parallel midbody."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "hull_bulb.json")) as f:
        data = json.load(f)

    def zh(h):                                  # reference height -> height above the new baseline
        return h * T / 9.0 if h <= 9.0 else T + (h - 9.0) * (D - T) / 8.66

    # parallel midbody: stretch/shrink between two fixed points, bow and stern keep their shape
    xa0, xf0, c = 63.5, 88.0, 75.75             # reference midbody (about 15 % of the length)
    half = max(5.0, min(30.0, float(pmb))) / 100.0 * 163.48 / 2
    old = [0.0, 30.0, xa0, xf0, 130.0, 163.48]
    new = [0.0, 30.0, c - half, c + half, 130.0, 163.48]

    def xmap(x):
        for i in range(len(old) - 1):
            if x <= old[i + 1]:
                break
        return new[i] + (x - old[i]) * (new[i + 1] - new[i]) / (old[i + 1] - old[i])

    sy = B / 24.0
    secs = [(ty, [(xmap(x) * L / 163.48, y * sy, zh(h)) for x, y, h in pts], pts) for ty, pts in data]

    # bilge radius: shift every section by the change of the midship arc, weighted by its fullness
    mid = next(p for ty, p in data if ty == "Q" and abs(p[0][0] - 77.5) < 0.1)
    mid_z = [zh(q[2]) for q in mid]
    ref = _bilge(3.0 * sy, B / 2, D, mid_z)
    cur = _bilge(R, B / 2, D, mid_z)
    out = []
    for ty, pts, src in secs:
        if ty == "Q":
            w = min(1.0, src[3][1] / 9.0)       # flat of bottom relative to midship
            pts = [(x, min(B / 2, max(0.0, y + w * (cur[k][0] - ref[k][0]))),
                    max(0.0, z + w * (cur[k][1] - ref[k][1]))) for k, (x, y, z) in enumerate(pts)]
        out.append((ty, [(x, y, z - T) for x, y, z in pts]))
    return out


def check(key, L, B, T, D, R, pmb):
    if key == "bulb" and not 5 <= pmb <= 30:
        raise ValueError("Parallel midbody of this concept must be between 5 % and 30 %")
    if D <= T:
        raise ValueError("Depth must be larger than the draught")
    if key in ("bulb", "nobulb", "azipod"):
        if key != "bulb" and D < 1.3 * T:
            raise ValueError("This concept needs depth >= 1.3 x draught (high transom)")
        if not 0.05 <= R <= min(0.33 * B, 0.65 * T):
            raise ValueError("Bilge radius must be between 0.05 m and min(0.33 B, 0.65 T)")


def generate(key, L, B, T, D, R=1.8, pmb=30):
    """Returns ([(type, [(x, y, z) in m])], end code). Code 4 = shape preserving longitudinals."""
    check(key, L, B, T, D, R, pmb)
    b2, F = B / 2.0, D - T
    if key == "bulb":
        return bulb_hull(L, B, T, D, R, pmb), 4

    if key == "my":
        def z(h):
            return h * (T if h < 0 else F)
        out = [("Q", [(x * L, y * b2, z(h)) for y, h in sec]) for x, sec in MY]
        out.append(("L", [(x * L, 0.0, z(h)) for x, h in MY_STEM]))
        return out, 4

    def z(h):                                   # cargo: height above baseline -> z from waterline
        return h[1] * F if isinstance(h, tuple) else (h - 1.0) * T

    def sec(x, table):
        return ("Q", [(x * L, y * b2, z(h)) for y, h in table])

    # midship: flat of bottom, bilge arc (two quadratic segments = near circle), vertical side
    t = R * (math.sqrt(2.0) - 1.0)
    flat = b2 - R
    upper = -T + R + t
    mid = [(0.0, -T), (flat - t, -T), (flat + t, -T), (b2, -T + R - t),
           (b2, upper), (b2, 0.5 * (upper + F)), (b2, F)]

    p = max(0.0, min(45.0, float(pmb))) / 100.0
    xa, xf = 0.52 - p / 2.0, 0.52 + p / 2.0
    stations = [xa, 0.52, xf] if p >= 0.02 else [0.52]

    if key == "azipod":
        out = [sec(0.0, POD_AFT), sec(0.10, POD_FWD), sec(0.22, AFT_SHOULDER)]
    else:
        out = [sec(0.0, TRANSOM), sec(0.030, COUNTER), sec(0.050, BOSS_AFT),
               sec(0.085, BOSS_FWD), sec(0.22, AFT_SHOULDER)]
    out += [("Q", [(x * L, y, zz) for y, zz in mid]) for x in stations]
    out.append(sec(xf + 0.5 * (0.94 - xf), FWD_SHOULDER))
    out.append(sec(0.94, FWD_PLAIN))
    out.append(("L", [(x * L, 0.0, z(h)) for x, h in STEM_PLAIN]))

    xmax = max(q[0] for _t, pts in out for q in pts)
    return [(ty, [(x * L / xmax, y, zz) for x, y, zz in pts]) for ty, pts in out], 4


def scale_demo(demo, L, B, T, D):
    """Sailing yacht: hull.DEMO (12.126 x 3.944 x 0.57 x 1.545 m) scaled to the new dimensions."""
    sx, sy = L / 12.126, B / 3.944
    return [(ty, [(v.x * sx, v.y * sy, v.z * (T / 0.5698 if v.z < 0 else (D - T) / 0.975))
                  for v in pts]) for ty, pts in demo], 0


def ask(parent, QtWidgets):
    """Dialog. Returns (key, L, B, T, D, R, pmb) or None."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("New hull from concept")
    form = QtWidgets.QFormLayout(dlg)
    box = QtWidgets.QComboBox()
    box.addItems([c[1] for c in CONCEPTS])
    form.addRow("Concept:", box)
    spins = []
    for name, lo, hi, suffix in (("Length over all:", 2, 400, " m"), ("Beam:", 0.5, 70, " m"),
                                 ("Draught:", 0.1, 25, " m"), ("Depth (keel to deck):", 0.2, 40, " m"),
                                 ("Bilge radius:", 0, 10, " m"), ("Parallel midbody:", 0, 45, " %")):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(3)
        s.setSuffix(suffix)
        form.addRow(name, s)
        spins.append(s)

    def defaults(i):
        for s, v in zip(spins, CONCEPTS[i][2]):
            s.setValue(v)
        for s in spins[4:]:
            s.setEnabled(CONCEPTS[i][0] not in ("sy", "my"))

    box.currentIndexChanged.connect(defaults)
    defaults(0)
    info = QtWidgets.QLabel("This replaces all support curves of the current hull.")
    info.setWordWrap(True)
    form.addRow(info)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    form.addRow(bb)
    while True:
        if not (dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()):
            return None
        res = (CONCEPTS[box.currentIndex()][0],) + tuple(s.value() for s in spins)
        try:
            check(*res)
            return res
        except ValueError as e:
            info.setText(str(e))


def scratch(n_curves, n_points, L, profiles=True):
    """Empty table: curves evenly spaced from x = 0 to x = L, all y = z = 0.
    profiles: first and last curve are stern / stem profiles (x editable per point)."""
    return [("L" if profiles and i in (0, n_curves - 1) else "Q",
             [(L * i / (n_curves - 1), 0.0, 0.0)] * n_points) for i in range(n_curves)]


def ask_scratch(parent, QtWidgets):
    """Dialog. Returns (curves, end code) or None."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("Design from scratch")
    form = QtWidgets.QFormLayout(dlg)
    n_c, n_p = QtWidgets.QSpinBox(), QtWidgets.QSpinBox()
    n_c.setRange(3, 60)
    n_c.setValue(7)
    n_p.setRange(3, 40)
    n_p.setValue(7)
    length = QtWidgets.QDoubleSpinBox()
    length.setRange(0.5, 400)
    length.setDecimals(3)
    length.setValue(12.0)
    length.setSuffix(" m")
    prof = QtWidgets.QCheckBox("First and last curve are stern / stem profiles")
    prof.setChecked(True)
    fair = QtWidgets.QCheckBox("Shape-preserving longitudinals (parallel midbody)")
    form.addRow("Number of curves:", n_c)
    form.addRow("Points per curve:", n_p)
    form.addRow("Length:", length)
    form.addRow(prof)
    form.addRow(fair)
    form.addRow(QtWidgets.QLabel("This replaces all support curves of the current hull."))
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    form.addRow(bb)
    if not (dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()):
        return None
    return scratch(n_c.value(), n_p.value(), length.value(), prof.isChecked()), 4 if fair.isChecked() else 0
