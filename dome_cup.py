bl_info = {
    "name": "圆顶杯",
    "author": "Codex",
    "version": (1, 0),
    "blender": (2, 80, 0),
    "location": "View3D > Add > Mesh > 圆顶杯",
    "description": "添加圆顶杯网格（上半半球 + 下半无顶无底圆柱），全连接无重合顶点，自动平滑着色",
    "warning": "",
    "doc_url": "",
    "category": "Add Mesh",
}

import bpy
import math
from bpy.types import Operator
from bpy_extras.object_utils import AddObjectHelper
from bpy.props import FloatProperty, IntProperty


def create_dome_cup(segments, rings, radius, height):
    """Build a dome-cup mesh: hemisphere above, open cylinder below.
    All vertices are shared at the equator — zero duplicates.
    """
    mesh = bpy.data.meshes.new("圆顶杯")

    verts = []
    faces = []

    # Top pole
    verts.append((0.0, 0.0, radius))  # index 0

    # Hemisphere rings (1 … rings)
    for r in range(1, rings + 1):
        theta = (r / rings) * (math.pi / 2.0)        # 0 at pole, π/2 at equator
        z = radius * math.cos(theta)
        r_xy = radius * math.sin(theta)
        for s in range(segments):
            phi = (s / segments) * 2.0 * math.pi
            verts.append((
                r_xy * math.cos(phi),
                r_xy * math.sin(phi),
                z,
            ))

    # Start of cylinder vertices (after pole + hemisphere rings)
    cyl_base = 1 + rings * segments

    # Cylinder rings (1 … rings, no caps)
    for c in range(1, rings + 1):
        z = -(c / rings) * height
        for s in range(segments):
            phi = (s / segments) * 2.0 * math.pi
            verts.append((
                radius * math.cos(phi),
                radius * math.sin(phi),
                z,
            ))

    # Faces

    # Hemisphere: pole → ring 1 (triangles)
    for s in range(segments):
        a = 0
        b = 1 + s
        c = 1 + (s + 1) % segments
        faces.append((a, b, c))

    # Hemisphere: between rings (quads)
    # Fixed winding: (upper_s, lower_s, lower_{s+1}, upper_{s+1})
    for r in range(1, rings):
        row0 = 1 + (r - 1) * segments
        row1 = 1 + r * segments
        for s in range(segments):
            faces.append((
                row0 + s,
                row1 + s,
                row1 + (s + 1) % segments,
                row0 + (s + 1) % segments,
            ))

    # Equator → cylinder ring 1 (quads)
    equator = 1 + (rings - 1) * segments
    for s in range(segments):
        faces.append((
            equator + s,
            cyl_base + s,
            cyl_base + (s + 1) % segments,
            equator + (s + 1) % segments,
        ))

    # Cylinder: between rings (quads)
    for c in range(1, rings):
        row0 = cyl_base + (c - 1) * segments
        row1 = cyl_base + c * segments
        for s in range(segments):
            faces.append((
                row0 + s,
                row1 + s,
                row1 + (s + 1) % segments,
                row0 + (s + 1) % segments,
            ))

    mesh.from_pydata(verts, [], faces)
    mesh.update()

    return mesh


class MESH_OT_add_dome_cup(Operator, AddObjectHelper):
    bl_idname = "mesh.add_dome_cup"
    bl_label = "圆顶杯"
    bl_description = "创建圆顶杯网格：上半半球 + 下半无顶无底圆柱，自动平滑着色"
    bl_options = {'REGISTER', 'UNDO'}

    radius: FloatProperty(
        name="球半径",
        description="半球半径",
        default=1.0,
        min=0.001,
        max=100.0,
        unit='LENGTH',
    )

    height: FloatProperty(
        name="圆柱高",
        description="圆柱高度",
        default=2.0,
        min=0.001,
        max=100.0,
        unit='LENGTH',
    )

    segments: IntProperty(
        name="分段",
        description="环绕分段数（经线数）",
        default=64,
        min=3,
        max=1024,
    )

    rings: IntProperty(
        name="环",
        description="半球环数 / 圆柱高度分段数",
        default=64,
        min=1,
        max=1024,
    )

    def execute(self, context):
        mesh = create_dome_cup(
            segments=self.segments,
            rings=self.rings,
            radius=self.radius,
            height=self.height,
        )

        obj = bpy.data.objects.new("圆顶杯", mesh)
        context.collection.objects.link(obj)

        # Activate and select
        context.view_layer.objects.active = obj
        obj.select_set(True)

        # Smooth shading
        for f in mesh.polygons:
            f.use_smooth = True

        mesh.update()
        mesh.validate()

        return {'FINISHED'}


# Menu registration

def menu_func(self, context):
    self.layout.operator(MESH_OT_add_dome_cup.bl_idname, icon='MESH_UVSPHERE')


def register():
    bpy.utils.register_class(MESH_OT_add_dome_cup)
    bpy.types.VIEW3D_MT_mesh_add.append(menu_func)


def unregister():
    bpy.types.VIEW3D_MT_mesh_add.remove(menu_func)
    bpy.utils.unregister_class(MESH_OT_add_dome_cup)


if __name__ == "__main__":
    register()
