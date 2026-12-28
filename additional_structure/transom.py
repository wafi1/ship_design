# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Transom for the AutoYacht-style hull (FreeCAD) - SIMPLIFIED.

Nur noch ein Parameter: die x-Position des Spiegels. Der Spiegel ist immer
eine senkrechte Platte (Angle = 0, Radius = 0). Die geometrische Ausformung
(Radius/Torus, Winkel) geschieht NACH dem Watertight-Solid im Add-ons-Panel
durch Schneiden des Solids - nicht mehr ueber die Naht-Geometrie.

Kompatibilitaet: geometry()/params_of()/make_cutter()/trim_shape() behalten
ihre Signaturen (angle_deg und radius werden ignoriert bzw. auf 0 gesetzt),
damit deck.py und bow_hole.py unveraendert weiterarbeiten.
"""
import math
import traceback
from types import SimpleNamespace

import FreeCAD as App
import Part
from FreeCAD import Vector

try:
    from PySide import QtWidgets, QtCore
except ImportError:
    try:
        from PySide import QtGui as QtWidgets, QtCore
    except ImportError:
        from PySide6 import QtWidgets, QtCore

import hull as hull_mod

TRANSOM_NAME = "transom"
TRANSOM_STYLE = ((0.74, 0.60, 0.44), 0)     # colour, transparency

SHEER_GAP_CONNECTOR = 0.01      # mm
SHEER_GAP_HARD = 5.0            # mm
# -1: Heck liegt bei -X (Bug bei +X, Standardorientierung)
# +1: Heck liegt bei +X (alte Orientierung)
# Wenn hull.py spaeter eine eigene AFT_SIGN-Konstante bekommt, wird sie automatisch benutzt.
AFT_SIGN = getattr(hull_mod, "AFT_SIGN", -1)


def _is_aft(x, x_ref):
    """True, wenn x auf der Heckseite von x_ref liegt (oder genau auf x_ref)."""
    return AFT_SIGN * (x - x_ref) >= 0.0


def _deck():
    from additional_structure import deck
    return deck


# ================= Document object =================
def find_transom(doc):
    return doc.getObject(TRANSOM_NAME) if doc is not None else None


def ensure_transom(doc):
    o = doc.getObject(TRANSOM_NAME)
    if o is None:
        o = doc.addObject("Part::Feature", TRANSOM_NAME)
        vo = o.ViewObject
        if vo is not None:
            col, tr = TRANSOM_STYLE
            vo.ShapeColor = col
            vo.LineColor = (0.2, 0.2, 0.2)
            vo.Transparency = tr
            vo.Visibility = True
    if not hasattr(o, "XDeck"):
        o.addProperty("App::PropertyFloat", "XDeck", "Transom",
                      "x position of the vertical transom plate (mm)")
    # Alte Properties sauber auf 0 halten (Kompatibilitaet mit bow_hole.py)
    if not hasattr(o, "Angle"):
        o.addProperty("App::PropertyFloat", "Angle", "Transom", "fixed: vertical plate")
    o.Angle = 0.0
    if not hasattr(o, "Radius"):
        o.addProperty("App::PropertyFloat", "Radius", "Transom", "fixed: straight plate")
    o.Radius = 0.0
    return o


def params_of(o):
    """(x, 0, 0) - Winkel/Radius sind kein Parameter mehr."""
    return float(o.XDeck), 0.0, 0.0


def deck_settings(doc):
    deck = _deck()
    o = deck.find_deck(doc)
    if o is not None and hasattr(o, "CamberDivisor"):
        return float(o.CamberDivisor), bool(o.Flat)
    return deck.DEFAULT_DIV, False


# ================= Geometry =================
def interp_sheer(pts, x):
    for a, b in zip(pts, pts[1:]):
        if abs(b.x - a.x) > 1e-9 and min(a.x, b.x) <= x <= max(a.x, b.x):
            t = (x - a.x) / (b.x - a.x)
            return a + (b - a) * t
    raise ValueError("x is outside the deck edge (%.3f ... %.3f m)" % (
        min(p.x for p in pts) / hull_mod.UNIT, max(p.x for p in pts) / hull_mod.UNIT))


def geometry(hull, x_deck, angle_deg=0.0, radius=0.0, bb=None):
    """Senkrechte Transom-Ebene bei x_deck. angle/radius werden ignoriert
    (Kompatibilitaet zur alten API)."""
    deck = _deck()
    div, flat = deck_settings(hull.Document)
    pts, _note = deck.edge_points(hull, 40)
    E = interp_sheer(pts, x_deck)
    b = max(abs(E.y), deck.MIN_HALF_BEAM)
    z_cl = E.z + deck.camber_height(b, div, flat)            # Deckkamm bei x_deck
    d = Vector(0.0, 0.0, 1.0)                 # oben
    n = Vector(float(AFT_SIGN), 0.0, 0.0)     # <-- NEU: achterliche Normale
    R0 = Vector(x_deck, 0.0, z_cl)

    if bb is None:
        bb = hull_mod.loft_shape(hull)[0].BoundBox
    z_lo, z_hi = bb.ZMin - 1000.0, bb.ZMax + 1000.0
    x_cut_min = x_deck
    y_need = b
    for _t, p, _m in hull_mod.get_curves(hull):
        if _is_aft(hull_mod.mean_x(p), x_cut_min):        # <-- NEU
            y_need = max(y_need, max(abs(v.y) for v in p))
    for v in pts:
        if _is_aft(v.x, x_cut_min):                        # <-- NEU
            y_need = max(y_need, abs(v.y))
    ym = y_need * 1.2 + 500.0
    return SimpleNamespace(R0=R0, d=d, n=n, angle=0.0, radius=0.0, z_cl=z_cl,
                           ym=ym, y_need=y_need,
                           s0=z_lo - z_cl, s1=z_hi - z_cl,
                           big=bb.DiagonalLength + 20000.0, x_cut_min=x_cut_min)

def surf(g, y, s):
    return g.R0 + g.d * s + Vector(0.0, y, 0.0)


def patch(g, y0, y1):
    pts = [surf(g, y0, g.s0), surf(g, y1, g.s0), surf(g, y1, g.s1), surf(g, y0, g.s1), surf(g, y0, g.s0)]
    return Part.Face(Part.makePolygon(pts))


def make_cutter(g):
    """Solid = alles hinter der senkrechten Ebene."""
    return patch(g, -g.ym, g.ym).extrude(g.n * g.big)


def trim_shape(doc, hull, shape, fuzzy=0.05):
    """Cuts 'shape' off aft of the transom plane. Uses the UNTRIMMED hull bbox."""
    o = find_transom(doc)
    if o is None or hull is None or shape is None or shape.isNull():
        return shape, ""
    try:
        x, _ang, _rad = params_of(o)
        try:
            bb = hull_mod.loft_shape(hull)[0].BoundBox
        except Exception:
            bb = shape.BoundBox
        g = geometry(hull, x, 0.0, 0.0, bb)
        cutter = make_cutter(g)
        res = None
        for fuz in (fuzzy, 0.1, 0.2):
            try:
                cand = shape.cut(cutter, fuz) if fuz > 0 else shape.cut(cutter)
                if cand is not None and not cand.isNull() and cand.Faces and cand.isValid():
                    res = cand
                    break
            except Exception:
                continue
        if res is None:
            res = shape.cut(cutter, fuzzy)
        if res.isNull() or not res.Faces:
            raise ValueError("nothing left after cutting - transom too far forward?")
        return res, ""
    except Exception as e:
        App.Console.PrintError("Transom trim failed:\n" + traceback.format_exc() + "\n")
        return shape, "Transom trim failed: %s" % e



# ================= Plate =================
def _dedupe_edges(edges, tol=0.05):
    kept = []
    for e in edges:
        dup = False
        for k in kept:
            try:
                p = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
                q = k.valueAt(0.5 * (k.FirstParameter + k.LastParameter))
                p0, p1 = e.valueAt(e.FirstParameter), e.valueAt(e.LastParameter)
                k0, k1 = k.valueAt(k.FirstParameter), k.valueAt(k.LastParameter)
                if (Part.Vertex(p).distToShape(Part.Vertex(q))[0] < tol
                        and Part.Vertex(p0).distToShape(Part.Vertex(k0))[0] < tol
                        and Part.Vertex(p1).distToShape(Part.Vertex(k1))[0] < tol
                        and abs(e.Length - k.Length) < 10.0 * tol):
                    dup = True
                    break
                if (Part.Vertex(p0).distToShape(Part.Vertex(k1))[0] < tol
                        and Part.Vertex(p1).distToShape(Part.Vertex(k0))[0] < tol
                        and abs(e.Length - k.Length) < 10.0 * tol):
                    dup = True
                    break
            except Exception:
                pass
        if not dup:
            kept.append(e)
    return kept


def _wire_on_transom_plane(shape, g, tol=0.5):
    if shape is None or shape.isNull():
        return None
    on_plane = []
    for e in shape.Edges:
        try:
            pts = e.discretize(5)
        except Exception:
            continue
        if all(abs((p - g.R0).dot(g.n)) < tol for p in pts):
            on_plane.append(e)
    on_plane = _dedupe_edges(on_plane)
    if not on_plane:
        return None
    try:
        groups = Part.sortEdges(on_plane)
    except Exception:
        return None
    if not groups:
        return None
    best = max(groups, key=lambda grp: sum(e.Length for e in grp))
    try:
        return Part.Wire(best)
    except Exception:
        return None


def _intersection_chain(plane_face, shape, near_cl_tol=1.0):
    edges = []
    for a, b in ((plane_face, shape), (shape, plane_face)):
        try:
            res = a.section(b)
            if res is not None and not res.isNull() and res.Edges:
                edges = list(res.Edges)
                break
        except Exception:
            pass
    if not edges:
        return None
    try:
        groups = Part.sortEdges(edges)
    except Exception:
        groups = [edges]
    best, best_max_y = None, -1.0
    for group in groups:
        if not group:
            continue
        pts = []
        for e in group:
            pts.append(e.valueAt(e.FirstParameter))
            pts.append(e.valueAt(e.LastParameter))
        if not pts:
            continue
        if min(abs(p.y) for p in pts) > near_cl_tol:
            continue
        max_y = max(abs(p.y) for p in pts)
        if max_y > best_max_y:
            best_max_y, best = max_y, group
    if best is None:
        return None
    try:
        return Part.Wire(best)
    except Exception:
        return None


def _wire_ends(wire):
    if wire is None or not wire.Edges:
        return None, None
    try:
        pts = wire.discretize(Number=2)
        if pts and len(pts) >= 2:
            return pts[0], pts[-1]
    except Exception:
        pass
    e0, e1 = wire.Edges[0], wire.Edges[-1]
    return e0.valueAt(e0.FirstParameter), e1.valueAt(e1.LastParameter)


def build_plate(hull, o):
    """Platte aus den getrimmten Shapes: Rumpf-Kette + Deck-Kette + Mittellinie."""
    deck = _deck()
    div, flat = deck_settings(hull.Document)
    hull_trimmed = hull.Shape
    deck_o = deck.find_deck(hull.Document)
    deck_trimmed = deck_o.Shape if deck_o is not None else None
    if hull_trimmed is None or hull_trimmed.isNull():
        raise ValueError("Hull shape not available")

    x, _ang, _rad = params_of(o)
    g = geometry(hull, x, 0.0, 0.0, hull_trimmed.BoundBox)
    plane = patch(g, 0.0, g.ym)

    hull_chain = _wire_on_transom_plane(hull_trimmed, g)
    deck_chain = _wire_on_transom_plane(deck_trimmed, g) if deck_trimmed is not None else None
    if hull_chain is None:
        hull_full = hull_mod.loft_shape(hull)[0]
        hull_chain = _intersection_chain(plane, hull_full)
    if deck_chain is None and deck_trimmed is not None:
        deck_full = deck.build_deck_shape(hull, div, flat, trim=False)[0]
        deck_chain = _intersection_chain(plane, deck_full)
    if hull_chain is None or deck_chain is None:
        raise ValueError("No continuous cut chain found")

    hs, he = _wire_ends(hull_chain)
    ds, de = _wire_ends(deck_chain)
    if hs is None or he is None or ds is None or de is None:
        raise ValueError("Schnittkurve ohne Endpunkte.")

    def _cl(a, b):
        return a if abs(a.y) < abs(b.y) else b

    def _far(a, b):
        return a if abs(a.y) > abs(b.y) else b

    p_keel = _cl(hs, he)
    p_sheer_h = _far(hs, he)
    p_crown = _cl(ds, de)
    p_sheer_d = _far(ds, de)

    gap = (p_sheer_h - p_sheer_d).Length
    App.Console.PrintMessage("build_plate: sheer gap = %.4f mm\n" % gap)

    if gap > SHEER_GAP_HARD and deck_trimmed is not None:
        # Deck evtl. veraltet -> Kette neu aus dem ungetrimmten Deck
        try:
            deck_full = deck.build_deck_shape(hull, div, flat, trim=False)[0]
            alt = _intersection_chain(plane, deck_full)
            if alt is not None:
                as_, ae = _wire_ends(alt)
                if as_ is not None and ae is not None:
                    alt_sheer = _far(as_, ae)
                    alt_gap = (p_sheer_h - alt_sheer).Length
                    if alt_gap < gap:
                        deck_chain = alt
                        p_crown = _cl(as_, ae)
                        p_sheer_d = alt_sheer
                        gap = alt_gap
        except Exception:
            App.Console.PrintWarning("build_plate: Deck-Fallback fehlgeschlagen.\n")

    if gap > SHEER_GAP_HARD:
        raise ValueError("Hull- und Deck-Schnittkurve liegen %.3f mm auseinander." % gap)

    cl = Part.LineSegment(p_keel, p_crown).toShape()
    all_edges = _dedupe_edges([cl] + list(deck_chain.Edges) + list(hull_chain.Edges))
    if gap > SHEER_GAP_CONNECTOR:
        all_edges.append(Part.LineSegment(p_sheer_d, p_sheer_h).toShape())

    groups = Part.sortEdges(all_edges)
    if not groups:
        raise ValueError("Part.sortEdges() fand keinen Loop.")
    wire = Part.Wire(max(groups, key=lambda grp: len(grp)))
    face = Part.Face(wire)
    if not face.isValid():
        raise ValueError("Part.Face() lieferte ein invalides Face.")
    return face


def refresh(doc=None):
    doc = doc or App.ActiveDocument
    o = find_transom(doc)
    hull = hull_mod.find_hull(doc) if doc is not None else None
    if o is None or hull is None or not hasattr(o, "XDeck"):
        return
    try:
        o.Shape = build_plate(hull, o)
    except Exception:
        App.Console.PrintError("Transom refresh failed:\n" + traceback.format_exc() + "\n")


# ================= TaskPanel =================
class TransomPanel:
    _update_depth = 0

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.hull = hull_mod.find_hull(self.doc) if self.doc is not None else None
        self._closed = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Transom")
        lay = QtWidgets.QVBoxLayout(self.form)
        if self.hull is None:
            lay.addWidget(QtWidgets.QLabel("No hull found in the active document."))
            lay.addStretch(1)
            return

        o = find_transom(self.doc)
        unit = hull_mod.UNIT
        x0 = float(o.XDeck) / unit if (o is not None and hasattr(o, "XDeck")) else 0.0

        box = QtWidgets.QGroupBox("Transom (senkrechte Platte, schneidet Rumpf/Deck)")
        g = QtWidgets.QGridLayout(box)
        g.addWidget(QtWidgets.QLabel("x-Position des Spiegels:"), 0, 0)
        self.xs = QtWidgets.QDoubleSpinBox()
        self.xs.setRange(-1000.0, 100000.0)
        self.xs.setDecimals(3)
        self.xs.setSingleStep(0.05)
        self.xs.setSuffix(" m")
        self.xs.setValue(x0)
        g.addWidget(self.xs, 0, 1)

        r = QtWidgets.QHBoxLayout()
        self.btnUpdate = QtWidgets.QPushButton("Update transom" if o is not None else "Create transom")
        self.btnUpdate.clicked.connect(self.on_update)
        r.addWidget(self.btnUpdate)
        self.btnRemove = QtWidgets.QPushButton("Remove transom")
        self.btnRemove.clicked.connect(self.on_remove)
        self.btnRemove.setEnabled(o is not None)
        r.addWidget(self.btnRemove)
        g.addLayout(r, 1, 0, 1, 2)
        lay.addWidget(box)

        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color: #b00020;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.info = QtWidgets.QLabel(
            "Senkrechte Platte an x. Die Ausformung (Radius/Torus) erfolgt spaeter\n"
            "im Add-ons-Panel am fertigen Solid. Dimensions in m.")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

    def on_update(self):
        if TransomPanel._update_depth > 0:
            return
        TransomPanel._update_depth += 1
        try:
            self._do_update()
        finally:
            TransomPanel._update_depth -= 1

    def _do_update(self):
        unit = hull_mod.UNIT
        x = self.xs.value() * unit
        self.status.setText("")
        try:
            o = ensure_transom(self.doc)
            o.XDeck = x
            m = hull_mod.rebuild(self.hull)
            if m:
                self.status.setText(m)
            from additional_structure import deck as deck_mod
            deck_mod.refresh(self.doc)
            o.Shape = build_plate(self.hull, o)
            if o.ViewObject:
                o.ViewObject.Visibility = True
            self.status.setText(self.status.text())
        except Exception as e:
            App.Console.PrintError("Transom failed:\n" + traceback.format_exc() + "\n")
            self.status.setText("Transom failed: %s" % e)
        self.btnUpdate.setText("Update transom")
        self.btnRemove.setEnabled(True)

    def on_remove(self):
        o = find_transom(self.doc)
        if o is None:
            return
        if QtWidgets.QMessageBox.question(
                self.form, "Remove transom", "Really remove the transom? Hull and deck are restored to full length.",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        self.doc.removeObject(o.Name)
        hull_mod.rebuild(self.hull)
        _deck().refresh(self.doc)
        self.btnUpdate.setText("Create transom")
        self.btnRemove.setEnabled(False)

    def _close(self):
        self._closed = True
        return True

    def accept(self):
        return self._close()

    def reject(self):
        return self._close()
