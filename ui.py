import bpy
from .core import FALLOFF_ITEMS


class AutoAlignLoopsProps(bpy.types.PropertyGroup):
    # Falloff (position)
    falloff_type: bpy.props.EnumProperty(
        name="Falloff Type", items=FALLOFF_ITEMS, default='SMOOTH',
    )
    falloff_radius_factor: bpy.props.FloatProperty(
        name="Radius Factor", default=10.0, min=0.01,
        description="Multiplier of avg edge length (no upper limit)",
    )
    apply_falloff: bpy.props.BoolProperty(
        name="Position Falloff", default=True,
    )

    # Weight smoothing
    smooth_weights_enabled: bpy.props.BoolProperty(
        name="Smooth Weights", default=False,
    )
    weight_seam_strength: bpy.props.FloatProperty(
        name="Seam Blend", default=1.0, min=0.0, max=1.0,
        description="Blend unlocked seam weights toward the pair average",
    )
    weight_smooth_factor: bpy.props.FloatProperty(
        name="Outer Weight Falloff", default=0.5, min=0.0, max=1.0,
        step=0.1, precision=2,
    )
    weight_smooth_rings: bpy.props.IntProperty(
        name="Weight Rings", default=5, min=1, max=50,
    )

    # Normal smoothing
    smooth_normals_enabled: bpy.props.BoolProperty(
        name="Smooth Normals", default=False,
    )
    normal_smooth_factor: bpy.props.FloatProperty(
        name="Outer Normal Falloff", default=0.5, min=0.0, max=1.0,
        step=0.1, precision=2,
    )
    normal_smooth_rings: bpy.props.IntProperty(
        name="Normal Rings", default=5, min=1, max=50,
    )

    # Post-processing
    postprocess_enabled: bpy.props.BoolProperty(
        name="Post-Process", default=False,
        description="Weld matched pairs and triangulate and smooth the two-ring seam area",
    )
    merge_dist: bpy.props.FloatProperty(
        name="Merge Dist", default=0.001, min=0.00001, max=1.0,
        step=0.001, precision=5,
        description="Maximum separation for welding a matched pair",
    )


class MESH_OT_reduce_loop_a(bpy.types.Operator):
    bl_idname = "mesh.reduce_loop_a"
    bl_label = "Reduce Loop Vertex"
    bl_description = (
        "Delete extra vertices from the longer edge loop to match "
        "the shorter one, then reconnect edges/faces"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.edit_object and context.edit_object.type == 'MESH'

    def execute(self, context):
        from .core import reduce_loops_cmd
        ok, msg = reduce_loops_cmd(context)
        if ok:
            self.report({'INFO'}, msg)
            return {'FINISHED'}
        self.report({'ERROR'}, msg)
        return {'CANCELLED'}


class MESH_OT_auto_align_loops(bpy.types.Operator):
    bl_idname = "mesh.auto_align_loops"
    bl_label = "Align Edge Loops"
    bl_description = "Snap the longer edge loop to the shorter one"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.edit_object and context.edit_object.type == 'MESH'

    def execute(self, context):
        p = context.scene.auto_align_loops_props
        from .core import align_edge_loops
        ok, msg = align_edge_loops(
            context,
            falloff_type=p.falloff_type,
            falloff_radius_factor=p.falloff_radius_factor,
            apply_falloff=p.apply_falloff,
            smooth_weights_enabled=p.smooth_weights_enabled,
            weight_seam_strength=p.weight_seam_strength,
            weight_smooth_factor=p.weight_smooth_factor,
            weight_smooth_rings=p.weight_smooth_rings,
            smooth_normals_enabled=p.smooth_normals_enabled,
            normal_smooth_factor=p.normal_smooth_factor,
            normal_smooth_rings=p.normal_smooth_rings,
            postprocess_enabled=p.postprocess_enabled,
            merge_dist=p.merge_dist,
        )
        if ok:
            self.report({'INFO'}, msg)
            return {'FINISHED'}
        self.report({'ERROR'}, msg)
        return {'CANCELLED'}


class MESH_PT_auto_align_loops(bpy.types.Panel):
    bl_label = "Auto Align Edge Loops"
    bl_idname = "MESH_PT_auto_align_loops"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Edge Loop"
    bl_context = "mesh_edit"

    @classmethod
    def poll(cls, context):
        return context.edit_object and context.edit_object.type == 'MESH'

    def draw(self, context):
        layout = self.layout
        p = context.scene.auto_align_loops_props

        layout.label(text="Fixed: shorter loop; equal: active side")
        # Standalone reduce
        layout.operator("mesh.reduce_loop_a", text="Reduce Loop A", icon='REMOVE')

        layout.separator()

        # Position Falloff
        box = layout.box()
        box.label(text="Position Falloff", icon='SMOOTHCURVE')
        row = box.row(align=True)
        row.prop(p, "falloff_type", text="")
        box.prop(p, "falloff_radius_factor")
        box.prop(p, "apply_falloff", toggle=True)

        # Weight Smoothing
        box = layout.box()
        box.label(text="Weight Smoothing", icon='GROUP_VERTEX')
        box.prop(p, "smooth_weights_enabled", toggle=True)
        if p.smooth_weights_enabled:
            col = box.column(align=True)
            col.prop(p, "weight_seam_strength", slider=True)
            col.prop(p, "weight_smooth_factor", slider=True)
            col.prop(p, "weight_smooth_rings")

        # Normal Smoothing
        box = layout.box()
        box.label(text="Normal Smoothing", icon='LIGHT_HEMI')
        box.prop(p, "smooth_normals_enabled", toggle=True)
        if p.smooth_normals_enabled:
            col = box.column(align=True)
            col.prop(p, "normal_smooth_factor", slider=True)
            col.prop(p, "normal_smooth_rings")

        # Post-Processing
        box = layout.box()
        box.label(text="Post-Process", icon='MODIFIER')
        box.prop(p, "postprocess_enabled", toggle=True)
        if p.postprocess_enabled:
            box.prop(p, "merge_dist")

        layout.separator()
        layout.operator("mesh.auto_align_loops", text="Align Edge Loops", icon='SNAP_ON')


classes = (
    AutoAlignLoopsProps,
    MESH_OT_reduce_loop_a,
    MESH_OT_auto_align_loops,
    MESH_PT_auto_align_loops,
)

def register():
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Scene.auto_align_loops_props = bpy.props.PointerProperty(type=AutoAlignLoopsProps)

def unregister():
    del bpy.types.Scene.auto_align_loops_props
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
