"""DwarvenModeller -- do two triangle meshes overlap?  Pure Python (DM depends on Pillow and vtracer only).

A mesh is a list of triangles ((x,y,z), (x,y,z), (x,y,z)) and both meshes must be in the same space.
"Overlap" means the SOLIDS share volume. Surfaces that only touch (flush faces, a shared edge, a shared corner, a
tangent point) are NOT an overlap, because DM's whole point is putting shapes against each other.

Solids that share volume do it in one of two ways, and each has its own test:
  1. their surfaces cross: some edge of one mesh passes through the INSIDE of a triangle of the other;
  2. one is inside the other with no crossing (a bead inside a big sphere): a point of one is inside the other.

Exact coincidences: DM scenes are full of symmetric shapes on the axes, so an edge of one mesh often crosses the other
exactly ON one of its edges, which a strict "inside the triangle" test would miss. Mesh b is therefore shifted by a
tiny, irrational-direction offset (_NUDGE, far below the contact tolerance) before the crossing tests: genuine
overlaps then cross inside faces, while genuine contact stays below the tolerance and is still ignored.

Speed: only triangles that reach into the overlap of the two bounding boxes can cross, and those are binned in a
coarse grid so each edge only meets nearby triangles. The first crossing found ends the search.
"""
import math

__all__ = ['meshes_overlap']

_REL = 1e-7          # contact tolerance, as a fraction of the size of the shapes: shallower than this is touching
_NUDGE = 1e-8        # how far one mesh is shifted to break exact coincidences, as a fraction of size (far below _REL)
_EDGE = 1e-12        # how close to a triangle's own edge a crossing may be and still count as inside the triangle
_NUDGE_DIR = (0.37136, 0.57136, 0.73136)
_RAYS = ((0.5773, 0.3715, 0.7253), (-0.4142, 0.8203, 0.3918), (0.2742, -0.5301, -0.8038))


def _prep(mesh):
    """Each triangle as (a, b, c, e1, e2): its corners plus the two edge vectors from a, computed once."""
    return [(a, b, c, (b[0] - a[0], b[1] - a[1], b[2] - a[2]), (c[0] - a[0], c[1] - a[1], c[2] - a[2])) for a, b, c in mesh]


def _bounds(tris):
    xs = [v[0] for t in tris for v in t[:3]]; ys = [v[1] for t in tris for v in t[:3]]; zs = [v[2] for t in tris for v in t[:3]]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _tri_box(t):
    a, b, c = t[0], t[1], t[2]
    return (min(a[0], b[0], c[0]), min(a[1], b[1], c[1]), min(a[2], b[2], c[2]),
            max(a[0], b[0], c[0]), max(a[1], b[1], c[1]), max(a[2], b[2], c[2]))


def _in_box(p, box, tol):
    return all(box[0][i] - tol <= p[i] <= box[1][i] + tol for i in range(3))


def _segment_crosses_triangle(p, d, length, tri, tol):
    """Where along the segment from p by d (length `length`) it passes through the INTERIOR of the triangle, at least
    `tol` from both of its ends, as 0..1; None if it does not. (Moller-Trumbore, arithmetic inlined: this runs
    millions of times.) Grazing and edge-on-face contact are not crossings."""
    (ax, ay, az), _b, _c, (e1x, e1y, e1z), (e2x, e2y, e2z) = tri
    dx, dy, dz = d
    hx = dy * e2z - dz * e2y; hy = dz * e2x - dx * e2z; hz = dx * e2y - dy * e2x
    det = e1x * hx + e1y * hy + e1z * hz
    if -1e-12 * length * math.sqrt((e1x * e1x + e1y * e1y + e1z * e1z) * (e2x * e2x + e2y * e2y + e2z * e2z)) <= det <= 1e-12 * length * math.sqrt((e1x * e1x + e1y * e1y + e1z * e1z) * (e2x * e2x + e2y * e2y + e2z * e2z)):
        return None                                                               # parallel to the face
    inv = 1.0 / det; sx = p[0] - ax; sy = p[1] - ay; sz = p[2] - az
    u = inv * (sx * hx + sy * hy + sz * hz)
    if u <= _EDGE or u >= 1 - _EDGE: return None
    qx = sy * e1z - sz * e1y; qy = sz * e1x - sx * e1z; qz = sx * e1y - sy * e1x
    v = inv * (dx * qx + dy * qy + dz * qz)
    if v <= _EDGE or u + v >= 1 - _EDGE: return None
    t = inv * (e2x * qx + e2y * qy + e2z * qz)                                    # position along the segment, 0..1
    margin = tol / length
    return t if margin < t < 1 - margin else None


def _inside(point, mesh, box, tol):
    """Is `point` inside the solid `mesh` (whose bounding box is `box`)? True or False only when three different rays
    agree; None when they do not (the point is on the surface or too close to tell), so a point merely touching
    never counts as inside. A hit closer than `tol` is ignored, which is what makes a point only a hair inside
    ambiguous instead of 'inside'."""
    if not _in_box(point, box, tol): return False
    px, py, pz = point; votes = set()
    for dx, dy, dz in _RAYS:
        n = 0
        for (ax, ay, az), _b, _c, (e1x, e1y, e1z), (e2x, e2y, e2z) in mesh:
            hx = dy * e2z - dz * e2y; hy = dz * e2x - dx * e2z; hz = dx * e2y - dy * e2x
            det = e1x * hx + e1y * hy + e1z * hz
            if -1e-14 < det < 1e-14: continue
            inv = 1.0 / det; sx = px - ax; sy = py - ay; sz = pz - az
            u = inv * (sx * hx + sy * hy + sz * hz)
            if u < 0 or u > 1: continue
            qx = sy * e1z - sz * e1y; qy = sz * e1x - sx * e1z; qz = sx * e1y - sy * e1x
            v = inv * (dx * qx + dy * qy + dz * qz)
            if v < 0 or u + v > 1: continue
            if inv * (e2x * qx + e2y * qy + e2z * qz) > tol: n += 1
        votes.add(n & 1)
        if len(votes) > 1: return None
    return votes.pop() == 1


def _box_inside(inner, outer, tol):
    return all(inner[0][i] >= outer[0][i] - tol and inner[1][i] <= outer[1][i] + tol for i in range(3))


def _sample_points(mesh):
    """Points of the solid worth testing for 'is it inside the other': the average of its vertices (inside for any
    reasonable shape, and the one that still works when two surfaces coincide exactly), then a few spread vertices."""
    verts = [v for t in mesh for v in t[:3]]; n = len(verts)
    mean = (sum(v[0] for v in verts) / n, sum(v[1] for v in verts) / n, sum(v[2] for v in verts) / n)
    step = max(1, n // 6)
    return [mean] + verts[::step][:6]


def _surface_samples(tris, centre, cap=120):
    """Points on the surface of a mesh worth testing as 'inside the other solid': triangle centres and vertices,
    nearest to `centre` (the middle of where the two shapes' boxes overlap) first, at most `cap` of them."""
    pts = {((t[0][0] + t[1][0] + t[2][0]) / 3, (t[0][1] + t[1][1] + t[2][1]) / 3, (t[0][2] + t[1][2] + t[2][2]) / 3) for t in tris}
    pts.update(v for t in tris for v in t[:3])
    return sorted(pts, key=lambda p: (p[0] - centre[0]) ** 2 + (p[1] - centre[1]) ** 2 + (p[2] - centre[2]) ** 2)[:cap]


def _crossing(edge_tris, face_tris, whole, whole_box, lo, hi, tol):
    """2 = an edge of edge_tris crosses the inside of a triangle of face_tris AND is witnessed inside `whole` (a sure
    overlap); 1 = some edge crosses a face but no witness was deep enough (an overlap, or only contact seen through
    the nudge: ask the surface samples); 0 = no crossing. A crossing only counts with a WITNESS: a point on that edge,
    just either side of the crossing, inside `whole` by more than the contact tolerance. Without it, a shape nudged a
    hair into another it merely touches would have edges lying inside it at a depth of 1e-8 and read as an overlap.
    Face triangles are binned in a coarse grid over the box lo..hi so each edge only meets nearby triangles."""
    if not edge_tris or not face_tris: return 0
    crossed = 0
    span = max(hi[i] - lo[i] for i in range(3))
    boxes = [_tri_box(t) for t in face_tris]
    mean_extent = sum(max(b[3] - b[0], b[4] - b[1], b[5] - b[2]) for b in boxes) / len(boxes)
    cell = max(mean_extent, span / 24.0, 1e-9)
    origin = (lo[0] - tol, lo[1] - tol, lo[2] - tol)
    cells = lambda lo_, hi_: [range(int((lo_[i] - origin[i]) // cell), int((hi_[i] - origin[i]) // cell) + 1) for i in range(3)]
    grid = {}
    for t, b in zip(face_tris, boxes):
        ri, rj, rk = cells(b[:3], b[3:])
        for i in ri:
            for j in rj:
                for k in rk: grid.setdefault((i, j, k), []).append(t)
    seen = set()
    for t in edge_tris:
        for p, q in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            key = (p, q) if p <= q else (q, p)
            if key in seen: continue
            seen.add(key)
            d = (q[0] - p[0], q[1] - p[1], q[2] - p[2]); reach = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])
            if reach <= tol: continue
            rx, ry, rz = cells((min(p[0], q[0]), min(p[1], q[1]), min(p[2], q[2])), (max(p[0], q[0]), max(p[1], q[1]), max(p[2], q[2])))
            tried = set()
            for i in rx:
                for j in ry:
                    for k in rz:
                        for f in grid.get((i, j, k), ()):
                            if id(f) in tried: continue
                            tried.add(id(f))
                            t0 = _segment_crosses_triangle(p, d, reach, f, tol)
                            if t0 is None: continue
                            crossed = 1
                            near_crossing = [t0 + sign * k_ * tol / reach for k_ in (1e2, 1e4) for sign in (1, -1)]
                            for w in near_crossing + [0.5 * t0, 0.5 * (1 + t0)]:      # just inside the crossing, then halves
                                if 0 < w < 1 and _inside((p[0] + w * d[0], p[1] + w * d[1], p[2] + w * d[2]), whole, whole_box, tol): return 2
    return crossed


def meshes_overlap(a, b):
    """True when the solids of the two meshes share volume (touching surfaces do not count)."""
    if not a or not b: return False
    box_a, box_b = _bounds(a), _bounds(b)
    size = max(max(box_a[1][i] - box_a[0][i], box_b[1][i] - box_b[0][i]) for i in range(3))
    tol = _REL * max(size, 1e-9)
    shift = tuple(_NUDGE * max(size, 1e-9) * c for c in _NUDGE_DIR)
    b = [tuple((v[0] + shift[0], v[1] + shift[1], v[2] + shift[2]) for v in t) for t in b]
    a, b = _prep(a), _prep(b)
    box_b = _bounds(b)
    lo = tuple(max(box_a[0][i], box_b[0][i]) for i in range(3)); hi = tuple(min(box_a[1][i], box_b[1][i]) for i in range(3))
    if any(hi[i] < lo[i] - tol for i in range(3)): return False
    near = lambda t: (lambda bx: all(bx[i] <= hi[i] + tol and bx[i + 3] >= lo[i] - tol for i in range(3)))(_tri_box(t))
    ca = [t for t in a if near(t)]; cb = [t for t in b if near(t)]
    crossed = max(_crossing(ca, cb, b, box_b, lo, hi, tol), _crossing(cb, ca, a, box_a, lo, hi, tol))
    if crossed == 2: return True                                       # an edge passes deep into the other solid
    if crossed == 1:                                                   # surfaces cross, but only shallowly at edges:
        centre = tuple((lo[i] + hi[i]) / 2 for i in range(3))         # a face centre or vertex deep inside the other?
        for mine, other, obox in ((ca, b, box_b), (cb, a, box_a)):
            if any(_inside(p, other, obox, tol) for p in _surface_samples(mine, centre)): return True
        return False
    if _box_inside(box_a, box_b, tol) and any(_inside(p, b, box_b, tol) for p in _sample_points(a)): return True
    if _box_inside(box_b, box_a, tol) and any(_inside(p, a, box_a, tol) for p in _sample_points(b)): return True
    return False
