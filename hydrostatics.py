# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
hydrostatics.py - Open-source hydrostatics, pantokarenen, GZ curve.
ShipDesign workbench. No StowMind dependencies.

Works on the watertight ship solid (hull + deck + transom + keel + rudder).
Frames are extracted by slicing the solid -> keel/rudder cross sections
are included automatically.

TaskPanel:
    from . import hydrostatics
    hydrostatics.start_hydrostatics_panel()

Curve sheet semantics
---------------------
The user directly enters:
    z    - lower draft of the curve sheet [m above keel]
    z2   - upper draft of the curve sheet [m above keel]
    dz   - step between two drafts
All hydrostatic and pantokarenen tables are computed on the grid
    z, z + dz, z + 2*dz, ..., z2
(no automatic guess of range or step).

GZ curve:
    The operating draft and KG are entered directly (no mid-draft
    automation), so the GZ curve matches the loading condition the
    user actually wants to assess.
"""
import datetime
import math
import os
import tempfile
import zipfile
from xml.sax.saxutils import escape

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Vector

try:
    from PySide6 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide2 import QtWidgets, QtCore, QtGui

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
RHO_SW  = 1.025
RHO_BW  = 1.015
RHO_FW  = 1.000
ROLL_ANGLES_DEFAULT = [0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90]
N_SAMPLES_PER_WIRE = 80
MIN_AREA_MM2 = 100.0


# ---------------------------------------------------------------------------
# Polygon math
# ---------------------------------------------------------------------------
def sample_wire(wire, n_pts=80):
    """Return a closed polygon [(y, z), ...] sampled along the wire."""
    try:
        pts = wire.discretize(n_pts)
        if len(pts) >= 3:
            return [(p.y, p.z) for p in pts]
    except Exception:
        pass
    out = []
    edges = list(wire.Edges)
    total = sum(e.Length for e in edges) or 1.0
    for e in edges:
        n_e = max(2, int(round(n_pts * e.Length / total)))
        for i in range(n_e):
            t = e.FirstParameter + i / n_e * (e.LastParameter - e.FirstParameter)
            try:
                p = e.valueAt(t)
                out.append((p.y, p.z))
            except Exception:
                continue
    return out


def polygon_area_centroid(pts):
    """Shoelace: return (area, y_centroid, z_centroid)."""
    n = len(pts)
    if n < 3:
        return 0.0, 0.0, 0.0
    a = cy = cz = 0.0
    for i in range(n):
        j = (i + 1) % n
        cr = pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1]
        a  += cr
        cy += (pts[i][0] + pts[j][0]) * cr
        cz += (pts[i][1] + pts[j][1]) * cr
    a *= 0.5
    if abs(a) < 1e-12:
        return 0.0, 0.0, 0.0
    return abs(a), cy / (6.0 * a), cz / (6.0 * a)


def clip_polygon_below_z(pts, z_max):
    """Sutherland-Hodgman clip against z <= z_max."""
    if not pts:
        return []
    def inside(p): return p[1] <= z_max
    def intersect(p1, p2):
        dz = p2[1] - p1[1]
        if abs(dz) < 1e-12:
            return (p1[0], z_max)
        t = (z_max - p1[1]) / dz
        return (p1[0] + t * (p2[0] - p1[0]), z_max)
    out, n = [], len(pts)
    for i in range(n):
        cur = (pts[i][0], pts[i][1])
        prv = (pts[(i - 1) % n][0], pts[(i - 1) % n][1])
        if inside(cur):
            if not inside(prv):
                out.append(intersect(prv, cur))
            out.append(cur)
        elif inside(prv):
            out.append(intersect(prv, cur))
    return out


def rotate_polygon(pts, phi_rad, pivot_z):
    """Rotate the polygon around (y=0, z=pivot_z) by phi_rad (ship heel)."""
    c, s = math.cos(phi_rad), math.sin(phi_rad)
    return [[y * c - (z - pivot_z) * s,
             y * s + (z - pivot_z) * c + pivot_z]
            for y, z in pts]


# ---------------------------------------------------------------------------
# Frame extraction
# ---------------------------------------------------------------------------
def extract_frames(solid, n_frames=50, min_area_mm2=MIN_AREA_MM2):
    """Slice `solid` at n_frames X positions. Keel (ZMin) is shifted to z=0.

    The solid may include keel and rudder. Slices that cross the keel or
    the rudder show up as separate polygons inside one frame entry.
    """
    bb = solid.BoundBox
    x_min, x_max = bb.XMin, bb.XMax
    z_keel = bb.ZMin
    if x_max - x_min < 100.0:
        return []
    dx = (x_max - x_min) / max(1, n_frames - 1)
    frames = []
    for i in range(n_frames):
        x = x_min + i * dx
        try:
            wires = solid.slice(Vector(1, 0, 0), x)
        except Exception:
            frames.append(None)
            continue
        if not wires:
            frames.append(None)
            continue
        polys = []
        for w in wires:
            try:
                if not w.isClosed():
                    try:
                        w2 = Part.Wire(w.Edges)
                        if w2.isClosed():
                            w = w2
                        else:
                            continue
                    except Exception:
                        continue
                pts = sample_wire(w, N_SAMPLES_PER_WIRE)
                if len(pts) < 3:
                    continue
                pts = [(y, z - z_keel) for (y, z) in pts]     # keel → z = 0
                a, _, _ = polygon_area_centroid(pts)
                if a > min_area_mm2:
                    polys.append(pts)
            except Exception:
                continue
        if not polys:
            frames.append(None)
            continue
        frames.append({
            'x': x,
            'polys': polys,
            'area_total': sum(polygon_area_centroid(p)[0] for p in polys),
        })
    return frames


def frames_z_range(frames):
    """(z_min, z_max) over all frame polygons, in mm, keel at z = 0."""
    zmin, zmax = float('inf'), float('-inf')
    for f in frames:
        if f is None:
            continue
        for p in f['polys']:
            for _y, z in p:
                if z < zmin: zmin = z
                if z > zmax: zmax = z
    if zmin == float('inf'):
        return 0.0, 1000.0
    return zmin, zmax


# ---------------------------------------------------------------------------
# Integration (trapezoidal along x)
# ---------------------------------------------------------------------------
def _clip_moments(polys, z_wl):
    """Integrate (area, area*y, area*z) over one frame, clipped at z_wl."""
    a_t = my_t = mz_t = 0.0
    for p in polys:
        c = clip_polygon_below_z(p, z_wl)
        if len(c) < 3:
            continue
        a, cy, cz = polygon_area_centroid(c)
        a_t  += a
        my_t += a * cy
        mz_t += a * cz
    return a_t, my_t, mz_t


def _wpa_width(polys, z_wl):
    """Waterplane width at z = z_wl for one frame, summed over its polygons."""
    total = 0.0
    tol = max(1.0, 0.001 * abs(z_wl))
    for p in polys:
        c = clip_polygon_below_z(p, z_wl)
        if len(c) < 3:
            continue
        ys = [q[0] for q in c if abs(q[1] - z_wl) <= tol]
        if len(ys) >= 2:
            total += max(ys) - min(ys)
    return total


def _empty_hydro():
    return {k: 0.0 for k in
            ('vol_m3', 'disp_sw', 'disp_bw', 'disp_fw',
             'lcb_m', 'kb_m', 'bm_m', 'bml_m', 'km_m', 'kml_m',
             'wpa_m2', 'lcf_m', 'tpc_sw')}


def integrate_hydrostatics(frames, z_wl_mm):
    """Hydrostatic quantities at waterplane z = z_wl_mm above keel."""
    valid = [f for f in frames if f is not None]
    if len(valid) < 2:
        return _empty_hydro()
    vol = mx = mz = wpa = mwl = itt = itl0 = 0.0
    for i in range(len(valid) - 1):
        f0, f1 = valid[i], valid[i + 1]
        dx = f1['x'] - f0['x']
        a0, _, mz0 = _clip_moments(f0['polys'], z_wl_mm)
        a1, _, mz1 = _clip_moments(f1['polys'], z_wl_mm)
        vol += (a0 + a1) * 0.5 * dx
        mx  += (f0['x'] * a0 + f1['x'] * a1) * 0.5 * dx
        mz  += (mz0 + mz1) * 0.5 * dx
        w0 = _wpa_width(f0['polys'], z_wl_mm)
        w1 = _wpa_width(f1['polys'], z_wl_mm)
        wpa  += (w0 + w1) * 0.5 * dx
        mwl  += (f0['x'] * w0 + f1['x'] * w1) * 0.5 * dx
        itt  += (w0**3 + w1**3) / 24.0 * dx
        itl0 += (f0['x']**2 * w0 + f1['x']**2 * w1) * 0.5 * dx
    if vol < 1.0:
        return _empty_hydro()
    vol_m3 = vol / 1e9
    lcb_mm = mx / vol
    vcb_mm = mz / vol
    lcf_mm = mwl / wpa if wpa > 1e-3 else 0.0
    itl    = itl0 - wpa * lcf_mm**2
    wpa_m2 = wpa / 1e6
    bm_m  = (itt / 1e12) / vol_m3 if vol_m3 > 0 else 0.0
    bml_m = (itl / 1e12) / vol_m3 if vol_m3 > 0 else 0.0
    kb_m  = vcb_mm / 1000.0
    return {
        'vol_m3':   vol_m3,
        'disp_sw':  vol_m3 * RHO_SW,
        'disp_bw':  vol_m3 * RHO_BW,
        'disp_fw':  vol_m3 * RHO_FW,
        'lcb_m':    lcb_mm / 1000.0,
        'kb_m':     kb_m,
        'bm_m':     bm_m,
        'bml_m':    bml_m,
        'km_m':     kb_m + bm_m,
        'kml_m':    kb_m + bml_m,
        'wpa_m2':   wpa_m2,
        'lcf_m':    lcf_mm / 1000.0,
        'tpc_sw':   wpa_m2 * RHO_SW / 100.0,
    }


def integrate_volume(frames, z_wl_mm):
    return integrate_hydrostatics(frames, z_wl_mm)['vol_m3'] * 1e9


def integrate_buoyancy(frames, z_wl_mm):
    """Return (volume_mm3, y_B_mm, z_B_mm) at waterplane z_wl_mm."""
    valid = [f for f in frames if f is not None]
    if len(valid) < 2:
        return 0.0, 0.0, 0.0
    vol = my = mz = 0.0
    for i in range(len(valid) - 1):
        f0, f1 = valid[i], valid[i + 1]
        dx = f1['x'] - f0['x']
        a0, my0, mz0 = _clip_moments(f0['polys'], z_wl_mm)
        a1, my1, mz1 = _clip_moments(f1['polys'], z_wl_mm)
        vol += (a0 + a1) * 0.5 * dx
        my  += (my0 + my1) * 0.5 * dx
        mz  += (mz0 + mz1) * 0.5 * dx
    if vol < 1.0:
        return 0.0, 0.0, 0.0
    return vol, my / vol, mz / vol


# ---------------------------------------------------------------------------
# KN (pantokarenen)
# ---------------------------------------------------------------------------
def rotate_frames(frames, phi_rad, pivot_z_mm):
    out = []
    for f in frames:
        if f is None:
            out.append(None)
            continue
        out.append({
            'x':          f['x'],
            'polys':      [rotate_polygon(p, phi_rad, pivot_z_mm)
                           for p in f['polys']],
            'area_total': f['area_total'],
        })
    return out


def bisect_wl_for_vol(frames, target_vol_mm3, tol_rel=1e-4, max_iter=60):
    """Find waterplane z (mm) so that displacement equals target_vol_mm3."""
    zmin, zmax = frames_z_range(frames)
    zmin -= 1.0
    zmax += 1.0
    vmax = integrate_volume(frames, zmax)
    if vmax <= 0 or target_vol_mm3 > vmax * 1.01:
        return None
    for _ in range(max_iter):
        zmid = 0.5 * (zmin + zmax)
        v = integrate_volume(frames, zmid)
        if v < 1e-6:
            zmin = zmid
            continue
        if abs(v - target_vol_mm3) / max(target_vol_mm3, 1.0) < tol_rel:
            return zmid
        if v < target_vol_mm3:
            zmin = zmid
        else:
            zmax = zmid
    return 0.5 * (zmin + zmax)


def compute_kn(frames, draft_mm, phi_deg):
    """KN at given draft [mm] and heel angle [deg], in metres."""
    if phi_deg == 0:
        return 0.0              # upright: no transverse lever (symmetric ship)
    tvol, _, _ = integrate_buoyancy(frames, draft_mm)
    if tvol <= 0:
        return 0.0
    phi = math.radians(phi_deg)
    rot = rotate_frames(frames, phi, draft_mm)
    zwl = bisect_wl_for_vol(rot, tvol)
    if zwl is None:
        return 0.0
    _, by_w, bz_w = integrate_buoyancy(rot, zwl)
    c, s = math.cos(phi), math.sin(phi)
    dz = bz_w - draft_mm
    by_s =  by_w * c + dz * s
    bz_s = -by_w * s + dz * c + draft_mm
    kn_mm = -by_s * c + bz_s * s
    return kn_mm / 1000.0


def compute_gz_curve(frames, draft_mm, kg_mm, roll_angles):
    """GZ(phi) = KN(phi) - KG * sin(phi). Returns [(phi_deg, gz_m), ...]."""
    out = []
    for a in roll_angles:
        kn = compute_kn(frames, draft_mm, a)
        gz = kn - (kg_mm / 1000.0) * math.sin(math.radians(a))
        out.append((float(a), gz))
    return out


# ---------------------------------------------------------------------------
# Table builders
# ---------------------------------------------------------------------------
def waterline_length(frames, z_wl_mm):
    """Length [m] between the first and last frame that has a waterline width at z_wl."""
    xs = [f['x'] for f in frames if f is not None and _wpa_width(f['polys'], z_wl_mm) > 1.0]
    return (max(xs) - min(xs)) / 1000.0 if len(xs) > 1 else 0.0


def build_hydro_table(frames, z0_m, z1_m, dz_m, lpp_m=0.0):
    """MCT [tm/cm] = Disp SW * BML / (100 * L); L = lpp_m, or the waterline length if lpp_m is 0."""
    headers = ['Draft [m]', 'Disp SW [t]', 'Disp BW [t]', 'Disp FW [t]',
               'LCB [m]', 'KB [m]', 'BM [m]', 'KM [m]', 'BML [m]', 'KML [m]',
               'LCF [m]', 'WPA [m2]', 'TPC [t/cm]', 'MCT [tm/cm]']
    rows = []
    d = z0_m
    while d <= z1_m + 1e-9:
        h = integrate_hydrostatics(frames, d * 1000.0)
        if h['vol_m3'] > 1e-4:
            length = lpp_m if lpp_m > 0 else waterline_length(frames, d * 1000.0)
            mct = h['disp_sw'] * h['bml_m'] / (100.0 * length) if length > 0 else 0.0
            rows.append([
                round(d, 3),
                round(h['disp_sw'], 2),
                round(h['disp_bw'], 2),
                round(h['disp_fw'], 2),
                round(h['lcb_m'], 3),
                round(h['kb_m'], 3),
                round(h['bm_m'], 3),
                round(h['km_m'], 3),
                round(h['bml_m'], 3),
                round(h['kml_m'], 3),
                round(h['lcf_m'], 3),
                round(h['wpa_m2'], 2),
                round(h['tpc_sw'], 3),
                round(mct, 3),
            ])
        d = round(d + dz_m, 6)
    return headers, rows


def build_panto_table(frames, z0_m, z1_m, dz_m, roll_angles):
    headers = (['Draft [m]', 'Disp SW [t]', 'Disp BW [t]', 'Disp FW [t]'] +
               [f'KN {a}deg [m]' for a in roll_angles])
    rows = []
    d = z0_m
    while d <= z1_m + 1e-9:
        h = integrate_hydrostatics(frames, d * 1000.0)
        if h['vol_m3'] > 1e-4:
            row = [round(d, 3), round(h['disp_sw'], 2),
                   round(h['disp_bw'], 2), round(h['disp_fw'], 2)]
            for a in roll_angles:
                row.append(round(compute_kn(frames, d * 1000.0, a), 4))
            rows.append(row)
        d = round(d + dz_m, 6)
    return headers, rows


# ---------------------------------------------------------------------------
# Spreadsheet I/O
# ---------------------------------------------------------------------------
def _col_name(c):
    """0 -> 'A', 25 -> 'Z', 26 -> 'AA' (many roll angles need more than 26 columns)."""
    name = ''
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        name = chr(65 + r) + name
    return name


def _replace_sheet(doc, name, headers, rows, group=None, title='', info=()):
    """Create or refresh a spreadsheet inside the document.

    An existing sheet is cleared and refilled (not deleted), so expressions and
    TechDraw views that refer to it keep working.
    Layout: title, info lines, empty row, header row, data."""
    sh = doc.getObject(name)
    if sh is None:
        sh = doc.addObject("Spreadsheet::Sheet", name)
    else:
        sh.clearAll()
    if group and sh not in group.Group:
        group.addObject(sh)

    # leading apostrophe = plain text, never parsed as unit or formula
    sh.set('A1', "'" + (title or name))
    sh.setStyle('A1', 'bold')
    r = 2
    for line in info:
        sh.set('A%d' % r, "'" + line)
        r += 1
    r += 1                                   # empty row
    head_row = r
    for c, h in enumerate(headers):
        col = _col_name(c)
        sh.set('%s%d' % (col, head_row), "'" + str(h))
        sh.setColumnWidth(col, 110)
    last = _col_name(len(headers) - 1)
    sh.setStyle('A%d:%s%d' % (head_row, last, head_row), 'bold')
    for i, row in enumerate(rows, start=head_row + 1):
        for c, v in enumerate(row):
            cell = '%s%d' % (_col_name(c), i)
            if isinstance(v, (int, float)):
                sh.set(cell, '%.10g' % v)
            else:
                sh.set(cell, "'" + str(v))
    return sh


def write_xlsx(path, sheet_name, headers, rows):
    """Minimal .xlsx file (opens in Excel and LibreOffice), needs no extra Python package."""
    def col(c):
        name = ''
        c += 1
        while c:
            c, r = divmod(c - 1, 26)
            name = chr(65 + r) + name
        return name

    def cell(r, c, v):
        ref = f'{col(c)}{r}'
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr" s="1"><is><t>{escape(str(v))}</t></is></c>'

    data = ''.join(f'<row r="{r}">' + ''.join(cell(r, c, v) for c, v in enumerate(row)) + '</row>'
                   for r, row in enumerate([headers] + rows, start=1))
    ns = 'http://schemas.openxmlformats.org'
    main = f'{ns}/spreadsheetml/2006/main'
    rel = f'{ns}/officeDocument/2006/relationships'
    ct = 'application/vnd.openxmlformats-officedocument.spreadsheetml'
    parts = {
        '[Content_Types].xml':
            f'<Types xmlns="{ns}/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{ct}.sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}.worksheet+xml"/>'
            f'<Override PartName="/xl/styles.xml" ContentType="{ct}.styles+xml"/></Types>',
        '_rels/.rels':
            f'<Relationships xmlns="{ns}/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml':
            f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
            f'<sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':
            f'<Relationships xmlns="{ns}/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        'xl/styles.xml':                                      # style 1 = bold header
            f'<styleSheet xmlns="{main}">'
            '<fonts count="2"><font/><font><b/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
            '<cellXfs count="2"><xf/><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>',
        'xl/worksheets/sheet1.xml':
            f'<worksheet xmlns="{main}">'
            '<sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews>'
            f'<cols><col min="1" max="{len(headers)}" width="14" customWidth="1"/></cols>'
            f'<sheetData>{data}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + xml)


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------
def plot_hydrostatics(rows, png_path):
    draft = [r[0] for r in rows]
    disp  = [r[1] for r in rows]
    lcb   = [r[4] for r in rows]
    kb    = [r[5] for r in rows]
    bm    = [r[6] for r in rows]
    km    = [r[7] for r in rows]
    tpc   = [r[12] for r in rows]
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    ax = axes[0][0]
    ax.plot(draft, disp, 'b-', lw=2)
    ax.set_xlabel('Draft [m]'); ax.set_ylabel('Displacement [t]')
    ax.set_title('Displacement'); ax.grid(True, alpha=0.3)
    ax = axes[0][1]
    ax.plot(draft, lcb, 'g-', lw=2, label='LCB')
    ax.set_xlabel('Draft [m]'); ax.set_ylabel('LCB [m]')
    ax.set_title('LCB'); ax.grid(True, alpha=0.3); ax.legend()
    ax = axes[1][0]
    ax.plot(draft, kb, label='KB')
    ax.plot(draft, bm, label='BM')
    ax.plot(draft, km, label='KM', lw=2)
    ax.set_xlabel('Draft [m]'); ax.set_ylabel('[m]')
    ax.set_title('KB / BM / KM'); ax.grid(True, alpha=0.3); ax.legend()
    ax = axes[1][1]
    ax.plot(draft, tpc, 'r-', lw=2)
    ax.set_xlabel('Draft [m]'); ax.set_ylabel('TPC [t/cm]')
    ax.set_title('TPC'); ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(png_path, dpi=150, bbox_inches='tight')
    plt.close(fig)


def plot_pantokarenen(headers, rows, png_path):
    angles = [float(h.replace('KN ', '').replace('deg [m]', ''))
              for h in headers[4:]]
    fig, ax = plt.subplots(figsize=(10, 7))
    for r in rows:
        disp = r[1]
        kns = r[4:]
        ax.plot(angles, kns, '-', label=f'Δ={disp:.0f} t')
    ax.set_xlabel('Roll angle [deg]'); ax.set_ylabel('KN [m]')
    ax.set_title('Pantokarenen (KN curves)')
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(png_path, dpi=150, bbox_inches='tight')
    plt.close(fig)


def plot_gz_curve(gz_data, kg_m, draft_m, png_path):
    angles = [a for a, _ in gz_data]
    gzs    = [g for _, g in gz_data]
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.plot(angles, gzs, 'b-', lw=2, label=f'GZ (KG={kg_m:.2f} m)')
    ax.axhline(0, color='k', lw=0.8)
    ax.set_xlabel('Roll angle [deg]'); ax.set_ylabel('GZ [m]')
    ax.set_title(f'GZ curve at draft {draft_m:.2f} m, KG {kg_m:.2f} m')
    ax.grid(True, alpha=0.3)
    if len(angles) >= 2 and angles[1] > 0:
        gm_est = gzs[1] / math.sin(math.radians(angles[1]))
        ax.text(0.02, 0.98, f'GM ≈ {gm_est:.3f} m',
                transform=ax.transAxes, va='top', fontsize=11,
                bbox=dict(boxstyle='round', fc='wheat'))
    if gzs:
        gmax = max(gzs)
        idx  = gzs.index(gmax)
        ax.plot(angles[idx], gmax, 'ro')
        ax.annotate(f'max={gmax:.3f} m @ {angles[idx]:.0f}°',
                    xy=(angles[idx], gmax),
                    xytext=(10, -20), textcoords='offset points')
    ax.legend()
    fig.tight_layout()
    fig.savefig(png_path, dpi=150, bbox_inches='tight')
    plt.close(fig)


# ---------------------------------------------------------------------------
# Ship solid auto-detect
# ---------------------------------------------------------------------------
def find_ship_solid(doc):
    if doc is None:
        return None
    for name in ('ship_solid', 'ShipSolid', 'hull_solid'):
        o = doc.getObject(name)
        if o and hasattr(o, 'Shape') and o.Shape and not o.Shape.isNull():
            try:
                if o.Shape.ShapeType == 'Solid' and o.Shape.isClosed():
                    return o
            except Exception:
                pass
    best = None
    for o in doc.Objects:
        if not (hasattr(o, 'Shape') and o.Shape and not o.Shape.isNull()):
            continue
        try:
            s = o.Shape
            if s.ShapeType == 'Solid' and s.isClosed() and s.Volume > 0:
                if best is None or s.Volume > best[1]:
                    best = (o, s.Volume)
        except Exception:
            continue
    return best[0] if best else None


# ---------------------------------------------------------------------------
# TaskPanel
# ---------------------------------------------------------------------------
class HydrostaticsTaskPanel:
    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument
        self.frames = None
        self.hydro_rows = None
        self.hydro_headers = None
        self.panto_rows = None
        self.panto_headers = None
        self.gz_data = None
        self.gz_draft = None
        self.gz_kg = None

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Hydrostatics & Pantokarenen")
        self.form.resize(680, 820)
        self._setup_ui()

    # ---- FreeCAD TaskPanel API ----
    def getTitle(self):
        return "Hydrostatics & Pantokarenen"

    def getStandardButtons(self):
        return 0x00400000

    def accept(self):
        return True

    def reject(self):
        return True

    def isAllowedAlterSelection(self):
        return True

    def isAllowedAlterDocument(self):
        return False

    # ---- UI ----
    def _setup_ui(self):
        lay = QtWidgets.QVBoxLayout(self.form)

        info = QtWidgets.QLabel(
            "Select the watertight full ship model (must include keel and rudder).\n"
            "Frames are cut from the solid → keel/rudder cross sections are\n"
            "included automatically.\n\n"
            "Draft is taken directly from the fields below (no auto-fill)."
        )
        info.setWordWrap(True)
        lay.addWidget(info)

        # Object selector
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Ship model:"))
        self.ship_combo = QtWidgets.QComboBox()
        self._populate_ships()
        row.addWidget(self.ship_combo, 1)
        lay.addLayout(row)

        # ----- Curve-sheet parameters (z, z2, dz) -----
        sheet_box = QtWidgets.QGroupBox("Curve sheet: z → z2, step Δz")
        form = QtWidgets.QFormLayout(sheet_box)

        self.n_frames = QtWidgets.QSpinBox()
        self.n_frames.setRange(10, 500)
        self.n_frames.setValue(50)
        form.addRow("N Spants:", self.n_frames)

        self.z_start = QtWidgets.QDoubleSpinBox()
        self.z_start.setRange(-100.0, 1000.0)
        self.z_start.setDecimals(3)
        self.z_start.setSuffix(" m")
        self.z_start.setValue(0.500)
        self.z_start.setToolTip(
            "Lower draft of the curve sheet [m above keel].")
        form.addRow("z  (draft start) [m]:", self.z_start)

        self.z_end = QtWidgets.QDoubleSpinBox()
        self.z_end.setRange(-100.0, 1000.0)
        self.z_end.setDecimals(3)
        self.z_end.setSuffix(" m")
        self.z_end.setValue(8.000)
        self.z_end.setToolTip(
            "Upper draft of the curve sheet [m above keel].")
        form.addRow("z2 (draft end)   [m]:", self.z_end)

        self.delta_z = QtWidgets.QDoubleSpinBox()
        self.delta_z.setRange(0.005, 5.0)
        self.delta_z.setDecimals(3)
        self.delta_z.setSuffix(" m")
        self.delta_z.setValue(0.250)
        self.delta_z.setToolTip(
            "Step between two drafts in the curve sheet.")
        form.addRow("Δz (step)        [m]:", self.delta_z)

        self.lpp = QtWidgets.QDoubleSpinBox()
        self.lpp.setRange(0.0, 1000.0)
        self.lpp.setDecimals(3)
        self.lpp.setSuffix(" m")
        self.lpp.setSpecialValueText("waterline length")
        self.lpp.setToolTip("Length used for MCT. 0 = waterline length at each draft.")
        form.addRow("Lpp for MCT [m]:", self.lpp)

        lay.addWidget(sheet_box)

        # ----- GZ parameters (draft + KG, no automation) -----
        gz_box = QtWidgets.QGroupBox("GZ curve (operating condition)")
        gform = QtWidgets.QFormLayout(gz_box)

        self.gz_draft_edit = QtWidgets.QDoubleSpinBox()
        self.gz_draft_edit.setRange(0.0, 1000.0)
        self.gz_draft_edit.setDecimals(3)
        self.gz_draft_edit.setSuffix(" m")
        self.gz_draft_edit.setValue(5.000)
        self.gz_draft_edit.setToolTip(
            "Operating draft for the GZ curve [m above keel].")
        gform.addRow("Draft [m]:", self.gz_draft_edit)

        self.gz_kg_edit = QtWidgets.QDoubleSpinBox()
        self.gz_kg_edit.setRange(0.0, 500.0)
        self.gz_kg_edit.setDecimals(3)
        self.gz_kg_edit.setSuffix(" m")
        self.gz_kg_edit.setValue(4.000)
        self.gz_kg_edit.setToolTip(
            "VCG / KG above keel [m].")
        gform.addRow("KG [m]:", self.gz_kg_edit)

        self.roll_angles = QtWidgets.QLineEdit(
            "0,5,10,15,20,25,30,40,50,60,70,80,90")
        gform.addRow("Roll angles [deg]:", self.roll_angles)

        lay.addWidget(gz_box)

        # ----- Actions -----
        abox = QtWidgets.QGroupBox("Actions")
        grid = QtWidgets.QGridLayout(abox)

        self.b_extract = QtWidgets.QPushButton("1. Extract frames")
        self.b_extract.clicked.connect(self._extract)
        self.b_hydro = QtWidgets.QPushButton("2. Compute hydrostatics")
        self.b_hydro.clicked.connect(self._compute_hydro)
        self.b_panto = QtWidgets.QPushButton("3. Compute pantokarenen")
        self.b_panto.clicked.connect(self._compute_panto)
        self.b_gz = QtWidgets.QPushButton("4. GZ curve")
        self.b_gz.clicked.connect(self._compute_gz)
        self.b_plot_h = QtWidgets.QPushButton("Plot hydrostatics")
        self.b_plot_h.clicked.connect(self._plot_hydro)
        self.b_plot_p = QtWidgets.QPushButton("Plot pantokarenen")
        self.b_plot_p.clicked.connect(self._plot_panto)
        self.b_plot_gz = QtWidgets.QPushButton("Plot GZ")
        self.b_plot_gz.clicked.connect(self._plot_gz)

        grid.addWidget(self.b_extract, 0, 0)
        grid.addWidget(self.b_hydro,   0, 1)
        grid.addWidget(self.b_panto,   1, 0)
        grid.addWidget(self.b_gz,      1, 1)
        grid.addWidget(self.b_plot_h,  2, 0)
        grid.addWidget(self.b_plot_p,  2, 1)
        grid.addWidget(self.b_plot_gz, 3, 0, 1, 2)
        lay.addWidget(abox)

        # Plot preview
        self.plot_label = QtWidgets.QLabel()
        self.plot_label.setMinimumHeight(300)
        self.plot_label.setStyleSheet(
            "background: #ecf0f1; border: 1px solid #bdc3c7;")
        self.plot_label.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.plot_label, 1)

        # Log
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(140)
        lay.addWidget(self.log)

    def _populate_ships(self):
        self.ship_combo.clear()
        if self.doc is None:
            self.ship_combo.addItem("No document")
            return
        target = find_ship_solid(self.doc)
        all_solids = []
        for o in self.doc.Objects:
            if hasattr(o, 'Shape') and o.Shape and not o.Shape.isNull():
                try:
                    if o.Shape.ShapeType == 'Solid' and o.Shape.isClosed():
                        all_solids.append((o, o.Shape.Volume))
                except Exception:
                    continue
        all_solids.sort(key=lambda t: -t[1])
        if not all_solids:
            self.ship_combo.addItem("No solid found")
            return
        for o, vol in all_solids:
            self.ship_combo.addItem(f"{o.Label}  [{vol/1e9:.1f} m³]", o)
        if target is not None:
            for i in range(self.ship_combo.count()):
                if self.ship_combo.itemData(i) is target:
                    self.ship_combo.setCurrentIndex(i)
                    break

    def _log(self, msg):
        self.log.appendPlainText(msg)
        try:
            QtWidgets.QApplication.processEvents()
        except Exception:
            pass

    def _parse_angles(self):
        txt = self.roll_angles.text().strip()
        out = []
        for tok in txt.split(','):
            tok = tok.strip()
            if not tok:
                continue
            try:
                out.append(float(tok))
            except ValueError:
                self._log(f"Bad angle: {tok!r}")
        return out or list(ROLL_ANGLES_DEFAULT)

    def _validate_range(self):
        z0 = self.z_start.value()
        z1 = self.z_end.value()
        dz = self.delta_z.value()
        if dz <= 0:
            self._log("Δz must be > 0.")
            return None
        if z1 <= z0:
            self._log("z2 must be > z.")
            return None
        n_rows = int(round((z1 - z0) / dz)) + 1
        if n_rows > 1000:
            self._log(f"Too many rows ({n_rows}), reduce range or increase Δz.")
            return None
        return z0, z1, dz, n_rows

    def _write_sheet(self, name, title, headers, rows, info=()):
        """Write a table into the group 'Hydrostatics' and show it."""
        group = self.doc.getObject("Hydrostatics")
        if group is None:
            group = self.doc.addObject("App::DocumentObjectGroup", "Hydrostatics")
            group.Label = "Hydrostatics"
        ship = self.ship_combo.currentData()
        head = ["Ship model: %s    Frames: %d    Calculated: %s" % (
            ship.Label if ship is not None else "-", len(self.frames),
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))] + list(info)
        sh = _replace_sheet(self.doc, name, headers, rows, group, title, head)
        self.doc.recompute()
        try:
            sh.ViewObject.doubleClicked()          # open the sheet as a tab
        except Exception as e:
            self._log(f"  Sheet created, open it in the tree ({e}).")
        self._log(f"  → sheet '{name}' written ({len(rows)} rows). "
                  f"Save the document to keep it.")

    # ---- Actions ----
    def _extract(self):
        ship = self.ship_combo.currentData()
        if ship is None:
            self._log("No ship solid selected.")
            return
        self._log(f"Extracting frames from '{ship.Label}' ...")
        n = self.n_frames.value()
        self.frames = extract_frames(ship.Shape, n_frames=n)
        valid = sum(1 for f in self.frames if f is not None)
        total_polys = sum(len(f['polys']) for f in self.frames if f)
        zmin, zmax = frames_z_range(self.frames)
        self._log(f"  → {valid}/{n} frames, {total_polys} polygon(s) total.")
        self._log(f"  Keel is at z=0. Extracted z-range: "
                  f"{zmin/1000:.3f} m … {zmax/1000:.3f} m.")
        if valid < 4:
            self._log("WARNING: fewer than 4 valid frames - check the model.")

    def _ensure_frames(self):
        if self.frames is None:
            self._extract()
        return self.frames is not None and any(f is not None for f in self.frames)

    def _compute_hydro(self):
        if not self._ensure_frames():
            return
        rng = self._validate_range()
        if rng is None:
            return
        z0, z1, dz, n_rows = rng
        self._log(f"Hydrostatics: z={z0:.3f} → z2={z1:.3f} m, "
                  f"Δz={dz:.3f} m ({n_rows} rows)")
        headers, rows = build_hydro_table(self.frames, z0, z1, dz,
                                          self.lpp.value())
        self.hydro_headers, self.hydro_rows = headers, rows

        mct_len = ("%.3f m (Lpp)" % self.lpp.value()) if self.lpp.value() > 0 else "waterline length"
        self._write_sheet("HydrostaticCurves", "Hydrostatic curves", headers, rows,
                          ["Draft above keel. Length for MCT: " + mct_len,
                           "LCB, LCF: x position in model coordinates"])
        self._export("hydrostatic_curves.xlsx", "Hydrostatics", headers, rows)
        if rows:
            last = rows[-1]
            self._log(f"  Last row: draft={last[0]:.3f} m, "
                      f"disp={last[1]:.1f} t, KM={last[7]:.3f} m, "
                      f"TPC={last[12]:.3f} t/cm")

    def _compute_panto(self):
        if not self._ensure_frames():
            return
        rng = self._validate_range()
        if rng is None:
            return
        z0, z1, dz, n_rows = rng
        angles = self._parse_angles()
        self._log(f"Pantokarenen: z={z0:.3f} → z2={z1:.3f} m, "
                  f"Δz={dz:.3f} m, {len(angles)} angles, {n_rows} rows ...")
        self._log("  (this may take a while)")
        headers, rows = build_panto_table(self.frames, z0, z1, dz, angles)
        self.panto_headers, self.panto_rows = headers, rows

        self._write_sheet("PantokarenenCurves", "Cross curves of stability (KN)",
                          headers, rows, ["Draft above keel, KN in m, fixed trim"])
        self._export("pantokarenen.xlsx", "Pantokarenen", headers, rows)

    def _compute_gz(self):
        if not self._ensure_frames():
            return
        angles = self._parse_angles()
        draft_m = self.gz_draft_edit.value()
        kg_m    = self.gz_kg_edit.value()
        if draft_m <= 0:
            self._log("GZ draft must be > 0.")
            return
        if kg_m <= 0:
            self._log("GZ KG must be > 0.")
            return
        self._log(f"GZ curve: draft={draft_m:.3f} m, KG={kg_m:.3f} m, "
                  f"{len(angles)} angles")
        gz = compute_gz_curve(self.frames, draft_m * 1000.0,
                              kg_m * 1000.0, angles)
        self.gz_data  = gz
        self.gz_draft = draft_m
        self.gz_kg    = kg_m

        # Write a spreadsheet GZCurve
        headers = ['phi [deg]', 'KN [m]', 'GZ [m]']
        rows = []
        for a, gz_m in gz:
            kn_m = gz_m + kg_m * math.sin(math.radians(a))
            rows.append([float(a), round(kn_m, 4), round(gz_m, 4)])
        self._write_sheet("GZCurve", "GZ curve", headers, rows,
                          ["Draft: %.3f m    KG: %.3f m" % (draft_m, kg_m)])

        self._log("  phi [deg]    KN [m]     GZ [m]")
        for a, kn_m, gz_m in rows:
            self._log(f"  {a:7.1f}   {kn_m:8.4f}   {gz_m:8.4f}")
        # GM estimate from the smallest non-zero angle
        for a, gz_m in gz:
            if a > 0 and a <= 10:
                gm = gz_m / math.sin(math.radians(a))
                self._log(f"  GM ≈ {gm:.3f} m  (from φ={a:.1f}°)")
                break

    # ---- Plots ----
    def _plot_hydro(self):
        if not self.hydro_rows:
            self._log("Compute hydrostatics first.")
            return
        png = self._plot_path("hydrostatics.png")
        plot_hydrostatics(self.hydro_rows, png)
        self._show_png(png)

    def _plot_panto(self):
        if not self.panto_rows:
            self._log("Compute pantokarenen first.")
            return
        png = self._plot_path("pantokarenen.png")
        plot_pantokarenen(self.panto_headers, self.panto_rows, png)
        self._show_png(png)

    def _plot_gz(self):
        if not self.gz_data:
            self._log("Compute GZ curve first.")
            return
        png = self._plot_path("gz_curve.png")
        plot_gz_curve(self.gz_data, self.gz_kg, self.gz_draft, png)
        self._show_png(png)

    def _export(self, name, sheet_name, headers, rows):
        path = self._plot_path(name)
        try:
            write_xlsx(path, sheet_name, headers, rows)
            self._log(f"  File saved: {path}")
        except Exception as e:
            self._log(f"  Could not write {path}: {e} (file still open in Excel?)")

    def _plot_path(self, name):
        try:
            if self.doc and self.doc.FileName:
                folder = os.path.join(
                    os.path.dirname(self.doc.FileName), "hydrostatics")
                os.makedirs(folder, exist_ok=True)
                return os.path.join(folder, name)
        except Exception:
            pass
        return os.path.join(tempfile.gettempdir(), name)

    def _show_png(self, png_path):
        if not os.path.exists(png_path):
            self._log(f"PNG not created: {png_path}")
            return
        pix = QtGui.QPixmap(png_path)
        if pix.isNull():
            self._log(f"Cannot load {png_path}")
            return
        w = max(100, self.plot_label.width() - 10)
        h = max(100, self.plot_label.height() - 10)
        scaled = pix.scaled(w, h, QtCore.Qt.KeepAspectRatio,
                            QtCore.Qt.SmoothTransformation)
        self.plot_label.setPixmap(scaled)
        self._log(f"Plot saved: {png_path}")


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def start_hydrostatics_panel():
    panel = HydrostaticsTaskPanel(App.ActiveDocument)
    Gui.Control.showDialog(panel)
    return panel


def createTask(dataset=None, output_dir=None):
    return HydrostaticsTaskPanel()
