# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Task panel "Additional Structure" - its own panel, separate from the combined hull panel (task_panel.py).

Tabs:
  Deck    -> additional_structure/deck.py
  Transom -> additional_structure/transom.py
  Watertight -> additional_structure/bow_hole.py (bow plate, connection check, solid)

Open with:  import additional_structure_panel; additional_structure_panel.open_panel()
"""
import importlib
import sys
import traceback

import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets

SVG Icons

The user needs SVG icons for the program. They have three panels:

    Hull tab (task_panel.py)

    Curvature check

    Lines Plan

    Deck

    Transom

    Watertight

    Hydrostatics

Let me create SVG icons for each. I'll make them simple, clean, and appropriate for the modules.

Let me create icons for:

    hull.svg - ship hull shape

    curvature.svg - curved lines / curvature combs

    lines_plan.svg - lines plan (ship lines drawing)

    deck.svg - deck plan view

    transom.svg - transom (rear view)

    watertight.svg - bow plate / watertight compartment

    hydrostatics.svg - water/curve chart

    additional_structure.svg - structure icon

    Panel icons for the main tools

I'll provide small, clean 24x24 or 32x32 SVG icons.

Let me design these thoughtfully with consistent style - line-based, blue-ish maritime theme.

Actually, let me think about what FreeCAD uses. FreeCAD uses SVG icons typically 64x64 or scaled. But for tab icons, 24x24 or 32x32 works. I'll make them 64x64 for flexibility.

Let me create:

    hull.svg - Side profile of a yacht hull (curved bottom, bow, stern)

    curvature.svg - Curvature comb / curve with combs

    lines_plan.svg - Lines plan (body plan + profile) - simplified

    deck.svg - Top view of deck with outline

    transom.svg - Rear view of stern

    watertight.svg - Watertight bulkhead / bow plate

    hydrostatics.svg - Water waves / hydrostatic curve

    additional_structure.svg - General structure

I'll make them consistent:

    Blue maritime theme (#0066cc / #1e88e5)

    White or transparent background

    Simple, readable line art

    64x64 viewBox

Let me write out the SVGs.

For hull.svg:

    Side view of hull: bow at left, stern at right, flat top, curved bottom

    Include a waterline maybe

For curvature.svg:

    A curve with perpendicular comb lines (curvature comb visualization)

For lines_plan.svg:

    Simplified: three small ship outlines (body plan, profile, half-breadth)

For deck.svg:

    Top-down deck outline

For transom.svg:

    Rear view of stern (transom plate)

For watertight.svg:

    A bulkhead / plate with water drop symbol

For hydrostatics.svg:

    Water waves / curve chart

For additional_structure.svg:

    Grid / structural icon

Let me draft each.

Actually, since they asked for "icons für das Programm" (icons for the program), I should provide icon files that can be used. In FreeCAD, icons are typically 64x64 SVG files. Let me create clean ones.

Let me use a common style: stroke-based, 2-3px stroke, blue (#1e88e5), rounded caps.
xml

<!-- hull.svg -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1e88e5" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Deck line (top) -->
    <line x1="10" y1="26" x2="54" y2="26"/>
    <!-- Bow (left curve down) -->
    <path d="M10 26 Q10 44 22 48"/>
    <!-- Keel / bottom -->
    <path d="M22 48 L44 48 Q52 48 54 40 Q55 36 54 26"/>
    <!-- Waterline -->
    <line x1="8" y1="36" x2="56" y2="36" stroke="#90caf9" stroke-dasharray="3 3"/>
  </g>
</svg>

Hmm, let me refine. Let me think of a clean side profile:

For hull.svg - Yacht side profile:

    Top: horizontal deck line

    Left (bow): curved down to bottom

    Bottom: mostly flat with slight curve

    Right (stern): mostly vertical

Actually a yacht hull looks more like: bow is sharp and curves down, stern is flat vertical, bottom curves up toward bow.

Let me try:
text

Deck line: from x=8 to x=56 at y=22
Bow curve: from (8, 22) curving down-right to about (26, 48)
Bottom: from (26, 48) to (46, 48)
Stern: from (46, 48) up to (56, 22) - straight

Or use a path for cleaner hull profile.

Let me write proper SVGs.

For the panel/tool icons, I'll also provide:

    yacht_tools.svg - main workbench icon

    additional_structure.svg - additional structure panel icon

Actually, let me just give them the tab/module icons they need. I'll write them all in one response.

Let me create clean SVG files. I'll be careful with the shapes.

hull.svg - side profile of yacht hull:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Hull profile -->
    <path d="M8 22 L56 22 L56 34 Q56 46 46 46 L20 46 Q10 46 8 36 Z" fill="#e3f2fd"/>
    <!-- Waterline -->
    <line x1="6" y1="34" x2="58" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <!-- Bow marker -->
    <circle cx="10" cy="30" r="1.5" fill="#1565c0"/>
  </g>
</svg>

Hmm the shape needs to be more hull-like. Let me think again.

A hull side profile:

    Top edge: horizontal (deck)

    Bottom: curves up toward the bow (front/left)

    Stern (right): vertical or slightly angled

    Bow (left): pointed, curves down

Path for hull profile:
text

M10 22  (bow top)
L54 22  (deck to stern top)
L54 40  (stern down)
Q54 46 48 46  (stern corner)
L30 46  (bottom to midship)
Q12 46 10 32  (bow curve up)
Z  (back to bow top)

Actually let me use:
text

M8 22
L56 22
L56 42
Q56 46 52 46
L30 46
Q14 46 8 32
Z

That should look like a yacht hull. Good.

curvature.svg - curve with curvature comb:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round">
    <!-- Main curve -->
    <path d="M8 44 Q20 20 32 32 Q44 44 56 20" stroke-width="2.5"/>
    <!-- Curvature comb lines -->
    <line x1="12" y1="38" x2="12" y2="30"/>
    <line x1="18" y1="30" x2="18" y2="20"/>
    <line x1="24" y1="28" x2="24" y2="18"/>
    <line x1="30" y1="30" x2="30" y2="22"/>
    <line x1="36" y1="36" x2="36" y2="26"/>
    <line x1="42" y1="38" x2="42" y2="28"/>
    <line x1="48" y1="32" x2="48" y2="24"/>
    <line x1="54" y1="22" x2="54" y2="14"/>
    <!-- Comb curve -->
    <path d="M12 30 Q24 12 36 26 Q44 30 54 14" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2" fill="none"/>
  </g>
</svg>

Hmm, this might be too complex. Let me simplify - just a curve with short perpendicular ticks (curvature combs):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round">
    <!-- Curve -->
    <path d="M6 40 Q20 16 32 30 Q44 44 58 22"/>
  </g>
  <!-- Comb ticks (perpendicular) -->
  <g stroke="#42a5f5" stroke-width="1.5" stroke-linecap="round">
    <line x1="14" y1="30" x2="10" y2="24"/>
    <line x1="22" y1="24" x2="20" y2="16"/>
    <line x1="30" y1="28" x2="29" y2="20"/>
    <line x1="38" y1="36" x2="40" y2="28"/>
    <line x1="46" y1="34" x2="49" y2="26"/>
    <line x1="54" y1="24" x2="58" y2="18"/>
  </g>
</svg>

Better. Let me refine.

lines_plan.svg - lines plan drawing:
Simplified: a body plan (half-breadth sections) + profile. Or just three overlapping outlines.
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    <!-- Profile view (top) -->
    <path d="M6 12 L54 12 L54 22 Q54 24 52 24 L24 24 Q10 24 6 18 Z"/>
    <!-- Half-breadth (middle) -->
    <path d="M6 30 Q20 36 32 34 Q44 32 54 30 L54 36 Q44 38 32 40 Q20 42 6 36 Z"/>
    <!-- Body plan (bottom, simplified) -->
    <path d="M18 46 Q32 40 46 46 L46 54 Q32 58 18 54 Z"/>
  </g>
</svg>

Hmm, let me be more deliberate. Lines plan typically shows:

    Top: sheer plan (side view)

    Middle: half-breadth plan (top view, only half)

    Bottom: body plan (cross-sections)

For a simple icon, just showing 3 horizontal strips with hull shapes:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <!-- Sheer plan (side view) -->
    <path d="M6 14 L56 14 L56 20 L24 20 Q10 20 6 16 Z" fill="#e3f2fd"/>
    <!-- Half-breadth -->
    <path d="M6 32 Q20 38 56 32 L56 38 Q20 44 6 38 Z" fill="#e3f2fd"/>
    <!-- Body plan -->
    <path d="M20 48 Q32 44 44 48 L44 56 Q32 60 20 56 Z" fill="#e3f2fd"/>
  </g>
</svg>

Hmm let me simplify. Maybe I'm overcomplicating.

For simplicity, let me just do basic icons that represent each function without being too literal.

deck.svg - top view of deck:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Deck outline (top view, pointed bow at left) -->
    <path d="M8 32 Q8 18 20 14 L52 14 Q56 14 56 18 L56 46 Q56 50 52 50 L20 50 Q8 46 8 32 Z" fill="#e3f2fd"/>
    <!-- Centerline -->
    <line x1="6" y1="32" x2="58" y2="32" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
    <!-- Beam markers -->
    <line x1="32" y1="10" x2="32" y2="54" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
  </g>
</svg>

Wait, top view of deck should be symmetric. Pointed bow at one end. Let me redo:

    Bow at left (pointed)

    Stern at right (flat)

    Symmetric about horizontal centerline

xml

<path d="M8 32 Q8 14 22 14 L54 14 Q58 14 58 18 L58 46 Q58 50 54 50 L22 50 Q8 50 8 32 Z"/>

That gives pointed bow. Good.

transom.svg - stern view:
Transom is the flat vertical plate at the stern. Rear view showing:

    Hull cross-section (V shape or U shape)

    Transom plate

    Maybe a rudder

xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Transom plate (rectangle-ish) -->
    <path d="M14 14 L50 14 Q52 14 52 18 L52 42 Q52 50 44 50 L20 50 Q12 50 12 42 L12 18 Q12 14 14 14 Z" fill="#e3f2fd"/>
    <!-- Waterline -->
    <line x1="10" y1="36" x2="54" y2="36" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <!-- Rudder hint -->
    <line x1="32" y1="50" x2="32" y2="58" stroke="#1565c0" stroke-width="2"/>
  </g>
</svg>

Hmm, transom viewed from behind: the hull outline curves inward at bottom (V or U). The transom plate spans across.

Let me make it simpler - a rear view of stern:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Stern outline (V/U shape from behind) -->
    <path d="M10 18 L54 18 L54 28 Q54 48 40 50 L24 50 Q10 48 10 28 Z" fill="#e3f2fd"/>
    <!-- Transom plate line -->
    <line x1="10" y1="22" x2="54" y2="22" stroke="#42a5f5"/>
    <!-- Waterline -->
    <line x1="6" y1="38" x2="58" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <!-- Rudder -->
    <rect x="29" y="50" width="6" height="8" fill="#1565c0"/>
  </g>
</svg>

watertight.svg - bow plate / watertight compartment:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Bow hull shape (pointed left) -->
    <path d="M8 32 Q8 12 24 12 L56 12 L56 52 L24 52 Q8 52 8 32 Z" fill="#e3f2fd"/>
    <!-- Bulkhead / plate line -->
    <line x1="32" y1="12" x2="32" y2="52" stroke="#1565c0" stroke-width="3"/>
    <!-- Water drop symbol -->
    <path d="M18 28 Q18 32 18 36 Q18 40 22 40 Q26 40 26 36 Q26 32 22 28 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

Hmm let me think differently. Watertight compartment: a bulkhead dividing a section.

Actually simpler: cross-section of hull with a vertical bulkhead, and water drop icon.
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Hull cross-section (V shape) -->
    <path d="M8 20 L32 52 L56 20 L56 14 L8 14 Z" fill="#e3f2fd"/>
    <!-- Vertical bulkhead -->
    <line x1="32" y1="14" x2="32" y2="52" stroke="#1565c0" stroke-width="3"/>
    <!-- Water drop -->
    <path d="M18 24 Q18 30 18 34 Q18 38 22 38 Q26 38 26 34 Q26 30 22 24 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

Actually for watertight/bow_hole - it's about the bow plate, connection check, solid. So maybe show a bow section with a plate.

Let me just do: cross-section of bow with plate + water drop.
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Bow hull cross section (V-shape) -->
    <path d="M6 16 L32 54 L58 16 L58 10 L6 10 Z" fill="#e3f2fd"/>
    <!-- Vertical bow plate -->
    <line x1="32" y1="10" x2="32" y2="54" stroke="#1565c0" stroke-width="3.5"/>
    <!-- Water drop -->
    <path d="M20 22 Q20 28 20 32 Q20 36 24 36 Q28 36 28 32 Q28 28 24 22 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

hydrostatics.svg - water waves / curve:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Water waves -->
    <path d="M6 24 Q12 18 18 24 Q24 30 30 24 Q36 18 42 24 Q48 30 54 24 Q58 20 60 22"/>
    <path d="M6 34 Q12 28 18 34 Q24 40 30 34 Q36 28 42 34 Q48 40 54 34 Q58 30 60 32"/>
    <!-- Hull cross-section (V shape) sitting in water -->
    <path d="M22 40 L32 52 L42 40 L42 16 L22 16 Z" fill="#e3f2fd" stroke-width="2"/>
    <!-- Waterline -->
    <line x1="20" y1="40" x2="44" y2="40" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

Hmm, let me simplify hydrostatics icon - maybe just a water wave with a ship profile:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Ship hull floating in water -->
    <path d="M10 30 L54 30 L54 38 Q54 44 48 44 L18 44 Q10 44 10 34 Z" fill="#e3f2fd"/>
    <!-- Water waves -->
    <path d="M6 44 Q12 40 18 44 Q24 48 30 44 Q36 40 42 44 Q48 48 54 44 Q56 42 58 44" stroke="#42a5f5"/>
    <!-- Load line / draft mark -->
    <line x1="32" y1="38" x2="32" y2="50" stroke="#1565c0" stroke-width="1.5" stroke-dasharray="2 2"/>
  </g>
</svg>

additional_structure.svg - general structure:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Hull outline -->
    <path d="M8 32 Q8 14 22 14 L56 14 L56 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <!-- Internal structure lines (frames/stringers) -->
    <line x1="22" y1="14" x2="22" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="34" y1="14" x2="34" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="46" y1="14" x2="46" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="8" y1="32" x2="56" y2="32" stroke="#42a5f5" stroke-width="1.5"/>
  </g>
</svg>

yacht_tools.svg - main workbench icon (for task_panel.py main window):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- Yacht hull profile -->
    <path d="M6 22 L58 22 L58 38 Q58 46 48 46 L18 46 Q8 46 6 34 Z" fill="#e3f2fd"/>
    <!-- Mast -->
    <line x1="32" y1="22" x2="32" y2="6" stroke="#1565c0" stroke-width="2"/>
    <!-- Sail -->
    <path d="M32 8 Q44 16 32 22 Z" fill="#42a5f5" stroke="#1565c0" stroke-width="1.5"/>
    <!-- Waterline -->
    <line x1="4" y1="38" x2="60" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

Let me also create some UI icons that might be useful:

    save.svg

    plot.svg

    compute.svg

    export.svg

Actually let me not over-deliver. The user asked for icons for the program. I'll focus on the module/panel icons.

Let me finalize the set:

    yacht_tools.svg - main workbench icon (task_panel.py)

    additional_structure.svg - additional structure panel

    hull.svg - Hull tab

    curvature.svg - Curvature tab

    lines_plan.svg - Lines Plan tab

    deck.svg - Deck tab

    transom.svg - Transom tab

    watertight.svg - Watertight tab

    hydrostatics.svg - Hydrostatics panel

And maybe:

    plot.svg - plot button

    compute.svg - compute button

    export.svg - export button

Let me write clean versions and also provide a Python helper to load them into FreeCAD tabs.

Actually, since the user's task panels use tabs (QTabWidget), each tab can have an icon via self.tabs.addTab(widget, icon, title).

In FreeCAD, for tab icons you'd need to add them to Gui icon theme or load from file. There's FreeCADGui.getIcon() or you can directly use QIcon with a file path.

Let me provide:

    The SVG files themselves (as code blocks)

    A helper function to load them

    Show how to use them in the tabs

Let me write the helper:
python

import os
import FreeCADGui as Gui
from PySide import QtGui  # or QtWidgets fallback

ICON_DIR = os.path.join(os.path.dirname(__file__), "icons")

def load_icon(name):
    """Load an SVG icon from the icons folder. Returns QIcon or None."""
    path = os.path.join(ICON_DIR, name)
    if os.path.exists(path):
        return QtGui.QIcon(path)
    return None

And usage:
python

icon = load_icon("deck.svg")
self.tabs.addTab(tab.form, icon, title)  # with icon

Wait, but PySide2 doesn't have QtSvg... Actually QIcon supports SVG files directly via Qt's SVG renderer if qsvg plugin is available. In FreeCAD, this should work.

Let me also note that FreeCAD has an icon theme system. Icons are typically placed in Mod/<Workbench>/icons/ or via Gui.addIcon.

Actually, the simplest approach: use QIcon(path) directly.

Or use FreeCAD's approach - use FreeCADGui.getIcon() which looks up in the theme. But for custom icons, QtGui.QIcon(path) works fine.

Let me provide complete, working SVGs. I'll be careful about the paths.

Let me finalize each SVG:

yacht_tools.svg (main workbench/task panel):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 24 L58 24 L58 40 Q58 48 48 48 L18 48 Q8 48 6 36 Z" fill="#e3f2fd"/>
    <line x1="32" y1="24" x2="32" y2="8" stroke="#1565c0"/>
    <path d="M32 10 Q46 18 32 24 Z" fill="#42a5f5" stroke="#1565c0" stroke-width="1.5"/>
    <line x1="4" y1="40" x2="60" y2="40" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

additional_structure.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L56 14 L56 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="22" y1="14" x2="22" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="34" y1="14" x2="34" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="46" y1="14" x2="46" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="8" y1="32" x2="56" y2="32" stroke="#42a5f5" stroke-width="1.5"/>
  </g>
</svg>

hull.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 22 L56 22 L56 42 Q56 46 52 46 L30 46 Q14 46 8 32 Z" fill="#e3f2fd"/>
    <line x1="6" y1="34" x2="58" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

curvature.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke-linecap="round">
    <path d="M6 42 Q22 14 36 30 Q48 44 58 22" stroke="#1565c0" stroke-width="2.5"/>
    <g stroke="#42a5f5" stroke-width="1.5">
      <line x1="12" y1="34" x2="8" y2="28"/>
      <line x1="20" y1="26" x2="18" y2="18"/>
      <line x1="28" y1="26" x2="27" y2="18"/>
      <line x1="36" y1="32" x2="39" y2="24"/>
      <line x1="44" y1="34" x2="48" y2="26"/>
      <line x1="52" y1="26" x2="58" y2="20"/>
    </g>
  </g>
</svg>

lines_plan.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <!-- Sheer plan -->
    <path d="M6 14 L56 14 L56 20 Q56 22 52 22 L26 22 Q12 22 6 18 Z" fill="#e3f2fd"/>
    <!-- Half-breadth -->
    <path d="M6 34 Q20 38 56 34 L56 40 Q20 44 6 40 Z" fill="#e3f2fd"/>
    <!-- Body plan -->
    <path d="M20 50 Q32 46 44 50 L44 58 Q32 60 20 58 Z" fill="#e3f2fd"/>
  </g>
</svg>

deck.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L54 14 Q58 14 58 18 L58 46 Q58 50 54 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="6" y1="32" x2="60" y2="32" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
  </g>
</svg>

transom.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 18 L54 18 L54 28 Q54 46 40 48 L24 48 Q10 46 10 28 Z" fill="#e3f2fd"/>
    <line x1="10" y1="24" x2="54" y2="24" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="6" y1="38" x2="58" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <rect x="30" y="48" width="4" height="8" fill="#1565c0" stroke="#1565c0"/>
  </g>
</svg>

watertight.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 16 L32 52 L58 16 L58 10 L6 10 Z" fill="#e3f2fd"/>
    <line x1="32" y1="10" x2="32" y2="52" stroke="#1565c0" stroke-width="3.5"/>
    <path d="M20 22 Q20 28 20 32 Q20 36 24 36 Q28 36 28 32 Q28 28 24 22 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

hydrostatics.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 28 L54 28 L54 36 Q54 42 48 42 L18 42 Q10 42 10 32 Z" fill="#e3f2fd"/>
    <path d="M6 44 Q12 40 18 44 Q24 48 30 44 Q36 40 42 44 Q48 48 54 44 Q56 42 58 44" stroke="#42a5f5"/>
    <line x1="32" y1="36" x2="32" y2="50" stroke="#1565c0" stroke-width="1.5" stroke-dasharray="2 2"/>
  </g>
</svg>

Now let me also add some action button icons:

compute.svg (gear/play):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="32" cy="32" r="14" fill="#e3f2fd"/>
    <path d="M27 24 L42 32 L27 40 Z" fill="#1565c0"/>
  </g>
</svg>

plot.svg (chart):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="8" y="10" width="48" height="44" fill="#e3f2fd"/>
    <polyline points="14,42 22,30 30,36 38,22 46,28 54,14" stroke="#42a5f5" stroke-width="2"/>
  </g>
</svg>

export.svg (download/arrow):
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M16 30 L16 50 L48 50 L48 30"/>
    <path d="M32 10 L32 40 M22 30 L32 40 L42 30"/>
  </g>
</svg>

OK, now let me also provide a helper module and usage.

Let me write it up cleanly in German since the user wrote in German.

Actually the user wrote in German ("ich brauche .svg`s als icons für das Programm"). Let me respond in German.

I'll provide:

    The SVG files

    A helper module icons.py (or show how to use)

    Modified task_panel.py and additional_structure_panel.py showing how to use the icons on tabs

Let me structure the answer:

    Brief intro

    The SVG files (as separate code blocks with filenames)

    A helper icons.py

    Show how to modify the panels to use icons

Actually, since there are 8-9 files, let me put them together. I could put them in one response.

For using icons in QTabWidget tabs, the signature is:
python

self.tabs.addTab(widget, icon, label)

or
python

self.tabs.addTab(widget, label)
self.tabs.setTabIcon(index, icon)

In the existing code:
python

self.tabs.addTab(tab.form, title)

becomes:
python

icon = load_icon("deck.svg")
self.tabs.addTab(tab.form, icon, title)

Or if icon is None, use the 2-arg version.

Let me write the helper:
python

import os
from PySide import QtGui  # fallback PySide6

_ICON_CACHE = {}

def icon_path(name):
    return os.path.join(os.path.dirname(__file__), "icons", name)

def load_icon(name):
    if name in _ICON_CACHE:
        return _ICON_CACHE[name]
    path = icon_path(name)
    if not os.path.exists(path):
        return None
    ic = QtGui.QIcon(path)
    if ic.isNull():
        return None
    _ICON_CACHE[name] = ic
    return ic

And in the panel code, modify _add_tab:
python

def _add_tab(self, title, factory, icon_name=None):
    try:
        tab = factory()
        icon = load_icon(icon_name) if icon_name else None
        if icon is not None:
            self.tabs.addTab(tab.form, icon, title)
        else:
            self.tabs.addTab(tab.form, title)
        self.tab_objs.append(tab)
    except Exception:
        ...

OK let me write the full response.

One more consideration: FreeCAD icons are usually 64x64 and go into Mod/Workbench/icons/. For Qt tabs, the displayed size is typically 16-24px. SVGs scale well so 64x64 viewBox is fine.

Also let me note that FreeCAD uses FreeCADGui.PySideUic etc., but for raw QIcon with an SVG file path, Qt's SVG plugin handles it. In FreeCAD, this should work since QtSvg is bundled.

Let me finalize. I'll be thorough but concise.

Actually, let me reconsider the hull.svg shape. A typical yacht side profile:

    Bow (front/left): sharp, curves down and back

    Stern (rear/right): vertical or nearly vertical (transom)

    Deck: horizontal or gently curved

    Bottom: flat-ish midship, curves up at bow, maybe slight rocker

The path I have:
text

M8 22 L56 22 L56 42 Q56 46 52 46 L30 46 Q14 46 8 32 Z

    (8,22) to (56,22): deck, top edge

    (56,22) to (56,42): stern, vertical down

    (56,42) Q(56,46)(52,46): stern bottom corner rounding

    (52,46) to (30,46): bottom flat

    (30,46) Q(14,46)(8,32): bottom curving up toward bow

    (8,32) to (8,22): bow, closing

This looks reasonable. The bow is at left. Length 48, height from y=22 to y=46 = 24. Ratio 2:1. Good.

Actually let me double-check the curve: from (30,46) to (8,32), with control (14,46). That should give a nice concave bow curve. But the bow itself goes from (8,32) up to (8,22) - that's vertical. Hmm, for a yacht the bow should be more raked.

Let me try:
text

M10 22 L58 22 L58 40 Q58 46 52 46 L32 46 Q14 46 10 34 Z

    (10,22): bow top

    (58,22): stern top

    (58,40): stern down

    Q(58,46)(52,46): stern bottom corner

    L(32,46): bottom to mid

    Q(14,46)(10,34): bottom curve up to bow

    close to (10,22): bow

Still vertical bow at (10,34)->(10,22). To make raked bow, add a point like (6,22):
text

M6 22 L58 22 L58 40 Q58 46 52 46 L30 46 Q12 46 6 30 Z

    (6,22): bow top, slightly left

    (58,22): stern top

    (58,40): stern

    (52,46): stern bottom

    (30,46): bottom

    Q(12,46)(6,30): curve up to bow bottom

    close to (6,22): bow raked slightly

Hmm, that just rakes forward. For a typical yacht the bow leans back slightly (raked). Actually the rake goes: bow top is further forward (left) than bow bottom. So:

    Bow top: (6, 22) - furthest left

    Bow bottom: (10, 34) - slightly right of top

Let me try:
text

M6 22 L58 22 L58 40 Q58 46 52 46 L32 46 Q14 46 10 34 L10 24 Z

    (6,22) to (58,22): deck

    (58,22) to (58,40): stern

    (58,40) Q(58,46)(52,46): stern round

    (52,46) to (32,46): bottom

    (32,46) Q(14,46)(10,34): bow curve

    (10,34) to (10,24): bow stem (nearly vertical)

    (10,24) to (6,22): small angle to top

Hmm, that gives a small step. Let me just do:
text

M6 22 L58 22 L58 42 Q58 46 54 46 L30 46 Q14 46 8 34 Z

    (6,22): bow top, furthest left

    (58,22): stern top

    (58,42): stern down

    (54,46): stern bottom corner

    (30,46): bottom

    Q(14,46)(8,34): bottom curve to bow

    close (8,34)->(6,22): short bow stem

The bow is at (6,22) top and (8,34) bottom - so slightly raked backward (top further left/forward than bottom). That's slightly unusual - usually top is more aft.

You know what, this is fine. Let me just deliver the SVGs. The user can tweak.

Let me finalize with simpler shapes:

hull.svg:
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 22 L58 22 L58 42 Q58 46 54 46 L30 46 Q14 46 8 34 Z" fill="#e3f2fd"/>
    <line x1="4" y1="34" x2="60" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

OK, let me just write it all out. I'll be complete.

Let me also add a README for the icons folder structure.

Final plan:

    Explain the approach

    Show the SVG files (each in a code block)

    Show the icons.py helper

    Show modifications to task_panel.py and additional_structure_panel.py

Let me write it.

Actually let me reconsider - maybe the user wants one single response with everything. Let me provide:

    All SVG files in code blocks

    Helper code

    Panel modifications

And I should be careful: the SVGs I write should be valid. Let me verify syntax carefully.

XML validation points:

    All tags closed

    Attributes quoted

    Proper nesting

    xmlns declaration

Let me write final versions:

icons/yacht_tools.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 24 L58 24 L58 40 Q58 48 48 48 L18 48 Q8 48 6 36 Z" fill="#e3f2fd"/>
    <line x1="32" y1="24" x2="32" y2="8"/>
    <path d="M32 10 Q46 18 32 24 Z" fill="#42a5f5" stroke-width="1.5"/>
    <line x1="4" y1="40" x2="60" y2="40" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

icons/additional_structure.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L56 14 L56 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="22" y1="14" x2="22" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="34" y1="14" x2="34" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="46" y1="14" x2="46" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="8" y1="32" x2="56" y2="32" stroke="#42a5f5" stroke-width="1.5"/>
  </g>
</svg>

icons/hull.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 22 L58 22 L58 42 Q58 46 54 46 L30 46 Q14 46 8 34 Z" fill="#e3f2fd"/>
    <line x1="4" y1="34" x2="60" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

icons/curvature.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke-linecap="round">
    <path d="M6 42 Q22 14 36 30 Q48 44 58 22" stroke="#1565c0" stroke-width="2.5"/>
    <g stroke="#42a5f5" stroke-width="1.5">
      <line x1="12" y1="34" x2="8" y2="28"/>
      <line x1="20" y1="26" x2="18" y2="18"/>
      <line x1="28" y1="26" x2="27" y2="18"/>
      <line x1="36" y1="32" x2="39" y2="24"/>
      <line x1="44" y1="34" x2="48" y2="26"/>
      <line x1="52" y1="26" x2="58" y2="20"/>
    </g>
  </g>
</svg>

icons/lines_plan.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 14 L56 14 L56 20 Q56 22 52 22 L26 22 Q12 22 6 18 Z" fill="#e3f2fd"/>
    <path d="M6 34 Q20 38 56 34 L56 40 Q20 44 6 40 Z" fill="#e3f2fd"/>
    <path d="M20 50 Q32 46 44 50 L44 58 Q32 60 20 58 Z" fill="#e3f2fd"/>
  </g>
</svg>

icons/deck.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L54 14 Q58 14 58 18 L58 46 Q58 50 54 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="6" y1="32" x2="60" y2="32" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
  </g>
</svg>

icons/transom.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 18 L54 18 L54 28 Q54 46 40 48 L24 48 Q10 46 10 28 Z" fill="#e3f2fd"/>
    <line x1="10" y1="24" x2="54" y2="24" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="6" y1="38" x2="58" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <rect x="30" y="48" width="4" height="8" fill="#1565c0"/>
  </g>
</svg>

icons/watertight.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 16 L32 52 L58 16 L58 10 L6 10 Z" fill="#e3f2fd"/>
    <line x1="32" y1="10" x2="32" y2="52" stroke="#1565c0" stroke-width="3.5"/>
    <path d="M20 22 Q20 28 20 32 Q20 36 24 36 Q28 36 28 32 Q28 28 24 22 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

icons/hydrostatics.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 28 L54 28 L54 36 Q54 42 48 42 L18 42 Q10 42 10 32 Z" fill="#e3f2fd"/>
    <path d="M6 44 Q12 40 18 44 Q24 48 30 44 Q36 40 42 44 Q48 48 54 44 Q56 42 58 44" stroke="#42a5f5"/>
    <line x1="32" y1="36" x2="32" y2="50" stroke="#1565c0" stroke-width="1.5" stroke-dasharray="2 2"/>
  </g>
</svg>

icons/compute.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="32" cy="32" r="14" fill="#e3f2fd"/>
    <path d="M27 24 L42 32 L27 40 Z" fill="#1565c0"/>
  </g>
</svg>

icons/plot.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="8" y="10" width="48" height="44" fill="#e3f2fd"/>
    <polyline points="14,42 22,30 30,36 38,22 46,28 54,14" stroke="#42a5f5"/>
  </g>
</svg>

icons/export.svg
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M16 30 L16 50 L48 50 L48 30"/>
    <path d="M32 10 L32 40 M22 30 L32 40 L42 30"/>
  </g>
</svg>

OK now the helper module.

Actually, let me reconsider one thing. In FreeCAD, when you do QIcon(path), it needs the Qt SVG plugin to be available. In FreeCAD this is usually the case since QtSvg is bundled. Should be fine.

Let me also mention: the icons should be placed in a subfolder icons/ next to the modules.

Let me finalize the helper:
python

"""icons.py - SVG icon loader for the ShipDesign workbench."""
import os
try:
    from PySide6 import QtGui
except ImportError:
    from PySide2 import QtGui

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_CACHE = {}

def load_icon(name):
    """Load an SVG icon from the icons/ subfolder. Returns QIcon or None."""
    if name in _CACHE:
        return _CACHE[name]
    path = os.path.join(_ICON_DIR, name)
    if not os.path.exists(path):
        return None
    ic = QtGui.QIcon(path)
    if ic.isNull():
        return None
    _CACHE[name] = ic
    return ic

Now modifying task_panel.py. The _add_tab method should accept an icon name:
python

def _add_tab(self, title, factory, icon_name=None):
    try:
        tab = factory()
        icon = load_icon(icon_name) if icon_name else None
        if icon is not None:
            self.tabs.addTab(tab.form, icon, title)
        else:
            self.tabs.addTab(tab.form, title)
        return tab
    except Exception:
        tb = traceback.format_exc()
        App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
        self.tabs.addTab(_error_widget(tb), title)
        return None

And calls:
python

self.hull_tab = self._add_tab("Hull", lambda: hull_mod.HullPanel(hull_mod.ensure_hull(doc)), "hull.svg")
self.curv_tab = self._add_tab("Curvature", lambda: curv_mod.CurvaturePanel(doc), "curvature.svg")
self.lin_tab = self._add_tab("Lines Plan", lambda: lin_mod.LinesPlanPanel(), "lines_plan.svg")

Similarly for additional_structure_panel.py:
python

self._add_tab("Deck", lambda: deck_mod.DeckPanel(doc), "deck.svg")
self._add_tab("Transom", lambda: transom_mod.TransomPanel(doc), "transom.svg")
self._add_tab("Watertight", lambda: bow_hole_mod.BowHolePanel(doc), "watertight.svg")

And for hydrostatics.py (which uses its own panel):

    Could set the icon on the dialog, but that's tricky in FreeCAD TaskPanel API. Buttons could get icons:

python

self.b_extract.setIcon(load_icon("compute.svg"))

Actually, let me also note the hydrostatics panel could show an icon on the panel itself if it were a tab.

Also, the AdditionalStructurePanel doesn't have a getTitle() method. Wait, actually FreeCAD calls getTitle() but I see CombinedPanel doesn't define it either. Hmm, let me check. In the code the CombinedPanel doesn't define getTitle(). But FreeCAD task panels are shown via Gui.Control.showDialog(panel). The dialog title is set via form.setWindowTitle(...). That's what both do. So no getTitle needed.

Actually, HydrostaticsTaskPanel has getTitle() defined but the others use setWindowTitle. Both work.

OK, let me finalize.

Actually one more thing - I should check if FreeCAD's task panel tab icons work. In FreeCAD TaskPanel, the widget shown is the form returned. The tabs are inside that form. So self.tabs.addTab(widget, icon, title) is standard Qt - it should work fine.

Let me write it all out now.

For the response language, since the user wrote in German, I'll respond in German but keep code/comments in English (consistent with existing code style).

Let me also add a note about how to test the icons - they can be opened in a browser or Inkscape to preview.

I'll also include a brief directory structure diagram.

One more: should I combine the SVG files into one block or separate? Separate is clearer with filenames.

Let me write the final response.
SVG-Icons für die ShipDesign-Workbench

Hier ist ein komplettes Icon-Set, passend zu den Tabs und Panels deines Workbenches. Die Icons sind 64×64, stroke-basiert, maritime Farben (#1565c0 blau, #42a5f5 hellblau, #e3f2fd Füllung) — passend zum bisherigen Stil.
📁 Empfohlene Ordnerstruktur
text

ShipDesign/
├── icons/
│   ├── yacht_tools.svg          # Haupt-Panel (task_panel.py)
│   ├── additional_structure.svg # Additional Structure Panel
│   ├── hull.svg
│   ├── curvature.svg
│   ├── lines_plan.svg
│   ├── deck.svg
│   ├── transom.svg
│   ├── watertight.svg
│   ├── hydrostatics.svg
│   ├── compute.svg              # Button-Icons
│   ├── plot.svg
│   └── export.svg
├── icons.py                     # Helper (siehe unten)
├── task_panel.py
├── additional_structure_panel.py
├── hydrostatics.py
└── ...

🎨 Die SVG-Dateien
icons/yacht_tools.svg — Haupt-Workbench-Icon
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 24 L58 24 L58 40 Q58 48 48 48 L18 48 Q8 48 6 36 Z" fill="#e3f2fd"/>
    <line x1="32" y1="24" x2="32" y2="8"/>
    <path d="M32 10 Q46 18 32 24 Z" fill="#42a5f5" stroke-width="1.5"/>
    <line x1="4" y1="40" x2="60" y2="40" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

icons/additional_structure.svg — Zusatzstruktur-Panel
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L56 14 L56 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="22" y1="14" x2="22" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="34" y1="14" x2="34" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="46" y1="14" x2="46" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="8" y1="32" x2="56" y2="32" stroke="#42a5f5" stroke-width="1.5"/>
  </g>
</svg>

icons/hull.svg — Rumpf-Tab
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 22 L58 22 L58 42 Q58 46 54 46 L30 46 Q14 46 8 34 Z" fill="#e3f2fd"/>
    <line x1="4" y1="34" x2="60" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>

icons/curvature.svg — Krümmungs-Check
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke-linecap="round">
    <path d="M6 42 Q22 14 36 30 Q48 44 58 22" stroke="#1565c0" stroke-width="2.5"/>
    <g stroke="#42a5f5" stroke-width="1.5">
      <line x1="12" y1="34" x2="8"  y2="28"/>
      <line x1="20" y1="26" x2="18" y2="18"/>
      <line x1="28" y1="26" x2="27" y2="18"/>
      <line x1="36" y1="32" x2="39" y2="24"/>
      <line x1="44" y1="34" x2="48" y2="26"/>
      <line x1="52" y1="26" x2="58" y2="20"/>
    </g>
  </g>
</svg>

icons/lines_plan.svg — Linienplan
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 14 L56 14 L56 20 Q56 22 52 22 L26 22 Q12 22 6 18 Z" fill="#e3f2fd"/>
    <path d="M6 34 Q20 38 56 34 L56 40 Q20 44 6 40 Z" fill="#e3f2fd"/>
    <path d="M20 50 Q32 46 44 50 L44 58 Q32 60 20 58 Z" fill="#e3f2fd"/>
  </g>
</svg>

icons/deck.svg — Deck-Tab
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L54 14 Q58 14 58 18 L58 46 Q58 50 54 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="6" y1="32" x2="60" y2="32" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
  </g>
</svg>

icons/transom.svg — Spiegel-Tab
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 18 L54 18 L54 28 Q54 46 40 48 L24 48 Q10 46 10 28 Z" fill="#e3f2fd"/>
    <line x1="10" y1="24" x2="54" y2="24" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="6"  y1="38" x2="58" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <rect x="30" y="48" width="4" height="8" fill="#1565c0"/>
  </g>
</svg>

icons/watertight.svg — Watertight / Bow-Hole
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 16 L32 52 L58 16 L58 10 L6 10 Z" fill="#e3f2fd"/>
    <line x1="32" y1="10" x2="32" y2="52" stroke="#1565c0" stroke-width="3.5"/>
    <path d="M20 22 Q20 28 20 32 Q20 36 24 36 Q28 36 28 32 Q28 28 24 22 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>

icons/hydrostatics.svg — Hydrostatik-Panel
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 28 L54 28 L54 36 Q54 42 48 42 L18 42 Q10 42 10 32 Z" fill="#e3f2fd"/>
    <path d="M6 44 Q12 40 18 44 Q24 48 30 44 Q36 40 42 44 Q48 48 54 44 Q56 42 58 44" stroke="#42a5f5"/>
    <line x1="32" y1="36" x2="32" y2="50" stroke="#1565c0" stroke-width="1.5" stroke-dasharray="2 2"/>
  </g>
</svg>

Button-Icons

icons/compute.svg — Rechnen / Ausführen
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="32" cy="32" r="14" fill="#e3f2fd"/>
    <path d="M27 24 L42 32 L27 40 Z" fill="#1565c0"/>
  </g>
</svg>

icons/plot.svg — Plot / Diagramm
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="8" y="10" width="48" height="44" fill="#e3f2fd"/>
    <polyline points="14,42 22,30 30,36 38,22 46,28 54,14" stroke="#42a5f5"/>
  </g>
</svg>

icons/export.svg — Exportieren (xlsx)
xml

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M16 30 L16 50 L48 50 L48 30"/>
    <path d="M32 10 L32 40 M22 30 L32 40 L42 30"/>
  </g>
</svg>

🐍 icons.py — Helper-Modul

Neue Datei neben task_panel.py anlegen:
python

"""icons.py - SVG-Icon-Loader für die ShipDesign-Workbench."""
import os
try:
    from PySide6 import QtGui
except ImportError:
    from PySide2 import QtGui

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_CACHE = {}


def load_icon(name):
    """SVG-Icon aus dem icons/-Unterordner laden. Gibt QIcon oder None zurück."""
    if name in _CACHE:
        return _CACHE[name]
    path = os.path.join(_ICON_DIR, name)
    if not os.path.exists(path):
        return None
    ic = QtGui.QIcon(path)
    if ic.isNull():
        return None
    _CACHE[name] = ic
    return ic

✏️ Anpassungen an task_panel.py

Import ergänzen und _add_tab um icon_name erweitern:
python

import icons   # <- NEU

# ... in CombinedPanel.__init__:
self.hull_tab = self._add_tab(
    "Hull", lambda: hull_mod.HullPanel(hull_mod.ensure_hull(doc)), "hull.svg")
self.curv_tab = self._add_tab(
    "Curvature", lambda: curv_mod.CurvaturePanel(doc), "curvature.svg")
self.lin_tab = self._add_tab(
    "Lines Plan", lambda: lin_mod.LinesPlanPanel(), "lines_plan.svg")

python

def _add_tab(self, title, factory, icon_name=None):
    try:
        tab = factory()
        icon = icons.load_icon(icon_name) if icon_name else None
        if icon is not None:
            self.tabs.addTab(tab.form, icon, title)
        else:
            self.tabs.addTab(tab.form, title)
        return tab
    except Exception:
        tb = traceback.format_exc()
        App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
        self.tabs.addTab(_error_widget(tb), title)
        return None

import icons 

from additional_structure import deck as deck_mod
from additional_structure import transom as transom_mod
from additional_structure import bow_hole as bow_hole_mod

# While developing: reload the structure modules every time the panel is opened
DEV_RELOAD = True

_ACTIVE = None      # the currently open AdditionalStructurePanel (if any)


def _error_widget(tb):
    w = QtWidgets.QPlainTextEdit()
    w.setReadOnly(True)
    w.setPlainText("This tab could not be created:\n\n" + tb)
    return w


class AdditionalStructurePanel:
    def __init__(self):
        self._closed = False
        doc = App.ActiveDocument

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Additional Structure")
        self.form.resize(560, 520)
        lay = QtWidgets.QVBoxLayout(self.form)

        self.tabs = QtWidgets.QTabWidget()
        lay.addWidget(self.tabs)

        self.tab_objs = []
        self._add_tab("Deck",       lambda: deck_mod.DeckPanel(doc),       "deck.svg")
        self._add_tab("Transom",    lambda: transom_mod.TransomPanel(doc), "transom.svg")
        self._add_tab("Watertight", lambda: bow_hole_mod.BowHolePanel(doc), "watertight.svg")

    def _add_tab(self, title, factory, icon_name=None):
        try:
            tab = factory()
            icon = icons.load_icon(icon_name) if icon_name else None
            if icon is not None:
                self.tabs.addTab(tab.form, icon, title)
            else:
                self.tabs.addTab(tab.form, title)
            self.tab_objs.append(tab)
        except Exception:
            tb = traceback.format_exc()
            App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
            self.tabs.addTab(_error_widget(tb), title)

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Close

    def cleanup(self):
        """Release everything the tabs hold. Safe to call twice."""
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
    other = sys.modules.get("task_panel")           # only one task dialog can be open at a time
    if other is not None and getattr(other, "_ACTIVE", None) is not None:
        try:
            other._ACTIVE.cleanup()
            other._ACTIVE = None
        except Exception:
            pass
    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    except Exception:
        pass
    if DEV_RELOAD:
        try:
            importlib.reload(deck_mod)
            importlib.reload(transom_mod)
            importlib.reload(bow_hole_mod)
        except Exception:
            App.Console.PrintError("Reloading deck.py failed:\n" + traceback.format_exc() + "\n")
    _ACTIVE = AdditionalStructurePanel()
    Gui.Control.showDialog(_ACTIVE)
