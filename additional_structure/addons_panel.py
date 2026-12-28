# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Task panel "Ship Add-ons" - shaping AFTER the watertight solid.
- Shape transom: cuts 'ship_solid' with a radius transom ('ship_solid_shaped').
- Rudder: balanced NACA spade rudder, pivot at 30 % chord.
- Keel: hangs below the hull, mass from volume x density, centred under the
  centre of buoyancy.

Install as additional_structure/addons_panel.py
Open with: from additional_structure import addons_panel; addons_panel.open_panel()
"""
import math
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Vector

try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets

import hull as hull_mod
from additional_structure import transom as transom_mod

DEV_RELOAD = True
_ACTIVE = None

SEAWATER_RHO = 1025.0
DENSITY = {"Lead (Pb)": 11340.0, "Steel (Fe)": 7850.0}
UNIT = hull_mod.UNIT
AFT_SIGN = transom_mod.AFT_SIGN

RUDDER_NAME = "rudder"
KEEL_NAME = "keel"

NACA_PIVOT_FRAC = 0.30


def _naca_half_thickness(xc, t):
    """NACA 00tt half thickness (fraction of chord) at x/c, t = t/c."""
    return 5.0 * t * (0.2969 * math.sqrt(xc)
                      - 0.1260 * xc
                      - 0.3516 * xc * xc
                      + 0.2843 * xc ** 3
                      - 0.1036 * xc ** 4)


def _naca_section_wire(x_le, z, chord, t, plane_normal=Vector(0, 1, 0)):
    """Closed NACA section. x_le = nose (towards bow), chord runs aft, thickness in y."""
    n = 40
    pts = []
    for i in range(n + 1):
        xc = i / float(n)
        yt = _naca_half_thickness(xc, t) * chord
        pts.append(Vector(x_le + AFT_SIGN * xc * chord, yt, z))
    for i in range(n - 1, 0, -1):
        xc = i / float(n)
        yt = _naca_half_thickness(xc, t) * chord
        pts.append(Vector(x_le + AFT_SIGN * xc * chord, -yt, z))
    pts.append(pts[0])
    return Part.makePolygon(pts)


# ================= Hydrostatics =================
def _water_solid(hull_solid, z_water):
    bb = hull_solid.BoundBox
    box = Part.makeBox(bb.XLength + 4.0, bb.YLength + 4.0, bb.ZLength + 4.0,
                       Vector(bb.XMin - 2.0, bb.YMin - 2.0, z_water - bb.ZLength - 2.0))
    return box


def _submerged(hull_solid, z_water):
    """Part of the hull below z_water, or None."""
    try:
        res = hull_solid.common(_water_solid(hull_solid, z_water))
        if res is None or res.isNull() or not res.Solids:
            return None
        return max(res.Solids, key=lambda s: s.Volume)
    except Exception:
        return None


def solve_draft(hull_solid, displacement_kg, rho=SEAWATER_RHO):
    """Waterline z for the given displacement (bisection).
    Returns (z_water, submerged_solid, volume_m3) or (None, None, reason)."""
    bb = hull_solid.BoundBox
    target_m3 = displacement_kg / rho
    lo, hi = bb.ZMin, bb.ZMax

    def vol_at(z):
        s = _submerged(hull_solid, z)
        return (s.Volume / UNIT ** 3) if s is not None else 0.0

    if vol_at(hi) < target_m3:
        return None, None, "Fully submerged, the hull displaces only %.3f m3 (required: %.3f m3)." % (
            vol_at(hi), target_m3)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        v = vol_at(mid)
        if abs(v - target_m3) < max(1e-5 * target_m3, 1e-6):
            lo = mid
            break
        if v < target_m3:
            lo = mid
        else:
            hi = mid
    z = 0.5 * (lo + hi)
    s = _submerged(hull_solid, z)
    if s is None:
        return None, None, "Could not create the underwater body."
    return z, s, s.Volume / UNIT ** 3


def _get_hull_solid(doc):
    """Watertight solid preferred, else hull. Returns (solid, source) or (None, reason)."""
    so = doc.getObject("ship_solid")
    if so is not None and so.Shape is not None and not so.Shape.isNull():
        shp = so.Shape
        if shp.ShapeType != "Solid":
            sols = [s for s in shp.Solids if s.Volume > 0]
            if sols:
                shp = max(sols, key=lambda s: s.Volume)
        return shp, "ship_solid"
    hull = hull_mod.find_hull(doc)
    if hull is None or hull.Shape is None or hull.Shape.isNull():
        return None, "Neither 'ship_solid' nor a hull found - run Watertight first."
    shp = hull.Shape
    if shp.ShapeType != "Solid":
        sols = [s for s in shp.Solids if s.Volume > 0]
        if sols:
            shp = max(sols, key=lambda s: s.Volume)
        else:
            return None, "Hull is not a solid - run the Watertight workflow first."
    return shp, "hull"


def _ensure_part(doc, name, color):
    o = doc.getObject(name)
    if o is None:
        o = doc.addObject("Part::Feature", name)
        if o.ViewObject is not None:
            o.ViewObject.ShapeColor = color
            o.ViewObject.LineColor = (0.2, 0.2, 0.2)
    if o.ViewObject is not None:
        o.ViewObject.Visibility = True
    return o


# ================= Keel geometry =================
def _hull_bottom(solid, x):
    """Lowest hull point on the centre plane at x, or None."""
    bb = solid.BoundBox
    line = Part.makeLine(Vector(x, 0, bb.ZMin - 100.0), Vector(x, 0, bb.ZMax + 100.0))
    zs = [v.Point.z for v in line.common(solid).Vertexes]
    return min(zs) if zs else None


def _build_keel(solid, xc, c_root, c_tip, depth, t):
    """Keel below the hull: depth measured from the lowest hull point over the
    root chord, top edge follows the hull."""
    zb = [_hull_bottom(solid, xc + c_root * (i / 10.0 - 0.5)) for i in range(11)]
    zb = [z for z in zb if z is not None]
    if not zb:
        raise ValueError("There is no hull above the keel at this x position.")
    z_root = min(zb)
    z_over = max(zb) + 50.0
    nose = -AFT_SIGN * 0.5
    w_over = _naca_section_wire(xc + nose * c_root, z_over, c_root, t)
    w_root = _naca_section_wire(xc + nose * c_root, z_root, c_root, t)
    w_tip = _naca_section_wire(xc + nose * c_tip, z_root - depth, c_tip, t)
    prism = Part.makeLoft([w_over, w_root, w_tip], True, True)
    if prism is None or prism.isNull():
        raise ValueError("Keel loft failed.")
    if prism.Volume < 0:
        prism.reverse()
    sols = [s for s in prism.cut(solid).Solids if s.Volume > 1.0]
    if not sols:
        raise ValueError("Nothing left after the cut.")
    return max(sols, key=lambda s: s.Volume)


# ================= Tab: Shape transom =================
class TransomFormTab:
    """Cuts the finished 'ship_solid' with a radius transom bulging aft."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.hull = hull_mod.find_hull(self.doc) if self.doc else None
        self._closed = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Shape transom")
        lay = QtWidgets.QVBoxLayout(self.form)
        g = QtWidgets.QGridLayout()

        g.addWidget(QtWidgets.QLabel("Transom radius (m):"), 0, 0)
        self.rad = QtWidgets.QDoubleSpinBox()
        self.rad.setRange(0.5, 10000.0)
        self.rad.setDecimals(3)
        self.rad.setSingleStep(0.1)
        self.rad.setValue(6.0)
        g.addWidget(self.rad, 0, 1)

        g.addWidget(QtWidgets.QLabel("x position at deck centre (m):"), 1, 0)
        self.x = QtWidgets.QDoubleSpinBox()
        self.x.setRange(-1000.0, 100000.0)
        self.x.setDecimals(3)
        self.x.setSingleStep(0.05)
        o = transom_mod.find_transom(self.doc)
        if o is not None and hasattr(o, "XDeck"):
            self.x.setValue(float(o.XDeck) / hull_mod.UNIT)
        g.addWidget(self.x, 1, 1)
        lay.addLayout(g)

        b = QtWidgets.QPushButton("Cut solid with radius transom")
        b.clicked.connect(self.on_apply)
        lay.addWidget(b)

        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #b00020;")
        lay.addWidget(self.status)
        lay.addStretch(1)
        self.info = QtWidgets.QLabel(
            "Cuts 'ship_solid' aft of a curved surface through the deck centre at x\n"
            "(transom bulges aft). Result is 'ship_solid_shaped', the original is kept.\n"
            "Requires the watertight solid.")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

    def on_apply(self):
        try:
            u = hull_mod.UNIT
            solid, src = _get_hull_solid(self.doc)
            if solid is None:
                self.status.setText(src)
                return
            if src != "ship_solid":
                self.status.setText("No 'ship_solid' found - run the Watertight workflow first.")
                return
            x = self.x.value() * u
            radius = self.rad.value() * u
            bb = solid.BoundBox
            abs_y = max(abs(bb.YMin), abs(bb.YMax)) + 500.0
            z_pad = bb.ZLength + 1000.0
            plane = Part.makePlane(2.0 * abs_y, 2.0 * z_pad,
                                   Vector(x, -abs_y, bb.ZMin - z_pad),
                                   Vector(1, 0, 0))
            z_cl = bb.ZMax
            try:
                sec = solid.section(plane)
                zs = []
                for ed in sec.Edges:
                    for p in ed.discretize(40):
                        zs.append(p.z)
                if zs:
                    z_cl = max(zs)
            except Exception:
                pass

            y_need = max(abs(bb.YMin), abs(bb.YMax)) * 1.2 + 1000.0
            if radius <= 0.6 * y_need:
                self.status.setText("Radius too small: at least %.2f m required."
                                    % (0.6 * y_need / u))
                return
            z_lo, z_hi = bb.ZMin - 1000.0, bb.ZMax + 1000.0
            pts_c = []
            steps = 80
            for i in range(steps + 1):
                y = -y_need + 2.0 * y_need * i / steps
                off = radius - math.sqrt(max(radius ** 2 - y * y, 0.0))
                pts_c.append(Vector(x - AFT_SIGN * off, y, z_cl))
            edge = Part.BSplineCurve()
            edge.interpolate(pts_c)
            e = edge.toShape()
            face = e.extrude(Vector(0, 0, z_hi - z_lo))
            face.translate(Vector(0, 0, z_lo - z_cl))
            cutter = face.extrude(Vector(AFT_SIGN * 10.0 * radius, 0, 0))
            shaped = solid.cut(cutter)
            sols = [s for s in shaped.Solids if s.Volume > 0]
            if not sols:
                raise ValueError("Nothing left after the cut.")
            shaped = max(sols, key=lambda s: s.Volume)
            if not shaped.isValid():
                raise ValueError("The cut solid is not valid.")
            o = _ensure_part(self.doc, "ship_solid_shaped", (0.60, 0.80, 0.60))
            o.Shape = shaped
            vol = shaped.Volume / u ** 3
            self.status.setText("OK: ship_solid_shaped, %.3f m3, %d faces (original unchanged)."
                                % (vol, len(shaped.Faces)))
        except Exception:
            self.status.setText("Error:\n" + traceback.format_exc())

    def reject(self):
        self._closed = True
        return True

    accept = reject


# ================= Tab: Rudder =================
class RudderTab:
    """Vertical balanced NACA spade rudder (pivot at 30 % chord)."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.hull = hull_mod.find_hull(self.doc) if self.doc else None
        self._closed = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Rudder")
        lay = QtWidgets.QVBoxLayout(self.form)
        g = QtWidgets.QGridLayout()

        def add(i, label, spin, suffix=" m"):
            g.addWidget(QtWidgets.QLabel(label), i, 0)
            spin.setSuffix(suffix)
            spin.setDecimals(3)
            g.addWidget(spin, i, 1)

        def mk(lo, hi, val):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setValue(val)
            s.setSingleStep(0.05)
            return s

        self.root = mk(0.05, 100.0, 1.0);    add(0, "Root chord (m)", self.root)
        self.tip = mk(0.05, 100.0, 0.7);     add(1, "Bottom chord (m)", self.tip)
        self.depth = mk(0.05, 100.0, 1.2);   add(2, "Depth (m)", self.depth)
        self.thick = QtWidgets.QDoubleSpinBox()
        self.thick.setRange(5.0, 30.0)
        self.thick.setValue(12.0)
        self.thick.setDecimals(1)
        self.thick.setSuffix(" %")
        g.addWidget(QtWidgets.QLabel("NACA profile"), 3, 0)
        g.addWidget(self.thick, 3, 1)
        self.px = mk(-1000.0, 100000.0, 0.0); add(4, "x of rudder stock (m)", self.px)
        self.pz = mk(-1000.0, 100000.0, 0.0); add(5, "z of top edge (m)", self.pz)
        lay.addLayout(g)

        b = QtWidgets.QPushButton("Create rudder")
        b.clicked.connect(self.on_apply)
        lay.addWidget(b)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #b00020;")
        lay.addWidget(self.status)
        self.info = QtWidgets.QLabel(
            "Vertical, straight leading edge. Pivot at 30 % chord (max. thickness)\n"
            "= balanced spade rudder. The axis is created as a line.")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

    def on_apply(self):
        try:
            u = hull_mod.UNIT
            z_top = self.pz.value() * u
            z_bot = z_top - self.depth.value() * u
            t = self.thick.value() / 100.0
            ax = self.px.value() * u
            c_root = self.root.value() * u
            c_tip = self.tip.value() * u
            xle_root = ax - AFT_SIGN * NACA_PIVOT_FRAC * c_root
            xle_tip = ax - AFT_SIGN * NACA_PIVOT_FRAC * c_tip
            w_root = _naca_section_wire(xle_root, z_top, c_root, t)
            w_tip = _naca_section_wire(xle_tip, z_bot, c_tip, t)
            solid = Part.makeLoft([w_root, w_tip], True, True)
            if solid is None or solid.isNull():
                raise ValueError("Loft failed.")
            if solid.Volume < 0:
                solid.reverse()
            o = _ensure_part(self.doc, RUDDER_NAME, (0.85, 0.45, 0.45))
            o.Shape = solid
            ax_shape = Part.LineSegment(Vector(ax, 0, z_top + 50.0),
                                        Vector(ax, 0, z_bot - 50.0)).toShape()
            oax = self.doc.getObject("rudder_axis")
            if oax is None:
                oax = self.doc.addObject("Part::Feature", "rudder_axis")
                if oax.ViewObject is not None:
                    oax.ViewObject.LineColor = (0.9, 0.1, 0.1)
            oax.Shape = ax_shape
            if oax.ViewObject:
                oax.ViewObject.Visibility = True
            vol = solid.Volume / u ** 3
            self.status.setText("Rudder: %.3f m3, pivot at 30 %% chord (balanced)." % vol)
        except Exception:
            self.status.setText("Error:\n" + traceback.format_exc())

    def reject(self):
        self._closed = True
        return True

    accept = reject


# ================= Tab: Keel =================
class KeelTab:
    """Keel below the hull, mass/CG, positioned under the centre of buoyancy."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.hull = hull_mod.find_hull(self.doc) if self.doc else None
        self._closed = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Keel")
        lay = QtWidgets.QVBoxLayout(self.form)
        g = QtWidgets.QGridLayout()

        def add(i, label, spin, suffix=" m"):
            g.addWidget(QtWidgets.QLabel(label), i, 0)
            spin.setSuffix(suffix)
            spin.setDecimals(3)
            g.addWidget(spin, i, 1)

        def mk(lo, hi, val):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setValue(val)
            s.setSingleStep(0.05)
            return s

        self.root = mk(0.05, 100.0, 1.6);  add(0, "Root chord (m)", self.root)
        self.tip = mk(0.02, 100.0, 0.8);   add(1, "Tip chord (m)", self.tip)
        self.depth = mk(0.05, 100.0, 1.8); add(2, "Depth (m)", self.depth)
        self.thick = QtWidgets.QDoubleSpinBox()
        self.thick.setRange(5.0, 30.0)
        self.thick.setValue(14.0)
        self.thick.setDecimals(1)
        self.thick.setSuffix(" %")
        g.addWidget(QtWidgets.QLabel("NACA profile"), 3, 0)
        g.addWidget(self.thick, 3, 1)
        self.px = mk(-1000.0, 100000.0, 0.0); add(4, "x of root chord centre (m)", self.px)

        g.addWidget(QtWidgets.QLabel("Material:"), 5, 0)
        self.mat = QtWidgets.QComboBox()
        self.mat.addItems(list(DENSITY.keys()))
        g.addWidget(self.mat, 5, 1)

        g.addWidget(QtWidgets.QLabel("Displacement (t, seawater):"), 6, 0)
        self.disp = QtWidgets.QDoubleSpinBox()
        self.disp.setRange(0.01, 1e6)
        self.disp.setDecimals(3)
        self.disp.setValue(5.0)
        g.addWidget(self.disp, 6, 1)
        lay.addLayout(g)

        b = QtWidgets.QPushButton("Create + position keel")
        b.clicked.connect(self.on_apply)
        lay.addWidget(b)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #b00020;")
        lay.addWidget(self.status)
        lay.addStretch(1)

    def on_apply(self):
        try:
            u = hull_mod.UNIT
            hull_solid, src = _get_hull_solid(self.doc)
            if hull_solid is None:
                self.status.setText(src)
                return
            t = self.thick.value() / 100.0
            c_root = self.root.value() * u
            c_tip = self.tip.value() * u
            depth = self.depth.value() * u
            xc = self.px.value() * u

            keel = _build_keel(hull_solid, xc, c_root, c_tip, depth, t)

            rho = DENSITY[self.mat.currentText()]
            vol_m3 = keel.Volume / u ** 3
            mass_kg = vol_m3 * rho
            com = keel.CenterOfMass

            bb = hull_solid.BoundBox
            note = ""
            if bb.ZMax > 0.0:
                disp_kg = self.disp.value() * 1000.0
                z_w, sub, v_sub = solve_draft(hull_solid, disp_kg)
                if z_w is None:
                    self.status.setText("Hydrostatics: " + str(v_sub))
                    return
                cb = sub.CenterOfMass
                for _ in range(4):
                    if abs(cb.x - com.x) < 1.0:
                        break
                    xc += cb.x - com.x
                    keel = _build_keel(hull_solid, xc, c_root, c_tip, depth, t)
                    com = keel.CenterOfMass
                vol_m3 = keel.Volume / u ** 3
                mass_kg = vol_m3 * rho
                note = ("Waterline z=%.3f m (volume %.3f m3), centre of buoyancy x=%.3f m. "
                        "Keel CG set to x=%.3f m."
                        % (z_w / u, v_sub, cb.x / u, com.x / u))
            else:
                note = "Hull has negative z - keel built at the entered x position."
            o = _ensure_part(self.doc, KEEL_NAME, (0.45, 0.5, 0.85))
            o.Shape = keel
            self.status.setText(
                "Keel: %.3f m3, %.0f kg (%s), CG (%.3f, %.3f, %.3f) m. %s"
                % (vol_m3, mass_kg, self.mat.currentText(),
                   com.x / u, com.y / u, com.z / u, note))
        except Exception:
            self.status.setText("Error:\n" + traceback.format_exc())

    def reject(self):
        self._closed = True
        return True

    accept = reject


# ================= Task panel =================
class AddonsPanel:
    def __init__(self, doc=None):
        self._closed = False
        doc = doc or App.ActiveDocument
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Ship Add-ons")
        self.form.resize(560, 560)
        lay = QtWidgets.QVBoxLayout(self.form)
        self.tabs = QtWidgets.QTabWidget()
        lay.addWidget(self.tabs)
        self.tab_objs = []
        self._add_tab("Shape transom", TransomFormTab, doc)
        self._add_tab("Rudder", RudderTab, doc)
        self._add_tab("Keel", KeelTab, doc)

    def _add_tab(self, title, cls, doc):
        try:
            tab = cls(doc)
            self.tabs.addTab(tab.form, title)
            self.tab_objs.append(tab)
        except Exception:
            tb = traceback.format_exc()
            App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
            w = QtWidgets.QPlainTextEdit()
            w.setReadOnly(True)
            w.setPlainText("This tab could not be created:\n\n" + tb)
            self.tabs.addTab(w, title)

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Close

    def cleanup(self):
        if self._closed:
            return
        self._closed = True
        for tab in self.tab_objs:
            try:
                tab.reject()
            except Exception:
                App.Console.PrintError(traceback.format_exc() + "\n")

    def _finish(self):
        global _ACTIVE
        self.cleanup()
        if _ACTIVE is self:
            _ACTIVE = None
        Gui.Control.closeDialog()
        return True

    def accept(self):
        return self._finish()

    def reject(self):
        return self._finish()


def open_panel():
    global _ACTIVE
    if _ACTIVE is not None:
        try:
            _ACTIVE.cleanup()
        except Exception:
            pass
        _ACTIVE = None
    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    except Exception:
        pass
    if DEV_RELOAD:
        import importlib
        try:
            importlib.reload(hull_mod)
            importlib.reload(transom_mod)
        except Exception:
            App.Console.PrintError("Reload failed:\n" + traceback.format_exc() + "\n")
    _ACTIVE = AddonsPanel(App.ActiveDocument)
    Gui.Control.showDialog(_ACTIVE)
