#!/usr/bin/env python3
"""make_icons.py - erzeugt alle SVG-Icons und packt sie in shipdesign_icons.zip."""
import os
import zipfile

ICONS = {
"yacht_tools.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 24 L58 24 L58 40 Q58 48 48 48 L18 48 Q8 48 6 36 Z" fill="#e3f2fd"/>
    <line x1="32" y1="24" x2="32" y2="8"/>
    <path d="M32 10 Q46 18 32 24 Z" fill="#42a5f5" stroke-width="1.5"/>
    <line x1="4" y1="40" x2="60" y2="40" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>
''',

"additional_structure.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L56 14 L56 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="22" y1="14" x2="22" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="34" y1="14" x2="34" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="46" y1="14" x2="46" y2="50" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="8" y1="32" x2="56" y2="32" stroke="#42a5f5" stroke-width="1.5"/>
  </g>
</svg>
''',

"hull.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 22 L58 22 L58 42 Q58 46 54 46 L30 46 Q14 46 8 34 Z" fill="#e3f2fd"/>
    <line x1="4" y1="34" x2="60" y2="34" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
  </g>
</svg>
''',

"curvature.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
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
''',

"lines_plan.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 14 L56 14 L56 20 Q56 22 52 22 L26 22 Q12 22 6 18 Z" fill="#e3f2fd"/>
    <path d="M6 34 Q20 38 56 34 L56 40 Q20 44 6 40 Z" fill="#e3f2fd"/>
    <path d="M20 50 Q32 46 44 50 L44 58 Q32 60 20 58 Z" fill="#e3f2fd"/>
  </g>
</svg>
''',

"deck.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 32 Q8 14 22 14 L54 14 Q58 14 58 18 L58 46 Q58 50 54 50 L22 50 Q8 50 8 32 Z" fill="#e3f2fd"/>
    <line x1="6" y1="32" x2="60" y2="32" stroke="#42a5f5" stroke-width="1" stroke-dasharray="2 2"/>
  </g>
</svg>
''',

"transom.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 18 L54 18 L54 28 Q54 46 40 48 L24 48 Q10 46 10 28 Z" fill="#e3f2fd"/>
    <line x1="10" y1="24" x2="54" y2="24" stroke="#42a5f5" stroke-width="1.5"/>
    <line x1="6"  y1="38" x2="58" y2="38" stroke="#42a5f5" stroke-width="1.5" stroke-dasharray="3 3"/>
    <rect x="30" y="48" width="4" height="8" fill="#1565c0"/>
  </g>
</svg>
''',

"watertight.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6 16 L32 52 L58 16 L58 10 L6 10 Z" fill="#e3f2fd"/>
    <line x1="32" y1="10" x2="32" y2="52" stroke="#1565c0" stroke-width="3.5"/>
    <path d="M20 22 Q20 28 20 32 Q20 36 24 36 Q28 36 28 32 Q28 28 24 22 Z" fill="#42a5f5" stroke="none"/>
  </g>
</svg>
''',

"hydrostatics.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10 28 L54 28 L54 36 Q54 42 48 42 L18 42 Q10 42 10 32 Z" fill="#e3f2fd"/>
    <path d="M6 44 Q12 40 18 44 Q24 48 30 44 Q36 40 42 44 Q48 48 54 44 Q56 42 58 44" stroke="#42a5f5"/>
    <line x1="32" y1="36" x2="32" y2="50" stroke="#1565c0" stroke-width="1.5" stroke-dasharray="2 2"/>
  </g>
</svg>
''',

"compute.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="32" cy="32" r="14" fill="#e3f2fd"/>
    <path d="M27 24 L42 32 L27 40 Z" fill="#1565c0"/>
  </g>
</svg>
''',

"plot.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="8" y="10" width="48" height="44" fill="#e3f2fd"/>
    <polyline points="14,42 22,30 30,36 38,22 46,28 54,14" stroke="#42a5f5"/>
  </g>
</svg>
''',

"export.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <g fill="none" stroke="#1565c0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M16 30 L16 50 L48 50 L48 30"/>
    <path d="M32 10 L32 40 M22 30 L32 40 L42 30"/>
  </g>
</svg>
''',
}

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    icons_dir = os.path.join(here, "icons")
    os.makedirs(icons_dir, exist_ok=True)

    # 1) Einzeldateien schreiben
    for name, svg in ICONS.items():
        path = os.path.join(icons_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"  geschrieben: {path}  ({len(svg)} Bytes)")

    # 2) ZIP erzeugen (Icons liegen im ZIP direkt unter ihrem Namen)
    zip_path = os.path.join(here, "shipdesign_icons.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, svg in ICONS.items():
            z.writestr(name, svg)          # <- Dateiname im ZIP = exakter Icon-Name
        z.writestr("icons.py", '''"""icons.py - SVG-Icon-Loader für die ShipDesign-Workbench."""
import os
try:
    from PySide6 import QtGui
except ImportError:
    from PySide2 import QtGui

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_CACHE = {}

def load_icon(name):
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
''')

    print(f"\nZIP erzeugt: {zip_path}")
    print(f"Enthält: {len(ICONS)} SVGs + icons.py")

if __name__ == "__main__":
    main()
