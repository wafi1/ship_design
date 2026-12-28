# ship_design
FreeCAD Ship Design Workbench
# ShipDesign — FreeCAD Workbench

Parametric yacht hull design, deck/transom/bow-closure, hydrostatics,
pantokarenen and GZ curve — as a FreeCAD workbench.

Open source, licensed under **LGPL-2.1-or-later**.

---

## Features

| Area | What it does |
|---|---|
| **Hull** | Support-point hull (Q = cross section, L = longitudinal profile, G = intermediate). Cubic splines with curvature/slope end conditions, optional B-spline control points. AutoYacht file import. Double-click a control point in the 3D view to edit it in the panel. |
| **Curvature** | Curvature check along hull lines. |
| **Lines plan** | Body plan, profile, plan view — derived from the hull solid. |
| **Additional Structure** | **Deck**, **Transom**, **Watertight bow closure** (bow plate, connection check, solid generation). |
| **Hydrostatics** | Curve sheet over `z → z2` with step `Δz`: displacement (SW/BW/FW), LCB, KB, BM, KM, BML, KML, LCF, WPA, TPC, MCT. Exports to `.xlsx`. |
| **Pantokarenen** | KN curves over draft and roll angles. Plots + `.xlsx`. |
| **GZ curve** | At operating draft and KG — GZ(φ) = KN(φ) − KG·sin(φ), GM estimate. |
| **Frames → Report** | Spannten-Report (`frames_to_rep.py`). |

---

## Installation

### Via FreeCAD Addon-Manager

1. FreeCAD → **Tools → Addon-Manager**
2. Search for **ShipDesign**
3. Install → restart FreeCAD

### Manual (from source)

```bash
git clone https://github.com/<your-user>/shipdesign.git
