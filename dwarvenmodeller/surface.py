"""Points on a surface: where to pluck from, and where to scatter a flock. Pure geometry on triangles, so it works on any shape.

DM winds its triangles so that cross(b - a, c - a) points INWARD (measured on a sphere, a cube and a cylinder); the outward normal
of a triangle is therefore the negative of that cross product.
"""
from __future__ import annotations
import bisect, math

__all__ = ['outward_faces', 'scatter_points', 'facing_point', 'reach_along', 'extent_toward', 'nearest_approach', 'closest_surface_point', 'plane_to_local', 'plane_to_world', 'enclosed_volume']


def _sub(p, q): return (p[0] - q[0], p[1] - q[1], p[2] - q[2])
def _dot(p, q): return p[0] * q[0] + p[1] * q[1] + p[2] * q[2]


def outward_faces(tris):
    """[(a, b, c, outward unit normal, area)] for every non-degenerate triangle (world space)."""
    faces = []
    for a, b, c in tris:
        u, v = _sub(b, a), _sub(c, a)
        cx, cy, cz = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
        length = math.sqrt(cx * cx + cy * cy + cz * cz)
        if length < 1e-12: continue
        faces.append((a, b, c, (-cx / length, -cy / length, -cz / length), length / 2))
    return faces


def scatter_points(faces, count, rng, direction=None, spread_deg=90.0):
    """`count` random points on the surface as [(point, outward normal)], uniform by area, using the random generator `rng`.
    With a `direction`, only triangles whose normal lies within `spread_deg` of it are used (90 = the whole side that faces that way)."""
    if direction is not None:
        keep = math.cos(math.radians(spread_deg)) - 1e-9
        faces = [f for f in faces if _dot(f[3], direction) >= keep]
    if not faces: raise ValueError("nothing on that surface faces that way")
    cumulative, total = [], 0.0
    for f in faces:
        total += f[4]; cumulative.append(total)
    out = []
    for _ in range(count):
        a, b, c, normal, _area = faces[min(bisect.bisect_left(cumulative, rng.random() * total), len(faces) - 1)]
        u, v = rng.random(), rng.random()
        if u + v > 1: u, v = 1 - u, 1 - v
        ab, ac = _sub(b, a), _sub(c, a)
        out.append((tuple(a[i] + u * ab[i] + v * ac[i] for i in range(3)), normal))
    return out


def facing_point(faces, direction):
    """The point of the surface that faces `direction` most squarely, and its outward normal. Where a whole face faces that way
    (the top of a block) it is the middle of that face; on a curve it is the highest vertex. The normal is that of the best
    facing triangles around it, so a sphere gives a radial normal and a block gives its face normal."""
    reach = [(_dot(p, direction), p) for f in faces for p in f[:3]]
    top = max(r for r, _ in reach); span = (top - min(r for r, _ in reach)) or 1.0
    tied = [p for r, p in reach if r >= top - 1e-6 * span]
    point = tuple(sum(p[i] for p in tied) / len(tied) for i in range(3))
    touching = [f for f in faces if any(p in tied for p in f[:3])]
    best = max(_dot(f[3], direction) for f in touching)
    sel = [f for f in touching if _dot(f[3], direction) >= best - 1e-6]
    nx, ny, nz = (sum(f[3][i] * f[4] for f in sel) for i in range(3))
    length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return point, (nx / length, ny / length, nz / length)


def reach_along(tris, origin, direction):
    """How far from `origin` a line along the unit `direction` runs before it LEAVES the shape (the farthest place it crosses the
    surface), or None when it never touches it. `tris` are world triangles; winding does not matter. This is where 'press along
    that line' meets the surface of a cube, a cylinder or anything else, which the bounding sphere is not (it is the surface
    only for a sphere)."""
    best = None
    ox, oy, oz = origin; dx, dy, dz = direction
    for a, b, c in tris:
        e1 = _sub(b, a); e2 = _sub(c, a)
        px, py, pz = dy * e2[2] - dz * e2[1], dz * e2[0] - dx * e2[2], dx * e2[1] - dy * e2[0]
        det = e1[0] * px + e1[1] * py + e1[2] * pz
        if abs(det) < 1e-12: continue                                   # the line runs parallel to this triangle
        t0 = (ox - a[0], oy - a[1], oz - a[2])
        u = (t0[0] * px + t0[1] * py + t0[2] * pz) / det
        if u < -1e-9 or u > 1 + 1e-9: continue
        qx, qy, qz = t0[1] * e1[2] - t0[2] * e1[1], t0[2] * e1[0] - t0[0] * e1[2], t0[0] * e1[1] - t0[1] * e1[0]
        v = (dx * qx + dy * qy + dz * qz) / det
        if v < -1e-9 or u + v > 1 + 1e-9: continue
        t = (e2[0] * qx + e2[1] * qy + e2[2] * qz) / det
        if t > 1e-9 and (best is None or t > best): best = t
    return best


def extent_toward(tris, centre, direction):
    """How far the shape reaches from `centre` toward the unit `direction` (its farthest point that way), or None for no
    triangles. For a shape pressed into another this is its own depth in the pressing direction: half a cube's side when a face
    leads, more when an edge does, the radius for a ball."""
    best = None
    for tri in tris:
        for p in tri:
            r = (p[0] - centre[0]) * direction[0] + (p[1] - centre[1]) * direction[1] + (p[2] - centre[2]) * direction[2]
            if best is None or r > best: best = r
    return best


def _closest_on_triangle(p, a, b, c):
    """The point of triangle abc nearest to p (Ericson, Real-Time Collision Detection 5.1.5)."""
    ab, ac, ap = _sub(b, a), _sub(c, a), _sub(p, a)
    d1, d2 = _dot(ab, ap), _dot(ac, ap)
    if d1 <= 0 and d2 <= 0: return a
    bp = _sub(p, b); d3, d4 = _dot(ab, bp), _dot(ac, bp)
    if d3 >= 0 and d4 <= d3: return b
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        v = d1 / (d1 - d3); return (a[0] + v * ab[0], a[1] + v * ab[1], a[2] + v * ab[2])
    cp = _sub(p, c); d5, d6 = _dot(ab, cp), _dot(ac, cp)
    if d6 >= 0 and d5 <= d6: return c
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        w = d2 / (d2 - d6); return (a[0] + w * ac[0], a[1] + w * ac[1], a[2] + w * ac[2])
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); bc = _sub(c, b); return (b[0] + w * bc[0], b[1] + w * bc[1], b[2] + w * bc[2])
    den = 1.0 / (va + vb + vc); v, w = vb * den, vc * den
    return (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)


def _dist(p, q): return _dot(_sub(p, q), _sub(p, q)) ** 0.5


def _segment_gap(p1, q1, p2, q2):
    """Shortest distance between segments p1q1 and p2q2 (Ericson 5.1.9)."""
    d1, d2, r = _sub(q1, p1), _sub(q2, p2), _sub(p1, p2)
    a, e, f = _dot(d1, d1), _dot(d2, d2), _dot(d2, r)
    clamp = lambda x: 0.0 if x < 0 else 1.0 if x > 1 else x
    if a <= 1e-12 and e <= 1e-12: return _dist(p1, p2)
    if a <= 1e-12: s, t = 0.0, clamp(f / e)
    else:
        c = _dot(d1, r)
        if e <= 1e-12: t, s = 0.0, clamp(-c / a)
        else:
            b = _dot(d1, d2); den = a * e - b * b
            s = clamp((b * f - c * e) / den) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0: t, s = 0.0, clamp(-c / a)
            elif t > 1: t, s = 1.0, clamp((b - c) / a)
    c1 = (p1[0] + d1[0] * s, p1[1] + d1[1] * s, p1[2] + d1[2] * s); c2 = (p2[0] + d2[0] * t, p2[1] + d2[1] * t, p2[2] + d2[2] * t)
    return _dist(c1, c2)


def _triangle_gap(ta, tb):
    """Shortest distance between two triangles that do not cross: a corner of one to the face of the other, or an edge to an edge."""
    best = min(_dist(v, _closest_on_triangle(v, *tb)) for v in ta)
    best = min(best, min(_dist(v, _closest_on_triangle(v, *ta)) for v in tb))
    for i in range(3):
        for j in range(3):
            best = min(best, _segment_gap(ta[i], ta[(i + 1) % 3], tb[j], tb[(j + 1) % 3]))
    return best


def _box(tri):
    return (min(p[0] for p in tri), min(p[1] for p in tri), min(p[2] for p in tri), max(p[0] for p in tri), max(p[1] for p in tri), max(p[2] for p in tri))


def _box_gap(a, b):
    dx, dy, dz = max(0.0, b[0] - a[3], a[0] - b[3]), max(0.0, b[1] - a[4], a[1] - b[4]), max(0.0, b[2] - a[5], a[2] - b[5])
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def nearest_approach(tris_a, tris_b):
    """The shortest distance between the SURFACES of two shapes that do not overlap (world triangles each), or None when either has
    no triangles. Exact: the closest pair of points is always corner-to-face or edge-to-edge, and both are tried. A cheap upper
    bound from a spread of corners lets almost every triangle pair be skipped by its bounding box. For shapes that overlap there is
    no gap: ask collision.meshes_overlap first."""
    if not tris_a or not tris_b: return None
    spread = lambda tris: sorted({v for t in tris for v in t})[::max(1, len({v for t in tris for v in t}) // 400)]
    va, vb = spread(tris_a), spread(tris_b)
    best = min(_dist(p, q) for p in va for q in vb)
    boxes_a, boxes_b = [(_box(t), t) for t in tris_a], [(_box(t), t) for t in tris_b]
    whole = lambda bx: (min(b[0][0] for b in bx), min(b[0][1] for b in bx), min(b[0][2] for b in bx),
                        max(b[0][3] for b in bx), max(b[0][4] for b in bx), max(b[0][5] for b in bx))
    wa, wb = whole(boxes_a), whole(boxes_b)
    near_a = [x for x in boxes_a if _box_gap(x[0], wb) < best]           # only triangles that could be within the bound of the other shape
    near_b = [x for x in boxes_b if _box_gap(x[0], wa) < best]
    for ba, ta in near_a:
        for bb, tb in near_b:
            if _box_gap(ba, bb) >= best: continue
            g = _triangle_gap(ta, tb)
            if g < best: best = g
    return best


def closest_surface_point(tris, point, centre):
    """(surface point, unit normal) of the shape's REAL surface nearest `point`, or None for no triangles. The normal points from
    the surface toward `point` (so it is the outward normal for a point outside the shape, whether the nearest spot is a face, an edge
    or a corner); for a point that is ON the surface it is the face's normal turned away from `centre`."""
    best, best_d, best_tri = None, None, None
    for tri in tris:
        cp = _closest_on_triangle(point, *tri)
        d = _dist(point, cp)
        if best_d is None or d < best_d: best, best_d, best_tri = cp, d, tri
    if best is None: return None
    if best_d > 1e-9:
        return best, tuple((point[i] - best[i]) / best_d for i in range(3))
    a, b, c = best_tri; e1, e2 = _sub(b, a), _sub(c, a)
    n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]); ln = _dot(n, n) ** 0.5 or 1.0
    n = tuple(v / ln for v in n)
    return best, (n if _dot(n, _sub(best, centre)) >= 0 else tuple(-v for v in n))


def _linear_part(m): return [[m[r][c] for c in range(3)] for r in range(3)]


def _inverse3(a):
    """Inverse of a 3x3 matrix by cofactors; ValueError when it has no inverse (a shape scaled to nothing on some axis)."""
    c = [[a[(j + 1) % 3][(i + 1) % 3] * a[(j + 2) % 3][(i + 2) % 3] - a[(j + 1) % 3][(i + 2) % 3] * a[(j + 2) % 3][(i + 1) % 3] for j in range(3)] for i in range(3)]
    det = a[0][0] * c[0][0] + a[0][1] * c[1][0] + a[0][2] * c[2][0]
    if abs(det) < 1e-12: raise ValueError("the shape is scaled to nothing along one axis, so a cut plane has no meaning on it")
    return [[c[i][j] / det for j in range(3)] for i in range(3)]


def plane_to_local(m, n, off):
    """A world plane (keep n.p <= off) as the same plane in the frame of the shape whose 4x4 world matrix rows are `m`:
    (normal, offset) keeping normal.p <= offset for points p in the shape's OWN coordinates. The normal is NOT a unit vector when the
    shape is scaled; that is correct and kept (it only matters that the two sides stay the same)."""
    a = _linear_part(m); t = (m[0][3], m[1][3], m[2][3])
    nl = tuple(sum(a[r][c] * n[r] for r in range(3)) for c in range(3))              # A transposed times n
    return nl, off - (n[0] * t[0] + n[1] * t[1] + n[2] * t[2])


def plane_to_world(m, nl, dl):
    """The reverse of plane_to_local: a plane given in the shape's own frame as a unit world normal and offset (keep n.p <= off).
    A normal is carried by the INVERSE TRANSPOSE of the shape's linear part: a plain transform tilts the plane when the scale differs
    by axis."""
    inv = _inverse3(_linear_part(m)); t = (m[0][3], m[1][3], m[2][3])
    n = tuple(sum(inv[r][c] * nl[r] for r in range(3)) for c in range(3))              # inverse transposed times nl
    off = dl + n[0] * t[0] + n[1] * t[1] + n[2] * t[2]
    ln = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
    return tuple(v / ln for v in n), off / ln


def enclosed_volume(tris):
    """The volume a closed set of triangles encloses (signed tetrahedra from the origin; the sign only says which way they are wound,
    so the absolute value is returned). 0.0 for no triangles."""
    total = 0.0
    for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in tris:
        total += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6.0
    return abs(total)
