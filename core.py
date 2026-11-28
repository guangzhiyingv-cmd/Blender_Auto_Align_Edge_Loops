import math
from bisect import bisect_left
from heapq import heapify, heappop, heappush

import bmesh
import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree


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


def ordered_loops(bm):
    """Return two non-branching chains of the same type and their closure."""
    selected = [v for v in bm.verts if v.select]
    # In edge mode adjacent rings can be joined by an *unselected* mesh edge.
    edge_mode = bpy.context.tool_settings.mesh_select_mode[1]
    neighbors = {
        v: [e.other_vert(v) for e in v.link_edges
            if e.other_vert(v).select and (not edge_mode or e.select)]
        for v in selected
    }
    if any(len(adjacent) not in (1, 2) for adjacent in neighbors.values()):
        raise ValueError("Select two unbranched loops or chains")
    remaining = set(selected)
    loops = []
    for start in selected:
        if start not in remaining:
            continue
        component = []
        stack = [start]
        while stack:
            v = stack.pop()
            if v in remaining:
                remaining.remove(v)
                component.append(v)
                stack.extend(neighbors[v])
        endpoints = [v for v in component if len(neighbors[v]) == 1]
        vertex = endpoints[0] if endpoints else start
        path = []
        previous = None
        while vertex is not None:
            path.append(vertex)
            following = next((v for v in neighbors[vertex] if v != previous), None)
            if following == path[0]:
                break
            previous, vertex = vertex, following
        loops.append((path, not endpoints))
    if len(loops) != 2 or loops[0][1] != loops[1][1]:
        raise ValueError("Select two closed loops or two open chains on one mesh")
    (source, closed), (target, _) = loops
    if len(source) == len(target):
        active = bm.select_history.active
        if isinstance(active, bmesh.types.BMEdge):
            active = active.verts[0] if active.select else None
        if active in source:
            source, target = target, source
        elif active not in target:
            raise ValueError("Equal counts: make a vertex or edge on the fixed loop active")
    elif len(source) < len(target):
        source, target = target, source
    return source, target, closed


def arc_lengths(loop, closed):
    lengths = [0.0]
    for a, b in zip(loop, loop[1:]):
        lengths.append(lengths[-1] + (b.co - a.co).length)
    total = lengths[-1] + ((loop[-1].co - loop[0].co).length if closed else 0.0)
    if total == 0:
        raise ValueError("A selected loop has zero length")
    return lengths, total


def perimeter_center(loop, lengths, total):
    # Weight segment midpoints by length so dense sections do not bias the center.
    center = Vector((0.0, 0.0, 0.0))
    for i, a in enumerate(loop):
        b = loop[(i + 1) % len(loop)]
        end = lengths[i + 1] if i + 1 < len(loop) else total
        center += (a.co + b.co) * ((end - lengths[i]) / (2.0 * total))
    return center


def pair_loops(source, target, closed):
    """Try both traversal directions. Reserve one distinct source per target."""
    target_lengths, target_total = arc_lengths(target, closed)
    translation = Vector((0.0, 0.0, 0.0))
    if closed:
        source_lengths, source_total = arc_lengths(source, True)
        translation = (perimeter_center(target, target_lengths, target_total)
                       - perimeter_center(source, source_lengths, source_total))
        start = target[0].co - translation
        first = min(range(len(source)), key=lambda i: (source[i].co - start).length_squared)
        forward = source[first:] + source[:first]
        reverse = forward[:1] + forward[:0:-1]
    else:
        forward, reverse = source, source[::-1]

    best_cost = math.inf
    for path in (forward, reverse):
        lengths, total = arc_lengths(path, closed)
        anchors = [0]
        for j in range(1, len(target)):
            low = anchors[-1] + 1
            high = len(path) - (len(target) - j)
            position = target_lengths[j] * total / target_total
            right = min(bisect_left(lengths, position, low, high + 1), high)
            if right > low and position - lengths[right - 1] < lengths[right] - position:
                right -= 1
            anchors.append(right)
        if not closed:
            anchors[-1] = len(path) - 1
        cost = sum((path[i].co - v.co + translation).length_squared for i, v in zip(anchors, target))
        if cost < best_cost:
            best_cost = cost
            best = path, anchors, lengths, total

    path, anchors, lengths, total = best
    pairs = {path[i]: v for i, v in zip(anchors, target)}
    gaps = []
    for j in range(len(target) if closed else len(target) - 1):
        start = anchors[j]
        end = anchors[j + 1] if j + 1 < len(target) else len(path)
        finish_length = lengths[end] if end < len(path) else total
        span = finish_length - lengths[start]
        for i in range(start + 1, end):
            t = (lengths[i] - lengths[start]) / span if span else (i - start) / (end - start)
            gaps.append((path[i], target[j], target[(j + 1) % len(target)], t))
    return pairs, gaps


def neighbor_rings(seam, count):
    previous = set(seam)
    visited = set(previous)
    for ring in range(1, count + 1):
        following = {e.other_vert(v) for v in previous for e in v.link_edges} - visited
        if not following:
            break
        yield ring, previous, following
        visited.update(following)
        previous = following


def falloff_offsets(source, target, offsets, radius, curve):
    if radius <= 0:
        return {}
    distances = {v: 0.0 for v in source}
    fixed = set(target)
    queue = [(0.0, v.index, v) for v in source]
    heapify(queue)
    while queue:
        distance, _, v = heappop(queue)
        if distance != distances[v]:
            continue
        for edge in v.link_edges:
            neighbor = edge.other_vert(v)
            if neighbor in fixed:
                continue
            distance_next = distance + edge.calc_length()
            if distance_next < distances.get(neighbor, radius):
                distances[neighbor] = distance_next
                heappush(queue, (distance_next, neighbor.index, neighbor))
    moving = [v for v in source if offsets[v].length_squared > 0]
    if not moving:
        return {}
    tree = KDTree(len(moving))
    for i, v in enumerate(moving):
        tree.insert(v.co, i)
    tree.balance()
    result = {}
    for v in distances.keys() - offsets.keys():
        displacement = Vector((0, 0, 0))
        count = 0
        for _, index, distance in tree.find_range(v.co, radius):
            weight = curve(distance / radius)
            if weight > 0.0001:
                displacement += offsets[moving[index]] * weight
                count += 1
        if count:
            result[v] = displacement / count
    return result


def blend_weights(left, right, factor):
    return {g: left.get(g, 0) * (1 - factor) + right.get(g, 0) * factor
            for g in left.keys() | right.keys()}


def smooth_weights(bm, obj, pairs, gaps, rings, falloff, strength):
    deform = bm.verts.layers.deform.active
    if deform is None:
        return "weights skipped (no vertex weights)"
    locked = {g.index for g in obj.vertex_groups if g.lock_weight}

    def read(v):
        return {g: w for g, w in v[deform].items() if g not in locked}

    def write(v, weights):
        for group, weight in weights.items():
            if weight > 0:
                v[deform][group] = weight
            elif group in v[deform]:
                del v[deform][group]

    for a, b in pairs.items():
        left, right = read(a), read(b)
        write(a, blend_weights(left, right, strength * 0.5))
        write(b, blend_weights(right, left, strength * 0.5))
    for v, left, right, t in gaps:
        write(v, blend_weights(read(v), blend_weights(read(left), read(right), t), strength))
    seam = set(pairs) | set(pairs.values()) | {v for v, *_ in gaps}
    for ring, previous, following in neighbor_rings(seam, rings):
        for v in following:
            parents = [e.other_vert(v) for e in v.link_edges if e.other_vert(v) in previous]
            average = {}
            for parent in parents:
                for group, weight in read(parent).items():
                    average[group] = average.get(group, 0) + weight / len(parents)
            write(v, blend_weights(read(v), average, falloff / ring))
    return "weights"


def seam_normals(pairs, gaps, rings, factor):
    normals = {}
    for a, b in pairs.items():
        normal = (a.normal + b.normal).normalized()
        normals[a] = normals[b] = normal
    for v, left, right, t in gaps:
        normals[v] = normals[left].lerp(normals[right], t).normalized()
    corner_blends = {}
    if factor == 0:
        return normals, corner_blends
    for ring, previous, following in neighbor_rings(normals, rings):
        for v in following:
            parents = [e.other_vert(v) for e in v.link_edges if e.other_vert(v) in previous]
            average = sum((normals[p] for p in parents), Vector((0, 0, 0))) / len(parents)
            influence = factor / ring
            normals[v] = v.normal.lerp(average, influence).normalized()
            corner_blends[v] = (average, influence)
    return normals, corner_blends


def write_normals(mesh, normals, corner_blends):
    # Mesh custom normals must be written after the edit BMesh has been flushed.
    bpy.ops.object.mode_set(mode='OBJECT')
    try:
        if hasattr(mesh, "use_auto_smooth"):
            mesh.use_auto_smooth = True
        original = []
        if mesh.has_custom_normals or corner_blends:
            if hasattr(mesh, "corner_normals"):
                original = [n.vector.copy() for n in mesh.corner_normals]
            else:
                mesh.calc_normals_split()
                original = [loop.normal.copy() for loop in mesh.loops]
        values = original.copy() if mesh.has_custom_normals else [(0, 0, 0)] * len(mesh.loops)
        for loop in mesh.loops:
            index = loop.vertex_index
            if index in corner_blends:
                average, influence = corner_blends[index]
                values[loop.index] = original[loop.index].lerp(average, influence).normalized()
            elif index in normals:
                values[loop.index] = normals[index]
        mesh.normals_split_custom_set(values)
        mesh.update()
    finally:
        bpy.ops.object.mode_set(mode='EDIT')


def postprocess(bm, pairs, gaps, merge_dist):
    weld = {a: b for a, b in pairs.items() if (a.co - b.co).length <= merge_dist}
    seam = set(pairs.values()) | (set(pairs) - weld.keys()) | {v for v, *_ in gaps}
    bmesh.ops.weld_verts(bm, targetmap=weld)
    local = set(seam)
    for _, _, following in neighbor_rings(seam, 2):
        local.update(following)
    faces = {f for v in local for f in v.link_faces}
    for f in faces:
        f.smooth = True
    bmesh.ops.triangulate(bm, faces=[f for f in faces if len(f.verts) > 3])
    bm.normal_update()
    return local, len(weld)


def align_edge_loops(context, falloff_type='SMOOTH', falloff_radius_factor=10.0,
                     apply_falloff=True, smooth_weights_enabled=False,
                     weight_smooth_factor=0.5, weight_smooth_rings=10,
                     smooth_normals_enabled=False, normal_smooth_factor=0.5,
                     normal_smooth_rings=10, postprocess_enabled=False,
                     merge_dist=0.001, weight_seam_strength=1.0):
    obj = context.edit_object
    if not obj or obj.type != 'MESH':
        return False, "Select a mesh in Edit Mode"
    mesh = obj.data
    bm = bmesh.from_edit_mesh(mesh)
    bm.verts.index_update()
    try:
        source, target, closed = ordered_loops(bm)
        pairs, gaps = pair_loops(source, target, closed)
    except ValueError as exc:
        return False, str(exc)
    destinations = {a: b.co.copy() for a, b in pairs.items()}
    destinations.update({v: left.co.lerp(right.co, t) for v, left, right, t in gaps})
    parts = [f"Aligned {len(source)} to fixed {len(target)}"]
    if apply_falloff:
        offsets = {v: dest - v.co for v, dest in destinations.items()}
        _, length = arc_lengths(source, closed)
        radius = length * falloff_radius_factor / (len(source) if closed else len(source) - 1)
        local = falloff_offsets(source, target, offsets, radius, FALLOFF_FUNCTIONS[falloff_type])
        for v, offset in local.items():
            v.co += offset
        parts.append(f"{len(local)} falloff")
    for v, destination in destinations.items():
        v.co = destination

    if smooth_weights_enabled:
        parts.append(smooth_weights(bm, obj, pairs, gaps, weight_smooth_rings,
                                    weight_smooth_factor, weight_seam_strength))
    bm.normal_update()
    normals = {}
    corner_blends = {}
    if smooth_normals_enabled:
        normals, corner_blends = seam_normals(pairs, gaps, normal_smooth_rings, normal_smooth_factor)
        parts.append("normals")
    if postprocess_enabled:
        local, welded = postprocess(bm, pairs, gaps, merge_dist)
        for v in local:
            normals.setdefault(v, v.normal.copy())
        parts.append(f"{welded} pairs welded, local faces triangulated")
    bm.verts.index_update()
    indexed = {v.index: n for v, n in normals.items() if v.is_valid}
    for elements in (bm.faces, bm.edges, bm.verts):
        for element in elements:
            if element.select:
                element.select_set(False)
    bm.select_history.clear()
    bmesh.update_edit_mesh(mesh, destructive=postprocess_enabled)
    if indexed:
        indexed_blends = {v.index: blend for v, blend in corner_blends.items() if v.is_valid}
        write_normals(mesh, indexed, indexed_blends)
    return True, ", ".join(parts)


def split_uv_layers(edge, layers):
    """Compare both ends of a shared edge in every UV map."""
    sides = list(edge.link_loops)
    if len(sides) < 2:
        return
    first = edge.verts[0]
    for layer in layers:
        reference = None
        for loop in sides:
            a, b = loop, loop.link_loop_next
            if a.vert != first:
                a, b = b, a
            coords = tuple(a[layer].uv), tuple(b[layer].uv)
            if reference is not None and coords != reference:
                yield layer.name
                break
            reference = coords


def reduction_anchors(bm, source, pairs, closed):
    """Keep UV cuts, pins and seam junctions while meeting the target count."""
    layers = list(bm.loops.layers.uv.values())
    next_verts = source[1:] + (source[:1] if closed else [])
    edges = [bm.edges.get((a, b)) for a, b in zip(source, next_verts)]
    ring_edges = set(edges)
    cuts = [set(split_uv_layers(edge, layers)) for edge in edges]
    required = set()
    for i, v in enumerate(source):
        if not closed and i in (0, len(source) - 1):
            required.add(i)
        elif edges[i - 1].seam != edges[i].seam or cuts[i - 1] != cuts[i]:
            required.add(i)
        elif any(e.seam or any(split_uv_layers(e, layers)) for e in v.link_edges if e not in ring_edges):
            required.add(i)
        elif any(loop[layer].pin_uv for loop in v.link_loops for layer in layers):
            required.add(i)
    if len(required) > len(pairs):
        raise ValueError(f"UV cuts, seam marks, pins and endpoints require {len(required)} "
                         f"vertices; target has {len(pairs)}")

    kept = {i for i, v in enumerate(source) if v in pairs}
    missing = sorted(required - kept)
    if missing:
        positions, length = arc_lengths(source, closed)
        movable = sorted(kept - required)
        for i in missing:
            at = bisect_left(movable, i)
            candidates = [j for j in (at - 1, at) if 0 <= j < len(movable)]
            if closed:
                candidates.extend((0, len(movable) - 1))

            def distance(j):
                span = abs(positions[movable[j]] - positions[i])
                return min(span, length - span) if closed else span

            kept.remove(movable.pop(min(candidates, key=distance)))
            kept.add(i)

    ordered = sorted(kept)
    marked = [(source[i], source[j]) for i, j in
              zip(ordered, ordered[1:] + (ordered[:1] if closed else [])) if edges[i].seam]
    return [v for i, v in enumerate(source) if i not in kept], marked


def corner_uvs(vertex, layers):
    return tuple({(tuple(loop[layer].uv), loop[layer].pin_uv) for loop in vertex.link_loops}
                 for layer in layers)


def reduce_loops_cmd(context):
    obj = context.edit_object
    if not obj or obj.type != 'MESH':
        return False, "Select a mesh in Edit Mode"
    bm = bmesh.from_edit_mesh(obj.data)
    try:
        source, target, closed = ordered_loops(bm)
        if len(source) == len(target):
            return False, "Loops already have equal counts"
        pairs, _ = pair_loops(source, target, closed)
        remove, marked = reduction_anchors(bm, source, pairs, closed)
    except ValueError as exc:
        return False, str(exc)
    bm.verts.index_update()
    # Dissolve can also change adjacent topology. Check the actual operation
    # on a disposable copy before touching the user's edit mesh.
    trial = bm.copy()
    try:
        trial.verts.ensure_lookup_table()
        removed = set(remove)
        kept = [trial.verts[v.index] for v in source if v not in removed]
        fixed = [trial.verts[v.index] for v in target]
        doomed = {trial.verts[v.index] for v in remove}
        layers = list(trial.loops.layers.uv.values())
        before = {}
        if layers:
            affected = {neighbor for v in doomed for face in v.link_faces for neighbor in face.verts}
            before = {v: corner_uvs(v, layers) for v in affected - doomed}
        bmesh.ops.dissolve_verts(trial, verts=[trial.verts[v.index] for v in remove])
        if any(not v.is_valid or corner_uvs(v, layers) != values for v, values in before.items()):
            return False, "Dissolve would change UV coordinates or pins on surviving vertices"
        if len(trial.verts) != len(bm.verts) - len(remove):
            return False, "Dissolve would remove vertices outside the reduction"
        for chain in (kept, fixed):
            if not all(v.is_valid for v in chain):
                return False, "Dissolve would remove a required seam vertex"
            ends = chain[1:] + (chain[:1] if closed else [])
            if any(trial.edges.get((a, b)) is None for a, b in zip(chain, ends)):
                return False, "Dissolve would break a seam edge"
    except (RuntimeError, ValueError) as exc:
        return False, f"Cannot dissolve this selection: {exc}"
    finally:
        trial.free()
    bmesh.ops.dissolve_verts(bm, verts=remove)
    for a, b in marked:
        bm.edges.get((a, b)).seam = True
    # Carry the fixed side across the Reduce -> Align workflow, including edge mode.
    for original in (source, target):
        chain = [v for v in original if v.is_valid]
        for v in chain:
            v.select_set(True)
        for left, right in zip(chain, chain[1:] + (chain[:1] if closed else [])):
            bm.edges.get((left, right)).select_set(True)
    active = bm.edges.get((target[0], target[1])) if context.tool_settings.mesh_select_mode[1] else target[0]
    if active in bm.select_history:
        bm.select_history.remove(active)
    bm.select_history.add(active)
    bmesh.update_edit_mesh(obj.data)
    return True, f"Reduced {len(source)} to {len(target)}; target loop is active"


def register(): pass
def unregister(): pass
