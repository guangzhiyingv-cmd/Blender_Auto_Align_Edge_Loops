import bpy
import bmesh
import math
from mathutils import Vector


class Nod:
    __slots__ = ('vertex_index', 'displacement', 'repeat_count')
    def __init__(self, vertex_index):
        self.vertex_index = vertex_index
        self.displacement = Vector((0.0, 0.0, 0.0))
        self.repeat_count = 0


# --- Falloff functions ---

def falloff_smooth(d):
    if d >= 1.0: return 0.0
    return 1.0 - 3.0 * d * d + 2.0 * d * d * d

def falloff_linear(d):
    return 1.0 - d if d < 1.0 else 0.0

def falloff_sphere(d):
    return math.sqrt(1.0 - d * d) if d < 1.0 else 0.0

def falloff_root(d):
    return 1.0 - math.sqrt(d) if d < 1.0 else 0.0

def falloff_sharp(d):
    return (1.0 - d) ** 2 if d < 1.0 else 0.0

FALLOFF_FUNCTIONS = {
    'SMOOTH': falloff_smooth, 'LINEAR': falloff_linear,
    'SPHERE': falloff_sphere, 'ROOT': falloff_root, 'SHARP': falloff_sharp,
}

FALLOFF_ITEMS = [
    ('SMOOTH', "Smooth", "Hermite smooth (Blender default)"),
    ('LINEAR', "Linear", "Linear falloff"),
    ('SPHERE', "Sphere", "Spherical falloff"),
    ('ROOT', "Root", "Root falloff"),
    ('SHARP', "Sharp", "Sharp quadratic"),
]


# --- Topology helpers ---

def get_connected_components(selected_verts):
    vert_set = set(selected_verts)
    components, visited = [], set()
    for v in selected_verts:
        if v in visited: continue
        comp, stack = [], [v]
        while stack:
            c = stack.pop()
            if c in visited: continue
            visited.add(c); comp.append(c)
            for e in c.link_edges:
                o = e.other_vert(c)
                if o in vert_set and o not in visited: stack.append(o)
        components.append(comp)
    return components

def find_nearest_vertex(src, targets):
    best_d, best = float("inf"), None
    sc = src.co
    for t in targets:
        d = (sc - t.co).length_squared
        if d < best_d: best_d, best = d, t
    return best

def is_closed_loop(verts):
    vs = set(verts)
    for v in verts:
        if sum(1 for e in v.link_edges if e.other_vert(v) in vs) != 2: return False
    return True

def order_loop(verts):
    if not verts: return []
    vs, out, vis = set(verts), [verts[0]], {verts[0]}
    while len(out) < len(verts):
        last = out[-1]; found = False
        for e in last.link_edges:
            o = e.other_vert(last)
            if o in vs and o not in vis: vis.add(o); out.append(o); found = True; break
        if not found:
            for v in verts:
                if v not in vis: vis.add(v); out.append(v); found = True; break
            if not found: break
    return out

def order_open_loop(verts):
    if not verts: return []
    vs = set(verts)
    start = verts[0]
    for v in verts:
        if sum(1 for e in v.link_edges if e.other_vert(v) in vs) == 1: start = v; break
    out, vis = [start], {start}
    while len(out) < len(verts):
        last = out[-1]; found = False
        for e in last.link_edges:
            o = e.other_vert(last)
            if o in vs and o not in vis: vis.add(o); out.append(o); found = True; break
        if not found: break
    return out


# --- Reduce loop A (standalone) ---

def reduce_loop_a(bm, loop_a_verts, mapping):
    """Dissolve unmapped vertices from loop A, reconnect edges/faces.

    mapping: dict A_index -> B_BMVert  (one-to-one mapping from B to A)
    Returns (new_loop_a: list of BMVert, success: bool, msg: str).
    """
    mapped_set = set(mapping.keys())
    unmapped = [v for v in loop_a_verts if v.index not in mapped_set]
    if not unmapped:
        return loop_a_verts, False, "All vertices already mapped (nothing to reduce)"

    kept = [v for v in loop_a_verts if v.index in mapped_set]

    bmesh.ops.dissolve_verts(bm, verts=unmapped)
    bm.verts.ensure_lookup_table()

    new_loop = [v for v in kept if v.is_valid]
    if len(new_loop) < 3:
        return loop_a_verts, False, "Too few vertices remain after reduction"

    msg = f"Reduced A: {len(loop_a_verts)} -> {len(new_loop)} (matched B)"
    return new_loop, True, msg


# --- Weight smoothing ---

def smooth_weights_along_seam(bm, loop_a, loop_b, ordered_a, anchors, mapping, n_a, factor=0.5, rings=10):
    deform = bm.verts.layers.deform.active
    if deform is None: return False, "No vertex groups found"
    va_idx = {v.index: v for v in loop_a}

    for a_idx, bv in mapping.items():
        av = va_idx[a_idx]
        wa = {g: av[deform][g] for g in av[deform].keys()}
        wb = {g: bv[deform][g] for g in bv[deform].keys()}
        ag = set(wa.keys())|set(wb.keys())
        avg = {g: (wa.get(g,0.0)+wb.get(g,0.0))*0.5 for g in ag}
        for v in (av, bv):
            dv = v[deform]
            for g in list(dv.keys()): del dv[g]
            for g, w in avg.items():
                if w > 0.001: dv[g] = w

    closed = is_closed_loop(loop_a)
    segs = len(anchors) if not closed else len(anchors)
    for j in range(segs):
        sp, sb = anchors[j]
        ep, eb = anchors[(j+1)%len(anchors)]
        if closed: gap = (ep-sp-1) if ep>sp else (n_a-sp-1)+ep
        else:
            if ep <= sp: continue
            gap = ep-sp-1
        if gap <= 0: continue
        ws = {g: sb[deform][g] for g in sb[deform].keys()}
        we = {g: eb[deform][g] for g in eb[deform].keys()}
        ag = set(ws.keys())|set(we.keys())
        for k in range(1, gap+1):
            idx = (sp+k)%n_a; av = ordered_a[idx]; t = k/(gap+1)
            interp = {g: ws.get(g,0.0)*(1-t)+we.get(g,0.0)*t for g in ag}
            dv = av[deform]
            for g in list(dv.keys()): del dv[g]
            for g, w in interp.items():
                if w > 0.001: dv[g] = w

    seam = set(v.index for v in loop_a)|set(v.index for v in loop_b)
    visited, frontier = set(seam), list(seam)
    ring = 0
    while frontier and ring < rings:
        nf = []; f = factor/(ring+1)
        for vidx in frontier:
            v = bm.verts[vidx]
            for e in v.link_edges:
                o = e.other_vert(v)
                if o.index in visited: continue
                visited.add(o.index); nf.append(o.index)
                orig = {g: o[deform][g] for g in o[deform].keys()}
                gs, nc = {}, 0
                for ne in o.link_edges:
                    nv = ne.other_vert(o)
                    if nv.index in visited:
                        nc += 1
                        for g in nv[deform].keys(): gs[g] = gs.get(g,0.0)+nv[deform][g]
                if nc == 0: continue
                ag = set(orig.keys())|set(gs.keys())
                bl = {g: orig.get(g,0.0)*(1-f)+(gs.get(g,0.0)/nc)*f for g in ag}
                dv = o[deform]
                for g in list(dv.keys()): del dv[g]
                for g, w in bl.items():
                    if w > 0.001: dv[g] = w
        frontier = nf; ring += 1
    cnt = len(visited)-len(seam)
    return True, f"Weights: seam+{cnt} ({ring} rings)"


# --- Normal smoothing ---

def smooth_normals_along_seam(bm, mesh, loop_a, loop_b, ordered_a, anchors, mapping, n_a, factor=0.5, rings=10):
    target = {}
    va_idx = {v.index: v for v in loop_a}

    def _n(v):
        n = Vector(v.normal)
        if n.length_squared: n.normalize()
        return n

    for a_idx, bv in mapping.items():
        av = va_idx[a_idx]
        r = _n(av)+_n(bv)
        if r.length_squared: r.normalize()
        target[av.index] = r; target[bv.index] = r

    closed = is_closed_loop(loop_a)
    segs = len(anchors) if not closed else len(anchors)
    for j in range(segs):
        sp, sb = anchors[j]
        ep, eb = anchors[(j+1)%len(anchors)]
        if closed: gap = (ep-sp-1) if ep>sp else (n_a-sp-1)+ep
        else:
            if ep <= sp: continue
            gap = ep-sp-1
        if gap <= 0: continue
        ns, ne = _n(sb), _n(eb)
        for k in range(1, gap+1):
            idx = (sp+k)%n_a; av = ordered_a[idx]; t = k/(gap+1)
            r = ns.lerp(ne, t)
            if r.length_squared: r.normalize()
            target[av.index] = r

    seam = set(v.index for v in loop_a)|set(v.index for v in loop_b)
    visited, frontier = set(seam), list(seam)
    ring = 0
    while frontier and ring < rings:
        nf = []; f = factor/(ring+1)
        for vidx in frontier:
            v = bm.verts[vidx]
            for e in v.link_edges:
                o = e.other_vert(v)
                if o.index in visited: continue
                visited.add(o.index); nf.append(o.index)
                cur = _n(o); ns = None; nc = 0
                for ne in o.link_edges:
                    nv = ne.other_vert(o)
                    if nv.index in visited:
                        nc += 1; nd = target.get(nv.index, _n(nv))
                        ns = nd if ns is None else ns+nd
                if nc == 0: continue
                avg = ns/nc; r = cur.lerp(avg, f)
                if r.length_squared: r.normalize()
                target[o.index] = r
        frontier = nf; ring += 1

    normals = []
    for loop in mesh.loops:
        vidx = loop.vertex_index
        if vidx in target: normals.append(target[vidx])
        else: normals.append(Vector(mesh.vertices[vidx].normal))
    mesh.normals_split_custom_set(normals)

    cnt = len(visited)-len(seam)
    return True, f"Normals: seam+{cnt} ({ring} rings)"


# --- Main alignment ---



def _postprocess(bm, mesh, loop_a_verts, loop_b_verts, merge_dist=0.001):
    """Post-process: merge A<-B coincident pairs, then tri+sm on 2-ring area."""
    # Merge only A and B vertices (they coincide after alignment)
    ms = set()
    for v in loop_a_verts:
        if v.is_valid: ms.add(v.index)
    for v in loop_b_verts:
        if v.is_valid: ms.add(v.index)
    mv = [bm.verts[i] for i in ms]
    if mv:
        bmesh.ops.remove_doubles(bm, verts=mv, dist=merge_dist)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
    # Expand to AUB+2 rings for tri and smooth vectors
    af = set()
    for v in loop_a_verts:
        if v.is_valid: af.add(v.index)
    for v in loop_b_verts:
        if v.is_valid: af.add(v.index)
    fr = list(af)
    for _ in range(2):
        nf = []
        for vidx in fr:
            v = bm.verts[vidx]
            for e in v.link_edges:
                o = e.other_vert(v)
                if o.index not in af:
                    af.add(o.index); nf.append(o.index)
        fr = nf
    av = [bm.verts[i] for i in af if i < len(bm.verts)]
    if not av:
        return False, 'No vertices for tri/smoothen'
    af2 = {f for v in av for f in v.link_faces}
    if af2:
        bmesh.ops.triangulate(bm, faces=list(af2))
        bm.faces.ensure_lookup_table()
        for f in af2:
            f.smooth = True
    bmesh.update_edit_mesh(mesh)
    keep = set(v.index for v in av if v.is_valid)
    sn = {}
    for vidx in keep:
        v = bm.verts[vidx]
        na = Vector((0, 0, 0))
        for f in v.link_faces:
            na += f.normal
        if na.length_squared > 0:
            na.normalize()
        sn[vidx] = na
    normals = []
    for loop in mesh.loops:
        vidx = loop.vertex_index
        if vidx in sn:
            normals.append(sn[vidx])
        else:
            normals.append(Vector(mesh.vertices[vidx].normal))
    mesh.normals_split_custom_set(normals)
    return True, f'Post: merged+tri+sm ({len(keep)} verts, {len(af2)} faces)'

def align_edge_loops(context,
                     falloff_type='SMOOTH',
                     falloff_radius_factor=10.0,
                     apply_falloff=True,
                     smooth_weights_enabled=False,
                     weight_smooth_factor=0.5,
                     weight_smooth_rings=10,
                     smooth_normals_enabled=False,
                     normal_smooth_factor=0.5,
                     normal_smooth_rings=10,
                     postprocess_enabled=False,
                     merge_dist=0.001):
    obj = context.edit_object
    if not obj or obj.type != 'MESH':
        return False, "Select a mesh in Edit Mode"

    mesh = obj.data
    bm = bmesh.from_edit_mesh(mesh)

    sel = [v for v in bm.verts if v.select]
    if len(sel) < 3:
        return False, "Select at least 3 vertices (two edge loops)"

    comps = get_connected_components(sel)
    if len(comps) != 2:
        return False, f"Found {len(comps)} components, need 2"

    loop_a, loop_b = (comps[0], comps[1]) if len(comps[0]) >= len(comps[1]) else (comps[1], comps[0])
    print(f"[Align] A:{len(loop_a)} B:{len(loop_b)}")

    nod_a = {v.index: Nod(v.index) for v in loop_a}
    va_idx = {v.index: v for v in loop_a}

    # Map B -> A
    mapping = {}
    for bv in loop_b:
        na = find_nearest_vertex(bv, loop_a)
        mapping[na.index] = bv

    # Calculate A displacements
    ordered_a = order_loop(loop_a) if is_closed_loop(loop_a) else order_open_loop(loop_a)
    n_a = len(ordered_a)

    anchors = [(i, mapping[v.index]) for i, v in enumerate(ordered_a) if v.index in mapping]
    if len(anchors) < 2:
        return False, "Need at least 2 mapped vertices"

    closed = is_closed_loop(loop_a)
    segs = len(anchors) if not closed else len(anchors)
    for j in range(segs):
        sp, sb = anchors[j]
        ep, eb = anchors[(j+1)%len(anchors)]
        if closed:
            gap = (ep-sp-1) if ep>sp else (n_a-sp-1)+ep
        else:
            if ep <= sp: continue
            gap = ep-sp-1
        if gap <= 0: continue
        st, et = sb.co, eb.co
        for k in range(1, gap+1):
            idx = (sp+k)%n_a; av = ordered_a[idx]; t = k/(gap+1)
            nod_a[av.index].displacement = st.lerp(et, t) - av.co

    for ai, bv in mapping.items():
        if ai in va_idx:
            nod_a[ai].displacement = bv.co - va_idx[ai].co

    # Falloff C
    c_verts = {}
    if apply_falloff:
        tl = 0.0; ec = 0
        for av in loop_a:
            for e in av.link_edges:
                o = e.other_vert(av)
                if o.index in va_idx: tl += (av.co-o.co).length; ec += 1
        ael = tl/ec if ec else 0.1
        radius = ael * falloff_radius_factor
        ff = FALLOFF_FUNCTIONS.get(falloff_type, falloff_smooth)

        a_set = set(v.index for v in loop_a)
        fr = [(v.index, 0.0) for v in loop_a]
        vis = set(a_set)
        while fr:
            nf = []
            for vidx, acc in fr:
                v = bm.verts[vidx]
                for e in v.link_edges:
                    o = e.other_vert(v)
                    if o.index in vis: continue
                    vis.add(o.index)
                    nd = acc + (v.co-o.co).length
                    if o.index not in a_set and nd < radius:
                        c_verts[o.index] = Nod(o.index)
                        nf.append((o.index, nd))
            fr = nf
        if not c_verts:
            return False, "No falloff verts (increase Radius Factor)"

        for av in loop_a:
            an = nod_a[av.index]
            if an.displacement.length < 0.0001: continue
            for ci, cn in c_verts.items():
                d = (av.co - bm.verts[ci].co).length
                if d >= radius: continue
                f = ff(d/radius)
                if f > 0.0001:
                    cn.displacement += an.displacement * f
                    cn.repeat_count += 1

    # Apply displacements
    for v in bm.verts: v.select = False
    for e in bm.edges: e.select = False
    for f in bm.faces: f.select = False

    for n in nod_a.values():
        bm.verts[n.vertex_index].co += n.displacement
    if apply_falloff:
        for n in c_verts.values():
            if n.repeat_count:
                bm.verts[n.vertex_index].co += n.displacement / n.repeat_count

    # Weight smoothing
    if smooth_weights_enabled:
        ok, msg = smooth_weights_along_seam(
            bm, loop_a, loop_b, ordered_a, anchors, mapping, n_a,
            weight_smooth_factor, weight_smooth_rings)
        print(f"[Weight] {'OK' if ok else 'SKIP'} {msg}")

    bmesh.update_edit_mesh(mesh)

    # Normal smoothing
    if smooth_normals_enabled:
        ok, msg = smooth_normals_along_seam(
            bm, mesh, loop_a, loop_b, ordered_a, anchors, mapping, n_a,
            normal_smooth_factor, normal_smooth_rings)
        print(f"[Normal] {'OK' if ok else 'SKIP'} {msg}")

    parts = [f"Aligned {len(loop_a)} -> {len(loop_b)}"]
    if apply_falloff: parts.append(f"{len(c_verts)} falloff")
    if smooth_weights_enabled: parts.append("weights")
    if smooth_normals_enabled: parts.append("normals")
    if postprocess_enabled: parts.append("post")
    return True, ", ".join(parts)


# --- Standalone Reduce Loop A ---

def reduce_loops_cmd(context):
    """Standalone command to reduce the longer edge loop to match the shorter one.
    No displacement, no falloff, no smoothing — only topology reduction."""
    obj = context.edit_object
    if not obj or obj.type != 'MESH':
        return False, "Select a mesh in Edit Mode"

    mesh = obj.data
    bm = bmesh.from_edit_mesh(mesh)

    sel = [v for v in bm.verts if v.select]
    if len(sel) < 3:
        return False, "Select at least 3 vertices (two edge loops)"

    comps = get_connected_components(sel)
    if len(comps) != 2:
        return False, f"Found {len(comps)} components, need 2"

    loop_a, loop_b = (comps[0], comps[1]) if len(comps[0]) >= len(comps[1]) else (comps[1], comps[0])

    mapping = {}
    for bv in loop_b:
        na = find_nearest_vertex(bv, loop_a)
        mapping[na.index] = bv

    new_loop, ok, msg = reduce_loop_a(bm, loop_a, mapping)

    if ok:
        bmesh.update_edit_mesh(mesh)

    return True, msg


def register(): pass
def unregister(): pass
