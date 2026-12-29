# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

# Achtung: In Methoden NUR funktionslokale Imports + lokale Variablen
# verwenden. FreeCAD fuehrt InitGui.py ggf. per exec() mit getrennten
# globals/locals-Dicts aus -> Modul-Globals sind fuer Methoden unsichtbar.

import os, sys as _dbg_sys; _dbg_sys.stderr.write("[ShipDesign] InitGui.py EXECUTED\n"); _dbg_sys.stderr.flush()
import os
import FreeCAD
import FreeCADGui


class ShipDesignPanelCommand:
    def IsActive(self):
        return True

    def Activated(self):
        import FreeCAD, traceback
        try:
            from task_panel import open_panel
            open_panel()
        except Exception as e:
            FreeCAD.Console.PrintError(
                "ShipDesign: {}\n{}\n".format(e, traceback.format_exc())
            )

    def GetResources(self):
        import os, sys
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""
        icon = os.path.join(d, "resources", "icons", "shipdesign.svg") if d else ""
        return {
            'Pixmap': icon if icon and os.path.isfile(icon) else '',
            'MenuText': 'ShipDesign Panel',
            'ToolTip': 'Hull editor, curvature control, lines plan',
        }


class AdditionalStructurePanelCommand:
    def IsActive(self):
        return True

    def Activated(self):
        import FreeCAD, traceback
        try:
            from additional_structure_panel import open_panel
            open_panel()
        except Exception as e:
            FreeCAD.Console.PrintError(
                "ShipDesign: {}\n{}\n".format(e, traceback.format_exc())
            )

    def GetResources(self):
        import os, sys
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""
        icon = os.path.join(d, "resources", "icons", "additional_structure.svg") if d else ""
        return {
            'Pixmap': icon if icon and os.path.isfile(icon) else '',
            'MenuText': 'Additional Structure',
            'ToolTip': 'Deck, Transom (Platte), Watertight',
        }


class AddonPanelCommand:
    def IsActive(self):
        return True

    def Activated(self):
        import FreeCAD, traceback
        try:
            from additional_structure.addons_panel import open_panel
            open_panel()
        except Exception as e:
            FreeCAD.Console.PrintError(
                "ShipDesign: {}\n{}\n".format(e, traceback.format_exc())
            )

    def GetResources(self):
        import os, sys
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""
        icon = os.path.join(d, "resources", "icons", "additional_structure.svg") if d else ""
        return {
            'Pixmap': icon if icon and os.path.isfile(icon) else '',
            'MenuText': 'Ship Add-ons (Transom ausformen, Ruder, Kiel)',
            'ToolTip': 'Transom ausformen, Ruder (NACA), Kiel mit Hydrostatik',
        }


class HydrostaticsPanelCommand:
    def IsActive(self):
        return True

    def Activated(self):
        import FreeCAD, traceback
        try:
            from hydrostatics import start_hydrostatics_panel
            start_hydrostatics_panel()
        except Exception as e:
            FreeCAD.Console.PrintError(
                "ShipDesign Hydrostatics: {}\n{}\n".format(
                    e, traceback.format_exc())
            )

    def GetResources(self):
        import os, sys
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""
        icon = os.path.join(d, "resources", "icons", "hydrostatics.svg") if d else ""
        return {
            'Pixmap': icon if icon and os.path.isfile(icon) else '',
            'MenuText': 'Hydrostatics & Pantokarenen',
            'ToolTip': ('Hydrostatic curves, KN pantokarenen, '
                        'GZ curve from the watertight ship solid'),
        }


class ReDesignCommand:
    def IsActive(self):
        return True

    def Activated(self):
        import FreeCAD, traceback
        try:
            from frames_to_rep_gui import show_dialog
            show_dialog()
        except Exception as e:
            FreeCAD.Console.PrintError(
                "ShipDesign Re-design: {}\n{}\n".format(
                    e, traceback.format_exc())
            )

    def GetResources(self):
        import os, sys
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""
        icon = os.path.join(d, "resources", "icons", "redesign.svg") if d else ""
        return {
            'Pixmap': icon if icon and os.path.isfile(icon) else '',
            'MenuText': 'Re-design',
            'ToolTip': 'Convert frames and stems from DXF/CSV into a REP file',
        }


FreeCADGui.addCommand('ShipDesign_OpenPanel', ShipDesignPanelCommand())
FreeCADGui.addCommand('ShipDesign_OpenAdditionalStructure', AdditionalStructurePanelCommand())
FreeCADGui.addCommand('ShipDesign_OpenAddonPanel', AddonPanelCommand())
FreeCADGui.addCommand('ShipDesign_OpenHydrostatics', HydrostaticsPanelCommand())
FreeCADGui.addCommand('ShipDesign_ReDesign', ReDesignCommand())


class ShipDesignWorkbench(FreeCADGui.Workbench):
    MenuText = "ShipDesign"
    ToolTip  = "Ship design tools"

    def __init__(self):
        import os, sys, FreeCADGui
        super().__init__()

        # Verzeichnis robust ermitteln
        try:
            d = os.path.dirname(os.path.abspath(
                sys._getframe(0).f_code.co_filename))
            if not os.path.isdir(d):
                d = ""
        except Exception:
            d = ""

        lang  = os.path.join(d, "resources", "translations") if d else ""
        icons = os.path.join(d, "resources", "icons")        if d else ""

        if lang and os.path.isdir(lang):
            FreeCADGui.addLanguagePath(lang)
            FreeCADGui.updateLocale()
        if icons and os.path.isdir(icons):
            FreeCADGui.addIconPath(icons)

        icon_path = os.path.join(icons, "shipdesign.svg") if icons else ""
        if icon_path and os.path.isfile(icon_path):
            self.__class__.Icon = icon_path

    def Initialize(self):
        import FreeCAD
        tools = [
            "ShipDesign_OpenPanel",
            "ShipDesign_OpenAdditionalStructure",
            "ShipDesign_OpenAddonPanel",
            "ShipDesign_OpenHydrostatics",
            "ShipDesign_ReDesign",
        ]
        self.appendToolbar("ShipDesign", tools)
        self.appendMenu("ShipDesign", tools)
        FreeCAD.Console.PrintLog("ShipDesign Workbench loaded.\n")

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ShipDesignWorkbench())
