bl_info = {
    "name": "Auto Align Edge Loops",
    "author": "GZYV,Deepseek",
    "version": (1, 6, 1),
    "blender": (3, 0, 0),
    "location": "View3D > Edit Mode > Sidebar > Edge Loop",
    "description": "Automatically align two edge loops with falloff for smooth transitions. Select two edge loops, click 'Align Edge Loops'.",
    "doc_url": "",
    "category": "Mesh",
}

from . import core
from . import ui
from . import dome_cup

modules = [core, ui, dome_cup]

def register():
    for mod in modules:
        mod.register()

def unregister():
    for mod in reversed(modules):
        mod.unregister()

if __name__ == "__main__":
    register()
