# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Deck (and later further attachments) for the AutoYacht-style hull (FreeCAD)

Deck plate
- Outer boundary: the hull sheer line (top outer edge of the UNTRIMMED hull).
  The deck is built over the FULL hull length and is then cut off aft of the
  transom (transom.trim_shape). Only that way the deck's aft edge follows the
  transom surface and matches the hull's cut edge (sewing merges them).
  If the sheer line cannot be extracted (e.g. broken hull loft), the old
  independent parabolic loft is used as fallback.
- Runs from the centreline (y = 0, camber crown) to the sheer line (y = b).
- Camber: parabolic. In every section the crown on the centreline lies f = (full beam) / N
  above the edge:  z(y) = z_edge + f * (1 - (y / b)^2),  b = half beam of the deck edge.
  N = 50 by default, selectable from 40 (more camber) up to "flat" (no camber).
- The deck is a surface (Part::Feature "deck"); settings are stored as properties.

Fixes vs. previous version:
1. build_deck_shape(): the sheer is now ALWAYS taken from the UNTRIMMED hull
   loft. Previously (trim=True) the sheer of the already trimmed hull was used;
   that sheer STOPS at the transom, so the deck ended with a transverse
   (right-angled) section at the topmost hull/transom point instead of being
   cut along the transom plane -> gap transom-deck (~184 mm), open seam.
   Now: build full-length deck from the untrimmed sheer, then transom.trim_shape().
2. _find_hull_sheer_wire(): edges are rejected when they lie on the transom
   plane (the hull's transom cut edge) or plunge far below the top z-region,
   so the cut edge can never be mistaken for part of the sheer line.
3. _find_hull_sheer_wire() FIX (Bug-Naht ~200 mm): der Mittenebenen-Test wird
   an den Samples der Kante festgemacht (max |y| < 5 mm), nicht an der
   BoundBox mit y_thresh = 0.1 * YMax (~197 mm). Zuvor wurden die Bug-Abschnitte
   der Scherlinie (y -> 0 am Stem) fälschlich als Mittenebenen-Kanten verworfen,
   die Deckskante endete vor dem Bug -> offene Naht mit ~200 mm Lücke.
4. NEU: _sheer_wire_from_columns() - Fallback, der die Scherlinie direkt aus
   den Rumpf-Längslinien (letzte Punktspalte) als dicht interpolierten Spline
   baut. Geometrisch exakt dieselbe Kurve wie die Rumpfkante, reicht garantiert
   von Stem bis Heck.
5. _build_deck_from_sheer() FIX: Die extrahierte Wire wird nur verwendet, wenn
   sie >= 95 % der Rumpflänge abdeckt und am Bug (x min) ankommt; sonst
   Fallback auf die Säulen-basierte Scherlinie. (Verhindert Müll-Wires mit
   falsch angehängten Kanten, erkennbar an "sheer gap = 12000 mm".)
"""
import traceback

import FreeCAD as App
import FreeCADGui as Gui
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

DECK_NAME = "deck"
DEFAULT_DIV = 50.0          # camber = 1/N of the beam
MIN_DIV, MAX_DIV = 40.0, 200.0
MIN_HALF_BEAM = 1.0         # mm, avoids a degenerate section at the very bow
DECK_STYLE = ((0.80, 0.68, 0.50), 0)     # colour, transparency

# Number of intermediate camber rings used in the lofted deck.
# 1 = only the sheerline and the crown; 6 = visually indistinguishable from the exact parabola.
CAMBER_RINGS = 6
# Samples along the sheer wire used to interpolate the crown.
SHEER_SAMPLES = 400


# ================= Geometry =================
def edge_points(hull, per_span=None):
    """Points of the deck edge (sheer line), bow -> stern, in mm.
    Kept for compatibility with transom.py and the legacy fallback."""
    per_span = per_span or hull_mod.SUBDIV
    curves = hull_mod.get_curves(hull)
    counts = {len(p) for _, p, _m in curves}
    u = [hull_mod.mean_x(p) for _, p, _m in curves]
    if len(counts) == 1 and len(curves) >= 3 and all(u[i + 1] > u[i] for i in range(len(u) - 1)):
        n = counts.pop()
        u, cols = hull_mod.make_columns(curves, int(hull.EndCode))
        xs, ys, zs, Mx, My, Mz = cols[n - 1]                 # last column = deck edge
        ts = []
        for s in range(len(u) - 1):
            for j in range(per_span):
                ts.append(u[s] + (u[s + 1] - u[s]) * j / per_span)
        ts.append(u[-1])
        pts = [Vector(hull_mod.cubic_eval(u, xs, Mx, t),
                      hull_mod.cubic_eval(u, ys, My, t),
                      hull_mod.cubic_eval(u, zs, Mz, t)) for t in ts]
        return pts, ""
    pts = sorted((Vector(p[-1]) for _, p, _m in curves), key=lambda v: v.x)
    return pts, "Note: inconsistent hull curves, deck uses the last points of the curves directly"


def camber_height(half_beam, div, flat):
    """Crown height above the deck edge for a section with the given half beam (all in mm)."""
    return 0.0 if flat else 2.0 * half_beam / div


def deck_section(E, f):
    """Parabolic half section: quadratic Bezier from centreline (x, 0, z+f) to edge E = (x, b, z).
    Kept for the legacy fallback path."""
    b = max(abs(E.y), MIN_HALF_BEAM)
    zc = E.z + f
    poles = [Vector(E.x, 0.0, zc), Vector(E.x, b / 2.0, zc), Vector(E.x, b, E.z)]
    bs = Part.BSplineCurve()
    bs.buildFromPolesMultsKnots(poles, [3, 3], [0.0, 1.0], False, 2)
    return bs.toShape()


# ================= Transom-plane helper =================
def _transom_plane(hull, hull_shape):
    """(R0, n) der Transom-Ebene, oder None. Wird benoetigt, um die
    Transom-Schnittkante des Rumpfs von der Sheer-Linie zu unterscheiden."""
    if hull is None or not hasattr(hull, "Document"):
        return None
    try:
        from additional_structure import transom as _transom
        o = _transom.find_transom(hull.Document)
        if o is None or not hasattr(o, "XDeck"):
            return None
        x, ang, rad = _transom.params_of(o)
        try:
            bb = hull_mod.loft_shape(hull)[0].BoundBox
        except Exception:
            if hull_shape is None or hull_shape.isNull():
                return None
            bb = hull_shape.BoundBox
        g = _transom.geometry(hull, x, ang, rad, bb)
        return (g.R0, g.n)
    except Exception:
        return None


# ================= Sheer-line extraction =================
def _top_edge_from_loft(hull_shape):
    """Sheer line = the TOP boundary edge of the hull loft surface itself (no edge filtering).

    The hull is a loft: u runs along each section (keel -> deck), v runs along the ship.
    The sheer is therefore one of the four boundary iso-curves of the face:
    the longitudinal one (long in x), not on the centre plane and the highest one.
    Returns a one-edge Part.Wire, or None if the shape is not a single loft face."""
    if hull_shape is None or hull_shape.isNull():
        return None
    faces = hull_shape.Faces
    if len(faces) != 1:
        return None
    f = faces[0]
    try:
        u0, u1, v0, v1 = f.ParameterRange
        s = f.Surface
    except Exception:
        return None
    bb = hull_shape.BoundBox
    cands = []
    for kind, par in (("u", u0), ("u", u1), ("v", v0), ("v", v1)):
        try:
            if kind == "u":
                e = s.uIso(par).toShape(v0, v1)       # u fixed -> runs along the ship
            else:
                e = s.vIso(par).toShape(u0, u1)       # v fixed -> a section curve
            pts = e.discretize(25)
        except Exception:
            continue
        if e.BoundBox.XLength < 0.5 * bb.XLength:
            continue                                   # section curves (bow / stern end)
        if max(abs(p.y) for p in pts) < 5.0:
            continue                                   # keel / centre plane
        cands.append((sum(p.z for p in pts) / len(pts), e))
    if not cands:
        return None
    e = max(cands, key=lambda c: c[0])[1]              # topmost
    try:
        return Part.Wire([e])
    except Exception:
        return None


def _find_hull_sheer_wire(hull_shape, transom_plane=None):
    """Extract the actual sheer line (top outer edge of the hull with y > 0) from
    hull_shape as a Part.Wire.

    transom_plane: optional (R0, n) - Kanten, die auf dieser Ebene liegen
    (die Transom-Schnittkante des Rumpfs), werden ausgeschlossen.

    Returns None if no plausible sheer line is found (caller falls back to the
    column-based sheer wire).

    FIX (Bug-Naht ~200 mm): Der Mittenebenen-Test wird an den Samples der Kante
    festgemacht (max |y| < 5 mm), nicht an der BoundBox. Zuvor warf
    y_thresh = 0.1 * YMax (~197 mm) die Bug-Abschnitte der Scherlinie
    (y -> 0 am Stem) als "Mittenebenen-Kanten" weg -> Deckskante endete vor
    dem Bug, Naht offen."""
    if hull_shape is None or hull_shape.isNull() or not hull_shape.Edges:
        return None
    bb = hull_shape.BoundBox
    if bb.ZLength < 1e-3 or bb.XLength < 1e-3:
        return None

    # Sheer lies in the top part of the hull's z-range.
    high_z = bb.ZMin + 0.55 * bb.ZLength
    low_z_lim = bb.ZMin + 0.25 * bb.ZLength
    # FIX: echte Mittenebenen-Kanten (Kiel, Spiegelnaht) liegen bei |y| < ~5 mm.
    y_thresh = 5.0
    x_thresh = 1.0          # FIX: kurze Bug-Kanten nicht wegwerfen

    sheer_edges = []
    for e in hull_shape.Edges:
        eb = e.BoundBox
        if eb.ZMax < high_z:
            continue
        if eb.ZMin < low_z_lim:
            continue                              # taucht weit hinab (Transom-Schnittkante o.ä.)
        # FIX: Mittenebenen-Test an den Samples statt an der BoundBox
        try:
            max_y = max(abs(p.y) for p in e.discretize(9))
        except Exception:
            max_y = max(abs(eb.YMax), abs(eb.YMin))
        if max_y < y_thresh:
            continue                              # on the centreline (keel line, mirror seam)
        if eb.XLength < x_thresh:
            continue                              # winzige Kappen-Kanten, nicht die Scherlinie
        # Kante auf der Transom-Ebene (= Schnittkante Rumpf/Transom) ausschliessen
        if transom_plane is not None:
            try:
                R0, n = transom_plane
                if all(abs((p - R0).dot(n)) < 1.0 for p in e.discretize(5)):
                    continue
            except Exception:
                pass
        sheer_edges.append(e)

    if not sheer_edges:
        return None
    try:
        groups = Part.sortEdges(sheer_edges)
        if not groups:
            return None
        best = max(groups, key=lambda g: (sum(e.Length for e in g),
                                          max(e.BoundBox.XMax for e in g)
                                          - min(e.BoundBox.XMin for e in g)))
        wire = Part.Wire(best)
        if wire is None or not wire.isValid() or not wire.Edges:
            return None
        return wire
    except Exception:
        return None


def _sheer_wire_from_columns(hull, per_span=24):
    """Fallback: Scherlinie direkt aus den Rumpf-Längslinien (letzte Punktspalte)
    als dicht interpolierter Spline. Das ist geometrisch exakt dieselbe Kurve wie
    die obere Rumpfkante, inkl. Bugbereich (y -> 0 am Stem)."""
    try:
        pts, _note = edge_points(hull, per_span)
    except Exception:
        return None
    pts = [p for p in pts if p is not None]
    if len(pts) < 2:
        return None
    try:
        c = Part.BSplineCurve()
        c.interpolate(pts)
        return c.toShape()
    except Exception:
        return None


MIN_PT_DIST = 5.0  # mm, verhindert zusammenfallende/extrem nahe Punkte


def _spaced_points(pts, min_dist=MIN_PT_DIST):
    """Behält Punkte mit mindestens min_dist Abstand und sichert den letzten Punkt."""
    if not pts:
        return []
    kept = [pts[0]]
    for p in pts[1:]:
        if p is None:
            continue
        if (p - kept[-1]).Length >= min_dist:
            kept.append(p)
    last = pts[-1]
    if last is not None and (last - kept[-1]).Length > 1e-6:
        kept.append(last)
    return kept


def build_deck_from_sheer(hull_shape, div, flat, hull=None, transom_plane=None):
    """Build the deck as a loft through camber rings, with ring 0 = the hull
    sheer line. Returns (shape, info) or (None, None) if the sheer line cannot
    be determined.

    FIX: Die extrahierte Wire wird nur verwendet, wenn sie >= 95 % der
    Rumpflänge abdeckt und am Bug (x min) ankommt; sonst Fallback auf die
    Säulen-basierte Scherlinie (_sheer_wire_from_columns)."""
    # 1st choice: the top boundary edge of the hull loft surface itself (topology, no heuristics)
    sheer_wire = _top_edge_from_loft(hull_shape)
    if sheer_wire is None:
        # 2nd choice: heuristic edge search (older behaviour)
        sheer_wire = _find_hull_sheer_wire(hull_shape, transom_plane)

    # Nur verwenden, wenn die Wire den Rumpf wirklich ueberdeckt
    # (sonst endet das Deck vor dem Bug bzw. ist eine Muell-Kette).
    if sheer_wire is not None and hull_shape is not None and not hull_shape.isNull():
        bb = hull_shape.BoundBox
        wb = sheer_wire.BoundBox
        covered = (wb.XLength >= 0.95 * bb.XLength
                   and wb.XMin <= bb.XMin + 0.01 * bb.XLength
                   and wb.XMax >= bb.XMax - 0.01 * bb.XLength)
        if not covered:
            App.Console.PrintWarning(
                "Deck: extracted sheer wire covers only %.1f%% of the hull length "
                "- using the column-based sheer line instead.\n"
                % (100.0 * wb.XLength / max(bb.XLength, 1e-9)))
            sheer_wire = None

    # Fallback: Scherlinie aus den Rumpf-Längslinien (geometrisch identisch)
    if sheer_wire is None and hull is not None:
        sheer_wire = _sheer_wire_from_columns(hull)
        if sheer_wire is not None:
            App.Console.PrintWarning(
                "Deck: sheer line built from hull columns (not a shared hull edge) "
                "- sew with tolerance >= 0.01 mm.\n")

    if sheer_wire is None:
        return None, None

    # Part.Wire has no FirstParameter/LastParameter - only Part.Edge does.
    # discretize() walks the whole wire and returns evenly spaced points in order.
    N = SHEER_SAMPLES
    try:
        sheer_pts = list(sheer_wire.discretize(Number=N + 1))
    except Exception:
        return None, None
    if len(sheer_pts) < 2:
        return None, None

    bs = [max(abs(p.y), MIN_HALF_BEAM) for p in sheer_pts]
    fs = [camber_height(b, div, flat) for b in bs]

    # ring 0 = the sheer line itself; its direction defines the parameter
    # direction of all subsequent rings, so no reversing needed.
    rings = [sheer_wire]

    K = 1 if flat else CAMBER_RINGS
    for k in range(1, K + 1):
        frac = 1.0 - k / float(K)               # 1 -> 0 as k increases
        pts = []
        for p, b, f in zip(sheer_pts, bs, fs):
            y = frac * p.y
            z = p.z + f * (1.0 - frac * frac)   # exact parabola in y/b
            pts.append(Vector(p.x, y, z))
        try:
            c = Part.BSplineCurve()
            c.interpolate(pts)
            rings.append(c.toShape())
        except Exception:
            return None, None

    try:
        # ruled=True: der Loft geht durch alle Ringe EXAKT hindurch.
        # Ring 0 ist die Rumpf-Oberkante, damit ist die Deck-Aussenkante
        # bitgenau dieselbe Kurve wie die Rumpfkante -> Naht schliesst.
        shape = Part.makeLoft(rings, False, True, False)
    except Exception:
        return None, None
    if shape is None or shape.isNull() or not shape.Faces:
        return None, None

    f_max, x_max, beam_max = 0.0, 0.0, 0.0
    for p, b, f in zip(sheer_pts, bs, fs):
        if f >= f_max:
            f_max, x_max, beam_max = f, p.x, 2.0 * b
    info = {"n": len(sheer_pts), "f_max": f_max, "x_max": x_max, "beam_max": beam_max}
    return shape, info


# keep the old name as an alias (nothing else in the codebase calls it,
# but older imports stay working)
_build_deck_from_sheer = build_deck_from_sheer


# ================= Legacy fallback (independent loft) =================
def _build_deck_legacy(hull, div, flat, trim=True):
    """Old behaviour: independent parabolic loft through cambered sections.
    Only used when the hull's sheer line cannot be determined at all."""
    pts, note = edge_points(hull)
    if len(pts) < 2:
        raise ValueError("Not enough support curves for a deck")
    secs, f_max, x_max, beam_max = [], 0.0, 0.0, 0.0
    for E in pts:
        b = max(abs(E.y), MIN_HALF_BEAM)
        f = camber_height(b, div, flat)
        if f >= f_max:
            f_max, x_max, beam_max = f, E.x, 2.0 * b
        secs.append(deck_section(E, f))
    shape = Part.makeLoft(secs, False, False, False, 3)

    if trim:
        shape, trim_note = _trim_by_transom(hull, shape)
        if trim_note:
            note = (note + " | " + trim_note) if note else trim_note

    return shape, note, {"n": len(secs), "f_max": f_max, "x_max": x_max, "beam_max": beam_max}


def _trim_by_transom(hull, shape):
    """Cut 'shape' off aft of the transom. Returns (shape, note)."""
    if shape is None or shape.isNull():
        return shape, ""
    try:
        from additional_structure import transom
        return transom.trim_shape(hull.Document, hull, shape)
    except Exception:
        App.Console.PrintError("Deck trim failed:\n" + traceback.format_exc() + "\n")
        return shape, "Deck trim failed"


# ================= Public builder =================
def build_deck_shape(hull, div, flat, trim=True):
    """Build the deck.

    Die Sheer-Referenz ist immer der ungetrimmte Rumpf-Loft. Das Deck wird in
    voller Rumpflänge gebaut und erst ANSCHLIESSEND (trim=True) vom Transom
    geschnitten. Nur so folgt die achterliche Deckkante der Transomfläche und
    passt exakt zur Schnittkante des Rumpfs (Sewing kann die Naht schließen).

    trim=True  -> Deck wird nach dem Bau von transom.trim_shape geschnitten.
    trim=False -> Deck in voller Länge (inkl. Bereich hinter dem Transom);
                  wird von transom.build_plate für den Frischschnitt der
                  Deck-Schnittkurve verwendet.

    Returns (shape, note, info). Falls back to the legacy independent loft if
    the sheer line cannot be determined from the hull."""
    # 1. UNGETRIMMTE Referenz fuer die Sheer-Linie (immer!)
    hull_shape = None
    try:
        hull_shape = hull_mod.loft_shape(hull)[0]
    except Exception:
        hull_shape = None
    if hull_shape is None or hull_shape.isNull():
        # Notfall: getrimmtes Shape als Referenz (schlechter, aber besser als nichts).
        if hull is not None and hull.Shape is not None and not hull.Shape.isNull():
            hull_shape = hull.Shape

    # 2. Transom-Ebene fuer den Sheer-Filter besorgen
    tplane = _transom_plane(hull, hull_shape)

    # 3. Sheer-based path
    if hull_shape is not None and not hull_shape.isNull():
        shape, info = build_deck_from_sheer(hull_shape, div, flat,
                                            hull=hull, transom_plane=tplane)
        if shape is not None:
            note = ("Deck built as loft through camber rings from the hull's "
                    "sheer line.")
            if trim:
                shape, trim_note = _trim_by_transom(hull, shape)
                if trim_note:
                    note = note + " | " + trim_note
                else:
                    note = note + " | trimmed aft of the transom."
            return shape, note, info

    # 4. Fallback
    App.Console.PrintWarning(
        "Deck: could not determine hull sheer line, using legacy loft.\n")
    return _build_deck_legacy(hull, div, flat, trim)


# ================= Document object =================
def find_deck(doc):
    return doc.getObject(DECK_NAME)


def ensure_deck(doc):
    o = doc.getObject(DECK_NAME)
    if o is None:
        o = doc.addObject("Part::Feature", DECK_NAME)
        vo = o.ViewObject
        if vo is not None:
            col, tr = DECK_STYLE
            vo.ShapeColor = col
            vo.LineColor = (0.2, 0.2, 0.2)
            vo.Transparency = tr
            vo.Visibility = True
    if not hasattr(o, "CamberDivisor"):
        o.addProperty("App::PropertyFloat", "CamberDivisor", "Deck",
                      "Camber = 1/N of the full beam at each section (N = 10 ... 200)")
        o.CamberDivisor = DEFAULT_DIV
    if not hasattr(o, "Flat"):
        o.addProperty("App::PropertyBool", "Flat", "Deck", "Flat deck (no camber)")
        o.Flat = False
    return o


def refresh(doc=None):
    """Rebuild an existing deck from its stored settings (called when the hull panel closes,
    so the deck follows hull edits). Does nothing if there is no deck or no hull."""
    doc = doc or App.ActiveDocument
    if doc is None:
        return
    deck, hull = find_deck(doc), hull_mod.find_hull(doc)
    if deck is None or hull is None or not hasattr(deck, "CamberDivisor"):
        return
    try:
        shape, _note, _info = build_deck_shape(hull, float(deck.CamberDivisor), bool(deck.Flat))
        deck.Shape = shape
    except Exception:
        App.Console.PrintError("Deck refresh failed:\n" + traceback.format_exc() + "\n")


# ================= TaskPanel (one tab of additional_structure_panel) =================
class DeckPanel:
    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.hull = hull_mod.find_hull(self.doc) if self.doc is not None else None
        self._closed = False
        self._busy = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Deck")
        lay = QtWidgets.QVBoxLayout(self.form)

        if self.hull is None:
            lay.addWidget(QtWidgets.QLabel("No hull found in the active document."))
            lay.addStretch(1)
            return

        deck = find_deck(self.doc)
        div = float(deck.CamberDivisor) if deck is not None and hasattr(deck, "CamberDivisor") else DEFAULT_DIV
        flat = bool(deck.Flat) if deck is not None and hasattr(deck, "Flat") else False

        # --- Deck group ---
        box = QtWidgets.QGroupBox("Deck plate (centreline to deck edge)")
        g = QtWidgets.QGridLayout(box)

        g.addWidget(QtWidgets.QLabel("Camber  1 /"), 0, 0)
        self.div = QtWidgets.QDoubleSpinBox()
        self.div.setRange(MIN_DIV, MAX_DIV)
        self.div.setDecimals(0)
        self.div.setSingleStep(5.0)
        self.div.setKeyboardTracking(False)
        self.div.setValue(max(MIN_DIV, min(MAX_DIV, div)))
        self.div.setToolTip("Crown height = full beam / N. 50 = default, 40 = more camber.")
        g.addWidget(self.div, 0, 1)

        self.flat = QtWidgets.QCheckBox("Flat (no camber)")
        self.flat.setChecked(flat)
        g.addWidget(self.flat, 1, 0, 1, 2)

        self.live = QtWidgets.QCheckBox("Live update when parameters change")
        self.live.setChecked(True)
        g.addWidget(self.live, 2, 0, 1, 2)

        r = QtWidgets.QHBoxLayout()
        self.btnUpdate = QtWidgets.QPushButton("Update deck" if deck is not None else "Create deck")
        self.btnUpdate.clicked.connect(self.on_update)
        r.addWidget(self.btnUpdate)
        self.btnRemove = QtWidgets.QPushButton("Remove deck")
        self.btnRemove.clicked.connect(self.on_remove)
        self.btnRemove.setEnabled(deck is not None)
        r.addWidget(self.btnRemove)
        g.addLayout(r, 3, 0, 1, 2)
        lay.addWidget(box)

        self.info = QtWidgets.QLabel("Camber is measured against the full beam at the deck edge of each "
                                     "section; the crown lies on the centreline. The deck follows hull edits "
                                     "when the hull panel is closed. Dimensions in m.")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color: #b00020;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        lay.addStretch(1)

        self.div.valueChanged.connect(self.on_param)
        self.flat.toggled.connect(self.on_param)
        self.div.setEnabled(not flat)

        if deck is not None:
            self.update_deck()

    # ---- helpers ----
    def deck_exists(self):
        return find_deck(self.doc) is not None

    def update_deck(self):
        if self._busy or self._closed or self.hull is None:
            return
        self._busy = True
        try:
            flat = self.flat.isChecked()
            div = float(self.div.value())
            try:
                shape, note, info = build_deck_shape(self.hull, div, flat)
            except Exception as e:
                self.status.setText(f"Deck failed: {e}")
                App.Console.PrintError("Deck failed:\n" + traceback.format_exc() + "\n")
                return
            o = ensure_deck(self.doc)
            o.Shape = shape
            o.CamberDivisor = div
            o.Flat = flat
            if o.ViewObject:
                o.ViewObject.Visibility = True
            self.status.setText(note)
            if flat:
                txt = f"Flat deck, {info['n']} sections."
            else:
                txt = (f"{info['n']} sections. Max. crown {info['f_max'] / hull_mod.UNIT:.3f} m "
                       f"at x = {info['x_max'] / hull_mod.UNIT:.2f} m (beam {info['beam_max'] / hull_mod.UNIT:.3f} m).")
            self.info.setText(txt + " Dimensions in m.")
            self.btnUpdate.setText("Update deck")
            self.btnRemove.setEnabled(True)
        finally:
            self._busy = False

    # ---- events ----
    def on_param(self, _v=None):
        self.div.setEnabled(not self.flat.isChecked())
        if self.deck_exists():
            if self.live.isChecked():
                self.update_deck()
            else:
                self.status.setText("Parameters changed - press 'Update deck'.")

    def on_update(self):
        self.update_deck()

    def on_remove(self):
        deck = find_deck(self.doc)
        if deck is None:
            return
        if QtWidgets.QMessageBox.question(
                self.form, "Remove deck", "Really remove the deck?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        self.doc.removeObject(deck.Name)
        self.btnUpdate.setText("Create deck")
        self.btnRemove.setEnabled(False)
        self.info.setText("Deck removed.")
        self.status.setText("")

    def _close(self):
        self._closed = True
        return True

    def accept(self):
        return self._close()

    def reject(self):
        return self._close()
