"""DwarvenModeller -- tessellation: all shape geometry."""
from __future__ import annotations
import math
from collections import Counter
from .constants import *
from .math_utils import *
from .scene import *
# ═════════════════════════════════════════════════════════════════════════════



__all__ = ['_sphere_tris', '_dodecahedron_tris', 'tessellate_object', 'tessellate_scene',
           '_obj_no_children', '_bridge_rings', '_parse_radius_profile',
           '_interp_radius_profile', '_parse_holes', '_parse_profile',
           '_build_profile_points', '_inset_polygon', '_profile_points_to_segments',
           '_boundary_loops', '_bridge_loops', '_is_thickened_closed_prism',
           '_non_manifold_edges', '_pt_key', '_objects_owning_edges', '_swept_point', '_swept_ring',
           '_rotate_point_about_line', '_folded_rail_points']

def _sphere_tris(r, subdivisions=3):
    """
    Tessellate a unit sphere by icosahedron subdivision.
    Returns triangles in LOCAL space (centred at origin, radius r).
    """
    phi = (1 + math.sqrt(5)) / 2
    base = []
    for v in [(-1,phi,0),(1,phi,0),(-1,-phi,0),(1,-phi,0),
              (0,-1,phi),(0,1,phi),(0,-1,-phi),(0,1,-phi),
              (phi,0,-1),(phi,0,1),(-phi,0,-1),(-phi,0,1)]:
        l = math.sqrt(sum(x*x for x in v))
        base.append(tuple(x/l for x in v))
    faces = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),
             (1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),
             (3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),
             (4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
    verts = list(base); cache = {}
    def mid(i, j):
        key = (min(i,j), max(i,j))
        if key in cache: return cache[key]
        v1, v2 = verts[i], verts[j]
        m = tuple((a+b)/2 for a,b in zip(v1,v2))
        l = math.sqrt(sum(x*x for x in m))
        verts.append(tuple(x/l for x in m))
        cache[key] = len(verts)-1; return cache[key]
    for _ in range(subdivisions):
        nf = []
        for a,b,c in faces:
            ab=mid(a,b); bc=mid(b,c); ca=mid(c,a)
            nf += [(a,ab,ca),(b,bc,ab),(c,ca,bc),(ab,bc,ca)]
        faces = nf
    return [((verts[a][0]*r, verts[a][1]*r, verts[a][2]*r),
             (verts[b][0]*r, verts[b][1]*r, verts[b][2]*r),
             (verts[c][0]*r, verts[c][1]*r, verts[c][2]*r))
            for a,b,c in faces]


def _dodecahedron_tris(r):
    """A regular dodecahedron of circumradius r, in LOCAL space, wound outward.

    The 20 vertices are the cube corners plus three golden-ratio rectangles.
    The 12 pentagonal faces face the directions (0,+-1,+-phi) and their cyclic
    permutations (the dual icosahedron's vertices); each face is the 5 vertices
    nearest that direction, ordered by angle around it and fanned into 3
    triangles."""
    phi = (1 + math.sqrt(5)) / 2
    raw = [(s1, s2, s3) for s1 in (1, -1) for s2 in (1, -1) for s3 in (1, -1)]
    for s1 in (1, -1):
        for s2 in (1, -1):
            raw += [(0, s1 * phi, s2 / phi), (s1 / phi, 0, s2 * phi), (s1 * phi, s2 / phi, 0)]
    scale = r / math.sqrt(3)                      # every raw vertex lies sqrt(3) from the centre
    verts = [(x * scale, y * scale, z * scale) for x, y, z in raw]
    normals = []
    for s1 in (1, -1):
        for s2 in (1, -1):
            normals += [(0, s1, s2 * phi), (s1, s2 * phi, 0), (s1 * phi, 0, s2)]
    tris = []
    for n in normals:
        nl = math.sqrt(sum(c * c for c in n)); fd = tuple(c / nl for c in n)
        face = sorted(range(len(verts)), key=lambda i: -sum(verts[i][k] * fd[k] for k in range(3)))[:5]
        # two unit axes lying IN the face plane; angle about fd is then unambiguous
        u_raw = (fd[1] - fd[2], fd[2] - fd[0], fd[0] - fd[1])
        ul = math.sqrt(sum(c * c for c in u_raw)); u = tuple(c / ul for c in u_raw)
        w = (fd[1] * u[2] - fd[2] * u[1], fd[2] * u[0] - fd[0] * u[2], fd[0] * u[1] - fd[1] * u[0])   # fd x u
        face.sort(key=lambda i: math.atan2(sum(verts[i][k] * w[k] for k in range(3)),
                                           sum(verts[i][k] * u[k] for k in range(3))))
        v0 = verts[face[0]]
        for i in range(1, 4):
            tris.append((v0, verts[face[i + 1]], verts[face[i]]))     # DM winding (see WINDING CONVENTION)
    return tris


def _bridge_rings(ra, rb, tv, open_ring=False):
    """Connect two equal-length point rings with a band of quads (each
    emitted as a pair of triangles), matching corner k of ra to corner k
    of rb. This is the one shared primitive underneath every swept-tube
    wall segment: a straight/twisted/curved prism's own interior wall
    segments, its 'merge'/self-weld closing band, and (after resampling
    to equal length) a cross-object 'weld' bridge all reduce to repeated
    calls of this same routine -- one function, one purpose, called from
    several places instead of duplicated.

    open_ring=True skips the final wraparound segment (corner n-1 back
    to corner 0) -- for a genuinely open cross-section (built via
    'bend', two free ends, never a closed polygon), that connection
    doesn't exist and must not be synthesised just because every OTHER
    ring this function has ever been called with happened to be closed.

    Skips any triangle with two near-coincident vertices rather than
    emit it. Not a hypothetical: a bent open profile's own two corners
    can land within floating-point noise (~1e-16) of each other after a
    symmetry-inducing twist (a centred 2-point ribbon under an exact
    180 degree twist, say) even though the two coordinates were computed
    via genuinely different paths (one through the twist-rotation
    formula at one end, the plain untwisted formula at the other) --
    caught by testing a real welded Mobius construction directly, not
    anticipated in advance.
    """
    def _degenerate(a, b, c, eps=1e-9):
        return (abs(a[0]-b[0])<eps and abs(a[1]-b[1])<eps and abs(a[2]-b[2])<eps) or \
               (abs(a[0]-c[0])<eps and abs(a[1]-c[1])<eps and abs(a[2]-c[2])<eps) or \
               (abs(b[0]-c[0])<eps and abs(b[1]-c[1])<eps and abs(b[2]-c[2])<eps)
    n = len(ra)
    out = []
    last = n - 1 if open_ring else n
    for k in range(last):
        k2 = (k+1) % n
        t1 = (tv(*ra[k]),  tv(*ra[k2]), tv(*rb[k]))
        t2 = (tv(*rb[k]),  tv(*ra[k2]), tv(*rb[k2]))
        if not _degenerate(*t1): out.append(t1)
        if not _degenerate(*t2): out.append(t2)
    return out


def _parse_radius_profile(spec):
    """Parse a taper profile spec 'frac:radius,frac:radius,...' into a
    sorted list of (frac, radius) control points."""
    pts = []
    for part in str(spec).split(','):
        part = part.strip()
        if not part: continue
        f, rad = part.split(':')
        pts.append((float(f), float(rad)))
    pts.sort(key=lambda t: t[0])
    if not pts:
        raise ValueError(f"empty radius profile spec: {spec!r}")
    return pts


def _interp_radius_profile(pts, frac):
    """Piecewise-linear lookup; clamps flat beyond the first/last point."""
    if frac <= pts[0][0]: return pts[0][1]
    if frac >= pts[-1][0]: return pts[-1][1]
    for i in range(len(pts) - 1):
        f0, r0 = pts[i]; f1, r1 = pts[i+1]
        if f0 <= frac <= f1:
            t = (frac - f0) / (f1 - f0) if f1 != f0 else 0.0
            return r0 + t * (r1 - r0)
    return pts[-1][1]


def _parse_holes(spec):
    """Parse a holes spec 'frac:angle_deg:radius;frac:angle_deg:radius;...'
    into a list of (frac, angle_deg, radius) tuples. Semicolons separate
    holes, colons separate a hole's own fields (radius= already uses commas
    for taper profiles, so holes uses ';' between entries to stay
    unambiguous when both params are present on the same object)."""
    holes = []
    for part in str(spec).split(';'):
        part = part.strip()
        if not part: continue
        frac_s, angle_s, rad_s = part.split(':')
        holes.append((float(frac_s), float(angle_s), float(rad_s)))
    return holes


def _is_thickened_closed_prism(p):
    """True when a prism's params describe a CLOSED custom bend profile
    with real wall thickness set -- the one case tessellate_object routes
    to the dedicated double-rail (outer+inner) builder instead of the
    ordinary single-rail prism path, so a folded net (box3 and similar)
    comes out as genuine, watertight, printable material rather than a
    surface with nothing on either side of it."""
    return (bool(p.get('profile', '')) and
            bool(float(p.get('profile_closed', 0.0) or 0.0)) and
            bool(p.get('profile_wall', '')))


def _parse_profile(spec):
    """Parse a bend profile spec 'length:turn_deg;length:turn_deg;...'
    (set via the 'bend' op) into a list of (length, turn_deg) segments.
    turn_deg is the turn taken BEFORE laying down that segment, relative
    to the previous heading (0 for the first segment -- no turn before
    the first step). Same ';'-separated, ':'-fielded style as holes, for
    the same reason (radius_profile already uses commas)."""
    segs = []
    for part in str(spec).split(';'):
        part = part.strip()
        if not part: continue
        length_s, turn_s = part.split(':')
        segs.append((float(length_s), float(turn_s)))
    return segs


def _build_profile_points(segments):
    """Turtle-walk a bend profile into a list of (x, z) LOCAL cross-section
    corner points -- the custom-shape counterpart to the regular polygon's
    circle-of-corners formula. Heading starts at +X (matching corner 0's
    angle=0 convention in the regular-polygon case), turns by each
    segment's turn_deg (degrees, same counterclockwise sense as the
    existing cos/sin angle convention elsewhere in this file) before
    laying it down. Produces N+1 points for N segments -- an OPEN
    polyline with two free ends, never auto-closed; closing a bent
    profile into its own loop is a separate, explicit action, not
    automatic, for the same reason 'weld' is never implicit elsewhere in
    this codebase.

    The VERY FIRST segment is centred on local (0, 0) rather than
    starting there -- i.e. its own two endpoints sit at -length/2 and
    +length/2 along the initial heading, not 0 and length. Every
    subsequent segment continues normally (turtle behaviour, unaffected)
    from wherever the walk ends up after that first step.
    Confirmed necessary, not cosmetic: a regular polygon's corners are
    always offset from the spine (radius > 0 always) -- if the walk
    instead started AT (0, 0), that first point would sit exactly ON
    the spine axis for every frac (rotating a point at the origin by
    any angle leaves it at the origin), collapsing a single bend call's
    ribbon into a degenerate fan from the axis to one real edge rather
    than a proper two-sided strip spanning away from the spine on both
    sides -- caught by testing the minimal one-segment ribbon case
    directly, not assumed.
    """
    if not segments:
        return [(0.0, 0.0)]
    first_len, first_turn = segments[0]
    heading = math.radians(first_turn)
    x = -0.5 * first_len * math.cos(heading)
    z = -0.5 * first_len * math.sin(heading)
    pts = [(x, z)]
    x += first_len * math.cos(heading)
    z += first_len * math.sin(heading)
    pts.append((x, z))
    for length, turn_deg in segments[1:]:
        heading += math.radians(turn_deg)
        x += length * math.cos(heading)
        z += length * math.sin(heading)
        pts.append((x, z))
    return pts


def _inset_polygon(points, wall, closed=True):
    """Offset a closed polygon's own edges inward by 'wall' (perpendicular
    distance), returning the new, smaller corner list -- the shape a real
    hollowed wall's cavity actually needs, as opposed to shrinking an
    unrelated scalar radius (which is what a custom bend profile's
    'radius' param always is: the stale, never-set default, confirmed as
    a real bug -- hollowing a folded box's walls silently produced a
    degenerate near-zero-size cavity instead of a genuine thick wall).

    Standard polygon-offset construction: each edge is moved inward
    (perpendicular to its own direction, toward the polygon's centroid
    side) by 'wall'; new corners are the intersections of each pair of
    consecutive offset edges. Only 'closed' polygons are supported --
    an open profile has no enclosed area to inset consistently inward.

    Raises ValueError if 'wall' is large enough relative to the
    polygon's own feature size to invert the shape (detected by
    comparing the inset polygon's signed area winding direction against
    the original's -- a flipped winding is the standard signature of
    over-erosion in polygon offsetting) rather than silently returning
    self-intersecting, backwards-facing geometry.
    """
    n = len(points)
    if n < 3:
        raise ValueError(f"_inset_polygon: need at least 3 points, got {n}")
    cx = sum(p[0] for p in points) / n
    cz = sum(p[1] for p in points) / n

    offset_lines = []
    for i in range(n):
        p0, p1 = points[i], points[(i+1) % n]
        dx, dz = p1[0]-p0[0], p1[1]-p0[1]
        length = math.hypot(dx, dz)
        if length < 1e-9:
            raise ValueError(f"_inset_polygon: zero-length edge at corner {i}")
        dx, dz = dx/length, dz/length
        nx, nz = -dz, dx
        mid = ((p0[0]+p1[0])/2, (p0[1]+p1[1])/2)
        to_c = (cx-mid[0], cz-mid[1])
        if nx*to_c[0] + nz*to_c[1] < 0:
            nx, nz = -nx, -nz
        offset_lines.append(((p0[0]+nx*wall, p0[1]+nz*wall), (dx, dz)))

    def _line_intersect(p1, d1, p2, d2):
        denom = d1[0]*d2[1] - d1[1]*d2[0]
        if abs(denom) < 1e-9:
            return None
        t = ((p2[0]-p1[0])*d2[1] - (p2[1]-p1[1])*d2[0]) / denom
        return (p1[0] + t*d1[0], p1[1] + t*d1[1])

    new_points = []
    for i in range(n):
        prev_line = offset_lines[(i-1) % n]
        this_line = offset_lines[i]
        pt = _line_intersect(prev_line[0], prev_line[1], this_line[0], this_line[1])
        if pt is None:
            raise ValueError(f"_inset_polygon: parallel edges at corner {i}, can't inset")
        new_points.append(pt)

    def _signed_area(pts):
        a = 0.0
        m = len(pts)
        for i in range(m):
            x0, z0 = pts[i]
            x1, z1 = pts[(i+1) % m]
            a += x0*z1 - x1*z0
        return a * 0.5

    if _signed_area(new_points) * _signed_area(points) <= 0:
        raise ValueError(
            f"hollow: wall={wall} is too thick for this profile's own "
            f"feature size -- the inset would invert/self-intersect "
            f"rather than produce a genuine smaller polygon. Reduce wall.")
    return new_points


def _profile_points_to_segments(points):
    """The inverse of _build_profile_points: convert an explicit point
    list back into bend-style (length, turn_deg) segments -- length is
    the distance to the next point, turn_deg is relative to the
    previous heading (0 for the first segment). Used to turn a computed
    inset polygon (raw points) back into the turtle-walk format prism's
    'profile' param actually stores.
    """
    segs = []
    heading = 0.0
    for i in range(len(points) - 1):
        x0, z0 = points[i]
        x1, z1 = points[i+1]
        dx, dz = x1-x0, z1-z0
        length = math.hypot(dx, dz)
        new_heading = math.atan2(dz, dx)
        turn = math.degrees(new_heading - heading)
        turn = (turn + 180) % 360 - 180
        segs.append((length, turn))
        heading = new_heading
    return segs


def _pt_key(v):
    """The rounding that decides when two vertices are 'the same point'. One definition for every watertightness
    check and for the exporters' welding (it used to be written out four times)."""
    return (round(v[0], 6), round(v[1], 6), round(v[2], 6))


def _objects_owning_edges(groups, edges):
    """Which objects the given edges belong to: {label: how many of those edges it has}, most first.
    groups is [(label, triangles)], edges is [(point_a, point_b)] in the same space. Used to tell the user WHICH
    objects a refusal is about instead of 'inspect the object that produced this mesh'."""
    wanted = {frozenset((_pt_key(a), _pt_key(b))) for a, b in edges}
    owners = {}
    for label, tris in groups:
        have = set()
        for tri in tris:
            k = [_pt_key(v) for v in tri]
            have.update(e for e in (frozenset((k[0], k[1])), frozenset((k[1], k[2])), frozenset((k[2], k[0]))) if e in wanted)
        if have: owners[label] = len(have)
    return dict(sorted(owners.items(), key=lambda kv: (-kv[1], kv[0])))


def _non_manifold_edges(tris):
    """Return a list of (point_a, point_b) world-space edges shared by
    THREE OR MORE triangles -- a genuinely invalid mesh state distinct
    from an open boundary (shared by exactly one), and NOT caught by
    _boundary_loops, which only ever looks at count==1 edges and quietly
    ignores anything else. Found by measurement: a redundant duplicate
    quad (two different pieces of code both covering the same patch of
    material) produced count==3 edges that neither _boundary_loops nor
    the STL export guard built on it noticed at all -- a mesh can be
    reported fully watertight (zero open gaps) while still having a
    genuine self-overlapping defect. Same rounding convention as
    _boundary_loops so the two agree on what counts as 'the same point'.
    """
    rk = _pt_key
    undirected_count = Counter()
    orig = {}
    for tri in tris:
        for v in tri:
            k = rk(v)
            if k not in orig: orig[k] = v
        a, b, c = rk(tri[0]), rk(tri[1]), rk(tri[2])
        for u, v in ((a, b), (b, c), (c, a)):
            undirected_count[frozenset((u, v))] += 1
    return [tuple(orig[k] for k in edge)
            for edge, count in undirected_count.items() if count > 2]


def _boundary_loops(tris):
    """Extract ordered boundary vertex loops from a world-space triangle
    soup. A boundary edge is one that appears in exactly one triangle
    (interior edges are always shared by exactly two). Works identically
    whether the boundary came from an unclosed prism end or a pierced
    hole in the middle of a wall -- it only looks at edge-sharing counts,
    no knowledge of how the mesh was built. Returns a list of loops, each
    a list of (x,y,z) world points in loop-walk order.

    Rounds coordinates only to build the internal adjacency map (needed
    so that two vertices meant to be the same point actually compare
    equal); the loop points it RETURNS are the original full-precision
    coordinates, not the rounded ones. Returning pre-rounded coordinates
    caused a real, if subtle, bug: any caller that later rounds again
    (e.g. a downstream watertightness check, possibly at a different
    decimal precision) can round a twice-rounded value to a different
    last digit than it would from the original float, silently splitting
    an edge that should have matched. One rounding pass, at the point
    coordinates actually get compared, is correct; two is not."""
    rk = _pt_key
    undirected_count = Counter()
    directed = []
    orig = {}
    for tri in tris:
        for v in tri:
            k = rk(v)
            if k not in orig: orig[k] = v
        a, b, c = rk(tri[0]), rk(tri[1]), rk(tri[2])
        for u, v in ((a, b), (b, c), (c, a)):
            undirected_count[frozenset((u, v))] += 1
            directed.append((u, v))
    boundary_directed = [(u, v) for u, v in directed
                          if undirected_count[frozenset((u, v))] == 1]
    boundary_next = {}
    branch_points = set()
    for u, v in boundary_directed:
        if u in boundary_next and boundary_next[u] != v:
            # A vertex starting more than one boundary edge -- a plain
            # dict silently keeps only the LAST one seen here, and the
            # walk below then either forms a wrong/shorter loop or drops
            # the vertex's real loop entirely with no error at all. Found
            # this by direct measurement while building the box3 bottom
            # flaps: check_orientability reported real, nonzero boundary
            # edges on a mesh this function reported as fully closed
            # (zero gaps) -- a silent false "watertight" is worse than
            # this function simply refusing to guess.
            branch_points.add(u)
        boundary_next[u] = v
    if branch_points:
        raise ValueError(
            f"_boundary_loops: {len(branch_points)} vertex/vertices start "
            f"more than one boundary edge (a branching, non-simple gap) -- "
            f"refusing to silently pick one and misreport the mesh as more "
            f"closed than it is. This usually means overlapping or "
            f"self-intersecting open geometry rather than a single clean "
            f"hole; inspect the mesh directly rather than trusting a loop "
            f"count here.")
    incoming_count = Counter(boundary_next.values())
    merge_points = {v for v, c in incoming_count.items() if c > 1}
    if merge_points:
        raise ValueError(
            f"_boundary_loops: {len(merge_points)} vertex/vertices receive "
            f"more than one boundary edge -- same reasoning as the "
            f"branch-point check above, mirrored: two separate open "
            f"boundaries meeting at one point is not a simple loop, and "
            f"silently walking only one of them would misreport the gap.")
    loops = []
    seen = set()
    for start in list(boundary_next.keys()):
        if start in seen: continue
        loop = [start]
        seen.add(start)
        cur = boundary_next.get(start)
        while cur is not None and cur != start and cur not in seen:
            loop.append(cur)
            seen.add(cur)
            cur = boundary_next.get(cur)
        if cur != start:
            # A dead end (cur is None, a vertex with no outgoing boundary
            # edge) or a walk into another loop's already-seen vertex.
            # Either way this loop never closes -- previously silently
            # dropped here (the old code just fell through without
            # appending), which is exactly how a real gap could vanish
            # from a watertightness check. Fail loud instead.
            raise ValueError(
                f"_boundary_loops: a boundary walk starting at {orig[start]} "
                f"never closed back to its own start -- the boundary "
                f"structure isn't a set of simple disjoint loops. Refusing "
                f"to silently report zero gaps for a mesh with unresolved "
                f"boundary edges.")
        if len(loop) >= 3:
            loops.append([orig[k] for k in loop])
    return loops


def _bridge_loops(loop_a, loop_b, tv):
    """Weld two boundary loops together with a band of triangles, using
    the standard 'zipper' loop-stitching algorithm: walk both loops
    simultaneously, at each step advancing whichever loop gives the
    shorter new diagonal. This uses ONLY each loop's own original
    vertices -- critical, because inserting new points partway along one
    loop's original edges (e.g. via naive resampling to a common vertex
    count) creates a T-junction: the original mesh still has a single
    unsplit edge there, while the bridge has two, so that edge is never
    shared by exactly two triangles and the result is not watertight.
    Loops may have different vertex counts (a 6-sided prism welded onto
    an 8-sided one) and arbitrary starting offset / winding direction --
    both are searched for the alignment needing the shortest first
    connecting edge, the same 'closest fit wins' matching used for
    'merge's own rotation search."""
    n_a, n_b = len(loop_a), len(loop_b)

    def dist2(p, q):
        return sum((p[j]-q[j])**2 for j in range(3))

    best = None
    for direction in (1, -1):
        seq = loop_b if direction == 1 else list(reversed(loop_b))
        for offset in range(n_b):
            d = dist2(loop_a[0], seq[offset])
            if best is None or d < best[0]:
                best = (d, direction, offset)
    _, direction, offset = best
    seq = loop_b if direction == 1 else list(reversed(loop_b))
    lb = [seq[(offset + i) % n_b] for i in range(n_b)]

    # Rings that already coincide point for point (two identical prisms butted end to end) need no band at all: it would be
    # nothing but degenerate triangles lying on the ring edges, putting 4 triangles on every seam edge instead of 2. The two
    # meshes simply share the ring, which is the "zero new geometry" the weld documentation promises. Every direction and
    # starting point is tried: for identical rings the alignment chosen above is only one of several that tie at distance 0.
    if n_a == n_b:
        for ring in (loop_b, list(reversed(loop_b))):
            for start in range(n_b):
                if all(dist2(loop_a[i], ring[(start + i) % n_b]) <= 1e-12 for i in range(n_a)): return []

    tris = []
    ia = ib = 0
    while ia < n_a or ib < n_b:
        cur_a = loop_a[ia % n_a]
        cur_b = lb[ib % n_b]
        if ia == n_a:
            advance_a = False
        elif ib == n_b:
            advance_a = True
        else:
            # Proportional interleaving: advance whichever loop's
            # fractional progress (ia/n_a vs ib/n_b) is further behind.
            # A pure nearest-diagonal greedy was tried first and is
            # measurably wrong here: on a large/small loop pair (a
            # 16-point hole bridged to an 8-point tube), it consumes the
            # small loop's entire circumference in one go while the
            # large loop's index sits frozen at 0 (since every point of
            # the small loop stays closer to that one frozen point than
            # the large loop's own next neighbour does), producing two
            # separate fans meeting at a single vertex pair instead of a
            # proper connecting band -- confirmed directly: one edge
            # ended up shared by 4 triangles instead of 2. Proportional
            # interleaving can't degenerate that way: it always makes
            # even progress around both loops regardless of local point
            # spacing.
            advance_a = (ia / n_a) <= (ib / n_b)
        if advance_a:
            a_next = loop_a[(ia+1) % n_a]
            tris.append((tv(*cur_a), tv(*cur_b), tv(*a_next)))
            ia += 1
        else:
            b_next = lb[(ib+1) % n_b]
            tris.append((tv(*cur_a), tv(*cur_b), tv(*b_next)))
            ib += 1
    return tris



def _swept_point(frac, x_local, z_local, L, curve_rad):
    """Apply a curve= bend to a local cross-section offset at length-
    fraction frac (0..1 along the spine). Standalone version of what was
    a closure (_surface_point_xz) trapped inside the single-rail prism
    branch -- extracted so more than one caller can build a swept ring
    from an arbitrary point list, not just that one branch's own
    profile. Pure extraction: same formula, unchanged, verified against
    the original via the full test suite and a direct revert-and-restore
    rather than assumed safe.
    """
    use_curve = abs(curve_rad) > 1e-9
    if use_curve:
        R = L / curve_rad
        u = curve_rad * (frac - 0.5)
        cu, su = math.cos(u), math.sin(u)
        wx = R * (1 - cu) + x_local * cu
        wy = (R - x_local) * su
    else:
        wx = x_local
        wy = L * (frac - 0.5)
    return (wx, wy, z_local)


def _swept_ring(frac, base_pts, twist_deg, L, curve_rad):
    """Rigidly rotate each (x, z) in base_pts by the twist at this
    length-fraction, then curve-bend it -- the same "rotate first, bend
    second" pattern _prism_ring already uses for a custom profile,
    extracted so it can build a ring from ANY point list (an outer or
    inner offset rail, not just the base profile itself). Used by both
    the single-rail prism branch (via a thin wrapper, unchanged
    behaviour) and the thickened closed-profile branch's twist/curve
    support.
    """
    twist_rad = math.radians(twist_deg) * frac
    ct, st = math.cos(twist_rad), math.sin(twist_rad)
    pts = []
    for ex, ez in base_pts:
        x_local = ex * ct - ez * st
        z_local = ex * st + ez * ct
        pts.append(_swept_point(frac, x_local, z_local, L, curve_rad))
    return pts


def _rotate_point_about_line(pt, axis_point, axis_dir, angle_deg):
    """THE generic fold primitive -- Rodrigues' rotation formula, rigidly
    rotating `pt` by `angle_deg` (counterclockwise about `axis_dir`, right-
    hand rule, same sense as every other angle in this codebase) around
    the 3D line through `axis_point` running along `axis_dir`.

    This is deliberately the ONE place in the whole codebase that knows
    how to rotate a point about an arbitrary hinge line. A "fold" -- a
    crease line with material swinging around it -- is this and nothing
    more: take the material's own straight, unfolded continuation past
    the crease, then call this once. Every flap (bottom minor, bottom
    major, top minor, top major, a glue tab, or any future hinge this
    codebase grows) is the same call with a different axis and reach --
    not a new derivation. Confirmed by direct numeric comparison against
    the previous bottom-flap-only reach/centroid/transition-quad code it
    replaces: for the same wall segment, `flat point -> rotate -90 about
    that rail's own rim edge` reproduces the old hand-derived coordinates
    to floating-point precision. That old code stays deleted, not kept
    as a parallel path -- one function, called repeatedly (mantra: if you
    need it twice, make it a module and call it).

    axis_dir need not be unit length (normalised internally). Returns the
    rotated (x, y, z) tuple; does not mutate pt.
    """
    px, py, pz = pt
    ax, ay, az = axis_point
    dx, dy, dz = axis_dir
    dl = math.sqrt(dx * dx + dy * dy + dz * dz)
    dx, dy, dz = dx / dl, dy / dl, dz / dl
    vx, vy, vz = px - ax, py - ay, pz - az
    theta = math.radians(angle_deg)
    ct, st = math.cos(theta), math.sin(theta)
    dot = vx * dx + vy * dy + vz * dz
    cx = dy * vz - dz * vy
    cy = dz * vx - dx * vz
    cz = dx * vy - dy * vx
    rx = vx * ct + cx * st + dx * dot * (1 - ct)
    ry = vy * ct + cy * st + dy * dot * (1 - ct)
    rz = vz * ct + cz * st + dz * dot * (1 - ct)
    return (ax + rx, ay + ry, az + rz)


def _folded_rail_points(rail0, rail1, y_hinge, reach, centroid):
    """Fold ONE rail's worth of a flap (either the outer rail or the
    inner rail of a single wall segment -- call it twice, once per rail,
    for a full flap) about that rail's own rim edge, using the one
    generic `_rotate_point_about_line` primitive.

    rail0, rail1: (x, z) of this rail at the two ends of the wall segment
    being flapped (e.g. outer_pts[i], outer_pts[j]).
    y_hinge: the y of the rim being folded at -- y0 for a bottom flap,
    y1 for a top flap. The material is imagined continuing straight
    PAST that rim (further from the wall body) before the fold; which
    direction "past" is (-y for bottom, +y for top) is resolved
    automatically below by trying both and keeping whichever lands
    closer to centroid -- a flap that folds AWAY from centroid is not
    a flap, so this is a correctness check, not a guess.
    centroid: (x, z) of the profile's own centroid -- flaps reach here.

    Returns (folded_rail0_xz, folded_rail1_xz) at y_hinge.
    """
    x0, z0 = rail0
    x1, z1 = rail1
    axis_dir = (x1 - x0, 0.0, z1 - z0)

    def fold_one(rx, rz, sign, away):
        axis_point = (rx, y_hinge, rz)
        flat = (rx, y_hinge + away, rz)
        return _rotate_point_about_line(flat, axis_point, axis_dir, sign)

    def dist2_to_centroid(xz):
        return (xz[0] - centroid[0]) ** 2 + (xz[1] - centroid[1]) ** 2

    best = None
    best_d2 = None
    for away in (reach, -reach):
        for sign in (90.0, -90.0):
            p0 = fold_one(x0, z0, sign, away)
            p1 = fold_one(x1, z1, sign, away)
            xz0, xz1 = (p0[0], p0[2]), (p1[0], p1[2])
            d2 = dist2_to_centroid(xz0) + dist2_to_centroid(xz1)
            if best_d2 is None or d2 < best_d2:
                best_d2, best = d2, (xz0, xz1)
    return best


# -- WINDING CONVENTION ---------------------------------------------------------
# DM's world is LEFT-handed (x right, y up, z forward). Every closed solid lists
# each triangle's corners so that, read with the usual right-handed formula, its
# signed volume is NEGATIVE; that is what "outward" means in a left-handed world,
# and it is what the renderers rely on (the native PNG keeps a face when its
# screen-space area is negative and lights it by its normal). A generator that
# winds the other way is drawn inside-out there. The exporters to right-handed
# formats (glTF, OBJ, X3D, STL) do their own conversion and measure the result,
# see _dm_to_rh_tris in exporters.py. tests pin this for every closed primitive.

# -- Ring-sweep tessellation: ONE place for each idea --------------------------
# cylinder, cone and capsule are all "a ring of points swept along an axis".
# Each idea below lives in exactly one function; the per-primitive branches in
# tessellate_object only choose which rings to sweep between.

def _ring(radius, y, segs, tv):
    """One horizontal ring of segs+1 world-space points at height y (the last
    point repeats the first, so a strip can close without index wrapping)."""
    pts = []
    for k in range(segs + 1):
        a = 2 * math.pi * k / segs
        pts.append(tv(radius * math.cos(a), y, radius * math.sin(a)))
    return pts


def _quad_tris(p00, p01, p11, p10):
    """The ONLY place a quad is split into two triangles for ring sweeps.
    A quad that has collapsed to a point along one side (a cone's apex, a
    capsule's pole) is really one triangle: the zero-area sliver is dropped
    here, once, instead of being emitted and worked around downstream."""
    return [t for t in ((p00, p01, p11), (p00, p11, p10)) if len(set(t)) == 3]


def _strip_tris(ring_a, ring_b):
    """Quad strip between two rings (same segment count), lap by lap."""
    tris = []
    for i in range(len(ring_a) - 1):
        tris += _quad_tris(ring_a[i], ring_a[i + 1], ring_b[i + 1], ring_b[i])
    return tris


def _frustum_tris(r_bottom, r_top, height, segs, tv, cap_top):
    """Cylinder AND cone: a cylinder is a frustum whose two radii are equal.
    Centred on the origin along Y. Triangles come out lap by lap (side quad,
    bottom cap, top cap) so the order is stable and easy to diff."""
    yb, yt = -height / 2, height / 2
    bot = _ring(r_bottom, yb, segs, tv)
    top = _ring(r_top,    yt, segs, tv)
    centre_b, centre_t = tv(0, yb, 0), tv(0, yt, 0)
    tris = []
    for i in range(segs):
        tris += _quad_tris(bot[i], bot[i + 1], top[i + 1], top[i])
        tris.append((centre_b, bot[i + 1], bot[i]))
        if cap_top:
            tris.append((centre_t, top[i], top[i + 1]))
    return tris


def _latitude_ring(radius, base_y, cap_sign, el, segs, tv):
    """One ring on a hemispherical cap: el radians from the equator (0) up to
    the pole (pi/2), rising for the top cap (cap_sign +1) and hanging below
    for the bottom cap (-1). cos(pi/2) is 6e-17 in floating point, never 0,
    which left a pole ring of near-coincident unwelded points; the pole radius
    is snapped to an exact 0 so the whole ring is one vertex."""
    ring_r = radius * math.cos(el)
    if ring_r < radius * 1e-12:
        ring_r = 0.0
    return _ring(ring_r, base_y + cap_sign * radius * math.sin(el), segs, tv)


def _capsule_tris(radius, shaft_height, segs, tv):
    """Cylinder barrel plus a hemispherical cap on each end. shaft_height is
    the barrel only; each cap adds one radius, so the total is
    shaft_height + 2*radius. Every band is the same strip between two rings,
    always run from the LOWER ring to the UPPER ring so the whole surface
    winds one consistent way."""
    half = segs // 2                       # latitude bands per hemisphere
    yb, yt = -shaft_height / 2, shaft_height / 2
    tris = _strip_tris(_ring(radius, yb, segs, tv), _ring(radius, yt, segs, tv))
    for cap_sign in (+1, -1):              # +1 = top cap, -1 = bottom cap
        base_y = yt if cap_sign > 0 else yb
        for j in range(half):
            from_equator, toward_pole = (_latitude_ring(radius, base_y, cap_sign, math.pi / 2 * k / half, segs, tv)
                                         for k in (j, j + 1))
            lower, upper = (from_equator, toward_pole) if cap_sign > 0 else (toward_pole, from_equator)
            tris += _strip_tris(lower, upper)
    return tris


def tessellate_object(obj, world_matrix=None, subdivisions=None, _side_tags_out=None, _seam_map_out=None):
    """
    Tessellate a SceneObject into world-space triangles.

    world_matrix: accumulated parent world matrix (Mat4) or None for root.
    Returns list of ((x,y,z),(x,y,z),(x,y,z)) tuples.

    null primitives produce no triangles.
    Children are tessellated recursively with the updated world matrix.

    _side_tags_out: optional list, appended to IN PLACE with one entry per
    returned triangle (int side-index 0..sides-1 for a prism's side-wall
    quads, None for every other triangle -- end caps, other primitive
    types, etc). Purely additive/internal-use (see op_color's side=
    kwarg and the PNG-native per-side colour support) -- when left as
    None (the default), tessellation is 100% unchanged from before this
    was added; every existing caller and all pre-existing tests are
    unaffected.

    _seam_map_out: optional dict, populated IN PLACE (only for a MERGED
    prism) mapping each side-index k -> the side-index its far end
    (ring[segs]) physically coincides with at ring[0], measured directly
    by nearest-position matching (NOT assumed from the twist angle -- a
    merged prism's wall can continue into a DIFFERENT raw side-index at
    the seam, e.g. a 180deg twist on 4 sides connects side 1 into side 3
    and side 0 into side 2, confirmed by direct measurement; see
    op_color's side= handling, which follows this map to colour the
    WHOLE physically-continuous strip, not just one raw lap of it).
    Left empty (not populated) for a non-prism or non-merged object.
    """
    local_M = obj.transform.matrix()
    M = (world_matrix * local_M) if world_matrix else local_M

    def tv(x, y, z):
        p = M * Vec3(x, y, z); return (p.x, p.y, p.z)

    t    = obj.type
    p    = obj.params
    subs = int(subdivisions or float(p.get('subdivisions', 3)))
    tris = []
    _wall_tag_start = None   # set only by the prism branch's side-wall loop
    _wall_tags = None        # (see _side_tags_out in the docstring above)

    if t == 'null':
        pass   # no geometry

    elif t in ('sphere', 'icosahedron'):
        r = float(p.get('radius', 1.0))
        for a,b,c in _sphere_tris(r, subs):
            tris.append((tv(*a), tv(*c), tv(*b)))      # DM winding (see WINDING CONVENTION)

    elif t == 'cube':
        w=float(p.get('width',1.0)); h=float(p.get('height',1.0)); d=float(p.get('depth',1.0))
        hw=w/2; hh=h/2; hd=d/2
        quads = [
            ((-hw,-hh, hd),( hw,-hh, hd),( hw, hh, hd),(-hw, hh, hd)),
            (( hw,-hh,-hd),(-hw,-hh,-hd),(-hw, hh,-hd),( hw, hh,-hd)),
            ((-hw,-hh,-hd),( hw,-hh,-hd),( hw,-hh, hd),(-hw,-hh, hd)),
            ((-hw, hh, hd),( hw, hh, hd),( hw, hh,-hd),(-hw, hh,-hd)),
            ((-hw,-hh,-hd),(-hw,-hh, hd),(-hw, hh, hd),(-hw, hh,-hd)),
            (( hw,-hh, hd),( hw,-hh,-hd),( hw, hh,-hd),( hw, hh, hd)),
        ]
        for a,b,c,d_ in quads:
            tris.append((tv(*a),tv(*c),tv(*b)))        # DM winding: see WINDING CONVENTION above the ring helpers
            tris.append((tv(*a),tv(*d_),tv(*c)))

    elif t == 'tetrahedron':
        r = float(p.get('radius', 1.0))
        v0=(0,r,0)
        v1=(r*math.sqrt(8/9), -r/3, 0)
        v2=(-r*math.sqrt(2/9), -r/3,  r*math.sqrt(2/3))
        v3=(-r*math.sqrt(2/9), -r/3, -r*math.sqrt(2/3))
        for face in [(v0,v1,v2),(v0,v2,v3),(v0,v3,v1),(v1,v3,v2)]:
            tris.append(tuple(tv(*v) for v in face))

    elif t == 'octahedron':
        r = float(p.get('radius', 1.0))
        top=(0,r,0); bot=(0,-r,0); f=(r,0,0); bk=(-r,0,0); rt=(0,0,r); lt=(0,0,-r)
        for face in [(top,f,rt),(top,rt,bk),(top,bk,lt),(top,lt,f),
                     (bot,rt,f),(bot,bk,rt),(bot,lt,bk),(bot,f,lt)]:
            tris.append(tuple(tv(*v) for v in face))

    elif t == 'dodecahedron':
        r = float(p.get('radius', 1.0))
        for a,b,c in _dodecahedron_tris(r):
            tris.append((tv(*a), tv(*b), tv(*c)))

    elif t == 'cylinder':
        segs = int(float(p.get('segments', 32)))  # B8: 32 default for smooth renders
        r = float(p.get('radius', 1.0))
        tris += _frustum_tris(r, r, float(p.get('height', 2.0)), segs, tv, cap_top=True)

    elif t == 'cone':
        # Truncated cone: top_radius=0 gives a true cone, >0 a frustum.
        rt = float(p.get('top_radius', 0.0))
        tris += _frustum_tris(float(p.get('base_radius', 1.0)), rt, float(p.get('height', 2.0)),
                              int(float(p.get('segments', 16))), tv, cap_top=rt > 1e-6)

    elif t == 'capsule':
        tris += _capsule_tris(float(p.get('radius', 1.0)), float(p.get('height', 2.0)),
                              int(float(p.get('segments', 16))), tv)

    elif t == 'plane':
        # A flat 2-triangle sheet has no material on either side of it --
        # the same "digital clay, not CAD" zero-thickness problem as an
        # un-thickened bend profile, just for the simplest primitive in
        # the whole system. thickness= (required, validated at add-time
        # by validation.py the same as every other dimension) makes this
        # a genuine thin solid slab: 6 faces, same shape family as cube,
        # just proportioned for a floor/backdrop/sheet by default.
        w = float(p.get('width', 10.0)); d = float(p.get('depth', 10.0))
        th = float(p.get('thickness', 0.1))
        hw, hd, ht = w/2, d/2, th/2
        corners_top = [(-hw,ht,-hd), (hw,ht,-hd), (hw,ht,hd), (-hw,ht,hd)]
        corners_bot = [(-hw,-ht,-hd), (hw,-ht,-hd), (hw,-ht,hd), (-hw,-ht,hd)]
        def pquad(a, b, c, d_):
            tris.append((tv(*a), tv(*b), tv(*c)))
            tris.append((tv(*a), tv(*c), tv(*d_)))
        pquad(*corners_top)                                            # top, +Y
        pquad(corners_bot[3], corners_bot[2], corners_bot[1], corners_bot[0])  # bottom, -Y
        for i in range(4):
            j = (i + 1) % 4
            pquad(corners_top[i], corners_top[j], corners_bot[j], corners_bot[i])  # 4 sides

    elif t == 'text':
        # Text has no triangle tessellation -- rendered via POV-Ray text{} primitive.
        # ANSI feedback shows the content string at projected position.
        tris = []

    elif t == 'prism' and not _is_thickened_closed_prism(p):
        # General N-sided prism -- the Lego/plasticine primitive that
        # replaces the old hardcoded 'mobius' shape. A Mobius strip is now
        # an emergent composition: add type=prism, then twist + curve + merge
        # ops on top of it (see ops.py). No special-casing of famous shapes
        # here -- this branch only knows how to build a straight or bent,
        # optionally twisted, N-sided rod.
        #
        # Same local-axis convention as 'cylinder' above: cross-section in
        # the local XZ plane, length running along local Y from -length/2 to
        # +length/2 in the straight case, converted to world space via the
        # tv() helper in scope.
        sides = max(3, int(float(p.get('sides', 4))))  # floor of 3, see note below
        r     = float(p.get('radius', 0.5))
        L     = float(p.get('length', 6.0))
        segs  = max(1, int(float(p.get('segments', 32))))
        twist_deg = float(p.get('twist', 0.0))
        curve_deg = float(p.get('curve', 0.0))
        curve_rad = math.radians(curve_deg)

        # profile= (set via the 'bend' op) replaces the regular N-sided
        # polygon entirely with an arbitrary custom cross-section shape,
        # turtle-walked one segment at a time -- a steel-brake/paper-fold
        # primitive rather than a circle-of-corners one. OPEN by
        # construction (two free ends: rail 0's start, rail n-1's end)
        # unless profile_closed= is also set (via bend's own close=
        # kwarg, or 'param' directly) -- closing a bent profile into
        # its own loop is a separate, explicit action, never implicit.
        # Falls all the way back to the existing regular-polygon
        # behaviour, completely unchanged, when unset -- every existing
        # straight/twisted/curved/tapered/pierced prism is unaffected
        # by this branch's existence.
        bend_profile_raw = p.get('profile', '')
        is_custom_profile = bool(bend_profile_raw)
        if is_custom_profile:
            _bend_segs = _parse_profile(bend_profile_raw)
            _bend_base_pts = _build_profile_points(_bend_segs)  # [(x,z), ...], open chain, N+1 points for N segments
            is_open_profile = not bool(float(p.get('profile_closed', 0.0)))
            if is_open_profile:
                n_corners = len(_bend_base_pts)
            else:
                # Closing: the walk's own final endpoint is redundant --
                # it plays the same role the START point already does
                # (the wraparound wall connects the last real corner
                # straight back to corner 0, exactly like a regular
                # polygon's own Nth side does). N bend segments closed
                # therefore gives N corners, not N+1 -- matching
                # sides=N's own corner count directly, not one more
                # than it. Drop the walk's last point rather than treat
                # it as a genuine extra corner that then needs its own
                # separate connection back to point 0.
                n_corners = len(_bend_segs)
                _bend_base_pts = _bend_base_pts[:n_corners]
            if p.get('radius_profile', '') or p.get('holes', '') or \
               p.get('punt_start', '') or p.get('punt_end', ''):
                raise ValueError(
                    "a custom bend profile can't be combined with taper/pierce/punt "
                    "yet -- those are all defined in terms of a single scalar radius, "
                    "which a custom cross-section doesn't have. Build the shape with "
                    "'bend' first and leave those off, or use a regular (non-bent) "
                    "prism for tapering/piercing/punting.")
        else:
            n_corners = sides
            is_open_profile = False

        # radius_profile= (set via the 'taper' op) generalises the single
        # fixed radius into a piecewise-linear profile along the rod's
        # length -- e.g. thin neck -> wide belly -> thin base. Falls all
        # the way back to the plain scalar radius when unset, so every
        # existing straight/twisted/curved prism is unaffected.
        profile_raw = p.get('radius_profile', '')
        if profile_raw:
            _profile_pts = _parse_radius_profile(profile_raw)
            def _radius_at(frac): return _interp_radius_profile(_profile_pts, frac)
        else:
            def _radius_at(frac): return r

        # holes= (set via the 'pierce' op) cuts one or more openings in
        # the wall at given (frac, angle_deg, hole_radius) locations --
        # any wall quad whose centre falls within hole_radius (world
        # units) of that point is simply skipped, leaving an open
        # boundary loop there. Mesh-quad-grade, not a true boolean, but
        # that is the point: it is the same "poke a hole with a finger"
        # operation regardless of what shape the wall happens to be.
        holes_raw = p.get('holes', '')
        _holes = _parse_holes(holes_raw) if holes_raw else []

        # sides<3 floor note: an earlier attempt used max(2, ...), but
        # sides=2 is a degenerate zero-thickness line (two coincident-radius
        # points at 0/180 degrees) and produces broken, duplicate-overlapping
        # wall geometry -- confirmed directly, every edge came out shared by
        # 4 triangles instead of 2, the classic non-watertight signature.
        # A real Mobius strip (paper or otherwise) is always a thin
        # rectangular SOLID -- 4 real faces, front/back/two thin edges --
        # never truly 2D, so sides<3 floors to 3, not 2.

        # curve= bends the straight spine (originally running along local Y)
        # into an arc of total angle curve_deg, lying in the local XY plane.
        # The cross-section's local-X offset (radial, "outward" from the
        # spine) rotates along with the spine's tangent as it curves; the
        # local-Z offset stays fixed, perpendicular to the bend plane --
        # exactly the same split the 'torus' branch above uses (its y-axis
        # offset is untouched by the sweep angle u; only x/z rotate with
        # it). At curve_deg == 0 this reduces exactly to the original
        # straight-rod formula: as R = length/curve_rad -> infinity,
        # R*(1-cos u) -> 0 and (R-x)*sin(u) -> the plain straight-line
        # y-position, verified by direct small-angle expansion.
        #
        # A curve of exactly 360 degrees bends the rod into a closed loop:
        # the spine position at frac=0 and frac=1 coincide exactly (same
        # tangent direction too), which is precisely what 'merge' (weld the
        # two open ends) needs to act on.
        use_curve = abs(curve_rad) > 1e-9
        R = L / curve_rad if use_curve else 0.0

        def _surface_point_xz(frac, x_local, z_local):
            # Thin wrapper over the standalone _swept_point (extracted so
            # the thickened closed-profile branch can reuse the same
            # curve math for its own outer/inner rails) -- pure delegation,
            # not a behaviour change.
            return _swept_point(frac, x_local, z_local, L, curve_rad)

        def _surface_point_r(frac, angle_rad, rad_here):
            # Core position formula for an arbitrary continuous angle at
            # an EXPLICIT radius (not looked up from the taper profile).
            # Shared by _surface_point (normal wall/hole-centre points,
            # which look radius up via _radius_at) and the punt cone
            # (which overrides radius with its own inward taper instead).
            x_local, z_local = rad_here*math.cos(angle_rad), rad_here*math.sin(angle_rad)
            return _surface_point_xz(frac, x_local, z_local)

        def _surface_point(frac, angle_rad):
            # A single point on the swept surface at an arbitrary
            # continuous angle (not limited to one of the `sides`
            # discrete corners) -- shared by _prism_ring (stepping angle
            # by corner index) and hole-centre lookup (an arbitrary
            # angle from a pierce spec).
            return _surface_point_r(frac, angle_rad, _radius_at(frac))

        # radius_z= (set via the generic 'param' op) makes the cross-section
        # elliptical (rx=_radius_at(frac) unchanged, rz=radius_z) instead
        # of circular -- e.g. a traditional flat-ribbon Mobius strip
        # (wide/narrow sides) instead of a round tube. Handled as a
        # genuinely separate code path from the circular case, not a
        # post-hoc scale: scaling AFTER twist doesn't rotate along with
        # it, since twist is folded into a single combined angle before
        # cos/sin -- fine for a circle (rotationally symmetric, so
        # phase-shifting the parametrisation IS rotating the shape) but
        # WRONG for an ellipse, where the cross-section's actual shape
        # visibly wobbles at intermediate twist angles instead of
        # rotating rigidly. Confirmed this directly on a straight test
        # prism before writing the fix: bounding-box measurements at
        # twist=45/135deg came out smaller AND differently-shaped than
        # at twist=0/90/180deg, not just a rotated copy of the same
        # rectangle. The fix computes the ellipse point at the UNTWISTED
        # base corner angle first, then rigidly rotates that (x,z) pair
        # by twist_rad as an explicit 2D rotation -- reduces to exactly
        # the existing circular formula when radius_z == radius (the
        # angle-addition trick IS correct for that case), verified
        # algebraically before implementing.
        radius_z = float(p.get('radius_z', -1.0))

        def _prism_ring(frac):
            # frac in [0, 1] along the rod's length
            twist_rad = math.radians(twist_deg) * frac
            if is_custom_profile:
                # Same "compute base offset once, rigidly rotate by twist,
                # then curve-bend" pattern the elliptical branch below
                # already uses -- a custom profile point is just another
                # kind of base offset, not a fundamentally different case.
                # Gated on is_custom_profile, not is_open_profile: a
                # CLOSED custom profile still needs its own bent corner
                # positions here, not the regular-polygon/elliptical
                # fallback below -- using the wrong gate here was a real
                # bug, caught by an IndexError the first time a closed
                # custom profile was actually tessellated (n_corners
                # from the closed-profile branch didn't match however
                # many points the wrong fallback path silently produced).
                # Delegates to the standalone _swept_ring (pure wrapper).
                return _swept_ring(frac, _bend_base_pts, twist_deg, L, curve_rad)
            if radius_z >= 0:
                rx_here = _radius_at(frac)
                rz_here = radius_z
                ct, st = math.cos(twist_rad), math.sin(twist_rad)
                pts = []
                for k in range(sides):
                    base_angle = 2*math.pi*k/sides
                    ex, ez = rx_here*math.cos(base_angle), rz_here*math.sin(base_angle)
                    x_local = ex*ct - ez*st
                    z_local = ex*st + ez*ct
                    pts.append(_surface_point_xz(frac, x_local, z_local))
                return pts
            return [_surface_point(frac, 2*math.pi*k/sides + twist_rad) for k in range(sides)]

        rings = [_prism_ring(i/segs) for i in range(segs + 1)]

        if _seam_map_out is not None and bool(float(p.get('merged', 0.0))):
            # Measure (don't assume) which side-index each wall's far end
            # (rings[segs]) physically coincides with at the start
            # (rings[0]). Nearest-position matching, generalised for any
            # sides/twist combination -- NOT derived from the twist angle
            # formula, so it stays correct even for non-integer-multiple
            # twists or future prism variants. Uses n_corners throughout,
            # not sides -- for a custom (open-or-closed) bend profile,
            # sides is an unrelated, possibly stale param value that has
            # nothing to do with the profile's actual corner count.
            #
            # Works for a custom OPEN profile too, not just closed ones
            # -- verified by testing directly, not assumed from the code
            # reading generic: the matching itself is purely geometric
            # (measures 3D positions) and doesn't care whether the ring
            # is open or closed. The one real fix needed to make that
            # true: an open profile only has n_corners-1 real WALLS
            # (corner n_corners-1 is a dangling rail end with nothing
            # starting there, matching _wall_last elsewhere in this
            # function) even though it has n_corners CORNERS -- caught
            # by testing a multi-segment open profile directly and
            # finding a populated seam_map entry pointing at a wall
            # index that didn't exist in the tessellated mesh at all
            # (0 triangles tagged with that side), not anticipated in
            # advance. corner_map itself still considers all n_corners
            # corners as valid match targets (the dangling one included
            # -- it's a real geometric point other corners can
            # legitimately match onto); only the final population loop
            # is restricted to indices that are actually real walls.
            _seam_wall_range = n_corners - 1 if is_open_profile else n_corners
            start_ring, end_ring = rings[0], rings[segs]
            corner_map = {}
            for k in range(n_corners):
                ek = end_ring[k]
                best_k2, best_d = None, None
                for k2 in range(n_corners):
                    sk = start_ring[k2]
                    d = (ek[0]-sk[0])**2 + (ek[1]-sk[1])**2 + (ek[2]-sk[2])**2
                    if best_d is None or d < best_d:
                        best_d, best_k2 = d, k2
                corner_map[k] = best_k2
            # A wall spans corner k to corner (k+1)%n_corners. It continues
            # into the wall spanning corner_map[k] to corner_map[k+1] IFF
            # that is itself a valid adjacent pair (i.e. the correspondence
            # preserves adjacency, as any physically consistent twist-glue
            # must) -- verified, not assumed, before trusting it.
            for k in range(_seam_wall_range):
                k1, k2 = corner_map[k], corner_map[(k+1) % n_corners]
                if k2 == (k1 + 1) % n_corners and k1 < _seam_wall_range:
                    _seam_map_out[k] = k1

        hole_centres = [_surface_point(f, math.radians(a)) + (rad,) for f, a, rad in _holes]

        def _punt_rings(which, height, hole_r, n=10):
            # Fold this end's own boundary ring inward (toward the
            # tube's centre, i.e. increasing frac from 0, or decreasing
            # from 1) by `height` units of length, tapering the radius
            # down from the wall's own radius there to hole_r, ending in
            # a genuinely open ring (no cap) -- "poke a hole, then push
            # that hole inward" as a single continuous fold of the SAME
            # surface, not a second welded-on piece. Reuses the exact
            # same position formula (_surface_point_r) the main wall
            # uses, so it works correctly under twist/curve too, not
            # just a plain straight rod.
            frac_delta = height / L if L != 0 else 0.0
            out = []
            if which == 'start':
                r_rim = _radius_at(0.0)
                for i in range(n + 1):
                    t = i / n
                    frac_here = 0.0 + t * frac_delta
                    rad_here = r_rim + t * (hole_r - r_rim)
                    out.append([_surface_point_r(frac_here, 2*math.pi*k/sides, rad_here)
                                for k in range(sides)])
            else:
                r_rim = _radius_at(1.0)
                twist_full = math.radians(twist_deg)
                for i in range(n + 1):
                    t = i / n
                    frac_here = 1.0 - t * frac_delta
                    rad_here = r_rim + t * (hole_r - r_rim)
                    out.append([_surface_point_r(frac_here, 2*math.pi*k/sides + twist_full, rad_here)
                                for k in range(sides)])
            return out

        punt_start_raw = str(p.get('punt_start', ''))
        punt_end_raw   = str(p.get('punt_end', ''))
        punt_start = None
        punt_end   = None
        if punt_start_raw:
            h_s, hole_s = punt_start_raw.split(':')
            punt_start = (float(h_s), float(hole_s))
        if punt_end_raw:
            h_e, hole_e = punt_end_raw.split(':')
            punt_end = (float(h_e), float(hole_e))

        def _quad_pierced(qc):
            for hx, hy, hz, hrad in hole_centres:
                if (qc[0]-hx)**2 + (qc[1]-hy)**2 + (qc[2]-hz)**2 < hrad*hrad:
                    return True
            return False

        # side walls
        _wall_tag_start = len(tris)
        _wall_tags = []
        _wall_last = n_corners - 1 if is_open_profile else n_corners
        for i in range(segs):
            ra, rb = rings[i], rings[i+1]
            for k in range(_wall_last):
                k2 = (k+1) % n_corners
                if hole_centres:
                    qc = tuple(sum(v[j] for v in (ra[k], ra[k2], rb[k], rb[k2])) / 4 for j in range(3))
                    if _quad_pierced(qc):
                        continue
                tris.append((tv(*ra[k]),  tv(*ra[k2]), tv(*rb[k])))
                tris.append((tv(*rb[k]),  tv(*ra[k2]), tv(*rb[k2])))
                _wall_tags.append(k)
                _wall_tags.append(k)

        # flat end caps (fan from the spine position at each end, matching
        # cylinder's cap convention) -- EXCEPT when curve_deg is an exact
        # (nonzero) multiple of 360: in that case the bottom and top ring
        # positions coincide exactly, and capping BOTH would place two
        # overlapping flat disks in the same location -- a genuine
        # non-manifold defect (every boundary edge shared by 4 triangles
        # instead of 2), not a real closed surface. Leave both ends open
        # instead: this is precisely the "closed loop, two open ends" state
        # the 'merge' op is meant to weld together.
        is_full_loop = use_curve and abs(curve_rad % (2*math.pi)) < 1e-9
        merged = bool(float(p.get('merged', 0.0)))
        # An "aligned" twist (an exact multiple of 360/sides) already
        # self-closes via plain position coincidence -- ring[-1][k] is
        # physically the same point as ring[0][k+shift] for some integer
        # shift, with NO explicit connecting geometry needed (verified
        # separately: this is exactly the already-watertight case). Adding
        # an explicit wrap band on top of that would connect ring[-1][k] to
        # ring[0][k], a DIFFERENT point from the one it physically
        # coincides with (ring[0][k+shift]) -- producing a genuine
        # duplicate, overlapping seam, not a real closure. So the wrap
        # band is only needed, and only added, for the general misaligned
        # case where nothing closes the seam on its own.
        #
        # This N-fold-rotational-symmetry shortcut is specific to a
        # regular polygon -- a custom bend profile (open OR closed) has
        # no such symmetry in general, so it only gets the trivial case
        # (twist an exact multiple of a full 360, which self-coincides
        # for ANY shape, not just regular ones): every other twist
        # always takes the explicit bridge path below, never assumed to
        # coincide. Gated on is_custom_profile, not is_open_profile --
        # a CLOSED custom profile (built via bend + profile_closed) has
        # exactly the same lack-of-symmetry problem an open one does;
        # sides/radius's rotational shortcut would be wrong for either.
        if is_custom_profile:
            is_aligned = use_curve and (abs(twist_deg % 360.0) < 1e-6)
        else:
            period = 360.0 / sides
            twist_mod = twist_deg % period
            is_aligned = use_curve and (twist_mod < 1e-6 or period - twist_mod < 1e-6)
        if is_full_loop and merged and not is_aligned:
            # Weld the two open ends with one more wall segment, wrapping
            # from the last ring back to ring 0 -- exactly the same
            # per-corner-index connection every interior segment already
            # uses. This works for any misaligned twist: the spine
            # position is proven identical at both ends regardless of
            # twist (same u=+/-curve_rad/2 frame), so this is just one
            # more ordinary wall band, producing a single connected piece
            # (a twisted torus, NOT a Mobius band -- rotation-based gluing
            # is always orientable, verified via edge-adjacency check)
            # when gcd(shift, sides) == 1; multiple disjoint pieces
            # otherwise. open_ring=True for a custom profile: the two
            # free rails must NOT gain a synthetic wraparound connection
            # here just because a closed polygon's own wrap always would.
            tris.extend(_bridge_rings(rings[-1], rings[0], tv, open_ring=is_open_profile))
        elif not is_full_loop:
            # open= (set via the 'open' op) leaves one or both flat end
            # caps off instead of capping them -- the general-purpose
            # counterpart to a curve=360 loop's automatically-open ends,
            # giving 'weld' something to attach onto for any prism, not
            # just closed loops. punt= (set via the 'punt' op) takes
            # precedence over both flat-cap and open for whichever end
            # it's set on: instead of a flat disk or a plain opening,
            # that end's own boundary ring folds inward into a small
            # cone ending in a genuinely open hole -- one continuous
            # surface, no second object needed.
            open_spec = str(p.get('open', ''))
            cap_start = open_spec not in ('start', 'both') and punt_start is None
            cap_end   = open_spec not in ('end', 'both') and punt_end is None
            bottom, top = rings[0], rings[-1]
            if use_curve:
                u0, u1 = curve_rad * -0.5, curve_rad * 0.5
                spine_b = (R*(1 - math.cos(u0)), R*math.sin(u0), 0.0)
                spine_t = (R*(1 - math.cos(u1)), R*math.sin(u1), 0.0)
            else:
                spine_b = (0.0, -L/2, 0.0)
                spine_t = (0.0,  L/2, 0.0)
            def _degenerate(a, b, c, eps=1e-9):
                # A custom bend profile can legitimately pass through the
                # spine axis itself (e.g. a profile that starts at local
                # (0,0), same point the cap fan's own apex sits at) --
                # a regular polygon's corners never coincide with the
                # spine (radius > 0 always), so this never came up before
                # bend existed. Guard generally rather than special-case
                # the one starting-point coincidence: any cap triangle
                # with two coincident vertices is skipped outright,
                # whatever caused the coincidence.
                return (abs(a[0]-b[0])<eps and abs(a[1]-b[1])<eps and abs(a[2]-b[2])<eps) or \
                       (abs(a[0]-c[0])<eps and abs(a[1]-c[1])<eps and abs(a[2]-c[2])<eps) or \
                       (abs(b[0]-c[0])<eps and abs(b[1]-c[1])<eps and abs(b[2]-c[2])<eps)
            for k in range(_wall_last):
                k2 = (k+1) % n_corners
                if cap_start and not _degenerate(spine_b, bottom[k2], bottom[k]):
                    tris.append((tv(*spine_b), tv(*bottom[k2]), tv(*bottom[k])))
                if cap_end and not _degenerate(spine_t, top[k], top[k2]):
                    tris.append((tv(*spine_t), tv(*top[k]),      tv(*top[k2])))
            if punt_start is not None:
                p_rings = _punt_rings('start', punt_start[0], punt_start[1])
                for i in range(len(p_rings) - 1):
                    tris.extend(_bridge_rings(p_rings[i], p_rings[i+1], tv))
                # final (smallest) ring left open -- the hole
            if punt_end is not None:
                p_rings = _punt_rings('end', punt_end[0], punt_end[1])
                for i in range(len(p_rings) - 1):
                    tris.extend(_bridge_rings(p_rings[i], p_rings[i+1], tv))
        # else: is_full_loop and (not merged, or merged-but-aligned) --
        # leave both ends open with no extra geometry; the aligned case
        # is already closed via position coincidence, no action needed.

    elif t == 'prism':
        # Thickened closed bend profile -- box3 and anything else built the
        # same way (a real folded net, not a solid brick to be hollowed
        # afterward). Deliberately a SEPARATE, self-contained branch rather
        # than woven into the single-rail prism code above: that existing
        # ~440-line branch already correctly handles twist/curve/taper/
        # holes/seam-maps for every other prism shape, and touching its
        # interior to add double-rail support would risk all of that for
        # a feature only this one case needs. Zero shared state with it.
        #
        # "Cardboard, not hollowed plates" (direct instruction): the
        # authored profile is the material's CENTRELINE. wall/2 is offset
        # to each side via the SAME polygon-inset math 'hollow' already
        # uses for its cavity (_inset_polygon, called twice: once with a
        # NEGATIVE half-wall to move OUTWARD, once positive to move
        # INWARD) -- not duplicated, reused. The result is one genuinely
        # solid, watertight shell built directly, with a real interior
        # void baked in from construction -- not a solid column that
        # then needs 'hollow' to carve a cavity out of it after the fact.
        # Real, incidental improvement over the hollow-based approach:
        # PNG-native does no CSG at all (carve/difference{} is POV-Ray-
        # only, confirmed in 0.8.x), so a hollowed object NEVER rendered
        # correctly outside POV-Ray -- this one mesh renders correctly
        # everywhere, because it always was just one ordinary watertight
        # mesh, the same as any other solid.
        #
        # SCOPE, stated plainly rather than silently assumed: twist=/curve=
        # now build a genuine multi-ring swept shell (reusing the SAME
        # _swept_ring the single-rail branch uses, applied once per rail --
        # extracted specifically so this didn't need its own twist/curve
        # trig). NOT yet combined with flap= -- a twisted or curved bottom
        # flap is real, unexplored geometry (which end of the sweep does
        # "inward" even mean once the spine itself is curved?) and raises
        # a clear error below rather than guessing.
        wall = float(p.get('profile_wall'))
        L    = float(p.get('length', 6.0))
        twist_deg = float(p.get('twist', 0.0))
        curve_deg = float(p.get('curve', 0.0))
        curve_rad = math.radians(curve_deg)
        has_sweep = abs(twist_deg) > 1e-9 or abs(curve_deg) > 1e-9
        _bend_segs = _parse_profile(p.get('profile', ''))
        _bend_base_pts = _build_profile_points(_bend_segs)
        n_corners = len(_bend_segs)               # closed: drop the redundant walk-end point
        _bend_base_pts = _bend_base_pts[:n_corners]
        if p.get('radius_profile', '') or p.get('holes', '') or \
           p.get('punt_start', '') or p.get('punt_end', ''):
            raise ValueError(
                "a thickened closed bend profile can't be combined with "
                "taper/pierce/punt yet -- those are defined in terms of a "
                "single scalar radius, which a custom cross-section doesn't have.")

        half = wall / 2.0
        outer_pts = _inset_polygon(_bend_base_pts, -half, closed=True)  # negative = outward
        inner_pts = _inset_polygon(_bend_base_pts,  half, closed=True)  # positive = inward
        y0, y1 = -L/2.0, L/2.0
        # NOTE on 'open=': deliberately NOT read here. An ordinary prism's
        # open= toggles a flat DISC cap that fills the whole cross-section
        # -- skipping it reveals a genuine hollow interior. THIS cap is a
        # different thing entirely: a thin annular RING only as wide as
        # the wall itself (0.4 units here, not the whole footprint) --
        # it's the material's own cut edge, the same edge you'd see
        # looking side-on at a real strip of cardboard. Measured directly:
        # even with both rims capped, every triangle stays within `wall`
        # of the boundary; nothing ever fills the interior. So there is
        # no "open" vs "closed" reading of this cap at all -- skipping it
        # doesn't open the box for use, it just leaves a gap straight
        # through the material where the outer and inner surfaces should
        # meet. Always seal both. A genuine floor or lid -- something
        # that actually fills the footprint -- is a separate, additional
        # flat panel object, not a variant of this rim.

        def quad(a, b, c, d):
            tris.append((tv(*a), tv(*b), tv(*c)))
            tris.append((tv(*a), tv(*c), tv(*d)))

        n = n_corners
        centroid = (sum(pt[0] for pt in _bend_base_pts) / n,
                    sum(pt[1] for pt in _bend_base_pts) / n)

        def _idx_set(key):
            return set(int(x) for x in (p.get(key, '') or '').split(',') if x)

        def _angle_overrides(key):
            # "idx=angle" or "idx=angle/length" pairs -> {idx: (angle, length_or_None)}
            out = {}
            for pair in (p.get(key, '') or '').split(','):
                if not pair:
                    continue
                idx_s, spec = pair.split('=')
                if '/' in spec:
                    ang_s, len_s = spec.split('/')
                    out[int(idx_s)] = (float(ang_s), float(len_s))
                else:
                    out[int(idx_s)] = (float(spec), None)
            return out

        # Four independent flap sets: bottom/top x minor/major. A flat
        # net's flaps -- every one is the SAME hinge-and-fold operation
        # (see _rotate_point_about_line / _folded_rail_points below),
        # just at a different rim (y0 or y1) with a different stack
        # offset (0 for the first-folded "minor" layer, wall for the
        # "major" layer folded on top of it) -- not four different
        # kinds of geometry. Any of the four may carry an explicit angle
        # override (see _angle_overrides) making it an OPEN, splayed
        # flap instead of a fully-closed one -- same fold, different
        # target angle, so it's read alongside the segment set, not as
        # a separate mechanism.
        flap_sets = {
            ('bottom', 'minor'): _idx_set('profile_flap_segments'),
            ('bottom', 'major'): _idx_set('profile_flap_major_segments'),
            ('top',    'minor'): _idx_set('profile_top_flap_segments'),
            ('top',    'major'): _idx_set('profile_top_flap_major_segments'),
        }
        flap_angles = {
            ('bottom', 'minor'): _angle_overrides('profile_flap_angles'),
            ('bottom', 'major'): _angle_overrides('profile_flap_major_angles'),
            ('top',    'minor'): _angle_overrides('profile_top_flap_angles'),
            ('top',    'major'): _angle_overrides('profile_top_flap_major_angles'),
        }
        for rim in ('bottom', 'top'):
            minor, major = flap_sets[(rim, 'minor')], flap_sets[(rim, 'major')]
            # The 2-per-layer cap is a CLOSED-flap rule: closing a rim
            # with more than 2 interlocking flaps per layer needs a
            # stacking order that isn't computed. An OPEN (angled)
            # flap doesn't interlock with anything, so segments with an
            # explicit angle override are exempt from the cap.
            minor_closed = minor - set(flap_angles[(rim, 'minor')])
            major_closed = major - set(flap_angles[(rim, 'major')])
            if len(minor_closed) > 2 or len(major_closed) > 2:
                raise ValueError(
                    f"more than 2 CLOSED {rim} minor or {rim} major flap "
                    "segments isn't supported yet -- two opposite flaps "
                    "per layer close a rim with a single seam and no "
                    "overlap within that layer; that's the supported "
                    "case. An open flap (flap=...:ANGLE) isn't subject "
                    "to this -- it doesn't interlock with anything.")
            if minor & major:
                raise ValueError(
                    f"segment(s) {sorted(minor & major)} can't be both a "
                    f"minor and a major {rim} flap -- a segment folds once.")
        any_flap = any(flap_sets.values())
        if has_sweep and any_flap:
            raise ValueError(
                "flap= combined with twist=/curve= isn't supported yet -- "
                "a twisted or curved flap is unexplored geometry (there's "
                "no settled meaning for 'fold inward' once the spine "
                "itself curves). Build a straight flapped shell, or a "
                "twisted/curved shell with no flaps.")

        if has_sweep:
            # Multi-ring swept shell: reuses _swept_ring (the exact same
            # function the single-rail branch's own twist/curve support
            # calls) once per rail, per length-segment -- see the module
            # docstring note above this branch for why it's a separate
            # sub-path rather than woven into the flat case below.
            segs = max(1, int(float(p.get('segments', 32))))
            outer_rings = [_swept_ring(k/segs, outer_pts, twist_deg, L, curve_rad)
                           for k in range(segs + 1)]
            inner_rings = [_swept_ring(k/segs, inner_pts, twist_deg, L, curve_rad)
                           for k in range(segs + 1)]

            def quad(a, b, c, d):
                tris.append((tv(*a), tv(*b), tv(*c)))
                tris.append((tv(*a), tv(*c), tv(*d)))

            n = n_corners
            for k in range(segs):
                oA, oB = outer_rings[k], outer_rings[k + 1]
                iA, iB = inner_rings[k], inner_rings[k + 1]
                for i in range(n):
                    j = (i + 1) % n
                    quad(oA[i], oA[j], oB[j], oB[i])          # outer, faces out
                    quad(iB[i], iB[j], iA[j], iA[i])          # inner, faces in
            # End rims: the material's own cut edge at each end of the
            # sweep, same "always sealed, wall-width only" rule as the
            # flat case -- just using the first/last ring's own swept
            # positions instead of a flat XZ plane.
            for ring_o, ring_i, reverse in ((outer_rings[0], inner_rings[0], False),
                                             (outer_rings[-1], inner_rings[-1], True)):
                for i in range(n):
                    j = (i + 1) % n
                    if reverse:
                        quad(ring_o[j], ring_i[j], ring_i[i], ring_o[i])
                    else:
                        quad(ring_o[i], ring_i[i], ring_i[j], ring_o[j])
        else:
            def quad(a, b, c, d):
                tris.append((tv(*a), tv(*b), tv(*c)))
                tris.append((tv(*a), tv(*c), tv(*d)))
            n = n_corners
            for i in range(n):
                j = (i + 1) % n
                ox0, oz0 = outer_pts[i]; ox1, oz1 = outer_pts[j]
                ix0, iz0 = inner_pts[i]; ix1, iz1 = inner_pts[j]
                # Outer wall: normal faces outward (away from the cavity).
                quad((ox0, y0, oz0), (ox1, y0, oz1), (ox1, y1, oz1), (ox0, y1, oz0))
                # Inner wall: reversed index order so its normal faces the
                # cavity's own outward direction (i.e. toward the viewer
                # standing inside looking at the inner surface).
                quad((ix1, y0, iz1), (ix0, y0, iz0), (ix0, y1, iz0), (ix1, y1, iz1))

                def rim_flapped(y_hinge, sign, i=i, j=j, ox0=ox0, oz0=oz0,
                                 ox1=ox1, oz1=oz1, ix0=ix0, iz0=iz0,
                                 ix1=ix1, iz1=iz1):
                    """Emit one flapped rim (bottom at y0, top at y1) for
                    wall segment i, for however many of {minor, major} are
                    flapped there. `sign` is -1 for the bottom rim, +1 for
                    the top rim -- it's the only thing that differs between
                    the two, since both are the same fold about the same
                    rim's own rail edges, just built outward from y0 or
                    from y1. Falls back to the plain sealed rim (material's
                    own cut edge) when neither layer is flapped here.
                    """
                    minor_here = i in flap_sets[(('bottom' if sign < 0 else 'top'), 'minor')]
                    major_here = i in flap_sets[(('bottom' if sign < 0 else 'top'), 'major')]
                    if not (minor_here or major_here):
                        # Ordinary rim: material's own cut edge, sealed.
                        # Winding matches the existing bottom/top convention:
                        # normal faces away from the wall body either way.
                        if sign < 0:
                            quad((ox0, y_hinge, oz0), (ix0, y_hinge, iz0),
                                 (ix1, y_hinge, iz1), (ox1, y_hinge, oz1))
                        else:
                            quad((ox1, y_hinge, oz1), (ix1, y_hinge, iz1),
                                 (ix0, y_hinge, iz0), (ox0, y_hinge, oz0))
                        return

                    reach_i = ((centroid[0] - (ix0 + ix1) / 2.0) ** 2 +
                               (centroid[1] - (iz0 + iz1) / 2.0) ** 2) ** 0.5
                    reach_o = ((centroid[0] - (ox0 + ox1) / 2.0) ** 2 +
                               (centroid[1] - (oz0 + oz1) / 2.0) ** 2) ** 0.5

                    def open_flap(angle_deg, length):
                        """An OPEN flap: hinged at this rim like any other
                        flap, but folded to an arbitrary angle instead of
                        fully closed -- a flat rigid panel sticking out,
                        the way a real box flap looks once you've broken
                        the seal (or never sealed it). Doesn't need the
                        closed flap's dual-rail transition/corner-cap
                        machinery -- an open flap doesn't have to meet or
                        seal against anything, it's just a thin hinged
                        slab. Same one rotation primitive underneath.
                        """
                        length = length if length is not None else max(reach_o, reach_i)
                        axis_dir_o = (ox1 - ox0, 0.0, oz1 - oz0)
                        axis_dir_i = (ix1 - ix0, 0.0, iz1 - iz0)

                        def calibrated_fold(rx, rz, axis_dir, ang):
                            axis_point = (rx, y_hinge, rz)
                            flat90 = (rx, y_hinge + sign * length, rz)
                            p_plus = _rotate_point_about_line(flat90, axis_point, axis_dir, 90.0)
                            p_minus = _rotate_point_about_line(flat90, axis_point, axis_dir, -90.0)
                            d2p = (p_plus[0]-centroid[0])**2 + (p_plus[2]-centroid[1])**2
                            d2m = (p_minus[0]-centroid[0])**2 + (p_minus[2]-centroid[1])**2
                            inward_sign = 1.0 if d2p < d2m else -1.0
                            flat = (rx, y_hinge + sign * length, rz)
                            return _rotate_point_about_line(flat, axis_point, axis_dir, inward_sign * ang)

                        fO0 = calibrated_fold(ox0, oz0, axis_dir_o, angle_deg)
                        fO1 = calibrated_fold(ox1, oz1, axis_dir_o, angle_deg)
                        fI0 = calibrated_fold(ix0, iz0, axis_dir_i, angle_deg)
                        fI1 = calibrated_fold(ix1, iz1, axis_dir_i, angle_deg)
                        # Outer face, inner face, free (far) edge cap, two side caps.
                        quad((ox0, y_hinge, oz0), (ox1, y_hinge, oz1), fO1, fO0)
                        quad((ix1, y_hinge, iz1), (ix0, y_hinge, iz0), fI0, fI1)
                        quad(fI0, fI1, fO1, fO0)
                        quad((ix0, y_hinge, iz0), (ox0, y_hinge, oz0), fO0, fI0)
                        quad((ox1, y_hinge, oz1), (ix1, y_hinge, iz1), fI1, fO1)

                    def build_flap(y_offset):
                        """One folded flap layer: y_offset=0 is the layer
                        hinged and folded flat directly at the rim itself
                        (the first-folded 'minor' layer); y_offset=+-wall
                        is the second layer, stacked immediately on top of
                        the first with zero gap (the 'major' layer folding
                        over it) -- the flat XZ landing position is IDENTICAL
                        either way (same hinge, same reach), only the slab's
                        own y-band shifts by wall, same direction as `sign`
                        so it stacks away from the rim, not back into it.
                        """
                        yc = y_hinge + sign * y_offset
                        yt, yb = yc + half, yc - half
                        (fO0, fO1) = _folded_rail_points((ox0, oz0), (ox1, oz1),
                                                          y_hinge, reach_o, centroid)
                        (fI0, fI1) = _folded_rail_points((ix0, iz0), (ix1, iz1),
                                                          y_hinge, reach_i, centroid)
                        yA, yB = (yb, yt) if sign < 0 else (yt, yb)
                        oA, oB = (ox0, oz0), (ox1, oz1)
                        iA, iB = (ix0, iz0), (ix1, iz1)
                        quad((oA[0], y_hinge, oA[1]), (oB[0], y_hinge, oB[1]),
                             (oB[0], yA, oB[1]), (oA[0], yA, oA[1]))
                        quad((iB[0], y_hinge, iB[1]), (iA[0], y_hinge, iA[1]),
                             (iA[0], yB, iA[1]), (iB[0], yB, iB[1]))
                        quad((iA[0], yB, iA[1]), (iB[0], yB, iB[1]),
                             (fI1[0], yB, fI1[1]), (fI0[0], yB, fI0[1]))
                        quad((oB[0], yA, oB[1]), (oA[0], yA, oA[1]),
                             (fO0[0], yA, fO0[1]), (fO1[0], yA, fO1[1]))
                        quad((iA[0], yB, iA[1]), (oA[0], yA, oA[1]),
                             (fO0[0], yA, fO0[1]), (fI0[0], yB, fI0[1]))
                        quad((oB[0], yA, oB[1]), (iB[0], yB, iB[1]),
                             (fI1[0], yB, fI1[1]), (fO1[0], yA, fO1[1]))
                        # Corner caps closing each rail's own y_hinge..yA/yB edge.
                        quad((iA[0], y_hinge, iA[1]), (oA[0], y_hinge, oA[1]),
                             (oA[0], yA, oA[1]), (iA[0], yB, iA[1]))
                        quad((oB[0], y_hinge, oB[1]), (iB[0], y_hinge, iB[1]),
                             (iB[0], yB, iB[1]), (oB[0], yA, oB[1]))

                    if minor_here:
                        if i in flap_angles[(('bottom' if sign < 0 else 'top'), 'minor')]:
                            ang, length = flap_angles[(('bottom' if sign < 0 else 'top'), 'minor')][i]
                            open_flap(ang, length)
                        else:
                            build_flap(0.0)
                    if major_here:
                        if i in flap_angles[(('bottom' if sign < 0 else 'top'), 'major')]:
                            ang, length = flap_angles[(('bottom' if sign < 0 else 'top'), 'major')][i]
                            open_flap(ang, length)
                        else:
                            build_flap(wall)

                rim_flapped(y0, -1)
                rim_flapped(y1, +1)

    elif t == 'torus':
        R    = float(p.get('outer_radius', 2.0))
        r    = float(p.get('inner_radius', 0.5))
        segs = int(float(p.get('segments', 16)))
        for i in range(segs):
            for j in range(segs):
                u0=2*math.pi*i/segs; u1=2*math.pi*(i+1)/segs
                v0=2*math.pi*j/segs; v1=2*math.pi*(j+1)/segs
                def tp(u, v):
                    return ((R+r*math.cos(v))*math.cos(u),
                             r*math.sin(v),
                            (R+r*math.cos(v))*math.sin(u))
                a_=tp(u0,v0); b_=tp(u1,v0); c_=tp(u1,v1); d__=tp(u0,v1)
                tris += [(tv(*a_),tv(*b_),tv(*c_)),(tv(*a_),tv(*c_),tv(*d__))]

    # Recurse into children with updated world matrix
    for child in obj.children:
        tris.extend(tessellate_object(child, M, subdivisions))

    if _side_tags_out is not None:
        if _wall_tags is not None:
            full_tags = ([None] * _wall_tag_start
                         + _wall_tags
                         + [None] * (len(tris) - _wall_tag_start - len(_wall_tags)))
        else:
            full_tags = [None] * len(tris)
        _side_tags_out.extend(full_tags)

    return tris


def tessellate_scene(scene, subdivisions=None, _side_tags_out=None, _seam_map_out=None,
                      _bridges_out=None, _origin_mats_out=None, carving='warn'):
    """Every object's triangles as (triangles, material, label), with carved shapes (hollow) already cut: the cavity is
    subtracted from the shape it carves and removed as a part. See _tessellate_scene_raw for everything else, and
    carving.carve_triples for what `carving` does when the subtraction is impossible:
      'warn' (default) say so on stderr and export the cavity as a second solid; 'quiet' the same, silently (pictures);
      'strict' raise (STL: a printer would print it solid); 'off' no carving at all (POV-Ray subtracts for itself)."""
    triples = _tessellate_scene_raw(scene, subdivisions, _side_tags_out, _seam_map_out, _bridges_out, _origin_mats_out)
    if carving == 'off': return triples
    from .carving import carve_triples
    return carve_triples(scene, triples, carving, _side_tags_out, _origin_mats_out)


def _tessellate_scene_raw(scene, subdivisions=None, _side_tags_out=None, _seam_map_out=None,
                          _bridges_out=None, _origin_mats_out=None):
    """
    Tessellate all objects in scene, returning (triangles, material, label)
    triples. Each triple covers one object's own geometry (not its
    children), except weld bridges (see below), which have no single
    owning SceneObject and use a synthetic label instead.
    null primitives and group containers are skipped.

    After the main per-object pass, any object with a 'weld_to' param set
    (via the 'weld'/'fuse' op) gets its open boundary bridged onto the
    nearest matching open boundary of its named target object(s) -- the
    general cross-object counterpart to a single prism's own self-weld
    ('merge'). Unlike earlier versions, a welded group of objects comes
    out of this function as ONE combined (tris, material, label) entry,
    not as separate per-object entries plus a floating bridge -- welding
    always produces one seamless piece, never two pieces that happen to
    touch. weld_to can list more than one target (comma-separated, via
    repeated 'weld' calls) for an object that needs more than one
    independent weld (a tube welded to a body at one end and a different
    piece at the other, say) -- each directive claims whichever of its
    two objects' REMAINING open loops sit closest, so an earlier
    directive's loop can't be reused by a later one, and Union-Find over
    all directives groups chains of welds (A-to-B, C-to-B) into a single
    combined entry together.

    _side_tags_out: optional dict, populated IN PLACE as
    {obj.id: [side-tags aligned to that object's own_tris]} for every
    object -- the SAME per-triangle side-index data tessellate_object()
    exposes, just collected scene-wide so every exporter that calls
    tessellate_scene (SVG, OBJ, STL, glTF, X3D...) can honour a prism's
    per-side colour overrides identically, instead of each exporter
    needing its own separate wiring. See Material.side_colours and
    op_color's side= kwarg.

    _seam_map_out: optional dict, populated IN PLACE as
    {obj.id: seam_map} for every MERGED prism -- see tessellate_object's
    docstring for what a seam_map means.

    _bridges_out: optional list, populated IN PLACE with
    (obj_id, target_id, material, bridge_tris) for every successful weld
    directive -- JUST the connecting geometry between two members, not
    their own already-tessellated surfaces. For callers (POV-Ray) that
    keep each welded member as its own separately-declared analytical
    primitive and only need the small supplemental patch between them,
    not the fully-flattened combined triangle blob this function
    returns for everyone else.

    _origin_mats_out: optional dict, populated IN PLACE as
    {combined_label: [material_for_tri0, material_for_tri1, ...]} for
    every FUSED group only (absent for any label that isn't a weld
    group) -- which original member's own Material governs each
    triangle in the combined blob. A fused group's (tris, mat, label)
    entry still carries a single representative material in `mat` (for
    any caller that doesn't care about per-member colour), but callers
    that DO -- currently export_svg and export_png_native -- can use
    this to resolve each triangle against the member it actually came
    from instead. A bridge triangle (no single owning member) uses
    whichever member "owns" that weld directive (the object the 'weld'
    call was made FROM, not its 'to' target) -- an arbitrary but
    deterministic choice, not claimed to be more correct than the
    alternative. Combined with a correspondingly extended
    _side_tags_out entry for the SAME combined label (previously
    missing entirely for fused groups -- their combined label like
    'body+neck' never matched any per-object key _side_tags_out
    actually populated, silently losing even a member's OWN per-side
    colouring the moment it became part of a weld group, not just
    cross-member colour -- caught by tracing the actual key lookup an
    exporter performs, not anticipated in advance), this lets a welded
    sphere keep its own colour AND its own per-side overrides after
    being fused to something else.
    """
    result = []
    id_to_tris = {}
    id_to_obj  = {}

    def collect(obj, parent_M=None):
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M
        if not _should_skip(obj):
            tags = [] if _side_tags_out is not None else None
            smap = {} if _seam_map_out is not None else None
            own_tris = tessellate_object(_obj_no_children(obj), parent_M, subdivisions,
                                          _side_tags_out=tags, _seam_map_out=smap)
            if own_tris:
                result.append((own_tris, obj.material, obj.id))
                id_to_tris[obj.id] = own_tris
                id_to_obj[obj.id]  = obj
                if _side_tags_out is not None: _side_tags_out[obj.id] = tags
                if _seam_map_out is not None:  _seam_map_out[obj.id]  = smap
        for child in obj.children:
            collect(child, world_M)

    for obj in scene.objects:
        collect(obj)

    def _tv_identity(x, y, z): return (x, y, z)  # own_tris are already world-space

    def _centroid(loop):
        n = len(loop)
        return tuple(sum(v[j] for v in loop) / n for j in range(3))

    loops_cache = {}
    used_loop_idx = {}  # obj_id -> set of loop indices already claimed by an earlier weld

    def _loops_for(obj_id):
        if obj_id not in loops_cache:
            loops_cache[obj_id] = _boundary_loops(id_to_tris[obj_id])
            used_loop_idx[obj_id] = set()
        return loops_cache[obj_id]

    directives = []
    for obj_id, obj in id_to_obj.items():
        weld_to_raw = obj.params.get('weld_to', '')
        if not weld_to_raw:
            continue
        for target_id in str(weld_to_raw).split(','):
            target_id = target_id.strip()
            if target_id and target_id in id_to_tris:
                directives.append((obj_id, target_id, obj.material))

    # Union-Find over object ids connected by a weld directive -- every
    # object reachable from another via one or more 'weld'/'fuse' calls
    # belongs to the same fused group and must come out of this function
    # as ONE combined entry, not as separate per-object entries plus a
    # floating bridge labelled as if it were its own object. That
    # distinction -- one seamless piece vs. two pieces that happen to
    # touch plus a note connecting them -- is the whole point of a weld.
    _parent = {oid: oid for oid in id_to_obj}
    def _find(x):
        while _parent[x] != x:
            _parent[x] = _parent[_parent[x]]
            x = _parent[x]
        return x
    def _union(a, b):
        ra, rb = _find(a), _find(b)
        if ra != rb: _parent[ra] = rb

    bridges = []  # (obj_id, target_id, mat, bridge_tris)
    for obj_id, target_id, mat in directives:
        loops_a = _loops_for(obj_id)
        loops_b = _loops_for(target_id)
        used_a = used_loop_idx[obj_id]
        used_b = used_loop_idx[target_id]
        best = None
        for ia, la in enumerate(loops_a):
            if ia in used_a: continue
            ca = _centroid(la)
            for ib, lb in enumerate(loops_b):
                if obj_id == target_id and ib == ia: continue
                if ib in used_b: continue
                cb = _centroid(lb)
                d = sum((ca[j]-cb[j])**2 for j in range(3))
                if best is None or d < best[0]:
                    best = (d, ia, ib, la, lb)
        if best is None:
            continue  # no unused loops left on one side or the other -- skip quietly
        _, ia, ib, la, lb = best
        used_a.add(ia)
        used_b.add(ib)
        bridge_tris = _bridge_loops(la, lb, _tv_identity)
        bridges.append((obj_id, target_id, mat, bridge_tris))
        if _bridges_out is not None:
            _bridges_out.append((obj_id, target_id, mat, bridge_tris))
        _union(obj_id, target_id)

    if not bridges:
        return result

    # Regroup: replace every welded member's separate entry, plus its
    # bridges, with ONE combined entry per fused group (Union-Find
    # handles chains transitively -- A welded to B and C welded to B
    # puts all three in one group). Objects with no weld relationship
    # pass through completely untouched, identical to before this pass.
    groups = {}  # root -> list of member ids, in first-seen order
    for oid in id_to_obj:
        root = _find(oid)
        groups.setdefault(root, []).append(oid)

    fused_members = {oid for members in groups.values() if len(members) > 1 for oid in members}
    if not fused_members:
        return result

    new_result = [(tris, mat, label) for tris, mat, label in result if label not in fused_members]
    for members in groups.values():
        if len(members) <= 1:
            continue
        combined_tris = []
        combined_side_tags = [] if _side_tags_out is not None else None
        combined_origin_mats = [] if _origin_mats_out is not None else None
        for oid in members:
            member_tris = id_to_tris[oid]
            combined_tris.extend(member_tris)
            if combined_side_tags is not None:
                # Every member's own tags list is already the same
                # length as its own tris (verified: tessellate_object
                # fills it with None per-triangle even for non-prism
                # types, never leaves it short) -- concatenating is
                # safe without needing to pad or re-measure here.
                combined_side_tags.extend((_side_tags_out or {}).get(oid, [None] * len(member_tris)))
            if combined_origin_mats is not None:
                combined_origin_mats.extend([id_to_obj[oid].material] * len(member_tris))
        for obj_id, target_id, mat, bridge_tris in bridges:
            if obj_id in members:
                combined_tris.extend(bridge_tris)
                if combined_side_tags is not None:
                    # A bridge triangle has no single owning member, so
                    # no side-index of its own -- None, same convention
                    # as a non-prism member's own triangles.
                    combined_side_tags.extend([None] * len(bridge_tris))
                if combined_origin_mats is not None:
                    # Attributed to whichever member "owns" this weld
                    # directive (obj_id, the object 'weld' was called
                    # FROM) -- an arbitrary but deterministic choice
                    # among the two members the bridge connects, not
                    # claimed to be more correct than the alternative.
                    combined_origin_mats.extend([mat] * len(bridge_tris))
        # Representative material: the group's alphabetically-first
        # member's own material. Used as-is by every caller that
        # doesn't care about per-member colour (OBJ/STL/glTF/X3D --
        # known follow-up, not attempted this pass); callers that DO
        # (export_svg, export_png_native) instead resolve each
        # triangle against _origin_mats_out and the correspondingly
        # combined _side_tags_out entry below. POV-Ray is unaffected
        # either way: each member keeps its own analytical type and
        # colour inside a shared union{} block, never routing through
        # this triangle-soup path for its primary geometry.
        rep_id  = sorted(members)[0]
        rep_mat = id_to_obj[rep_id].material
        label   = '+'.join(sorted(members))
        new_result.append((combined_tris, rep_mat, label))
        if _side_tags_out is not None:
            _side_tags_out[label] = combined_side_tags
        if _origin_mats_out is not None:
            _origin_mats_out[label] = combined_origin_mats

    return new_result


def _obj_no_children(obj):
    """Shallow copy of obj with no children - for per-object tessellation."""
    c = SceneObject(obj.id, obj.type)
    c.transform = obj.transform
    c.material  = obj.material
    c.params    = obj.params
    return c


# ═════════════════════════════════════════════════════════════════════════════
