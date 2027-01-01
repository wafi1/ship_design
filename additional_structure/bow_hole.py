# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>


"""
Bow closure / watertight solid for the AutoYacht-style hull.

Workflow (Watertight tab):
  1. Stem check.
  2. Sew the HALF-model faces (hull + deck + transom).
  3. Midship lid at y=0 with THREE independent strategies:
        S1) geometric section: half_shell.section(Plane at y=0)
        S2) manual edge collection + Part.sortEdges + length plausibility
        S3) polar sort of all y=0 boundary points (works for convex
            mid-ship contours, robust against missing endpoints)
  4. Close the half shell with the lid -> half solid.
  5. Mirror -> fuse the two halves - WITHOUT removeSplitter.
  6. Store 'ship_solid'.

New in v6 (boolean stability fix):
  * MAX_SEW_TOL = 0.1 mm. All sewing loops are capped at this tolerance.
    Higher tolerances (0.5 - 10 mm, v5) produced a solid whose seams carry
    0.5 - 1 mm edge tolerances, which made EVERY later boolean (deck box,
    transom box, waterline cut) unstable: displacement table showed
    non-monotonic jumps (e.g. -67 % at draft 2.9 m). v6 fixes this.
  * _sew_half really sews (v5 returned an unsewn makeShell in the fast
    path). The half shell is now properly joined at y=0 edges, so
    _close_with_lid needs only small tolerances.
  * _best_shell no longer silently discards faces. Every caller checks
    that the face count survived the sewing step. If a shell split off,
    we abort with a clear message instead of building a solid with
    half the faces.
  * _finish_face: fix() only as last resort, and only if the boundary
    did not move by more than 0.01 mm. v5's fix() moved lid edges away
    from the shell's y=0 boundary, which then forced higher sewing
    tolerances - the root cause of the instability.
  * _full_by_sewing: face count check + capped tolerance + (as before)
    volume match. If sewing does not give a valid solid at <= 0.1 mm,
    we fall back to mirror + fuse with a warning.
  * Monotonicity self-test at the end of make_watertight: cut waterline
    slabs and verify that displacement grows monotonically with draft.
    This catches broken solids immediately (the exact symptom of v5).

Fixes from v4 kept:
  * Sew 3 half faces (works) instead of 6 mirrored faces (fails).
  * fuse() the two mirrored half solids - no removeSplitter (was the
    20-minute hang).
  * Prerequisites check: no deck or no transom -> clear message
    instead of useless sewing attempts.

Open with:  from additional_structure import bow_hole; bow_hole.open_panel()
Or as a tab:  bow_hole.BowHolePanel(doc)
"""

import math
import time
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

AFT_SIGN = getattr(hull_mod, "AFT_SIGN", -1)

# ------------------------------------------------------------- constants
SOLID_NAME       = "ship_solid"
STEM_Y_THRESHOLD = 5.0         # mm, max |y| for "stem on centre plane"
STRICT_CLOSE     = False       # True: abort if the half shell does not close;
                               # False: still build a solid from the open shell
                               # (with a warning) like before
MAX_SEW_TOL      = 0.1         # mm -- hard ceiling for every sewing step.
                               # Larger tolerances make the solid unusable for
                               # later boolean operations (the v5 bug).
SEW_TOLERANCES   = (0.001, 0.005, 0.01, 0.05, MAX_SEW_TOL)
Y0_EDGE_TOL      = 0.1         # mm, |y| below which an edge is "at y=0"
LID_MAX_AREA_MM2 = 1.0e9       # hard upper bound, further limited below
LID_MIN_AREA_MM2 = 1.0

# Plausibility limits relative to the hull's own dimensions
EDGE_LEN_FACTOR     = 3.0      # an edge may be at most 3x the hull diagonal
LID_AREA_FACTOR_MAX = 3.0      # lid area <= 3x (X * Z) of the hull bbox
LID_AREA_FACTOR_MIN = 0.02     # lid area >= 2% of (X * Z) of the hull bbox

SELFTEST_STEPS      = 20       # waterline slabs in the monotonicity test
SELFTEST_FUZZY      = 0.1      # mm, fuzzy tolerance used by the self-test
FIX_MAX_DEVIATION   = 0.01     # mm, fix() may move the lid boundary at most

BOP_FIX_TOLERANCES = (1e-4, 1e-3, 1e-2)   # fix()-Staffel fuer die Solid-Reparatur
STRICT_BOP         = False   # True: abbrechen, wenn der BOP-Check fehlschlaegt
FUZZY_BOOL         = 0.05    # mm, Fuzzy-Toleranz fuer den Fallback-Boolean

# ================================================================ helpers
def _find_stem_curve(hull):
    try:
        curves = hull_mod.get_curves(hull)
    except Exception:
        return None
    best = None
    for t, pts, moms in curves:
        if t != "L":
            continue
        try:
            mx = hull_mod.mean_x(pts)
        except Exception:
            continue
        if best is None or (-AFT_SIGN) * mx > (-AFT_SIGN) * best[0]:
            best = (mx, (t, pts, moms))
    return best[1] if best else None


def _stem_on_centre(hull):
    sc = _find_stem_curve(hull)
    if sc is None:
        return True, 0.0, "No L-curve found - assuming stem on centre plane."
    _t, pts, _m = sc
    if not pts:
        return True, 0.0, "Stem curve is empty."
    my = max(abs(p.y) for p in pts)
    if my < STEM_Y_THRESHOLD:
        return True, my, "Stem on centre plane (max |y| = %.4f mm)." % my
    return False, my, "Stem off centre plane (max |y| = %.4f mm)." % my


def _get_hull_half(hull):
    shp = hull.Shape
    if shp is not None and not shp.isNull() and len(shp.Faces) >= 1:
        return shp.copy()      # copy: Part.Face()/fix()/sewing raise edge
                               # tolerances IN PLACE, which would otherwise
                               # degrade hull.Shape with every run
    shape, _note, _ = hull_mod.loft_shape(hull)
    shape, _tnote = hull_mod.trim_aft(hull, shape)
    return shape


def _named_shape(doc, name):
    o = doc.getObject(name)
    if o is None or o.Shape is None or o.Shape.isNull():
        return None
    return o.Shape.copy()


def _build_bow_plate(hull):
    sc = _find_stem_curve(hull)
    if sc is None:
        return None
    _t, pts, _m = sc
    if len(pts) < 2:
        return None
    deg = int(hull.Degree)
    poles = bool(getattr(hull, "ControlPoints", True))

    def _as_edge(shape):
        if shape is None:
            return None
        if shape.ShapeType == "Edge":
            return shape
        try:
            edges = shape.Edges
            if edges:
                return edges[0]
        except Exception:
            pass
        return None

    try:
        # KRITISCH: gleiche Konstruktion wie der Rumpf-Loft (curve_shape).
        # Sonst koinzidiert die Stem-Kante der Bow-Plate nicht mit der
        # Stem-Kante des Rumpfs (interpolierender Spline vs. Kontrollpunkt-
        # B-Spline / Polyline bei Degree 1), und sewShape verliert bei
        # MAX_SEW_TOL die Bow-Plate-Fläche.
        stem = _as_edge(hull_mod.curve_shape(pts, deg, poles))
        proj = _as_edge(hull_mod.curve_shape(
            [Vector(p.x, 0.0, p.z) for p in pts], deg, poles))
        if stem is None or proj is None:
            raise ValueError("could not extract curve edges")
        ruled = Part.makeRuledSurface(stem, proj)
        if ruled is not None and not ruled.isNull() and ruled.Faces:
            return ruled.Faces[0]
    except Exception:
        App.Console.PrintError("Bow plate ruled surface failed:\n"
                               + traceback.format_exc() + "\n")

    # Fallback (letzter Ausweg – wird nicht sew-en, aber wenigstens sichtbar)
    try:
        closed = list(pts) + list(reversed([Vector(p.x, 0.0, p.z) for p in pts]))
        if (closed[-1] - closed[0]).Length > 1e-6:
            closed.append(closed[0])
        return Part.Face(Part.makePolygon(closed))
    except Exception:
        return None


def _build_bow_cap(bow, deck_half):
    """Closes the slot between the straight top edge of the bow plate and the
    cambered front edge of the deck (only needed if the stem is off the centre
    plane). Uses the deck's own front edges, so sewing shares them exactly.
    Returns a face, or None if there is no gap (flat deck)."""
    bb = bow.BoundBox
    top = max((v.Point for v in bow.Vertexes), key=lambda p: (p.z, abs(p.y)))
    x, z = top.x, top.z
    front = []
    for e in deck_half.Edges:
        b = e.BoundBox
        if (e.Length > 1e-6 and abs(b.XMin - x) < 0.5 and abs(b.XMax - x) < 0.5
                and b.ZMin > z - 0.5 and b.YMax <= bb.YMax + 0.5):
            front.append(e)
    if not front:
        return None
    pts = [v.Point for e in front for v in e.Vertexes]
    crown = min(pts, key=lambda p: abs(p.y))
    if crown.z - z <= MAX_SEW_TOL:
        return None
    foot = Vector(x, 0.0, z)
    edges = front + [Part.makeLine(crown, foot), Part.makeLine(foot, top)]
    return Part.Face(Part.Wire(Part.sortEdges(edges)[0]))


def _is_closed(shp):
    try:
        return bool(shp.isClosed())
    except Exception:
        return False


def _best_shell(shp):
    """Return the shell with the most faces. Callers MUST verify the face
    count afterwards (_face_count_ok) - if the sewing split into several
    shells, this returns only one and the faces of the others are lost."""
    if shp is None or shp.isNull():
        return None
    try:
        if shp.ShapeType == "Shell":
            return shp
        shells = list(shp.Shells)
        if shells:
            return max(shells, key=lambda s: len(s.Faces))
    except Exception:
        pass
    return None


def _face_count_ok(shell, expected):
    if shell is None:
        return False
    try:
        return len(shell.Faces) >= expected
    except Exception:
        return False


# ============================================== 1) sew half faces
def _sew_half(faces, log):
    """Sew the half-model faces into a single shell. Returns the shell only
    if the face count survived (i.e. the sewing did not split the shell)."""
    log.append("   Sewing %d half faces ..." % len(faces))
    expected = len(faces)

    # Real sewing at increasing (but capped) tolerances. v5's fast path used
    # makeShell alone, which does NOT join y=0 edges - the resulting shell
    # had open seams, so _close_with_lid needed large tolerances later.
    for tol in SEW_TOLERANCES:
        try:
            base = Part.makeShell(faces)
            base.sewShape(tol)
            sh = _best_shell(base)
        except Exception as e:
            log.append("     sewShape(%g) raised: %s" % (tol, e))
            continue
        if sh is None:
            log.append("     sewShape(%g): null" % tol)
            continue
        n = len(sh.Faces)
        log.append("     sewShape(%g): %d/%d faces" % (tol, n, expected))
        if _face_count_ok(sh, expected):
            return sh
        log.append("     sewShape(%g): FACE VERLUST - verworfen" % tol)

    # Fallback: pack as shell without sewing. The following _close_with_lid
    # will still try to join the edges, and _free_edges() will show the open
    # seams in the log.
    try:
        shp = Part.makeShell(faces)
        if shp is not None and not shp.isNull():
            shell = _best_shell(shp)
            if shell is not None:
                log.append("     makeShell (no sew): %d/%d faces - fallback"
                           % (len(shell.Faces), expected))
                return shell
    except Exception as e:
        log.append("     makeShell failed: %s" % e)
    return None


# ============================================== 2) y=0 edge diagnostics
def _collect_y0_edges_with_diag(shell, log):
    """Return list of (edge, length, bbox) for all edges that lie at y=0.
    Logs one line per edge so failures can be diagnosed."""
    result = []
    for i, e in enumerate(shell.Edges):
        try:
            if e.Length < MAX_SEW_TOL:
                continue
            ys = [abs(p.y) for p in e.discretize(15)]
            my = max(ys) if ys else 1e6
            if my < Y0_EDGE_TOL:
                bb = e.BoundBox
                result.append((e, e.Length, bb))
        except Exception:
            continue
    log.append("   y=0 edges found: %d" % len(result))
    for i, (e, L, bb) in enumerate(result):
        log.append("     edge %d: L=%9.1f mm  x=[%8.1f..%8.1f]  z=[%8.1f..%8.1f]"
                   % (i, L, bb.XMin, bb.XMax, bb.ZMin, bb.ZMax))
    return result


def _filter_plausible_edges(edges_with_diag, hull_bb, log):
    """Drop edges longer than EDGE_LEN_FACTOR * hull diagonal."""
    max_len = EDGE_LEN_FACTOR * hull_bb.DiagonalLength
    kept, dropped = [], 0
    for e, L, bb in edges_with_diag:
        if L > max_len:
            log.append("     REJECT edge: L=%.1f mm > %.1f mm limit" % (L, max_len))
            dropped += 1
        else:
            kept.append((e, L, bb))
    if dropped:
        log.append("     dropped %d implausibly long edge(s)." % dropped)
    return kept


def _lid_area_plausible(area_mm2, hull_bb):
    xz = hull_bb.XLength * hull_bb.ZLength
    return LID_AREA_FACTOR_MIN * xz < area_mm2 < LID_AREA_FACTOR_MAX * xz


def _free_edges(shell):
    """Edges that belong to only one face of the shell (= open seams)."""
    res = []
    for e in shell.Edges:
        try:
            if e.Length < 1e-6:                  # degenerated edge (surface pole)
                continue
            if len(shell.ancestorsOfType(e, Part.Face)) == 1:
                res.append(e)
        except Exception:
            pass
    return res


def _close_with_lid(half_shell, lid, log, expected_faces=None):
    """Join half shell + lid. The tolerance is capped at MAX_SEW_TOL (v5 went
    up to 10 mm, which produced a solid that broke on any later boolean).
    Face-count checks abort sewing rounds that lose faces."""
    if expected_faces is None:
        expected_faces = len(half_shell.Faces) + 1
    last = None
    for tol in SEW_TOLERANCES:
        try:
            # fresh copies for every attempt: sewing/ShapeFix modify shared
            # sub-shapes (tolerances), so a failed attempt must not influence
            # the next one. Copy the shell as a whole to keep the shared
            # seams between its faces.
            hs = half_shell.copy()
            sh = Part.makeShell(list(hs.Faces) + [lid.copy()])
            sh.sewShape(tol)
            sh = _best_shell(sh)
        except Exception as e:
            log.append("   sew(%g) failed: %s" % (tol, e))
            continue
        if sh is None:
            log.append("   sew(%g mm): null" % tol)
            continue
        free = _free_edges(sh)
        n = len(sh.Faces)
        log.append("   sew(%g mm): %d/%d faces, %d open edge(s), closed=%s"
                   % (tol, n, expected_faces, len(free), _is_closed(sh)))
        last = sh
        if n < expected_faces:
            log.append("   sew(%g mm): FACE VERLUST - verworfen" % tol)
            continue
        if _is_closed(sh):
            return sh
    if last is not None:
        for i, e in enumerate(_free_edges(last)[:8]):
            b = e.BoundBox
            log.append("     open edge %d: L=%.1f mm tol=%.3f "
                       "x[%.1f..%.1f] y[%.1f..%.1f] z[%.1f..%.1f]"
                       % (i, e.Length, e.Tolerance,
                          b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax))
    return last


def _full_by_sewing(half_shell, half_solid, log):
    """Full solid WITHOUT boolean: half shell + its mirror image are sewn
    along the common y=0 boundary edges (they coincide exactly), then
    makeSolid. Tolerance capped at MAX_SEW_TOL; face count must survive."""
    want = 2.0 * half_solid.Volume
    expected = 2 * len(half_shell.Faces)
    for tol in SEW_TOLERANCES:
        try:
            hs = half_shell.copy()
            ms = hs.mirror(Vector(0, 0, 0), Vector(0, 1, 0))
            sh = Part.makeShell(list(hs.Faces) + list(ms.Faces))
            sh.sewShape(tol)
            sh = _best_shell(sh)
        except Exception as e:
            log.append("   sew(%g) failed: %s" % (tol, e))
            continue
        if sh is None:
            log.append("   sew(%g mm): null" % tol)
            continue
        free = _free_edges(sh)
        n = len(sh.Faces)
        log.append("   sew(%g mm): %d/%d faces, %d open edge(s), closed=%s"
                   % (tol, n, expected, len(free), _is_closed(sh)))
        if n < expected:
            log.append("   sew(%g mm): FACE VERLUST - verworfen" % tol)
            continue
        if not _is_closed(sh):
            continue
        try:
            sol = Part.makeSolid(sh)
            if sol.Volume < 0:
                sol.reverse()
            ok = (abs(sol.Volume - want) <= 0.01 * want and sol.isValid())
            log.append("   solid: %.4f m^3 (expected %.4f), valid=%s"
                       % (sol.Volume / 1e9, want / 1e9, sol.isValid()))
            if ok:
                return sol
        except Exception as e:
            log.append("   makeSolid failed: %s" % e)
    return None


def _finish_face(f, hull_bb, log, tag):
    """Validate a lid face. If it is invalid, try ShapeFix - but ONLY if the
    fix does not move the face boundary by more than FIX_MAX_DEVIATION mm.
    v5 accepted any fix(), which shifted the lid edges away from the shell's
    y=0 boundary and then forced higher sewing tolerances (root cause of the
    non-monotonic displacement table)."""
    if f is None or f.isNull():
        log.append("     %s: Face is null." % tag)
        return None
    if not f.isValid():
        orig_bb = f.BoundBox
        try:
            f.check(True)
        except Exception as e:
            log.append("     %s: Face invalid: %s"
                       % (tag, " / ".join(str(e).split())))
        fixed = None
        # Fix tolerance also capped: a fix at 0.1 mm may already be too coarse.
        for tol in (1e-3, 1e-2, 0.05, MAX_SEW_TOL):
            try:
                g = f.copy()
                g.fix(tol, tol, tol)
            except Exception:
                continue
            if g is None or g.isNull() or not g.isValid():
                continue
            nb = g.BoundBox
            dev = max(
                abs(nb.XMin - orig_bb.XMin), abs(nb.XMax - orig_bb.XMax),
                abs(nb.ZMin - orig_bb.ZMin), abs(nb.ZMax - orig_bb.ZMax),
            )
            if dev > FIX_MAX_DEVIATION:
                log.append("     %s: fix(%g) moved boundary by %.3f mm - rejected"
                           % (tag, tol, dev))
                continue
            fixed = g
            log.append("     %s: Face repaired with fix(%g), boundary moved %.4f mm."
                       % (tag, tol, dev))
            break
        if fixed is None:
            log.append("     %s: Face could not be repaired safely." % tag)
            return None
        f = fixed
    if not _lid_area_plausible(f.Area, hull_bb):
        log.append("     %s: Face area %.3e mm^2 outside plausible range."
                   % (tag, f.Area))
        return None
    
    try:
        f.check(True)
    except Exception as e:
        log.append("     %s: BOP-Check der Einzelface meldet: %s (nur Hinweis)"
                   % (tag, str(e)[:160]))
    
    return f


# ============================================== 3) three lid strategies
def _lid_strategy_section(half_shell, hull_bb, log):
    """S1: intersect the half-shell with the y=0 plane, take the longest
    closed chain of section edges, build a planar face."""
    log.append("   S1: half_shell.section(y=0) ...")
    try:
        plane = Part.Plane(Vector(0, 0, 0), Vector(0, 1, 0))
        sec = half_shell.section(plane)
    except Exception as e:
        log.append("     section() raised: %s" % e)
        return None, "section raised"

    if sec is None or sec.isNull():
        log.append("     section returned null.")
        return None, "section null"

    try:
        sec_edges = list(sec.Edges)
    except Exception:
        sec_edges = []
    log.append("     section has %d edge(s)." % len(sec_edges))
    if not sec_edges:
        return None, "section produced no edges"

    max_len = EDGE_LEN_FACTOR * hull_bb.DiagonalLength
    sec_edges = [e for e in sec_edges if e.Length <= max_len]
    if not sec_edges:
        return None, "all section edges too long"

    try:
        groups = Part.sortEdges(sec_edges)
    except Exception as e:
        log.append("     Part.sortEdges raised: %s" % e)
        return None, "sortEdges raised"
    if not groups:
        return None, "sortEdges returned no chains"

    best = None
    for g in sorted(groups, key=lambda gg: -sum(e.Length for e in gg)):
        total = sum(e.Length for e in g)
        if total > 5.0 * hull_bb.DiagonalLength:
            continue
        try:
            w = Part.Wire(g)
        except Exception:
            continue
        if _is_closed(w):
            best = w
            log.append("     S1: closed chain, %d edges, L=%.1f mm."
                       % (len(g), total))
            break
    if best is None:
        return None, "no closed chain from section"

    try:
        f = Part.Face(best)
    except Exception as e:
        log.append("     Part.Face(wire) raised: %s" % e)
        return None, "Face construction raised"
    f = _finish_face(f, hull_bb, log, "S1")
    if f is None:
        return None, "Face invalid or implausible"
    log.append("     S1: SUCCESS (Face %.2f m^2)." % (f.Area / 1e6))
    return f, "section"


def _lid_strategy_sorted_edges(edges_with_diag, hull_bb, log):
    """S2: manual edge collection + sortEdges + plausibility filter."""
    log.append("   S2: manual edge collection + sortEdges ...")
    if len(edges_with_diag) < 3:
        return None, "too few y=0 edges"
    edges = [e for e, _L, _bb in edges_with_diag]
    try:
        groups = Part.sortEdges(edges)
    except Exception as e:
        log.append("     Part.sortEdges raised: %s" % e)
        return None, "sortEdges raised"
    if not groups:
        return None, "no chains"

    best = None
    for g in sorted(groups, key=lambda gg: -sum(e.Length for e in gg)):
        total = sum(e.Length for e in g)
        if total > 5.0 * hull_bb.DiagonalLength:
            log.append("     REJECT chain: L=%.1f mm too long." % total)
            continue
        try:
            w = Part.Wire(g)
        except Exception:
            continue
        if not _is_closed(w):
            try:
                first = w.Edges[0].Vertexes[0].Point
                last = w.Edges[-1].Vertexes[-1].Point
                if (first - last).Length < 0.5:
                    w = Part.Wire(list(w.Edges) + [Part.makeLine(last, first)])
            except Exception:
                pass
        if not _is_closed(w):
            continue
        best = w
        log.append("     S2: closed chain, %d edges, L=%.1f mm." % (len(g), total))
        break

    if best is None:
        return None, "no closed chain of plausible length"

    try:
        f = Part.Face(best)
    except Exception as e:
        log.append("     Part.Face(wire) raised: %s" % e)
        return None, "Face construction raised"
    f = _finish_face(f, hull_bb, log, "S2")
    if f is None:
        return None, "Face invalid or implausible"
    log.append("     S2: SUCCESS (Face %.2f m^2)." % (f.Area / 1e6))
    return f, "sorted edges"


def _lid_strategy_polar(edges_with_diag, hull_bb, log):
    """S3: polar sort of all boundary points around the centroid."""
    log.append("   S3: polar sort of boundary points ...")
    if not edges_with_diag:
        return None, "no edges"

    pts = []
    for e, _L, _bb in edges_with_diag:
        try:
            for p in e.discretize(Number=80):
                pts.append(Vector(p.x, 0.0, p.z))
        except Exception:
            continue
    if len(pts) < 6:
        return None, "fewer than 6 boundary points"

    seen = set()
    unique = []
    for p in pts:
        key = (round(p.x, 1), round(p.z, 1))
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)
    if len(unique) < 6:
        return None, "fewer than 6 unique boundary points"

    cx = sum(p.x for p in unique) / len(unique)
    cz = sum(p.z for p in unique) / len(unique)

    def angle(p):
        return math.atan2(p.z - cz, p.x - cx)

    ordered = sorted(unique, key=angle)
    if (ordered[-1] - ordered[0]).Length > 1e-3:
        ordered.append(ordered[0])

    try:
        f = Part.Face(Part.makePolygon(ordered))
    except Exception as e:
        log.append("     Part.Face(polygon) raised: %s" % e)
        return None, "polygon Face construction raised"
    if f is None or f.isNull():
        return None, "Face null"
    if not f.isValid():
        return None, "Face invalid"
    if not _lid_area_plausible(f.Area, hull_bb):
        return None, "Face area %.3e mm^2 outside plausible range" % f.Area
    log.append("     S3: SUCCESS (Face %.2f m^2, %d points)."
               % (f.Area / 1e6, len(ordered)))
    return f, "polar sort"


def _make_midship_lid(half_shell, log):
    """Try S2, S1, S3. Returns (face, strategy) or (None, failure_reason)."""
    hull_bb = half_shell.BoundBox
    log.append("   Hull bbox: X=%.0f Y=%.0f Z=%.0f mm, diag=%.0f mm."
               % (hull_bb.XLength, hull_bb.YLength, hull_bb.ZLength,
                  hull_bb.DiagonalLength))

    edges_diag_raw = _collect_y0_edges_with_diag(half_shell, log)
    edges_diag = _filter_plausible_edges(edges_diag_raw, hull_bb, log)
    if not edges_diag:
        return None, "no plausible y=0 edges"

    # S2 first: its lid is built from the shell's OWN y=0 boundary edges, so
    # it shares the edges with hull/deck/transom and the half shell closes
    # without gaps. (S1 uses surface.section(); those edges can differ from
    # the real boundary by a few mm, e.g. at a flat stem foot.)
    f, note = _lid_strategy_sorted_edges(edges_diag, hull_bb, log)
    if f is not None:
        return f, note

    f, note = _lid_strategy_section(half_shell, hull_bb, log)
    if f is not None:
        return f, note

    f, note = _lid_strategy_polar(edges_diag, hull_bb, log)
    if f is not None:
        return f, note

    return None, "all three strategies failed (last: %s)" % note


# ============================================== 4) mirror + fuse
def _mirror_solid(solid, log):
    try:
        mirrored = solid.mirror(Vector(0, 0, 0), Vector(0, 1, 0))
    except Exception as e:
        log.append("   Mirror failed: %s" % e)
        return None
    if mirrored is None or mirrored.isNull():
        return None
    log.append("   Mirror: %s, vol=%.4f m^3."
               % (mirrored.ShapeType, mirrored.Volume / 1e9))
    return mirrored

def _fuse_halfs(a, b, log):
    """Standard-Boolean fuse der beiden Halb-Solids (ohne removeSplitter)."""
    try:
        fused = a.fuse(b)
    except Exception as e:
        log.append("   fuse raised: %s" % e)
        return None
    if fused is None or fused.isNull():
        return None
    sols = [s for s in fused.Solids if s.Volume > 1e-6]
    if not sols:
        log.append("   fuse: kein Solid im Ergebnis.")
        return None
    cand = max(sols, key=lambda s: s.Volume)
    want = 2.0 * a.Volume
    log.append("   fuse: %.4f m^3 (erwartet %.4f m^3)."
               % (cand.Volume / 1e9, want / 1e9))
    if cand.Volume < 0.9 * want:
        log.append("   fuse: Ergebnis unplausibel klein - verworfen.")
        return None
    return cand

def _bop_clean(shp):
    """True, wenn der volle BOP-Check durchlaeuft (boolean-tauglich)."""
    if shp is None or shp.isNull():
        return False
    try:
        shp.check(True)
        return True
    except Exception:
        return False

def _bop_detail(shp):
    if shp is None or shp.isNull():
        return "null"
    try:
        shp.check(True)
        return "OK"
    except Exception as e:
        return " ".join(str(e).split())[:200]


def _repair_solid(solid, log):
    """BOP-geprüftes Solid zurückgeben oder None. Repariert per fix()-Staffel;
    akzeptiert nur Ergebnisse mit unverändertem Volumen."""
    if _bop_clean(solid):
        return solid
    want = solid.Volume
    for tol in BOP_FIX_TOLERANCES:
        try:
            g = solid.copy()
            g.fix(tol, tol, tol)
        except Exception:
            continue
        if g is None or g.isNull() or g.Volume <= 1e-6:
            continue
        if abs(g.Volume - want) > 0.01 * want:
            log.append("   fix(%g): Volumen geändert (%.4f -> %.4f m3) - verworfen."
                       % (tol, want / 1e9, g.Volume / 1e9))
            continue
        if _bop_clean(g):
            log.append("   fix(%g): BOP-Check jetzt sauber." % tol)
            return g
        log.append("   fix(%g): BOP-Check weiterhin fehlerhaft." % tol)
    return None

def cut_solid_safe(solid, x_aft, length_x, z_min, fuzzy=0.05):
    """Schneidet 'solid' mit einem Quader ab 'x_aft' um 'length_x' nach vorn
    und ab 'z_min' nach oben. Weicht bei Schnittkanten-Problemen auf leichte
    Versaetze und hoehere Fuzzy-Werte aus."""
    if solid is None or solid.isNull():
        raise ValueError("Kein gueltiges Solid zum Schneiden vorhanden.")
    bb = solid.BoundBox
    y0 = bb.YMin - 2000.0
    dy = (bb.YMax - bb.YMin) + 4000.0
    dz = (bb.ZMax - z_min) + 2000.0

    candidates = [
        (x_aft, length_x, z_min, fuzzy),
        (x_aft - 50.0, length_x + 50.0, z_min, fuzzy),
        (x_aft - 50.0, length_x + 50.0, z_min + 1.0, 0.1),
        (x_aft - 50.0, length_x + 50.0, z_min - 1.0, 0.1),
        (x_aft - 200.0, length_x + 200.0, z_min, 0.2),
    ]

    last_err = None
    for xa, lx, zl, fuz in candidates:
        box = Part.makeBox(lx, dy, dz, Vector(xa, y0, zl))
        try:
            res = solid.cut(box, fuz) if fuz > 0 else solid.cut(box)
            if res is not None and not res.isNull() and res.Faces and res.isValid():
                return res
            last_err = ValueError("Resulting shape is invalid or empty")
        except Exception as e:
            last_err = e
    raise ValueError("Quader-Schnitt fehlgeschlagen: %s" % last_err)



# ============================================== 5) monotonicity self-test
def _selftest_monotonic(solid, log, n=SELFTEST_STEPS):
    """Cut waterline slabs at increasing z and verify that the displacement
    grows monotonically. This is the exact symptom that broke in v5: cutting
    waterlines of a broken solid returned 1/3 of the volume at draft 2.9 m
    because the section crossed a 0.5-mm-tolerance seam."""
    if solid is None or solid.isNull():
        log.append("   SELBSTTEST: kein Solid.")
        return False
    bb = solid.BoundBox
    if bb.ZLength <= 0.0:
        return True
    # ascending z (deeper draft); the volume below z must grow monotonically
    zs = [bb.ZMin + i * bb.ZLength / n for i in range(1, n)]
    big = 2.0 * max(bb.XLength, bb.YLength, bb.ZLength) + 2000.0
    prev_v = None
    bad = []
    for z in zs:
        try:
            box = Part.makeBox(big, big, bb.ZMax - z + 10.0,
                               Vector(bb.XMin - big / 2,
                                      bb.YMin - big / 2, z))
            below = solid.cut(box, SELFTEST_FUZZY)
        except Exception as e:
            bad.append((z, "cut raised: %s" % e))
            continue
        try:
            v = below.Volume
        except Exception:
            v = 0.0
        if prev_v is not None and v < prev_v - 1e-3:
            bad.append((z, "V fällt beim Tiefertauchen: %.3f -> %.3f m3"
                        % (prev_v / 1e9, v / 1e9)))
        prev_v = v
    if bad:
        log.append("   SELBSTTEST: %d Problemzonen -- Solid NICHT boolean-tauglich!"
                   % len(bad))
        for z, why in bad[:6]:
            log.append("     z=%.2f m: %s" % (z / 1e3, why))
        log.append("   -> Fuzzy-Toleranz 0.1 mm beim Schneiden benutzen "
                   "oder das Solid neu bauen.")
        return False
    log.append("   SELBSTTEST: Volumen monoton beim Tiefertauchen, Solid OK.")
    return True


# ====================================================== main workflow
def make_watertight(doc, log=None, fuse=True):
    if log is None:
        log = []

    hull = hull_mod.find_hull(doc)
    if hull is None:
        raise ValueError("No hull found.")

    on_centre, _my, msg = _stem_on_centre(hull)
    log.append("1. Stem check: " + msg)

    hull_half = _get_hull_half(hull)
    if hull_half is None or hull_half.isNull():
        raise ValueError("Hull loft failed.")

    deck_half = _named_shape(doc, "deck")
    transom_half = _named_shape(doc, "transom")
    log.append("   Hull:    %d faces." % len(hull_half.Faces))
    log.append("   Deck:    %s." % ("%d faces" % len(deck_half.Faces)
                                    if deck_half else "MISSING"))
    log.append("   Transom: %s." % ("%d faces" % len(transom_half.Faces)
                                    if transom_half else "MISSING"))

    if deck_half is None:
        raise ValueError("Deck missing - cannot close the top of the hull.")
    if transom_half is None:
        raise ValueError("Transom missing - stern is open, cannot close.")

    half_shapes = [hull_half, deck_half, transom_half]
    if not on_centre:
        bow = _build_bow_plate(hull)
        if bow is not None:
            half_shapes.append(bow)
            log.append("   Bow plate: %.1f mm^2." % bow.Area)
            cap = _build_bow_cap(bow, deck_half)
            if cap is not None:
                half_shapes.append(cap)
                log.append("   Bow cap (deck camber): %.1f mm^2." % cap.Area)

    half_faces = []
    for s in half_shapes:
        half_faces.extend(s.Faces)
    log.append("   Half-model faces: %d" % len(half_faces))

    log.append("2. Sewing the half model ...")
    half_shell = _sew_half(half_faces, log)
    if half_shell is None:
        raise ValueError("Sewing the half model failed - regenerate deck AND "
                         "transom after the last hull edit.")
    if len(half_shell.Faces) < len(half_faces):
        raise ValueError(
            "Sewing the half model lost faces (%d/%d) - deck / transom do not "
            "meet the hull. Regenerate deck AND transom after the last hull "
            "edit, then retry."
            % (len(half_shell.Faces), len(half_faces)))

    log.append("3. Midship lid at y=0 ...")
    lid, lid_note = _make_midship_lid(half_shell, log)
    if lid is None:
        raise ValueError("Midship lid could not be built: " + lid_note)

    log.append("4. Closing the half model with the lid ...")
    closed = _close_with_lid(half_shell, lid, log)
    if closed is None:
        raise ValueError("Could not build closed half shell.")
    if not _is_closed(closed):
        if STRICT_CLOSE:
            raise ValueError(
                "Half shell not closed after lid (lid strategy: %s) - "
                "lid edges do not match the hull boundary. STRICT_CLOSE=True, "
                "nothing stored." % lid_note)
        try:
            hs = Part.makeSolid(closed)
        except Exception as e:
            raise ValueError("Half shell not closed after lid: %s" % e)
        usable = hs is not None and not hs.isNull() and hs.Volume > 1e-6
        valid = usable and hs.isValid()
        msg = ("WARNING: half shell is NOT closed (lid strategy: %s); the "
               "solid is %s. Volume/hydrostatics may be wrong - fix the hull "
               "boundary and rebuild."
               % (lid_note, "valid" if valid else "INVALID"))
        log.append("   " + msg)
        App.Console.PrintWarning(msg + "\n")
        half_solid = hs
    else:
        try:
            half_solid = Part.makeSolid(closed)
        except Exception as e:
            raise ValueError("Part.makeSolid on half shell failed: %s" % e)

    if half_solid is None or half_solid.isNull() or half_solid.Volume <= 1e-6:
        raise ValueError("Half solid invalid.")
    log.append("   Half solid: %.4f m^3, valid=%s."
               % (half_solid.Volume / 1e9, half_solid.isValid()))

    if not fuse:
        log.append("5. Skipping fuse (fuse=False). Storing as 'ship_half'.")
        o = doc.getObject("ship_half") or doc.addObject("Part::Feature", "ship_half")
        o.Shape = half_solid
        doc.recompute()
        return half_solid



    log.append("5. Full solid ...")
    full = None

    # _full_by_sewing ist extrem schnell, erzeugt aber bei breitem Bug (not on_centre)
    # doppelte y=0 Kanten an der Bugplatte. Daher nur nutzen, wenn BOP-sauber.
    cand_sew = _full_by_sewing(half_shell, half_solid, log)
    if cand_sew is not None and _bop_clean(cand_sew):
        full = cand_sew
        log.append("   Full solid via sewing: BOP-Check OK.")
    else:
        if cand_sew is not None:
            log.append("   Sewing-Solid nicht BOP-sauber -> nutze Boolean fuse() ...")
        mirrored = _mirror_solid(half_solid, log)
        if mirrored is not None:
            for fuz in (0.0, FUZZY_BOOL):
                try:
                    fused = half_solid.fuse(mirrored, fuz) if fuz > 0 else half_solid.fuse(mirrored)
                    sols = [x for x in fused.Solids if x.Volume > 1e-6]
                    cand = max(sols, key=lambda x: x.Volume) if sols else None
                    if cand is not None and cand.Volume >= 0.99 * (2.0 * half_solid.Volume):
                        repaired = _repair_solid(cand, log)
                        if repaired is not None:
                            full = repaired
                            log.append("   Boolean fuse(fuzzy=%g): BOP-Check OK." % fuz)
                            break
                        elif full is None:
                            full = cand
                except Exception as e:
                    log.append("   fuse(fuzzy=%g) fehlgeschlagen: %s" % (fuz, e))

    if full is None or full.isNull() or full.Volume <= 1e-6:
        raise ValueError("Konnte kein gültiges volles Solid erzeugen.")

    # Coplanare Mittelnaht (Deck / Spiegel) entfernen, sofern BOP-sauber
    try:
        cleaned = full.removeSplitter()
        if (cleaned is not None and not cleaned.isNull()
                and abs(cleaned.Volume - full.Volume) <= 0.001 * full.Volume
                and _bop_clean(cleaned)):
            log.append("   removeSplitter(): Flächen von %d auf %d reduziert."
                       % (len(full.Faces), len(cleaned.Faces)))
            full = cleaned
    except Exception:
        pass

    if not _bop_clean(full):
        msg = ("WARNING: ship_solid besteht den BOP-Check NICHT (%s)."
               % _bop_detail(full))
        log.append("   " + msg)
        App.Console.PrintWarning(msg + "\n")
        if STRICT_BOP:
            raise ValueError("BOP-Check fehlgeschlagen - kein Solid gespeichert.")



    log.append("7. Storing '%s' ..." % SOLID_NAME)
    o = doc.getObject(SOLID_NAME)
    if o is None:
        o = doc.addObject("Part::Feature", SOLID_NAME)
        if o.ViewObject is not None:
            o.ViewObject.ShapeColor = (0.55, 0.75, 0.95)
            o.ViewObject.LineColor = (0.20, 0.30, 0.50)
    o.Shape = full
    if o.ViewObject is not None:
        o.ViewObject.Visibility = True
    doc.recompute()
    log.append("   done: %.4f m^3, %d faces, valid=%s."
               % (full.Volume / 1e9, len(full.Faces), full.isValid()))

    # quick tolerance probe (informative - if the max edge tolerance is above
    # MAX_SEW_TOL, the sewing ran into the cap and the solid is questionable)
    try:
        max_tol = max((e.Tolerance for e in full.Edges), default=0.0)
        log.append("   max edge tolerance: %.4f mm (cap %.3f mm)"
                   % (max_tol, MAX_SEW_TOL))
    except Exception:
        pass

    log.append("8. Monotonicity self-test (waterline cuts) ...")
    _selftest_monotonic(full, log)

    return full


def refresh(doc=None):
    """Hook for additional_structure.refresh_all(): called when the hull
    panel is closed. The watertight solid is deliberately NOT rebuilt
    automatically (sewing, lid and fuse can be slow and require valid deck +
    transom). If a solid exists from an earlier run, only a hint is printed
    that it must be regenerated after a hull change (Watertight tab)."""
    doc = doc or App.ActiveDocument
    if doc is None:
        return
    stale = [n for n in (SOLID_NAME, "ship_half") if doc.getObject(n) is not None]
    if stale:
        App.Console.PrintMessage(
            "Watertight: %s ggf. veraltet - nach Rumpfaenderung im Tab "
            "'Watertight' neu erzeugen.\n" % ", ".join(stale))


# ================================================================ panel
class BowHolePanel:
    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self._closed = False

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Watertight (v6)")
        self.form.resize(620, 700)
        lay = QtWidgets.QVBoxLayout(self.form)

        info = QtWidgets.QLabel(
            "Version 6 - boolean-stability fix.\n\n"
            "Changes vs v5:\n"
            "  * every sewing step capped at %.1f mm tolerance\n"
            "  * _sew_half really sews (v5 could return an unsewn shell)\n"
            "  * face-count checks after every sewing step (no silent\n"
            "    face loss any more)\n"
            "  * fix() of the lid is rejected if it moves the boundary\n"
            "  * monotonicity self-test with waterline cuts at the end\n\n"
            "Workflow: stem check -> sew half model -> lid at y=0 ->\n"
            "half solid -> mirror/sew -> full solid.\n\n"
            "Prerequisites: hull + deck + TRANSOM." % MAX_SEW_TOL
        )
        info.setWordWrap(True)
        lay.addWidget(info)

        row = QtWidgets.QHBoxLayout()
        self.b_check = QtWidgets.QPushButton("Check prerequisites")
        self.b_check.clicked.connect(self.on_check)
        row.addWidget(self.b_check)
        self.b_half = QtWidgets.QPushButton("Half solid only (no fuse)")
        self.b_half.clicked.connect(self.on_make_half)
        row.addWidget(self.b_half)
        self.b_make = QtWidgets.QPushButton("Create watertight solid")
        self.b_make.clicked.connect(self.on_make)
        row.addWidget(self.b_make)
        lay.addLayout(row)

        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #b00020;")
        lay.addWidget(self.status)

        lay.addWidget(QtWidgets.QLabel("Log:"))
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(440)
        lay.addWidget(self.log, 1)

    def _append(self, text):
        self.log.appendPlainText(text)
        try:
            QtWidgets.QApplication.processEvents()
        except Exception:
            pass

    def on_check(self):
        self.status.setText("")
        self.log.clear()
        try:
            hull = hull_mod.find_hull(self.doc)
            if hull is None:
                self.status.setText("No hull found.")
                return
            _on, _my, msg = _stem_on_centre(hull)
            self._append("Stem:    " + msg)
            d = _named_shape(self.doc, "deck")
            t = _named_shape(self.doc, "transom")
            self._append("Deck:    "
                         + ("present (%d faces)" % len(d.Faces) if d else "MISSING"))
            self._append("Transom: "
                         + ("present (%d faces)" % len(t.Faces) if t else "MISSING"))
            try:
                hh = _get_hull_half(hull)
                self._append("Hull:    %d faces, %d edges."
                             % (len(hh.Faces), len(hh.Edges)))
            except Exception as e:
                self._append("Hull loft failed: %s" % e)
            if d is None or t is None:
                self._append("")
                self._append("=> Solid cannot be created until both are present.")
        except Exception:
            self.status.setText("Check failed:\n" + traceback.format_exc())

    def _set_buttons_enabled(self, enabled):
        self.b_check.setEnabled(enabled)
        self.b_half.setEnabled(enabled)
        self.b_make.setEnabled(enabled)

    def _run(self, fuse):
        self.status.setText("")
        self.log.clear()
        self._set_buttons_enabled(False)
        log = []
        try:
            solid = make_watertight(self.doc, log, fuse=fuse)
            for line in log:
                self._append(line)
            self._append("")
            self._append("Done: %.4f m^3, %d faces."
                         % (solid.Volume / 1e9, len(solid.Faces)))
        except Exception as e:
            for line in log:
                self._append(line)
            self._append("")
            self._append("ERROR: %s" % e)
            self.status.setText(str(e))
        finally:
            self._set_buttons_enabled(True)


    def on_make(self):
        self._run(fuse=True)

    def on_make_half(self):
        self._run(fuse=False)

    def cleanup(self):
        self._closed = True

    def close(self):
        self._closed = True
        return True

    def accept(self):
        return self.close()

    def reject(self):
        return self.close()


# ============================================================ standalone
_ACTIVE = None


def open_panel():
    global _ACTIVE
    if _ACTIVE is not None:
        try:
            _ACTIVE.close()
        except Exception:
            pass
        _ACTIVE = None
    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    except Exception:
        pass
    _ACTIVE = BowHolePanel(App.ActiveDocument)
    Gui.Control.showDialog(_ACTIVE)
