"""Run with blender -b --factory-startup --python-exit-code 1 -P tests/test_alignment.py."""
import importlib
import math
import pathlib
import sys
import unittest

import bmesh
import bpy
from mathutils import Vector

repo = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo.parent))
addon = importlib.import_module(repo.name)
addon.register()


def circle(count, z, angles=None):
    if angles is None:
        angles = [math.tau * i / count for i in range(count)]
    return [(math.cos(a), math.sin(a), z) for a in angles]


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        if bpy.context.edit_object:
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='DESELECT')
        bpy.context.tool_settings.mesh_select_mode = (True, False, False)
        self.options = bpy.context.scene.auto_align_loops_props
        for name in self.options.bl_rna.properties.keys():
            if name != "rna_type":
                self.options.property_unset(name)

    def mesh(self, a, b, *, bridge=False, custom=False, closed=True):
        coords, faces, edges, selected, outer = [], [], [], [], []
        for side, chain in enumerate((a, b)):
            start, n = len(coords), len(chain)
            coords.extend(chain)
            coords.extend((x * 1.1, y * 1.1, z + (0.2 if side else -0.2)) for x, y, z in chain)
            selected.extend(range(start, start + n))
            outer.append(start + n)
            for i in range(n if closed else n - 1):
                j = (i + 1) % n
                faces.append((start+i, start+j, start+n+j, start+n+i))
        if bridge:
            faces.append((outer[0], outer[0]+1, outer[1]+1, outer[1]))
        s = len(coords)
        coords.extend(((5, 0, 0), (6, 0, 0), (5, 1, 0)))
        faces.append((s, s+1, s+2))
        mesh = bpy.data.meshes.new("Seam test")
        mesh.from_pydata(coords, edges, faces)
        mesh.update()
        obj = bpy.data.objects.new("Seam test", mesh)
        bpy.context.collection.objects.link(obj)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        for face in mesh.polygons:
            face.use_smooth = True
        if custom:
            mesh.normals_split_custom_set([(0.6, 0, 0.8)] * len(mesh.loops))
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='DESELECT')
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        for i in selected:
            bm.verts[i].select_set(True)
        bmesh.update_edit_mesh(mesh)
        return obj, bm

    def test_clustered_reduce_then_align(self):
        a, b = circle(8, 0), circle(4, 0.05, [0, 0.05, 0.1, 0.12])
        obj, bm = self.mesh(a, b)
        target = [bm.verts[i] for i in range(16, 20)]
        count = len(bm.verts)
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        self.assertEqual(len(bm.verts), count - 4)
        self.assertIn(bm.select_history.active, target)
        source, fixed, _ = addon.core.ordered_loops(bm)
        self.assertEqual(set(fixed), set(target))
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual({tuple(v.co) for v in source}, {tuple(v.co) for v in target})

    def uv_fixture(self, per_face=False):
        obj, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        for name in ("Base", "Atlas"):
            bm.loops.layers.uv.new(name)
        bm.verts.ensure_lookup_table()
        bm.faces.index_update()
        for face in bm.faces:
            for corner in face.loops:
                co = corner.vert.co
                for name in ("Base", "Atlas"):
                    uv = corner[bm.loops.layers.uv[name]]
                    tile = 0
                    if name == "Atlas":
                        tile = face.index if per_face else int(1 <= face.index < 5)
                    uv.uv = (tile + co.x * 0.2, co.y * 0.3)
        return obj, bm

    @staticmethod
    def uv_values(v, layer):
        return {(tuple(loop[layer].uv), loop[layer].pin_uv) for loop in v.link_loops}

    def test_nonactive_uv_islands_survive_reduction(self):
        obj, bm = self.uv_fixture()
        self.assertEqual(obj.data.uv_layers.active.name, 'Base')
        original = list(bm.verts)
        layers = list(bm.loops.layers.uv.values())
        before = [[self.uv_values(v, layer) for layer in layers] for v in original]
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        self.assertEqual(len(bm.verts), len(original) - 4)
        for i in (1, 5):
            self.assertTrue(original[i].is_valid, f"UV split at source vertex {i} disappeared")
        for i, v in enumerate(original):
            if v.is_valid:
                self.assertEqual([self.uv_values(v, layer) for layer in layers], before[i])

        # Every new face must still sample one tile, including corners at the cut.
        atlas = bm.loops.layers.uv["Atlas"]
        for face in bm.faces:
            tiles = {round(loop[atlas].uv.x - loop.vert.co.x * 0.2) for loop in face.loops}
            self.assertEqual(len(tiles), 1)

    def test_uv_pin_and_marked_edges_survive_reduction(self):
        _, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        bm.loops.layers.uv.new("Pinned")
        layer = bm.loops.layers.uv["Pinned"]
        bm.verts.ensure_lookup_table()
        ring = list(bm.verts)[:8]
        pin = ring[1]
        for loop in pin.link_loops:
            loop[layer].pin_uv = True
        for i, a in enumerate(ring):
            bm.edges.get((a, ring[(i + 1) % len(ring)])).seam = True
        branch = bm.edges.get((ring[5], bm.verts[13]))
        branch.seam = True
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        self.assertTrue(pin.is_valid and all(loop[layer].pin_uv for loop in pin.link_loops))
        self.assertTrue(branch.is_valid and branch.seam)
        kept = [v for v in ring if v.is_valid]
        self.assertEqual(len(kept), 4)
        self.assertTrue(all(bm.edges.get((a, b)).seam for a, b in zip(kept, kept[1:] + kept[:1])))

    def test_open_chain_keeps_marked_segment_endpoints(self):
        a = [(i, 0, 0) for i in range(8)]
        b = [(i, 0, 1) for i in (0, 2, 5, 7)]
        _, bm = self.mesh(a, b, closed=False)
        ring = list(bm.verts)[:8]
        for i in range(1, 4):
            bm.edges.get((ring[i], ring[i + 1])).seam = True
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        kept = [v for v in ring if v.is_valid]
        self.assertEqual(kept, [ring[i] for i in (0, 1, 4, 7)])
        marks = [bm.edges.get((a, b)).seam for a, b in zip(kept, kept[1:])]
        self.assertEqual(marks, [False, True, False])

    def test_uv_conflict_leaves_selection_and_mesh_intact(self):
        obj, bm = self.uv_fixture(per_face=True)
        before = [(v, v.select, tuple(v.co)) for v in bm.verts]
        faces = [(f, tuple(f.verts)) for f in bm.faces]
        ok, reason = addon.core.reduce_loops_cmd(bpy.context)
        self.assertFalse(ok)
        self.assertIn("UV", reason)
        self.assertEqual(before, [(v, v.select, tuple(v.co)) for v in bm.verts])
        self.assertEqual(faces, [(f, tuple(f.verts)) for f in bm.faces])

    def test_invalid_selection_does_not_mutate(self):
        _, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        bm.verts[8].select_set(True)
        before = [(tuple(v.co), v.select) for v in bm.verts]
        counts = len(bm.edges), len(bm.faces)
        ok, _ = addon.core.reduce_loops_cmd(bpy.context)
        self.assertFalse(ok)
        self.assertEqual(before, [(tuple(v.co), v.select) for v in bm.verts])
        self.assertEqual(counts, (len(bm.edges), len(bm.faces)))

    def test_active_equal_loop(self):
        _, bm = self.mesh(circle(4, 0), circle(4, 0.05))
        self.assertFalse(addon.core.align_edge_loops(bpy.context)[0])
        bm.select_history.add(bm.verts[0])
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertTrue(all(abs(bm.verts[i].co.z) < 1e-7 for i in range(8, 12)))

    def test_edge_mode_reduce_keeps_active_edge(self):
        _, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        bpy.context.tool_settings.mesh_select_mode = (False, True, False)
        bm.select_mode = {'EDGE'}
        for edge in bm.edges:
            if all(v.index in (*range(8), *range(16, 20)) for v in edge.verts):
                edge.select_set(True)
        fixed = {bm.verts[i] for i in range(16, 20)}
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        active = bm.select_history.active
        self.assertIsInstance(active, bmesh.types.BMEdge)
        self.assertTrue(all(v in fixed for v in active.verts))
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})

    def test_zero_falloff_neighbors_still_aligns(self):
        _, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        self.options.falloff_radius_factor = 0.01
        neighbor = bm.verts[8].co.copy()
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual(bm.verts[8].co, neighbor)
        self.assertAlmostEqual(bm.verts[0].co.z, 0.05)

    def test_open_chain_matches_both_ends(self):
        a = [(i, 0, 0) for i in range(5)]
        b = [(4, 0, 1), (1, 0, 1), (0, 0, 1)]
        _, bm = self.mesh(a, b, closed=False)
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual(tuple(bm.verts[0].co), b[-1])
        self.assertEqual(tuple(bm.verts[4].co), b[0])
        self.assertTrue(all(bm.verts[i].co.z == 1 for i in range(5)))

    def test_connected_target_stays_fixed(self):
        _, bm = self.mesh(circle(8, 0), circle(4, 0.05), bridge=True)
        fixed = [bm.verts[i] for i in range(16, 20)]
        before = [v.co.copy() for v in fixed]
        neighbor = bm.verts[8].co.copy()
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual(before, [v.co for v in fixed])
        self.assertGreater((bm.verts[8].co - neighbor).length, 0)

    def test_translated_closed_loop_preserves_vertex_correspondence(self):
        first = circle(8, 0)
        offset = Vector((-3, 4, 0.2))
        second = [Vector(co) + offset for co in first]
        _, bm = self.mesh(first, second)
        bm.select_history.add(bm.verts[16])
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        for i, expected in enumerate(second):
            self.assertLess((bm.verts[i].co - expected).length, 1e-5)

    def test_zero_outer_normal_falloff_preserves_custom_corners(self):
        measured = []
        for factor in (None, 0.0, 0.01):
            if bpy.context.edit_object:
                bpy.ops.object.mode_set(mode='OBJECT')
            bpy.ops.object.select_all(action='DESELECT')
            obj, _ = self.mesh(circle(8, 0), circle(4, 0.05), custom=True)
            self.options.apply_falloff = False
            self.options.smooth_normals_enabled = factor is not None
            self.options.normal_smooth_factor = factor or 0.0
            self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
            bpy.ops.object.mode_set(mode='OBJECT')
            measured.append([obj.data.corner_normals[loop.index].vector.copy()
                             for loop in obj.data.loops if 8 <= loop.vertex_index < 16])
        self.assertTrue(measured[0])
        for values, tolerance in zip(measured[1:], (0.001, 0.025)):
            self.assertLess(max((a - b).length for a, b in zip(measured[0], values)), tolerance)

    def test_reduced_weld_is_manifold_at_seam(self):
        obj, _ = self.mesh(circle(8, 0), circle(4, 0.05))
        self.assertEqual(bpy.ops.mesh.reduce_loop_a(), {'FINISHED'})
        self.options.postprocess_enabled = True
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        bm = bmesh.from_edit_mesh(obj.data)
        seam = [e for e in bm.edges if all(abs(v.co.z - 0.05) < 1e-6 for v in e.verts)]
        self.assertEqual(len(seam), 4)
        self.assertTrue(all(e.is_manifold for e in seam))

    def test_normals_preserve_multi_object_edit_session(self):
        other, _ = self.mesh(circle(4, 0), circle(4, 0.05))
        bpy.ops.object.mode_set(mode='OBJECT')
        obj, _ = self.mesh(circle(8, 0), circle(4, 0.05))
        session = {item.name for item in bpy.context.objects_in_mode}
        self.assertEqual(session, {other.name, obj.name})
        other_mesh = bmesh.from_edit_mesh(other.data)
        other_mesh.verts.ensure_lookup_table()
        other_mesh.verts[0].select_set(True)
        self.options.smooth_normals_enabled = True
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual(session, {item.name for item in bpy.context.objects_in_mode})
        self.assertEqual(obj, bpy.context.edit_object)
        other_mesh = bmesh.from_edit_mesh(other.data)
        other_mesh.verts.ensure_lookup_table()
        self.assertTrue(other_mesh.verts[0].select)
        self.assertFalse(other.data.has_custom_normals)

    def test_weights_and_locks(self):
        obj, bm = self.mesh(circle(8, 0), circle(4, 0.05))
        locked = obj.vertex_groups.new(name="Locked")
        locked.lock_weight = True
        free = obj.vertex_groups.new(name="Editable")
        layer = bm.verts.layers.deform.verify()
        bm.verts.ensure_lookup_table()
        for i in range(16):
            bm.verts[i][layer][locked.index] = 0.6
            bm.verts[i][layer][free.index] = 0.4
        self.options.smooth_weights_enabled = True
        self.options.weight_seam_strength = 0.5
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertAlmostEqual(bm.verts[0][layer][locked.index], 0.6)
        self.assertAlmostEqual(bm.verts[0][layer][free.index], 0.3)
        self.assertAlmostEqual(bm.verts[16][layer][free.index], 0.1)
        self.assertNotIn(locked.index, bm.verts[16][layer].keys())

    def test_persistent_normals_and_matched_welds(self):
        obj, bm = self.mesh(circle(8, 0), circle(4, 0.05, [0, 0.0001, 3.1, 4.7]), custom=True)
        count = len(bm.verts)
        self.options.smooth_normals_enabled = True
        self.options.postprocess_enabled = True
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        self.assertEqual(obj.mode, 'EDIT')
        bm = bmesh.from_edit_mesh(obj.data)
        self.assertEqual(len(bm.verts), count - 4)
        self.assertTrue(all(len(face.verts) == 3 for face in bm.faces))
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertTrue(obj.data.has_custom_normals)
        remote = next(p for p in obj.data.polygons if all(obj.data.vertices[i].co.x >= 5 for i in p.vertices))
        for i in remote.loop_indices:
            self.assertLess((obj.data.corner_normals[i].vector - Vector((0.6, 0, 0.8))).length, 0.001)

    def test_create_normals_without_postprocess(self):
        obj, _ = self.mesh(circle(8, 0), circle(4, 0.05))
        self.options.smooth_normals_enabled = True
        self.assertEqual(bpy.ops.mesh.auto_align_loops(), {'FINISHED'})
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertTrue(obj.data.has_custom_normals)


suite = unittest.defaultTestLoader.loadTestsFromTestCase(AlignmentTests)
result = unittest.TextTestRunner(verbosity=2).run(suite)
addon.unregister()
if not result.wasSuccessful():
    raise RuntimeError("Seam regression tests failed")
