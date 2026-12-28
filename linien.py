# -*- coding: utf-8 -*-
# Ship lines plan for FreeCAD 1.1.x
# Hull: X = longitudinal, Y = transverse, Z = vertical
# Profile view: buttocks + waterlines (X-Z)
# Body plan: frame sections (Y-Z)
# Waterlines plan: waterlines + buttocks + frames (X-Y)
# Sheet size computed automatically, no DIN format.
import FreeCAD as App
import FreeCADGui as Gui
import Part
import math
import os
import tempfile

# Ensure the TechDraw object types are registered even when the user is
# running this from a non-TechDraw workbench (e.g. ShipDesign).
try:
    import TechDraw
    import TechDrawGui
except ImportError:
    App.Console.PrintError("TechDraw module is not available.\n")

try:
    from PySide import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

# True: stern at smallest X (frames counted from aft).
# False: stern at largest X.
STERN_AT_XMIN = True

DOC = None


def _get_doc_and_hull():
    """Return (document, hull object). Raises RuntimeError with a clear message."""
    doc = App.ActiveDocument
    if doc is None:
        raise RuntimeError("Please open a document containing a hull first.")
    hull = doc.getObject("hull") or doc.getObject("Rumpf")
    if hull is None:
        raise RuntimeError("No object named 'hull' or 'Rumpf' found in the document.")
    if hull.Shape.isNull():
        raise RuntimeError("The hull object has no valid shape.")
    return doc, hull


def _bind_doc():
    """Set module-level DOC. Does not clobber it on failure."""
    doc, hull = _get_doc_and_hull()
    global DOC
    DOC = doc
    return hull


def hull_shape():
    return _bind_doc().Shape


def section(shape, axis, value):
    """Cross-section of shape at the given coordinate.
    axis: 0 = X-plane (frame), 1 = Y-plane (buttock), 2 = Z-plane (waterline)."""
    bb = shape.BoundBox
    m = max(bb.XLength, bb.YLength, bb.ZLength) * 0.5 + 100
    lo = [bb.XMin - m, bb.YMin - m, bb.ZMin - m]
    hi = [bb.XMax + m, bb.YMax + m, bb.ZMax + m]
    a, b = [i for i in range(3) if i != axis]
    pts = []
    for u, v in ((lo[a], lo[b]), (hi[a], lo[b]), (hi[a], hi[b]),
                 (lo[a], hi[b]), (lo[a], lo[b])):
        p = [0.0, 0.0, 0.0]
        p[axis] = value
        p[a] = u
        p[b] = v
        pts.append(App.Vector(*p))
    try:
        face = Part.Face(Part.makePolygon(pts))
        result = shape.section(face)
        if result.isNull() or not result.Edges:
            return None
        return result
    except Exception as e:
        App.Console.PrintWarning("Section error: %s\n" % e)
        return None


def add_curve(group, name, label, shape):
    if shape is None or shape.isNull() or not shape.Edges:
        return None
    obj = DOC.addObject("Part::Feature", name)
    obj.Label = label
    obj.Shape = shape
    if group is not None:
        group.addObject(obj)
    return obj


def frame_half(shape, x, side):
    """Half frame on the requested side (side=+1: Y>=0, side=-1: Y<=0).
    If the hull only exists on the opposite side, the frame is mirrored."""
    bb = shape.BoundBox
    m = max(bb.XLength, bb.YLength, bb.ZLength) * 0.5 + 100
    z0, z1 = bb.ZMin - m, bb.ZMax + m
    for s in (side, -side):
        if s > 0:
            y0, y1 = 0.0, bb.YMax + m
        else:
            y0, y1 = bb.YMin - m, 0.0
        pts = [App.Vector(x, y0, z0), App.Vector(x, y1, z0),
               App.Vector(x, y1, z1), App.Vector(x, y0, z1),
               App.Vector(x, y0, z0)]
        try:
            res = shape.section(Part.Face(Part.makePolygon(pts)))
        except Exception as e:
            App.Console.PrintWarning("Half-frame error: %s\n" % e)
            continue
        if res.isNull() or not res.Edges or res.Length < 1e-3:
            continue
        if s != side:
            res = res.mirror(App.Vector(0, 0, 0), App.Vector(0, 1, 0))
        return res
    return None


def deck_line(shape, n_pts=120):
    """Top edge of the hull: for each station the highest vertex of the section,
    all points joined as a polyline (always on the same side)."""
    bb = shape.BoundBox
    L = bb.XLength
    eps = max(L * 1e-4, 0.5)
    pts = []
    for k in range(n_pts + 1):
        x = bb.XMin + eps + k * (L - 2 * eps) / float(n_pts)
        sec = section(shape, 0, x)
        if sec is None or not sec.Vertexes:
            continue
        verts = [v for v in sec.Vertexes if v.Y > 1e-3]
        if not verts:
            verts = list(sec.Vertexes)
        top = max(verts, key=lambda v: v.Z)
        pts.append(App.Vector(top.X, top.Y, top.Z))
    if len(pts) < 2:
        return None
    return Part.makePolygon(pts)


def centerline(shape, ytol=None):
    """Inner boundary edge(s) of the surface (adjacent to one face only, near
    the centre plane), projected onto Y = 0."""
    bb = shape.BoundBox
    B = max(abs(bb.YMin), abs(bb.YMax))
    if ytol is None:
        ytol = max(B * 0.08, 1.0)
    edges = []
    for e in shape.Edges:
        try:
            if len(shape.ancestorsOfType(e, Part.Face)) != 1:
                continue
            pts = e.discretize(Number=60)
        except Exception:
            continue
        if all(abs(p.y) <= ytol for p in pts):
            edges.append(pts)
    if not edges:
        return None
    segs = []
    for pts in edges:
        flat = [App.Vector(p.x, 0.0, p.z) for p in pts]
        clean = [flat[0]]
        for p in flat[1:]:
            if (p - clean[-1]).Length > 1e-6:
                clean.append(p)
        if len(clean) >= 2:
            segs.append(Part.makePolygon(clean))
    if not segs:
        return None
    return Part.Compound(segs)


def values_between(vmin, vmax, step, omit_zero=False):
    if step <= 0:
        return []
    a = int(math.ceil(vmin / step))
    b = int(math.floor(vmax / step))
    vals = [k * step for k in range(a, b + 1)]
    if omit_zero:
        vals = [v for v in vals if abs(v) > 1e-7]
    return vals


def make_group(name, label):
    g = DOC.addObject("App::DocumentObjectGroup", name)
    g.Label = label
    return g


def set_view(view, sources, direction, xdirection, x, y, scale):
    view.Source = sources
    view.Direction = App.Vector(*direction)
    view.XDirection = App.Vector(*xdirection)
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X = x
    view.Y = y
    return view


def create_plan(wl_step, butt_step, frame_step, scale_choice, margin, gap, mirror):
    hull = hull_shape()               # sets DOC via _bind_doc()
    bb = hull.BoundBox
    L, B, H = bb.XLength, bb.YLength, bb.ZLength
    if min(L, B, H) <= 0:
        raise RuntimeError("Invalid hull surface dimensions.")
    den = (10 if L <= 20000 else 100) if scale_choice == 0 else int(scale_choice)
    scale = 1.0 / den

    # Remove previous output
    old_names = [
        "LinesPlan_Waterlines", "LinesPlan_Buttocks", "LinesPlan_Frames",
        "LinesPlan_Profile_View", "LinesPlan_Body_View",
        "LinesPlan_WL_View", "LinesPlan_Page", "LinesPlan_Template",
        "LinesPlan_HalfFrames", "LinesPlan_DeckEdge",
        "LinesPlan_Waterlines_Mirrored", "LinesPlan_Buttocks_Mirrored",
    ]
    for name in old_names:
        old = DOC.getObject(name)
        if old:
            DOC.removeObject(old.Name)
    for obj in list(DOC.Objects):
        if obj.Name.startswith(("WL_", "WLM_", "Buttock_", "ButtockM_", "Frame_", "FrameH_")):
            DOC.removeObject(obj.Name)
    DOC.recompute()

    gwl = make_group("LinesPlan_Waterlines", "Waterlines")
    gbutt = make_group("LinesPlan_Buttocks", "Buttocks")
    gframe = make_group("LinesPlan_Frames", "Frames")
    ghalf = make_group("LinesPlan_HalfFrames", "Half-frames (Body Plan)")
    gwlm = make_group("LinesPlan_Waterlines_Mirrored", "Waterlines (mirrored)")
    gbuttm = make_group("LinesPlan_Buttocks_Mirrored", "Buttocks (mirrored)")

    # Waterlines: horizontal planes Z = constant
    tol_y = max(bb.YLength * 1e-3, 0.5)
    one_sided = bb.YMin >= -tol_y or bb.YMax <= tol_y
    for i, z in enumerate(values_between(bb.ZMin, bb.ZMax, wl_step)):
        sh = section(hull, 2, z)
        add_curve(gwl, "WL_%03d" % i, "WL Z=%.0f mm" % z, sh)
        if mirror and one_sided and sh is not None and not sh.isNull():
            add_curve(gwlm, "WLM_%03d" % i, "WL mirrored Z=%.0f mm" % z,
                      sh.mirror(App.Vector(0, 0, 0), App.Vector(0, 1, 0)))

    # Buttocks: vertical longitudinal planes Y = constant
    yvals = values_between(bb.YMin, bb.YMax, butt_step, False)
    if mirror and bb.YMin >= -1e-6:
        yvals = sorted(set(yvals + [-v for v in yvals if v > 1e-7]))
    elif mirror and bb.YMax <= 1e-6:
        yvals = sorted(set(yvals + [-v for v in yvals if v < -1e-7]))
    if not any(abs(v) < 1e-9 for v in yvals):
        yvals.append(0.0)
        yvals.sort()
    for i, y in enumerate(yvals):
        mirrored = False
        if abs(y) < 1e-9:
            sh = centerline(hull)
            if sh is None:
                sh = section(hull, 1, 0.0)
        else:
            sh = section(hull, 1, y)
            if (sh is None or sh.isNull() or not sh.Edges) and mirror:
                sh2 = section(hull, 1, -y)
                if sh2 is not None and not sh2.isNull() and sh2.Edges:
                    sh = sh2.mirror(App.Vector(0, 0, 0), App.Vector(0, 1, 0))
                    mirrored = True
        if mirrored:
            add_curve(gbuttm, "ButtockM_%03d" % i, "Buttock mirrored Y=%.0f mm" % y, sh)
        else:
            add_curve(gbutt, "Buttock_%03d" % i, "Buttock Y=%.0f mm" % y, sh)

    # Frames: transverse planes X = constant
    n_intervals = max(2, int(math.ceil(L / float(frame_step))))
    frame_positions = [bb.XMin + (i * L / float(n_intervals)) for i in range(1, n_intervals)]
    for i, x in enumerate(frame_positions, start=1):
        nr = i if STERN_AT_XMIN else n_intervals - i
        sh = section(hull, 0, x)
        add_curve(gframe, "Frame_%03d" % i, "Frame %d X=%.1f mm" % (nr, x), sh)
        rel = (x - bb.XMin) / L
        aft = (rel < 0.5) if STERN_AT_XMIN else (rel > 0.5)
        midship = abs(rel - 0.5) < 1e-6
        if midship:
            sides = (-1, 1)
        elif aft:
            sides = (-1,)
        else:
            sides = (1,)
        for s in sides:
            hs = frame_half(hull, x, s)
            add_curve(ghalf, "FrameH_%03d_%s" % (i, "P" if s < 0 else "S"),
                      "Frame %d %s" % (nr, "port" if s < 0 else "starboard"), hs)

    deck = add_curve(None, "LinesPlan_DeckEdge", "Deck edge", deck_line(hull))
    deck_objs = [deck] if deck else []

    DOC.recompute()

    wl_objs = list(gwl.Group)
    butt_objs = list(gbutt.Group)
    frame_objs = list(gframe.Group)
    half_objs = list(ghalf.Group)
    wlm_objs = list(gwlm.Group)
    buttm_objs = list(gbuttm.Group)

    if not wl_objs or not butt_objs or not frame_objs or not half_objs:
        raise RuntimeError(
            "At least one curve family is empty. Check spacings and surface position "
            "(waterlines=%d, buttocks=%d, frames=%d).\n"
            "X range: %.1f .. %.1f mm; frame spacing: %.1f mm; stations placed: %d"
            % (len(wl_objs), len(butt_objs), len(frame_objs),
               bb.XMin, bb.XMax, frame_step, len(frame_positions))
        )

    # Full beam for the body plan (both sides, symmetric about Y=0)
    B_full = 2.0 * max(abs(bb.YMin), abs(bb.YMax))
    sw, sh_ = L * scale + 10, H * scale + 10
    bw, bh = B_full * scale + 10, H * scale + 10
    pw, ph = L * scale + 10, B * scale + 10

    body_shift = 0.0
    page_w = 2 * margin + sw + gap + bw
    page_h = 2 * margin + sh_ + gap + ph

    def write_svg(path, w, h):
        svg = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="%.2fmm" height="%.2fmm"
 viewBox="0 0 %.2f %.2f">
 <rect x="0.5" y="0.5" width="%.2f" height="%.2f" fill="none" stroke="black" stroke-width="0.5"/>
 <text x="%.2f" y="12" font-family="sans-serif" font-size="5">SHIP LINES PLAN</text>
 <text x="%.2f" y="19" font-family="sans-serif" font-size="3">Scale 1:%d | L = %.0f mm | B = %.0f mm</text>
 <text x="%.2f" y="%.2f" font-family="sans-serif" font-size="3">PROFILE VIEW</text>
 <text x="%.2f" y="%.2f" font-family="sans-serif" font-size="3">BODY PLAN</text>
 <text x="%.2f" y="%.2f" font-family="sans-serif" font-size="3">WATERLINES PLAN</text>
</svg>''' % (
            w, h, w, h, w - 1, h - 1,
            margin, margin, den, L, B_full,
            margin, margin + ph + gap + sh_ + 5,
            margin + sw + gap + body_shift, margin + ph + gap + bh + 5,
            margin, margin + ph - 2,
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)

    svg_path = os.path.join(tempfile.gettempdir(), "FreeCAD_ShipLinesPlan.svg")
    write_svg(svg_path, page_w, page_h)

    try:
        template = DOC.addObject("TechDraw::DrawSVGTemplate", "LinesPlan_Template")
        template.Template = svg_path
        page = DOC.addObject("TechDraw::DrawPage", "LinesPlan_Page")
        page.Label = "Ship Lines Plan"
        page.Template = template

        v1 = DOC.addObject("TechDraw::DrawViewPart", "LinesPlan_Profile_View")
        v1.Label = "Profile"
        page.addView(v1)
        set_view(v1, butt_objs + wl_objs + frame_objs + deck_objs, (0, -1, 0), (1, 0, 0),
                 margin + sw / 2, margin + ph + gap + sh_ / 2, scale)

        v2 = DOC.addObject("TechDraw::DrawViewPart", "LinesPlan_Body_View")
        v2.Label = "Body Plan"
        page.addView(v2)
        set_view(v2, half_objs + wl_objs + wlm_objs + butt_objs + buttm_objs,
                 (1, 0, 0), (0, 1, 0),
                 margin + sw + gap + bw / 2 + body_shift, margin + ph + gap + bh / 2, scale)

        v3 = DOC.addObject("TechDraw::DrawViewPart", "LinesPlan_WL_View")
        v3.Label = "Waterlines"
        page.addView(v3)
        set_view(v3, wl_objs + butt_objs + frame_objs, (0, 0, -1), (1, 0, 0),
                 margin + pw / 2, margin + ph / 2, scale)
    except Exception as e:
        App.Console.PrintError(
            "TechDraw objects could not be created: %s\n"
            "Make sure the TechDraw workbench/module is available.\n" % e
        )
        raise

    DOC.recompute()

    # Page im Zeichenfenster öffnen
    vp = Gui.getDocument(DOC.Name).getObject(page.Name)
    if vp is not None:
        vp.doubleClicked()
    Gui.updateGui()

    App.Console.PrintMessage(
        "Lines plan created. Scale 1:%d, sheet %.0f x %.0f mm. "
        "Spacings: WL %.0f, buttocks %.0f, frames %.0f mm.\n"
        "Open the TechDraw workbench to view the page '%s'.\n"
        % (den, page_w, page_h, wl_step, butt_step, frame_step, page.Name)
    )
    return page


# ================= Panel =================
class LinesPlanPanel:
    """Lines plan panel for tab operation (no own dialog)."""

    def __init__(self):
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Ship Lines Plan")
        lay = QtWidgets.QVBoxLayout(self.form)

        intro = QtWidgets.QLabel(
            "Creates the lines plan from the hull object. "
            "Sheet size is computed automatically. "
            "After creation, switch to the TechDraw workbench to view the page."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        f = QtWidgets.QFormLayout()
        lay.addLayout(f)
        self.wl = self._spin(200);    f.addRow("Waterline spacing:", self.wl)
        self.butt = self._spin(250);  f.addRow("Buttock spacing:", self.butt)
        self.frames = self._spin(500); f.addRow("Frame spacing:", self.frames)

        self.scale = QtWidgets.QComboBox()
        self.scale.addItem("Automatic", 0)
        for d in (10, 20, 50, 100, 200):
            self.scale.addItem("1:%d" % d, d)
        f.addRow("Scale:", self.scale)

        self.margin = QtWidgets.QDoubleSpinBox()
        self.margin.setRange(5, 500); self.margin.setValue(25)
        self.margin.setSuffix(" mm"); f.addRow("Sheet margin:", self.margin)

        self.gap = QtWidgets.QDoubleSpinBox()
        self.gap.setRange(5, 500); self.gap.setValue(30)
        self.gap.setSuffix(" mm"); f.addRow("View spacing:", self.gap)

        self.mirror = QtWidgets.QCheckBox("Mirror one-sided hull")
        self.mirror.setChecked(True)
        lay.addWidget(self.mirror)

        self.info = QtWidgets.QLabel(); self.info.setWordWrap(True)
        lay.addWidget(self.info)

        run = QtWidgets.QPushButton("Create lines plan")
        run.clicked.connect(self._run)
        lay.addWidget(run)

        try:
            self._set_defaults()
        except Exception as e:
            self.info.setText("Hull not available: {}".format(e))

    def _spin(self, v):
        w = QtWidgets.QDoubleSpinBox()
        w.setRange(1, 100000); w.setDecimals(0)
        w.setValue(v); w.setSuffix(" mm")
        return w

    def _set_defaults(self):
        bb = hull_shape().BoundBox
        L = bb.XLength
        if L < 20000:
            self.wl.setValue(200); self.butt.setValue(250)
        elif L <= 50000:
            self.wl.setValue(500); self.butt.setValue(500)
        else:
            self.wl.setValue(1000); self.butt.setValue(2500)
        self.frames.setValue(max(1, L / 20.0))
        self.info.setText(
            "Detected length: {:.2f} m | beam: {:.2f} m | depth: {:.2f} m".format(
                bb.XLength / 1000, bb.YLength / 1000, bb.ZLength / 1000))

    def _run(self):
        try:
            create_plan(self.wl.value(), self.butt.value(), self.frames.value(),
                        self.scale.currentData(), self.margin.value(),
                        self.gap.value(), self.mirror.isChecked())
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            App.Console.PrintError("Lines plan: {}\n{}\n".format(e, tb))
            QtWidgets.QMessageBox.critical(
                self.form, "Lines Plan Error",
                "{}\n\nSee the report view for details.".format(e))

    def accept(self): return True
    def reject(self): return True
