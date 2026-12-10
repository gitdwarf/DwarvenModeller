"""DwarvenModeller -- all exporters: SVG, POV, PNG, OBJ, STL, glTF, braille."""
from __future__ import annotations
import base64, json, math, os, struct, subprocess, sys, tempfile
from .constants import *
from .math_utils import *
from .scene import *
from .primitives import *
from .validation import *
from .carving import CarvingUnavailable, CARVE_FIX, carvings, clips, empty_space, overlapping_parts
from .feedback import *
from . import capabilities as _caps


def _signed_volume(tris):
    """Positive when a closed mesh faces outward, negative when inside-out,
    about zero for an open sheet (where orientation has no meaning)."""
    total = 0.0
    for a, b, c in tris:
        total += (a[0] * (b[1] * c[2] - b[2] * c[1])
                  + a[1] * (b[2] * c[0] - b[0] * c[2])
                  + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return total / 6.0


def _outward(tris):
    """Return tris wound so a closed solid faces OUTWARD as a RIGHT-handed file reads it.

    DM's world is left-handed and every generator winds "outward" the left-handed
    way: a NEGATIVE right-handed signed volume (see WINDING CONVENTION in
    primitives.py). glTF, OBJ, X3D and STL are right-handed and need the opposite
    sign. Rather than trust that convention, orientation is settled here by
    measurement, per closed object: flip only when the signed volume is
    negative. Open sheets (about zero volume) are left alone, as is any mesh
    that already reads outward. Call once per OBJECT, never on a merged scene."""
    if _signed_volume(tris) < -1e-9:
        return [(a, c, b) for a, b, c in tris]
    return tris


def _view_normal_z(tri, view):
    """z of a triangle's unit normal rotated into view space, or None for a
    zero-area sliver. Positive means the face looks toward the camera and is
    lit. The normal is the plain right-handed cross product of the triangle's
    edges, which under DM's winding convention (see WINDING CONVENTION in
    primitives.py) points into the solid, away from a camera that can see the
    face. ONE place for this: the native PNG and the POV cube each used to carry
    their own copy, and the cube's drifted (a stray minus sign tuned to its old
    winding) when the convention was unified."""
    v0, v1, v2 = tri
    ex, ey, ez = v1[0]-v0[0], v1[1]-v0[1], v1[2]-v0[2]
    fx, fy, fz = v2[0]-v0[0], v2[1]-v0[1], v2[2]-v0[2]
    nx, ny, nz = ey*fz-ez*fy, ez*fx-ex*fz, ex*fy-ey*fx
    nm = math.sqrt(nx*nx + ny*ny + nz*nz)
    if nm < 1e-10: return None
    nx, ny, nz = nx/nm, ny/nm, nz/nm
    return view.rotate(nx, ny, nz)[2]


POVRAY_TIMEOUT_S = 60


def _discard_files(*paths):
    """Delete temp files, ignoring only the ordinary 'already gone / not allowed' cases. The three call
    sites each had a bare `except: pass`, which also swallows KeyboardInterrupt and SystemExit."""
    import os
    for p in paths:
        try: os.unlink(p)
        except OSError: pass


def _povray_tail(raw):
    """The LAST few non-empty lines POV-Ray printed. The first lines are a licence banner; the real reason is at the end."""
    lines = [l.strip() for l in raw.decode('utf-8', 'replace').splitlines() if l.strip()]
    return ' | '.join(lines[-3:])[:400] or 'it printed nothing'


def _run_povray(pov_path, out_path, size):
    """Render pov_path to out_path with POV-Ray. Returns None on success, otherwise a
    plain-English reason. ONE place for the command and for every way it can fail
    (this used to be copy-pasted three times, each with its own half-handling)."""
    import subprocess, os
    cmd = ['povray', f'+I{pov_path}', f'+O{out_path}', f'+W{size}', f'+H{size}', '+Q9', '+A0.3', '-D', '+UA']
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=POVRAY_TIMEOUT_S)
    except FileNotFoundError:
        return _caps.missing_message('povray')
    except subprocess.TimeoutExpired:
        return (f"POV-Ray did not finish within {POVRAY_TIMEOUT_S} seconds. The time grows with the square of the image size, "
                f"so try half the size (about a quarter of the time) or a scene with fewer objects.")
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        return f"POV-Ray ran but produced no image. Its last messages were: {_povray_tail(proc.stderr)}"
    return None


def _dm_to_rh_point(v):
    """One point, DM world to right-handed Y-up: the z mirror. The ONE place that rule is written; the triangle
    converter below and the X3D camera both use it, so the camera is mirrored exactly as the geometry is."""
    return (v[0], v[1], -v[2])


def _rotation_to_axis_angle(right, up, back):
    """(x, y, z, angle) of the rotation whose columns are right, up and back (an orthonormal, right-handed
    frame): X3D writes an orientation this way. Angle in radians, 0 to pi."""
    r = [[right[0], up[0], back[0]], [right[1], up[1], back[1]], [right[2], up[2], back[2]]]
    angle = math.acos(max(-1.0, min(1.0, (r[0][0] + r[1][1] + r[2][2] - 1) / 2)))
    if angle < 1e-9: return 0.0, 1.0, 0.0, 0.0
    if abs(angle - math.pi) < 1e-6:                              # half turn: the axis is on the diagonal
        k = max(range(3), key=lambda i: r[i][i]); ax = [0.0] * 3
        ax[k] = math.sqrt(max(0.0, (r[k][k] + 1) / 2))
        for i in range(3):
            if i != k: ax[i] = (r[i][k] + r[k][i]) / (4 * ax[k])
        return ax[0], ax[1], ax[2], angle
    s = 2 * math.sin(angle)
    return (r[2][1] - r[1][2]) / s, (r[0][2] - r[2][0]) / s, (r[1][0] - r[0][1]) / s, angle


def _camera_axes_rh(vp):
    """The view's camera as a right-handed frame (right, up, back), DM's own View put through the same z mirror as the
    geometry. glTF and X3D both look down -Z with Y up, so both cameras are built from this one frame."""
    right, up, fwd = View(vp).camera_frame()
    return _dm_to_rh_point(right), _dm_to_rh_point(up), tuple(-c for c in _dm_to_rh_point(fwd))


def _rotation_to_quaternion(right, up, back):
    """(x, y, z, w) unit quaternion for the rotation whose columns are right, up and back (glTF order)."""
    ax, ay, az, ang = _rotation_to_axis_angle(right, up, back); h = math.sin(ang / 2)
    return ax * h, ay * h, az * h, math.cos(ang / 2)


def _rh_to_stl_point(v):
    """Right-handed Y-up (as OBJ) to STL's Z-up: a proper rotation, no mirror."""
    return (v[0], -v[2], v[1])


def _write_camera_sidecar(scene, out_path, to_file):
    """Write NAME.camera.json beside a mesh format that cannot hold a camera (STL, OBJ) and return its path.

    You are the fixed point and the scene turns, so the VIEW has to travel with the model or it is lost: POV-Ray, glTF and X3D
    carry a camera, these do not. `to_file` is the SAME point mapping the format's geometry uses, so cam, look_at and up are in
    the same axes as the mesh beside this file: put a camera at cam, aim it at look_at, with up as its up, and you see what DM
    showed. (They used to be mirrored relative to the STL and were never written for OBJ.)"""
    vp = scene.active_viewpoint()
    forward, right, up = View(vp).axes()
    origin = to_file((0.0, 0.0, 0.0))
    point = lambda p: [float(c) for c in to_file(tuple(p))]
    direction = lambda v: [float(a - b) for a, b in zip(to_file(tuple(v)), origin)]
    path = out_path.rsplit('.', 1)[0] + '.camera.json'
    with open(path, 'w') as f:
        json.dump({'cam': point(_camera_position(scene, vp)), 'look_at': point(_look_at(vp)), 'up': direction(up),
                   'axes': 'the same axes as the mesh file this sits beside',
                   'about': 'Camera position, the point it looks at, and its up direction, as DM showed the scene. '
                            'You are the fixed point and the scene turns.'}, f, indent=1)
    return path


def _dm_to_rh_tris(tris):
    """DM world (Z toward the viewer) to right-handed Y-up (glTF, OBJ, X3D).

    Negating Z is a MIRROR, which turns every triangle inside-out unless its
    winding is reversed too, so the mirror reverses winding, and then
    _outward settles the final orientation by measurement. STL uses the proper
    rotation (x, -z, y), which needs no mirror. Every triangle exporter aimed
    at a right-handed Y-up format goes through this ONE function."""
    mirrored = [(_dm_to_rh_point(a), _dm_to_rh_point(c), _dm_to_rh_point(b)) for a, b, c in tris]
    return _outward(mirrored)


def _crease_smoothed_mesh(tris, crease_deg=30.0):
    """(vertices, normals, faces) for a POV-Ray mesh2 with one shading normal per corner.

    A corner's normal blends only the neighbouring faces that lie within
    crease_deg of its own face. On a sphere neighbours differ by a few degrees,
    so it shades smoothly; on a cube, an icosahedron or a prism cap they differ
    by tens of degrees, so the edge stays crisp. (Blending EVERY neighbour, as
    this used to, rendered every polyhedron as a soft blob.) mesh2 allows one
    normal per vertex, so a vertex is duplicated across a crease."""
    tris = _outward(tris)                                  # normals must point out, whatever the source winding
    key = _pt_key
    cross = []
    for a, b, c in tris:
        ab = (b[0]-a[0], b[1]-a[1], b[2]-a[2]); ac = (c[0]-a[0], c[1]-a[1], c[2]-a[2])
        cross.append((ab[1]*ac[2]-ab[2]*ac[1], ab[2]*ac[0]-ab[0]*ac[2], ab[0]*ac[1]-ab[1]*ac[0]))
    unit = []
    for f in cross:
        m = math.sqrt(f[0]**2 + f[1]**2 + f[2]**2)
        unit.append((f[0]/m, f[1]/m, f[2]/m) if m > 1e-12 else None)      # None: zero-area sliver
    at_vertex = {}
    for i, tri in enumerate(tris):
        for v in tri: at_vertex.setdefault(key(v), []).append(i)
    cos_limit = math.cos(math.radians(crease_deg))
    verts, normals, faces, index = [], [], [], {}
    for i, tri in enumerate(tris):
        if unit[i] is None: continue
        corner = []
        for v in tri:
            k = key(v); acc = [0.0, 0.0, 0.0]
            for j in at_vertex[k]:
                if unit[j] is not None and sum(unit[i][d]*unit[j][d] for d in range(3)) >= cos_limit:
                    acc[0] += cross[j][0]; acc[1] += cross[j][1]; acc[2] += cross[j][2]
            m = math.sqrt(acc[0]**2 + acc[1]**2 + acc[2]**2)
            n = (acc[0]/m, acc[1]/m, acc[2]/m) if m > 1e-12 else unit[i]
            vk = (k, tuple(round(c, 4) for c in n))
            if vk not in index:
                index[vk] = len(verts); verts.append(k); normals.append(n)
            corner.append(index[vk])
        faces.append(tuple(corner))
    return verts, normals, faces

# -- Shared projection helper ------------------------------------------------─


def _pov_mesh2_lines(tris, tx_block):
    """The POV-Ray text of ONE closed mesh2 for these world triangles, with crease-smoothed shading and the given texture.
    Used for every tessellated shape and for a carved shape (a mesh2 cannot be subtracted by POV-Ray's difference{})."""
    all_v, normals, faces = _crease_smoothed_mesh(tris)
    out = ['  mesh2 {', f'    vertex_vectors {{ {len(all_v)},']
    out += [f'      <{v[0]:.4f},{v[1]:.4f},{v[2]:.4f}>,' for v in all_v]
    out += ['    }', f'    normal_vectors {{ {len(all_v)},']
    out += [f'      <{n[0]:.4f},{n[1]:.4f},{n[2]:.4f}>,' for n in normals]
    out += ['    }', f'    face_indices {{ {len(faces)},']
    out += [f'      <{ia},{ib},{ic}>,' for ia, ib, ic in faces]
    out += ['    }', f'    normal_indices {{ {len(faces)},']       # one normal per vertex: same indices as the faces
    out += [f'      <{ia},{ib},{ic}>,' for ia, ib, ic in faces]
    out += ['    }', f'    {tx_block}', '    double_illuminate', '  }']
    return out


def _carved_triangles(scene):
    """{shape id: world triangles} for the scene exactly as the mesh exports carve it (carving.carve_triples), or None when the
    subtraction cannot be done here (no manifold3d, or a shape that is not a closed solid): the caller then keeps POV-Ray's own."""
    from .carving import CarvingUnavailable
    try: triples = tessellate_scene(scene, carving='strict')
    except CarvingUnavailable: return None
    return {label: tris for tris, _, label in triples}




__all__ = ['_skip_in_emit', 'export_svg', '_camera_dist', 'export_povray', '_viewpoint_export_matrix', 'export_obj', 'export_stl', 'export_x3d', 'export_gltf', 'export_css3d', 'export_spatial_text', 'export_svg_povray', 'export_svg_trace', 'export_png_native', 'export_png', '_export_png_povray', '_export_disabled', '_BRAILLE_MAP', '_BRAILLE_NUM_IND', '_text_to_braille', '_build_scene_text', 'export_braille_text', 'export_braille_render', 'EXPORT_FORMATS', 'run_export', 'ansi_render']

def _skip_in_emit(obj):
    """True if this object should be skipped in analytical exporters (null/group)."""
    return obj.type == 'null' or 'group' in obj.tags


# -- SVG ----------------------------------------------------------------------

def _note_lines(scene, prefix):
    """The scene's title and description as comment lines ('# ' for OBJ, '// ' for POV-Ray); none when it has neither."""
    return ([f'{prefix}Title: {scene.title}'] if scene.title else []) + ([f'{prefix}Description: {scene.description}'] if scene.description else [])


def _xml_attr(text):
    from xml.sax.saxutils import escape
    return escape(text, {'"': '&quot;'})


def _label_svg(svg, scene):
    """Put the scene's <title> and <desc> as the FIRST children of the <svg> element, where a screen reader looks for a picture's name
    and long description. One helper for all three SVG writers. A scene with neither is returned unchanged."""
    import re
    from xml.sax.saxutils import escape
    labels = (f'<title>{escape(scene.title)}</title>\n' if scene.title else '') + (f'<desc>{escape(scene.description)}</desc>\n' if scene.description else '')
    if not labels: return svg
    m = re.search(r'<svg\b[^>]*>', svg)
    return svg if m is None else svg[:m.end()] + '\n' + labels + svg[m.end():]


def export_svg(scene, out_path, size=512):
    """Export scene as SVG. Uses camera-space BSP for correct painter ordering.

    #doc ARCHITECTURE: Mirrors tscircuit/simple-3d-svg.
    Pipeline: world coords → camera space → back-face cull → BSP sort → project 2D → render.
    Camera is at origin in camera space, simplifying BSP camera-side tests.

    #doc PROJECTION QUIRK: Orthographic projection (not perspective).
    Camera basis: fwd = normalize(lookAt - camPos), rgt = cross(worldUp, fwd),
    up = cross(rgt, fwd). Note: cross(worldUp, fwd) NOT cross(fwd, worldUp) -
    the order matters for handedness. Getting this wrong inverts left/right AND
    causes vertical flip at non-zero elevations.
    proj2d: screen_x = cam_x * scale, screen_y = cam_y * scale (NO Y-flip needed
    because the camera basis already handles orientation correctly).

    #doc BACK-FACE CULL: Uses camera-space dot product: vdot(normal, cam_vertex) >= 0
    means back-facing (normal points away from camera at origin). This is correct
    for orthographic projection. Faces with vdot < 0 are front-facing and visible.

    #doc SCREEN-AREA CULL: Projected triangles with screen area < 2.0 sq units
    are discarded as degenerate. This removes most edge faces of thin slabs
    (document pages, die colour faces) but NOT all - see KNOWN LIMITATION.

    #doc KNOWN LIMITATION: Thin slabs at oblique angles can show inner faces
    (the face pointing toward the object interior that also happens to face camera).
    This is geometrically correct but visually wrong for die/document construction
    patterns. The svg_trace pipeline (POV → vtracer) handles this correctly.
    """
    vp = scene.active_viewpoint()

    # -- Colour helpers --------------------------------------------------------
    def hex_to_rgb(h):
        h = h.strip().lstrip('#')
        if len(h) == 3: h = h[0]*2+h[1]*2+h[2]*2
        return int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)

    def shade_face(fill, cam_normal):
        """Shade fill colour by face normal Z in camera space (simple-3d-svg style)."""
        try:
            r,g,b = hex_to_rgb(fill)
        except Exception:
            return fill
        # Normalise cam_normal
        nx,ny,nz = cam_normal
        mag = math.sqrt(nx*nx+ny*ny+nz*nz)
        if mag < 1e-12: return fill
        nz /= mag
        # nz > 0 → face points toward camera → lighten slightly
        # nz < 0 → face points away → darken (shouldn't be visible, but handle anyway)
        # NOTE: this exporter's real constants are 0.55 + 0.45 (below). This comment
        # used to claim 0.6 + 0.4, which the code never matched. Deliberately NOT
        # unified with LIGHT_AMBIENT/LIGHT_DIFFUSE yet: doing so would change SVG
        # output, which is a look decision, not a refactor.
        # Light direction: slightly above camera (0, 0.3, 1) normalised in cam space
        lx,ly,lz = 0.0, 0.3, 1.0
        lm = math.sqrt(lx*lx+ly*ly+lz*lz)
        lx,ly,lz = lx/lm, ly/lm, lz/lm
        nx2,ny2,nz2 = nx/mag*mag, ny/mag*mag, nz  # already normalised above
        nx2 = cam_normal[0]/mag; ny2 = cam_normal[1]/mag
        diffuse = max(0.0, nx2*lx + ny2*ly + nz2*lz)
        brightness = 0.55 + 0.45 * diffuse
        r2 = min(255, int(r * brightness))
        g2 = min(255, int(g * brightness))
        b2 = min(255, int(b * brightness))
        return f'#{r2:02x}{g2:02x}{b2:02x}'

    # -- Camera basis vectors --------------------------------------------------
    # LOCKED CAMERA approach: camera fixed at <0, 0, -dist>.
    # Scene world points are pre-rotated by az(Y) then el(X) before projection.
    # Eliminates gimbal lock. Matches native renderer and POV approach.
    _dist = _camera_dist(scene, vp)

    def vsub(a,b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
    def vadd(a,b): return (a[0]+b[0], a[1]+b[1], a[2]+b[2])
    def vdot(a,b): return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]
    def vcross(a,b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    def vnorm(a):
        m=math.sqrt(vdot(a,a)); return (a[0]/m,a[1]/m,a[2]/m) if m>1e-12 else (0,0,1)
    def vscale(a,s): return (a[0]*s,a[1]*s,a[2]*s)

    _vw = View(vp)
    _lx, _ly, _lz = _vw.look                     # the view's centre

    def rotate_point(p):
        """A world point into view space, using the shared View maths."""
        return _vw.rotate(p[0]-_lx, p[1]-_ly, p[2]-_lz)

    # Camera fixed at <0, 0, -dist> looking at origin
    cam_pos = (0.0, 0.0, -_dist)
    look_at = (0.0, 0.0, 0.0)
    fwd = (0.0, 0.0, 1.0)   # fixed: camera looks along +Z
    rgt = (1.0, 0.0, 0.0)   # fixed: right is +X
    up  = (0.0, 1.0, 0.0)   # fixed: up is +Y

    def to_cam(p):
        """Rotate world point to camera space. Camera at origin looking along +Z."""
        return rotate_point(p)

    def proj2d(pc, sc):
        """Project camera-space point to 2D SVG coords (orthographic, scaled).
        Y is negated: camera-space +Y = up, but SVG +Y = down.
        Roll applied as 2D rotation of screen coords after projection."""
        sx, sy = pc[0]*sc, -pc[1]*sc
        if vp.roll:
            _rr = math.radians(vp.roll)
            _cr, _sr = math.cos(_rr), math.sin(_rr)
            return (sx*_cr - sy*_sr, sx*_sr + sy*_cr)
        return (sx, sy)

    # -- Tessellate and transform to camera space ------------------------------
    side_tags_by_id   = {}
    seam_map_by_id    = {}
    origin_mats_by_id = {}
    pairs = tessellate_scene(scene, subdivisions=2, _side_tags_out=side_tags_by_id,
                              _seam_map_out=seam_map_by_id, _origin_mats_out=origin_mats_by_id, carving='quiet')
    W_scene = None  # will compute from projected extents

    # Compute scale: use vp.scale, adjusted so scene fits nicely
    sc = vp.scale

    raw_faces = []  # list of (cam_verts, pts_2d, fill, stroke, sw, opacity)
    for tris, mat, _label in pairs:
        tags = side_tags_by_id.get(_label)
        origin_mats = origin_mats_by_id.get(_label)  # only set for a fused (welded) group
        smap = seam_map_by_id.get(_label, {})
        # Per-material expanded-colours cache: a fused group can carry
        # more than one distinct origin material (one per welded
        # member), each with its own side_colours -- computed once per
        # distinct material, not once per pair (which would silently
        # keep using the GROUP's single representative material for
        # every triangle regardless of which member it actually came
        # from -- the exact per-member colour loss this exists to fix).
        _expanded_cache = {}
        def _expanded_for(m):
            key = id(m)
            if key not in _expanded_cache:
                ec = dict(m.side_colours) if m.side_colours else None
                if ec:
                    for k0, colour in list(m.side_colours.items()):
                        k = smap.get(k0); seen = {k0}
                        while k is not None and k not in seen:
                            ec.setdefault(k, colour); seen.add(k); k = smap.get(k)
                _expanded_cache[key] = ec
            return _expanded_cache[key]
        expanded_colours = _expanded_for(mat)
        for tri_idx, tri in enumerate(tris):
            tri_mat = origin_mats[tri_idx] if origin_mats is not None else mat
            tri_expanded = _expanded_for(tri_mat) if origin_mats is not None else expanded_colours
            if tri_expanded and tags is not None:
                side_k = tags[tri_idx]
                face_fill = tri_expanded.get(side_k, tri_mat.fill) if side_k is not None else tri_mat.fill
            else:
                face_fill = tri_mat.fill
            # Transform to camera space
            cam_tri = tuple(to_cam(v) for v in tri)
            # Back-face cull in camera space.
            # Camera looks along +Z (fwd = (0,0,1)).
            # Face is front-facing if its normal has a negative Z component
            # (normal points toward camera = toward -Z).
            # Use cross product of camera-space edges; check sign of Z component.
            e1 = vsub(cam_tri[1], cam_tri[0])
            e2 = vsub(cam_tri[2], cam_tri[0])
            n  = vcross(e1, e2)
            # DM winds "outward" the LEFT-handed way (see WINDING CONVENTION in primitives.py): the
            # right-handed cross product of a closed solid's triangle points INTO the solid, so on a face
            # you can see it points AWAY from you (n.z > 0). This used to test n.z >= 0 and keep the far side.
            if n[2] <= 0:
                continue  # back-face
            # Shade fill by face normal in camera space
            shaded_fill = shade_face(face_fill, n)
            pts2 = tuple(proj2d(v, sc) for v in cam_tri)
            raw_faces.append((cam_tri, pts2, shaded_fill, tri_mat.stroke,
                               tri_mat.stroke_width, tri_mat.opacity))

    if not raw_faces:
        return "Nothing visible from current viewpoint."

    # Drop degenerate and sub-pixel faces. The threshold means "about 2 pixels on the output canvas", so it is
    # RELATIVE to the drawing's size. It used to be an absolute 2.0 in world units, so a cube of size 1 (about
    # 1 square unit on screen) had every face dropped as "tiny" and the exporter said "Nothing visible".
    xs = [p[0] for f in raw_faces for p in f[1]]; ys = [p[1] for f in raw_faces for p in f[1]]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    min_area = 2.0 * (span / size) ** 2
    def _area(f):
        a, b, c = f[1]
        return abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))*0.5
    raw_faces = [f for f in raw_faces if _area(f) >= min_area]
    if not raw_faces:
        return "Nothing visible from current viewpoint."

    # -- BSP sort in camera space ----------------------------------------------
    # Camera is at origin in camera space - simplifies cameraSide check.
    EPS = 1e-6

    def bsp_build(faces):
        if not faces: return None
        pivot = faces[0]
        cam_v, pts2, f, s, sw, op = pivot
        p0,p1,p2 = cam_v[0],cam_v[1],cam_v[2]
        normal = vcross(vsub(p1,p0), vsub(p2,p0))
        front_list, back_list = [], []
        for face in faces[1:]:
            fv = face[0]
            dists = [vdot(normal, vsub(v, p0)) for v in fv]
            pos = sum(1 for d in dists if d >  EPS)
            neg = sum(1 for d in dists if d < -EPS)
            if not pos and not neg:
                front_list.append(face)  # coplanar
            elif not neg:
                front_list.append(face)
            elif not pos:
                back_list.append(face)
            else:
                # Split face by plane
                fc_cam, fb_cam = [], []
                fc_pts, fb_pts = [], []
                n = len(fv)
                for i in range(n):
                    j = (i+1)%n
                    vc, vn = fv[i], fv[j]
                    pc, pn = face[1][i], face[1][j]
                    da, db = dists[i], dists[j]
                    if da >= -EPS:
                        fc_cam.append(vc); fc_pts.append(pc)
                    if da <=  EPS:
                        fb_cam.append(vc); fb_pts.append(pc)
                    if (da > EPS and db < -EPS) or (da < -EPS and db > EPS):
                        t = da/(da-db)
                        ic = tuple(vc[k]+t*(vn[k]-vc[k]) for k in range(3))
                        ip = (pc[0]+t*(pn[0]-pc[0]), pc[1]+t*(pn[1]-pc[1]))
                        fc_cam.append(ic); fc_pts.append(ip)
                        fb_cam.append(ic); fb_pts.append(ip)
                fill,stroke,sw2,opa = face[2],face[3],face[4],face[5]
                if len(fc_cam)>=3: front_list.append((tuple(fc_cam),tuple(fc_pts),fill,stroke,sw2,opa))
                if len(fb_cam)>=3: back_list.append((tuple(fb_cam),tuple(fb_pts),fill,stroke,sw2,opa))
        return (normal, p0, pivot, bsp_build(front_list), bsp_build(back_list))

    def bsp_traverse(node, result):
        if node is None: return
        normal, p0, pivot, front, back = node
        # Camera at origin; dot(normal, -p0) tells which side camera is on
        cam_side = vdot(normal, vscale(p0, -1))
        if cam_side >= 0:
            bsp_traverse(back,  result)
            result.append(pivot)
            bsp_traverse(front, result)
        else:
            bsp_traverse(front, result)
            result.append(pivot)
            bsp_traverse(back,  result)

    bsp_root = bsp_build(raw_faces)
    ordered  = []
    bsp_traverse(bsp_root, ordered)

    # -- Merge coplanar adjacent triangles into quads --------------------------
    # Group by material, find pairs sharing an edge on same plane, merge.
    EPS_M = 1e-3
    from collections import defaultdict
    mat_groups = defaultdict(list)
    for face in ordered:
        cam_v, pts2, f, s, sw, op = face
        mat_groups[(f,s,sw,op)].append((cam_v, pts2))

    # Build final polygon list preserving BSP back-to-front order
    # We need to re-sort merged polys by their original BSP position
    face_order = {id(face): i for i, face in enumerate(ordered)}

    merged = []  # (pts2_poly, fill, stroke, sw, opacity, order_idx)
    for (f,s,sw,op), face_list in mat_groups.items():
        used = [False]*len(face_list)
        for i in range(len(face_list)):
            if used[i]: continue
            cam_i, pts_i = face_list[i]
            merged_j = None
            for j in range(i+1, len(face_list)):
                if used[j]: continue
                cam_j, pts_j = face_list[j]
                # Same plane check: normals parallel and same d
                e1i=vsub(cam_i[1],cam_i[0]); e2i=vsub(cam_i[2],cam_i[0]); ni=vcross(e1i,e2i)
                e1j=vsub(cam_j[1],cam_j[0]); e2j=vsub(cam_j[2],cam_j[0]); nj=vcross(e1j,e2j)
                mi=math.sqrt(vdot(ni,ni)); mj=math.sqrt(vdot(nj,nj))
                if mi<EPS_M or mj<EPS_M: continue
                ni=(ni[0]/mi,ni[1]/mi,ni[2]/mi); nj=(nj[0]/mj,nj[1]/mj,nj[2]/mj)
                di=vdot(ni,cam_i[0]); dj=vdot(nj,cam_j[0])
                if abs(abs(vdot(ni,nj))-1)>EPS_M or abs(di-dj)>EPS_M: continue
                # Shared edge check in 2D screen space
                def close(a,b): return abs(a[0]-b[0])<EPS_M and abs(a[1]-b[1])<EPS_M
                shared_pts = [p for p in pts_i if any(close(p,q) for q in pts_j)]
                if len(shared_pts) == 2:
                    # Build quad: unshared_i, shared[0], unshared_j, shared[1]
                    u_i = next(p for p in pts_i if not any(close(p,q) for q in shared_pts))
                    u_j = next(p for p in pts_j if not any(close(p,q) for q in shared_pts))
                    quad = [u_i, shared_pts[0], u_j, shared_pts[1]]
                    merged_j = j
                    used[i]=used[j]=True
                    # Use earlier BSP index for sort
                    orig_face_i = ordered[list(mat_groups[(f,s,sw,op)]).index(face_list[i]) if False else 0]
                    merged.append((quad, f, s, sw, op, i))
                    break
            if not used[i]:
                used[i]=True
                merged.append((list(pts_i), f, s, sw, op, i))

    # -- Render --------------------------------------------------------------─
    all_pts = [p for poly,*_ in merged for p in poly]
    if not all_pts: return "Nothing visible from current viewpoint."
    xs=[p[0] for p in all_pts]; ys=[p[1] for p in all_pts]
    pad=2
    vx=min(xs)-pad; vy=min(ys)-pad; vw=max(xs)-vx+pad; vh=max(ys)-vy+pad
    scene_to_px = size / max(vw,vh) if max(vw,vh)>0 else 1.0
    svgl=[
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}" width="{size}" height="{size}">',
    ]
    for poly, fill, stroke, sw, opacity, _ in merged:
        pts=' '.join(f'{p[0]:.2f},{p[1]:.2f}' for p in poly)
        op=f' opacity="{opacity}"' if opacity<1 else ''
        sw_px = sw / scene_to_px
        svgl.append(f'  <polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw_px:.3f}"{op}/>')
    svgl.append('</svg>')
    with open(out_path, 'w', encoding='utf-8') as f: f.write(_label_svg('\n'.join(svgl), scene))
    return f"Exported SVG: {out_path} ({len(merged)} polygons)."


# -- Shared camera distance helper --------------------------------------------
def _camera_dist(scene, vp):
    """Compute camera distance for az/el viewpoints.

    Measure the scene extent from the look_at point (or origin if none), then place the camera
    at max_reach * 1.8 from that centre, minimum 5.

    Replaces the hardcoded dist=50 that ignored scene size and look_at offset.
    Factor 1.8 gives comfortable framing: scene fully visible with margin.
    vp.scale is the 2D projection multiplier -- it does NOT affect camera distance.
    Camera distance is auto-fitted to scene extent only.
    """
    lx = vp.look_at.x if vp.look_at else 0.0
    ly = vp.look_at.y if vp.look_at else 0.0
    lz = vp.look_at.z if vp.look_at else 0.0

    # Measure scene extent from look_at centre
    all_objs = [o for o in scene.all_objects() if not _should_skip(o)]
    if not all_objs:
        return 50.0

    max_r = 0.0
    for obj in all_objs:
        wp = scene.world_pos(obj)
        wr = scene.world_radius(obj)
        # Distance from look_at to object edge
        dx = wp.x - lx
        dy = wp.y - ly
        dz = wp.z - lz
        reach = math.sqrt(dx*dx + dy*dy + dz*dz) + wr
        if reach > max_r:
            max_r = reach

    # The camera uses a 45-degree FOV (see 'angle 45' in the camera{} block
    # below). Fitting a bounding sphere of radius max_r fully inside that
    # cone requires camera_dist >= max_r / sin(22.5deg) ~= 2.61 * max_r --
    # the previous factor of 1.8 was mathematically insufficient (it's
    # the factor for roughly a 66-degree half-angle, not 22.5), so it
    # would clip the top/bottom of any sufficiently large scene regardless
    # of correct centring. Confirmed directly: a tall vase, even after
    # correctly recentring it, was still clipped at the bottom of the
    # frame at the old factor; recomputing the true minimum from the FOV
    # geometry and adding a small margin (2.8 instead of the 2.61 exact
    # minimum) fixed it.
    return max(5.0, max_r * 4.0)


# -- POV-Ray ------------------------------------------------------------------


def _look_at(vp):
    """The point at the centre of the view as (x, y, z); the origin when none is set."""
    la = vp.look_at
    return (la.x, la.y, la.z) if la else (0, 0, 0)


def _camera_position(scene, vp):
    """Where DM puts the camera, in DM world axes. The view (yaw, pitch, roll, focus) decides; nothing else can move it."""
    return View(vp).camera_position(_camera_dist(scene, vp))

def _pov_finish():
    """The ONE place the POV-Ray finish block is spelled out. Was 7 identical
    inline copies. Reads the shared constants so the POV look can't drift from
    the native renderer's again."""
    return (f'finish {{ ambient {LIGHT_AMBIENT} diffuse {LIGHT_DIFFUSE} '
            f'specular {POV_SPECULAR} roughness {POV_ROUGHNESS} }}')


def export_povray(scene, out_path):
    """Export scene to POV-Ray .pov format. Spheres/cylinders stay analytical.

    #doc COORDINATE QUIRK: DM's world is LEFT-handed: +X right, +Y up, +Z away from you at az=0 (measured
    with feedback.View), with the camera at -Z for az=0. POV-Ray's camera convention differs.
    Camera position is computed as:
      cx = dist * cos(el) * sin(az)
      cy = dist * sin(el)
      cz = -dist * cos(el) * cos(az)
    The negative Z on cz is intentional - az=0 means "looking from front" which
    is the -Z direction in our system. This matches the SVG projection exactly.

    #doc CUBE QUIRK: Cubes are tessellated to mesh2 to correctly bake in
    parent-chain rotation matrices. A POV-Ray box{} primitive cannot represent
    an arbitrarily rotated cube from a parent chain, so we tessellate at
    subdivisions=1 (6 faces, 12 triangles) and emit world-space vertices.

    #doc MERGE_GROUP QUIRK: Objects tagged merge_group=X are emitted inside a
    POV-Ray union{} block with a shared texture. This removes internal surface
    boundaries between adjacent primitives (e.g. sphere+sphere head+muzzle),
    giving seamless organic blending. The texture of the first object in the
    group is used for the whole union.
    """
    vp = scene.active_viewpoint()

    # Camera position: always computed from the view (yaw, pitch, roll, focus); nothing sets it directly.
    # GROUND TRUTH is the viewpoint az/el as set and navigated in DM.
    # All exports must render from this exact angle - no recalculation.
    # Camera approach: LOCK camera, ROTATE scene.
    # Camera is fixed at <0, 0, -dist>. Scene rotates to match az/el.
    # This eliminates gimbal lock, sky vector issues, and all camera orbit math.
    # Same approach as native renderer -- rotate the clay, not the viewer.
    dist = _camera_dist(scene, vp)
    lx = vp.look_at.x if vp.look_at else 0.0
    ly = vp.look_at.y if vp.look_at else 0.0
    lz = vp.look_at.z if vp.look_at else 0.0
    cam_pos = f'<0,0,{-dist:.2f}>'
    look = '<0,0,0>'   # locked camera always looks at origin; scene is pre-translated
    cam_flip = False
    sky = '<0,1,0>'  # always valid -- camera never moves off Z axis

    def h2pov(h):
        r,g,b=_hex_to_rgb(h)
        return f'rgb<{r/255:.4f},{g/255:.4f},{b/255:.4f}>'

    lines = [
        f'// DwarvenModeller POV-Ray export  {_now()[:19]}',
        *_note_lines(scene, '// '),
        '',
        'global_settings { ambient_light rgb<1,1,1> }', '',
        # 'right x*image_width/image_height' makes the image plane match the pixel grid. Without it POV-Ray assumes 4:3, so a
        # square render squeezed every object horizontally by 25% (a perfect sphere came out as an egg).
        f'camera {{ location {cam_pos} look_at {look} angle 45 right x*image_width/image_height }}', '',
        # Key light positioned relative to the camera (which is always
        # fixed at <0,0,-dist> -- the SCENE rotates, not the camera/light)
        # so every render gets real per-face shading regardless of scene
        # orientation. This restores the "per-face POV-Ray shading"
        # documented in CHANGES.md 0.2.0/0.3.0 -- somewhere since then
        # every texture in this file had regressed to a flat
        # emission-only material with zero light sources anywhere,
        # which is a real rendering regression, not a style choice.
        f'light_source {{ <{dist*0.5:.2f},{dist*0.8:.2f},{-dist*1.3:.2f}> color rgb<1,1,1> }}', '',
        f'light_source {{ <{-dist*0.6:.2f},{dist*0.3:.2f},{-dist*0.8:.2f}> color rgb<0.35,0.35,0.35> }}', '',
        '// Transparent background - render with +UA for alpha, or remove for opaque black',
        'background { color rgbt <0,0,0,1> }', '',
        '// Mirror scene on X axis to match DM native projection convention',
        '#declare DM_scene = union {',
    ]

    # -- F6: collect merge_group tags → emit as POV union{} blocks ------------
    from collections import defaultdict
    merge_groups = defaultdict(list)
    blob_groups  = defaultdict(list)   # blob{} for smooth organic merging
    deform_map   = defaultdict(list, carvings(scene))   # shape id -> [cavity ids]: the ONE carve rule, shared with the mesh exports
    clipped_ids  = set(clips(scene))                 # sliced shapes take the carved-mesh route too, whatever their type
    for _cid in clipped_ids: deform_map.setdefault(_cid, [])
    for obj in scene.all_objects():
        for tag in obj.tags:
            if tag.startswith('merge_group='):
                merge_groups[tag.split('=',1)[1].strip()].append(obj)
            elif tag.startswith('blob_group='):
                blob_groups[tag.split('=',1)[1].strip()].append(obj)
    merge_group_ids = {obj.id for grp in merge_groups.values() for obj in grp}
    blob_group_ids  = {obj.id for grp in blob_groups.values()  for obj in grp}
    # Objects that will be emitted as difference{} blocks (carve=true + deformed_by)
    deformed_ids    = set(deform_map.keys())
    cavity_ids      = empty_space(scene, deform_map)    # empty space (a hollow's cavity), not parts: never drawn as solids

    def _emit_pov_geometry(obj, parent_M, world_M, tx_block, lines_out, text_lines=None):
        """Shared geometry emission for a single object -- used by BOTH
        emit_pov_object (merge_group/blob_group/deform-difference members)
        and emit() (ordinary scene objects). These two callers used to each
        carry an entire independent copy of this sphere/cube/cylinder/etc
        dispatch, which had quietly drifted apart: emit() had native
        torus{}/plane{} support that emit_pov_object lacked (so a torus
        inside a merge_group fell through to flat, unshaded mesh2 instead
        of a proper native torus), while emit_pov_object had per-face baked
        cube shading that emit() lacked (so an ordinary, non-grouped cube
        got flatter treatment than one in a merge_group). One function,
        one dispatch table, called from both places instead of maintained
        by hand in two -- the fix for BOTH the missing-smooth-normals bug
        and this inconsistency in one move.

        text_lines: if given, 'text' objects are appended there instead of
        lines_out (emit()'s behaviour, keeping text outside the main
        union{} to avoid occlusion); if None, text goes into lines_out
        (emit_pov_object's behaviour -- text inside a merge_group/
        difference{} block belongs with its group).
        """
        wp = world_M * Vec3(0, 0, 0)
        wpx, wpy, wpz = wp.x, wp.y, wp.z
        mat = obj.material
        t = obj.type; p = obj.params; sc = obj.transform.scale

        if t == 'sphere':      # an icosahedron is NOT a sphere: it takes the mesh path so its facets survive
            r = float(p.get('radius', 1.0))
            lines_out.append(f'  sphere {{ <{wpx:.4f},{wpy:.4f},{wpz:.4f}>, {r}')
            lines_out.append(f'    {tx_block}')
            if sc.x!=1 or sc.y!=1 or sc.z!=1:
                lines_out.append(f'    scale <{sc.x},{sc.y},{sc.z}>')
            lines_out.append('  }')
        elif t == 'cube':
            tris = tessellate_object(_obj_no_children(obj), parent_M, subdivisions=1)
            if tris:
                # Per-face shading: bake native _shade formula into each triangle's colour.
                # Use native rotation convention (clockwise az = +sin) to compute
                # face normal Z in camera space, matching ansi_render._view() exactly.
                _vw = View(vp)

                def _face_nz(tri):
                    nz = _view_normal_z(tri, _vw)
                    return 0.0 if nz is None else nz

                if mat.povray_finish:
                    all_v = list({v for tri in tris for v in tri})
                    vi = {v:i for i,v in enumerate(all_v)}
                    lines_out.append('  mesh2 {')
                    lines_out.append(f'    vertex_vectors {{ {len(all_v)},')
                    for v in all_v: lines_out.append(f'      <{v[0]:.4f},{v[1]:.4f},{v[2]:.4f}>,')
                    lines_out.append('    }')
                    lines_out.append(f'    face_indices {{ {len(tris)},')
                    for tri in tris: lines_out.append(f'      <{vi[tri[0]]},{vi[tri[1]]},{vi[tri[2]]}>,')
                    lines_out.append('    }')
                    lines_out.append(f'    {tx_block}')
                    lines_out.append('    double_illuminate')
                    lines_out.append('  }')
                else:
                    rgb_base = _hex_to_rgb(mat.fill)
                    from collections import defaultdict as _dd
                    groups = _dd(list)
                    for tri in tris:
                        nz = _face_nz(tri)
                        t_val = max(0.0, nz)
                        br = LIGHT_AMBIENT + LIGHT_DIFFUSE * t_val
                        r = min(255, int(rgb_base[0] * br))
                        g = min(255, int(rgb_base[1] * br))
                        b = min(255, int(rgb_base[2] * br))
                        groups[(r,g,b)].append(tri)
                    for (r,g,b), gtris in groups.items():
                        col = f'rgb<{r/255:.4f},{g/255:.4f},{b/255:.4f}>'
                        all_v = list({v for tri in gtris for v in tri})
                        vi = {v:i for i,v in enumerate(all_v)}
                        lines_out.append('  mesh2 {')
                        lines_out.append(f'    vertex_vectors {{ {len(all_v)},')
                        for v in all_v: lines_out.append(f'      <{v[0]:.4f},{v[1]:.4f},{v[2]:.4f}>,')
                        lines_out.append('    }')
                        lines_out.append(f'    face_indices {{ {len(gtris)},')
                        for tri in gtris: lines_out.append(f'      <{vi[tri[0]]},{vi[tri[1]]},{vi[tri[2]]}>,')
                        lines_out.append('    }')
                        lines_out.append(f'    texture {{ pigment {{ color {col} }} {_pov_finish()} }}')
                        lines_out.append('    double_illuminate')
                        lines_out.append('  }')
        elif t == 'cylinder':
            r=float(p.get('radius',1.0)); h=float(p.get('height',2.0))
            cap_b = world_M * Vec3(0, -h/2, 0)
            cap_t = world_M * Vec3(0,  h/2, 0)
            lines_out.append(f'  cylinder {{ <{cap_b.x:.4f},{cap_b.y:.4f},{cap_b.z:.4f}>,'
                             f'<{cap_t.x:.4f},{cap_t.y:.4f},{cap_t.z:.4f}>,{r}')
            lines_out.append(f'    {tx_block}')
            lines_out.append('  }')
        elif t == 'torus':
            R=float(p.get('outer_radius',2.0)); r=float(p.get('inner_radius',0.5))
            lines_out.append(f'  torus {{ {R},{r}  {tx_block}')
            lines_out.append(f'    translate <{wpx:.4f},{wpy:.4f},{wpz:.4f}>')
            lines_out.append('  }')
        elif t == 'plane':
            lines_out.append(f'  plane {{ y,{wpy:.4f}  {tx_block} }}')
        elif t == 'cone':
            rb=float(p.get('base_radius',1.0)); rt=float(p.get('top_radius',0.0))
            h=float(p.get('height',2.0))
            cap_b = world_M * Vec3(0, -h/2, 0)
            cap_t = world_M * Vec3(0,  h/2, 0)
            lines_out.append(f'  cone {{ <{cap_b.x:.4f},{cap_b.y:.4f},{cap_b.z:.4f}>,{rb},'
                             f'<{cap_t.x:.4f},{cap_t.y:.4f},{cap_t.z:.4f}>,{rt}')
            lines_out.append(f'    {tx_block}')
            lines_out.append('  }')
        elif t == 'capsule':
            r=float(p.get('radius',1.0)); h=float(p.get('height',2.0))
            cap_b = world_M * Vec3(0, -h/2, 0)
            cap_t = world_M * Vec3(0,  h/2, 0)
            lines_out.append(f'  union {{')
            lines_out.append(f'    cylinder {{ <{cap_b.x:.4f},{cap_b.y:.4f},{cap_b.z:.4f}>,'
                             f'<{cap_t.x:.4f},{cap_t.y:.4f},{cap_t.z:.4f}>,{r} }}')
            lines_out.append(f'    sphere {{ <{cap_t.x:.4f},{cap_t.y:.4f},{cap_t.z:.4f}>,{r} }}')
            lines_out.append(f'    sphere {{ <{cap_b.x:.4f},{cap_b.y:.4f},{cap_b.z:.4f}>,{r} }}')
            lines_out.append(f'    {tx_block}')
            lines_out.append('  }')
        elif t == 'text':
            content  = str(p.get('content', 'text')).replace('"', "'")
            size     = float(p.get('size', 5.0))
            depth_t  = float(p.get('depth', 0.5))
            font     = str(p.get('font', 'timrom.ttf'))
            offset_x = -len(content) * size * 0.35
            dest = text_lines if text_lines is not None else lines_out
            dest.append('  text {')
            dest.append(f'    ttf "{font}" "{content}" {depth_t:.3f}, 0')
            dest.append(f'    {tx_block}')
            dest.append(f'    scale {size:.4f}')
            dest.append(f'    translate <{offset_x:.4f}, 0, 0>')
            dest.append(f'    scale <-1,1,1>')
            if text_lines is not None:
                # emit()'s convention: rotate to match the scene, then place
                _txt_el = View(vp).el_deg
                _txt_az = vp.az
                if vp.look_at and (vp.look_at.x or vp.look_at.y or vp.look_at.z):
                    lx_ = vp.look_at.x; ly_ = vp.look_at.y; lz_ = vp.look_at.z
                    dest.append(f'    translate <{-lx_:.4f},{-ly_:.4f},{-lz_:.4f}>')
                    dest.append(f'    rotate <0,{_txt_az:.4f},0>')
                    dest.append(f'    rotate <{_txt_el:.4f},0,0>')
                else:
                    dest.append(f'    rotate <0,{_txt_az:.4f},0>')
                    dest.append(f'    rotate <{_txt_el:.4f},0,0>')
                    _txt_roll = View(vp).roll_deg
                    if _txt_roll: dest.append(f'    rotate <0,0,{_txt_roll:.4f}>')
            else:
                dest.append(f'    translate <{wpx:.4f},{wpy:.4f},{wpz:.4f}>')
            dest.append('  }')
        elif t == 'cube':
            pass  # unreachable: the real cube handler is the earlier
                  # 'elif t == cube' branch above -- this dead second one
                  # was my own mistaken addition while diagnosing a bug
                  # that turned out to not be here (verified: the real
                  # handler already emits all 12 triangles correctly,
                  # split across per-face-brightness colour groups).
                  # Left as a stub, not silently deleted, so a future
                  # diff shows exactly what was removed and why.
        else:
            # General tessellated shapes (prism, subdivided
            # dodecahedron/tetrahedron/octahedron etc). Smooth per-vertex
            # normals so POV-Ray Phong-interpolates shading across each
            # face -- without this every triangle is a flat, uniformly
            # lit patch, so a curved shape renders as a visibly faceted
            # polyhedron instead of a smooth curve regardless of how
            # fine the tessellation is.
            tris = tessellate_object(_obj_no_children(obj), parent_M)     # the object's own 'subdivisions' applies
            if tris:
                lines_out.extend(_pov_mesh2_lines(tris, tx_block))

    def emit_pov_object(obj, parent_M, lines_out, tx_override=None):
        """Emit a single object's POV geometry into lines_out."""
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M
        if _skip_in_emit(obj): return
        mat   = obj.material
        fill  = h2pov(mat.fill)
        tx_block = tx_override or (
            f'texture {{ pigment {{ color {fill} }} {mat.povray_finish} }}' if mat.povray_finish else
            f'texture {{ pigment {{ color {fill} transmit {1-mat.opacity:.2f} }} }}' if mat.opacity < 1 else
            f'texture {{ pigment {{ color {fill} }} {_pov_finish()} }}'
        )
        _emit_pov_geometry(obj, parent_M, world_M, tx_block, lines_out)

    def is_mesh2(obj, parent_M):
        """True when this shape is written to POV-Ray as mesh2 (cube, polyhedra, prism): patches, not a solid, so difference{}
        cannot subtract it or from it. Asked of the emitter itself, so it can never disagree with what is really written."""
        piece = []
        emit_pov_object(obj, parent_M, piece)
        return any('mesh2' in l for l in piece)

    # Emit merge groups first (union{} -- removes internal surfaces)
    for gname, grp_objs in merge_groups.items():
        rep_mat = grp_objs[0].material
        fill = h2pov(rep_mat.fill); shine = rep_mat.shininess
        tx = (f'texture {{ pigment {{ color {fill} }} {rep_mat.povray_finish} }}' if rep_mat.povray_finish else
              f'texture {{ pigment {{ color {fill} transmit {1-rep_mat.opacity:.2f} }} }}' if rep_mat.opacity < 1 else
              f'texture {{ pigment {{ color {fill} }} {_pov_finish()} }}')
        lines.append(f'// merge_group={gname}')
        lines.append('union {')
        for obj in grp_objs:
            parent = scene.find_parent(obj.id)
            parent_M = scene.world_matrix_of(parent.id) if parent else None
            lines.append(f'  // {obj.id}')
            emit_pov_object(obj, parent_M, lines)
        # Only add group-level texture if objects don't have per-face textures.
        # Cubes use per-face shading (inline textures), so skip group texture for them.
        # Null objects are transparent hinges -- exclude from the check.
        renderable = [o for o in grp_objs if o.type != 'null']
        all_cubes = all(o.type == 'cube' for o in renderable)
        if not all_cubes:
            lines.append(f'  {tx}')
        lines.append('}')
        lines.append('')

    # Emit blob groups (blob{} -- smooth organic merging between components)
    for gname, grp_objs in blob_groups.items():
        rep_mat = grp_objs[0].material
        fill = h2pov(rep_mat.fill); shine = rep_mat.shininess
        tx = (f'texture {{ pigment {{ color {fill} }} {rep_mat.povray_finish} }}' if rep_mat.povray_finish else
              f'texture {{ pigment {{ color {fill} transmit {1-rep_mat.opacity:.2f} }} }}' if rep_mat.opacity < 1 else
              f'texture {{ pigment {{ color {fill} }} {_pov_finish()} }}')
        lines.append(f'// blob_group={gname}')
        lines.append('blob {')
        lines.append('  threshold 0.5')
        for obj in grp_objs:
            parent = scene.find_parent(obj.id)
            parent_M = scene.world_matrix_of(parent.id) if parent else None
            local_M  = obj.transform.matrix()
            world_M  = (parent_M * local_M) if parent_M else local_M
            wp  = world_M * Vec3(0, 0, 0)
            p   = obj.params
            t   = obj.type
            sc  = obj.transform.scale
            lines.append(f'  // {obj.id}')
            if t in ('sphere', 'icosahedron', 'octahedron', 'tetrahedron', 'dodecahedron'):
                r = float(p.get('radius', 1.0)) * max(sc.x, sc.y, sc.z)
                lines.append(f'  sphere {{ <{wp.x:.4f},{wp.y:.4f},{wp.z:.4f}>, {r:.4f}, 2.0 }}')
            elif t == 'cylinder':
                r = float(p.get('radius', 1.0)); h = float(p.get('height', 2.0))
                cb = world_M * Vec3(0, -h/2, 0)
                ct = world_M * Vec3(0,  h/2, 0)
                lines.append(f'  cylinder {{ <{cb.x:.4f},{cb.y:.4f},{cb.z:.4f}>,'
                             f'<{ct.x:.4f},{ct.y:.4f},{ct.z:.4f}>,{r:.4f}, 2.0 }}')
            else:
                # Fallback: approximate as sphere using bounding radius
                r = scene.world_radius(obj)
                lines.append(f'  sphere {{ <{wp.x:.4f},{wp.y:.4f},{wp.z:.4f}>, {r:.4f}, 2.0 }}')
        lines.append(f'  {tx}')
        lines.append('}')
        lines.append('')

    # -- Clay deformation: emit difference{} for objects with deformed_by tags --
    # deformed_by=<presser_id> tags are set by the 'press' op and recorded in
    # the DMS file. The base object is emitted first, then all pressers are
    # subtracted from it, carving sockets at each press point.
    carved_tris = [None]            # the carve is done once per export, and only if a mesh2 shape needs it
    for base_id, presser_ids in deform_map.items():
        base_obj = scene.find_object(base_id)
        if not base_obj or _should_skip(base_obj): continue
        if base_id in merge_group_ids or base_id in blob_group_ids: continue

        base_parent = scene.find_parent(base_id)
        base_M = scene.world_matrix_of(base_parent.id) if base_parent else None

        mat = base_obj.material
        fill = h2pov(mat.fill); shine = mat.shininess
        tx = (f'texture {{ pigment {{ color {fill} }} {mat.povray_finish} }}' if mat.povray_finish else
              f'texture {{ pigment {{ color {fill} transmit {1-mat.opacity:.2f} }} }}' if mat.opacity < 1 else
              f'texture {{ pigment {{ color {fill} }} {_pov_finish()} }}')

        valid_pressers = [pid for pid in presser_ids if scene.find_object(pid)]
        if not valid_pressers and base_id not in clipped_ids:
            continue  # presser deleted -- skip, base will render normally

        pressers_M = {}
        for pid in valid_pressers:
            pp = scene.find_parent(pid); pressers_M[pid] = scene.world_matrix_of(pp.id) if pp else None
        if base_id in clipped_ids or is_mesh2(base_obj, base_M) or any(is_mesh2(scene.find_object(pid), pressers_M[pid]) for pid in valid_pressers):
            # Not solids for POV-Ray (or sliced by a plane, which difference{} cannot do at all): carve the triangles (the same carve
            # the STL gets) and write ONE closed mesh instead.
            if carved_tris[0] is None: carved_tris[0] = _carved_triangles(scene) or {}
            tris = carved_tris[0].get(base_id)
            if tris:
                what = '; '.join(([f'carved by: {", ".join(valid_pressers)}'] if valid_pressers else []) + (['cut by a plane'] if base_id in clipped_ids else []))
                lines.append(f'// {base_id} ({what})')
                lines.extend(_pov_mesh2_lines(tris, tx))
                lines.append('')
                continue
            if not valid_pressers:                         # a cut that cannot be made here (no manifold3d): draw the whole shape, say so
                lines.append(f'// {base_id}: cut planes not applied (they need manifold3d: {CARVE_FIX})')
                emit_pov_object(base_obj, base_M, lines)
                lines.append('')
                continue
        lines.append(f'// {base_id} (deformed by: {", ".join(valid_pressers)})')
        lines.append('difference {')
        lines.append(f'  // base object')
        emit_pov_object(base_obj, base_M, lines)
        for pid in valid_pressers:
            presser = scene.find_object(pid)
            presser_parent = scene.find_parent(pid)
            presser_M = scene.world_matrix_of(presser_parent.id) if presser_parent else None
            lines.append(f'  // socket carved by: {pid}')
            emit_pov_object(presser, presser_M, lines)
        lines.append(f'  {tx}')
        lines.append('}')
        lines.append('')

    text_lines = []  # text objects emitted outside the union to avoid occlusion

    def emit(obj, parent_M=None):
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M

        # Skip null/group - but still recurse into children
        if _skip_in_emit(obj):
            for child in obj.children: emit(child, world_M)
            return

        # Skip objects emitted as part of a merge_group or blob_group
        if obj.id in merge_group_ids or obj.id in blob_group_ids:
            for child in obj.children: emit(child, world_M)
            return

        # Skip objects emitted inside a deformed_by difference{} block, and the cavities that block subtracts
        if obj.id in deformed_ids or obj.id in cavity_ids:
            for child in obj.children: emit(child, world_M)
            return

        mat  = obj.material
        fill = h2pov(mat.fill)
        if mat.povray_finish:
            tx_block = f'texture {{ pigment {{ color {fill} }} {mat.povray_finish} }}'
        elif mat.opacity < 1:
            tx_block = f'texture {{ pigment {{ color {fill} transmit {1-mat.opacity:.2f} }} }}'
        else:
            tx_block = (f'texture {{ pigment {{ color {fill} }} '
                        f'{_pov_finish()} }}')

        lines.append(f'// {obj.id} ({obj.type})')
        _emit_pov_geometry(obj, parent_M, world_M, tx_block, lines, text_lines=text_lines)

        lines.append('')
        for child in obj.children: emit(child, world_M)

    for obj in scene.objects: emit(obj)

    # Weld-bridge geometry: tessellate_scene() (unlike the per-object
    # tessellate_object() calls used everywhere above) also generates the
    # bridging triangles between two objects joined via `weld`/`fuse` --
    # these have no single owning SceneObject, so the per-object emit()
    # above never sees them. Confirmed as a real, measured gap: a welded
    # pair's POV-Ray render was missing exactly the connecting geometry
    # that OBJ/STL/glTF (which go through tessellate_scene) already had.
    #
    # Uses _bridges_out, NOT tessellate_scene()'s normal return value --
    # that return value now combines a welded pair's OWN geometry plus
    # the bridge into one flattened blob (so every other exporter sees
    # one seamless piece), which would double up here: each member is
    # already declared above as its own analytical primitive, on
    # purpose, so a welded sphere stays an analytical sphere instead of
    # being tessellated into a triangle blob just because it got welded.
    # _bridges_out gives just the small connecting patch, nothing more.
    _bridges = []
    tessellate_scene(scene, subdivisions=3, _bridges_out=_bridges, carving='off')      # POV-Ray subtracts for itself
    for _obj_id, _target_id, _mat, _tris in _bridges:
        if not _tris:
            continue
        _label = f'{_obj_id}_weld_{_target_id}'
        _fill = h2pov(_mat.fill)
        _tx_block = (f'texture {{ pigment {{ color {_fill} }} '
                     f'{_pov_finish()} }}')
        lines.append(f'// {_label} (weld bridge)')
        _rk = _pt_key
        _all_v = list({_rk(v) for tri in _tris for v in tri})
        _vi = {v: i for i, v in enumerate(_all_v)}
        _normals = [[0.0, 0.0, 0.0] for _ in _all_v]
        for tri in _tris:
            a, b, c = tri
            ab = (b[0]-a[0], b[1]-a[1], b[2]-a[2])
            ac = (c[0]-a[0], c[1]-a[1], c[2]-a[2])
            fn = (ab[1]*ac[2]-ab[2]*ac[1], ab[2]*ac[0]-ab[0]*ac[2], ab[0]*ac[1]-ab[1]*ac[0])
            for v in (a, b, c):
                idx = _vi[_rk(v)]
                _normals[idx][0] += fn[0]; _normals[idx][1] += fn[1]; _normals[idx][2] += fn[2]
        for n in _normals:
            m = math.sqrt(n[0]**2 + n[1]**2 + n[2]**2)
            if m > 1e-12:
                n[0] /= m; n[1] /= m; n[2] /= m
        lines.append('  mesh2 {')
        lines.append(f'    vertex_vectors {{ {len(_all_v)},')
        for v in _all_v: lines.append(f'      <{v[0]:.4f},{v[1]:.4f},{v[2]:.4f}>,')
        lines.append('    }')
        lines.append(f'    normal_vectors {{ {len(_all_v)},')
        for n in _normals: lines.append(f'      <{n[0]:.4f},{n[1]:.4f},{n[2]:.4f}>,')
        lines.append('    }')
        lines.append(f'    face_indices {{ {len(_tris)},')
        for tri in _tris:
            ia, ib, ic = _vi[_rk(tri[0])], _vi[_rk(tri[1])], _vi[_rk(tri[2])]
            lines.append(f'      <{ia},{ib},{ic}>,')
        lines.append('    }')
        lines.append(f'    normal_indices {{ {len(_tris)},')
        for tri in _tris:
            ia, ib, ic = _vi[_rk(tri[0])], _vi[_rk(tri[1])], _vi[_rk(tri[2])]
            lines.append(f'      <{ia},{ib},{ic}>,')
        lines.append('    }')
        lines.append(f'    {_tx_block}')
        lines.append('    double_illuminate')
        lines.append('  }')
        lines.append('')

    # Close the union.
    # cam_flip=True  (cz<0): camera flipped to +Z, geometry correct as-is.
    # Both cases need X mirror to match native -rx convention (world +X = screen left).
    # cam_flip additionally moved the camera to +Z -- that fixes front-back.
    # scale <-1,1,1> fixes left-right in both cases.
    lines.append('}')
    # Rotate scene to match az/el viewpoint -- camera is fixed at <0,0,-dist>.
    # Rotation order: az (Y axis) first, then el (X axis). Matches native _view().
    # PITCH_INVERSION: negate el for POV to match native forward-pitch convention.
    _pov_el = View(vp).el_deg
    # az uses clockwise convention -- negate for POV right-hand rule
    _pov_az = vp.az
    # look_at offset: if look_at is set, translate scene so look_at is at origin
    lx, ly, lz = _look_at(vp)
    _pov_roll = View(vp).roll_deg
    if lx or ly or lz:
        lines.append(f'object {{ DM_scene translate <{-lx:.4f},{-ly:.4f},{-lz:.4f}> rotate <0,{_pov_az:.4f},0> rotate <{_pov_el:.4f},0,0> rotate <0,0,{_pov_roll:.4f}> }}')
    else:
        lines.append(f'object {{ DM_scene rotate <0,{_pov_az:.4f},0> rotate <{_pov_el:.4f},0,0> rotate <0,0,{_pov_roll:.4f}> }}')
    lines.append('')
    if text_lines:
        lines.append('// Text labels (outside union for correct visibility)')
        lines.extend(text_lines)
        lines.append('')

    with open(out_path, 'w', encoding='utf-8') as f: f.write('\n'.join(lines))
    exported = [o for o in scene.all_objects() if not _should_skip(o)]
    return f"Exported POV-Ray: {out_path} ({len(exported)} object{'s' if len(exported)!=1 else ''})."


# -- OBJ ----------------------------------------------------------------------

def _viewpoint_export_matrix(scene):
    """Return a Y-rotation matrix that orients the scene so DM's viewpoint
    faces the standard front direction used by OBJ/STL viewers (camera at -Z).
    Rotating by -az aligns DM's view with az=0 (standard front).
    """
    vp = scene.active_viewpoint()
    return Mat4.rotate_y(-vp.az)


def export_obj(scene, out_path):
    """Export scene as Wavefront OBJ -- compatible with Blender and most 3D tools.
    Geometry is exported in DM world space (no camera rotation applied).

    Uses tessellate_scene() rather than walking objects and calling
    tessellate_object() directly -- that duplicate-walker pattern used to
    live here, and it silently bypassed tessellate_scene()'s cross-object
    'weld' pass (a weld bridge isn't owned by any single SceneObject, so
    a per-object-only walk never sees it). Confirmed as a real bug, not a
    hypothetical: exporting a pierced+welded assembly through the old
    per-object walker produced open, unwelded boundary loops in the
    output file even though the exact same construction tessellated
    correctly (fully watertight) via tessellate_scene() in-process.

    F-OBJ-MTL (pending): OBJ supports colour via a .mtl sidecar file.
    When implemented, each object's fill colour will be written as a named
    material in <out_path>.mtl and referenced from the OBJ via 'usemtl'.
    """
    lines = [f'# DwarvenModeller OBJ  {_now()[:19]}', *_note_lines(scene, '# '), '']
    offset = 1      # OBJ vertex indices are 1-based and global across the whole file

    for tris, material, label in tessellate_scene(scene):      # each object's own 'subdivisions' setting applies
        if not tris: continue
        # Each object's faces MUST directly follow its own 'o' and vertices: a
        # reader attributes every 'f' to the most recent 'o', so writing all
        # faces at the end of the file made every face belong to the LAST object.
        lines.extend([f'o {label}', f'# fill={material.fill}'])
        for tri in _dm_to_rh_tris(tris):
            for v in tri:
                lines.append(f'v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}')
        for i in range(len(tris)):
            a = offset+i*3; lines.append(f'f {a} {a+1} {a+2}')
        offset += len(tris)*3
        lines.append('')

    with open(out_path, 'w', encoding='utf-8') as f: f.write('\n'.join(lines))

    # OBJ cannot hold a camera, so the view is written beside it, in the OBJ's own axes (right-handed, Y up).
    sidecar = _write_camera_sidecar(scene, out_path, _dm_to_rh_point)
    return f"Exported OBJ: {out_path}. Camera view: {sidecar}."


# -- STL ----------------------------------------------------------------------

def _owner_note(owners, what):
    """One sentence naming the objects behind a refusal, with how many of `what` each one has."""
    if not owners: return "No single object could be singled out."
    return f"Objects with {what} (count each): " + ", ".join(f"'{k}' ({n})" for k, n in owners.items()) + "."


def export_stl(scene, out_path, subdivisions=None):
    """Export scene as binary STL -- universal 3D printing format (Z-up).
    Geometry in DM world space. The view is written beside it as NAME.camera.json (see _write_camera_sidecar).

    Refuses to export a mesh that isn't watertight. STL has no concept of
    "material" -- it is only a boundary surface, printed by filling
    everything that surface encloses. A mesh with open boundary edges (an
    un-capped prism end left open via 'open' and never welded shut, a
    pierced hole, a custom bend profile that was never given real wall
    thickness via 'hollow') doesn't enclose a volume at all: a slicer
    handed that file either rejects it outright or silently "solidifies"
    it into something that was never actually modelled. Same underlying
    problem the modelling-time checks in validation.py exist for --
    checked again here because tessellation, welding and per-object
    boundary bridging can each independently leave a gap that no single
    dimension value would have caught.
    """
    try: pairs = tessellate_scene(scene, subdivisions, carving='strict')
    except CarvingUnavailable as e: raise DegenerateGeometryError(f"Cannot export STL: {e}. A printer would print it solid.") from None
    # DM is left-handed; STL is right-handed. _dm_to_rh_tris does that one mirror (and orients per OBJECT);
    # only a proper rotation to Z-up remains below, so STL can never be a mirror image of the glTF/OBJ.
    groups = [(label, list(_dm_to_rh_tris(obj_tris))) for obj_tris, _, label in pairs]
    tris  = [tri for _, ts in groups for tri in ts]

    # Each part is judged on its own. Parts that merely TOUCH (an eye sitting in its carved socket shares that surface exactly)
    # are an assembly, not a fault; a fault INSIDE one part (a bad weld seam, an open end) is still refused.
    for part in ([g] for g in groups):
        part_tris = part[0][1]
        bad_edges = _non_manifold_edges(part_tris)
        if bad_edges:
            raise DegenerateGeometryError(
                f"Cannot export STL: {len(bad_edges)} edge(s) are shared by "
                f"more than two triangles. STL describes a surface where "
                f"exactly two faces meet at every edge, the same way two "
                f"sheets of material can only ever have one seam between "
                f"them -- three or more meeting at once means some part of "
                f"the mesh genuinely overlaps itself, which a slicer cannot "
                f"resolve into a real solid. This usually means duplicate or "
                f"redundant geometry was generated for the same patch of "
                f"material. {_owner_note(_objects_owning_edges(part, bad_edges), 'those edges')}")

        gaps = _boundary_loops(part_tris)
        if gaps:
            sizes = sorted((len(loop) for loop in gaps), reverse=True)
            raise DegenerateGeometryError(
                f"Cannot export STL: {part[0][0]!r} is not watertight -- "
                f"{len(gaps)} open boundary loop(s) found (vertex counts "
                f"{sizes}). STL only describes a surface; an open gap means "
                f"there is no material on one side of it, and a slicer cannot "
                f"3D print that. Common causes: 'open' left on a prism end "
                f"that was never welded shut, a custom bend profile used "
                f"without 'hollow' to give it real wall thickness, or a "
                f"'pierce' hole. Close the gap (weld/hollow/cap) before "
                f"exporting, or export a different object if this one is "
                f"still a work in progress. "
                f"{_owner_note(_objects_owning_edges(part, [(l[i], l[(i + 1) % len(l)]) for l in gaps for i in range(len(l))]), 'the open edges')}")


    # Parts that touch share edges (an eye in its carved socket: 4 triangles on every rim edge) and that is fine; parts that
    # OVERLAP in volume (two cubes accidentally stacked in the same place) are not, and a slicer cannot make one solid of them.
    shared_bad = _non_manifold_edges(tris)
    if shared_bad:
        owners = _objects_owning_edges(groups, shared_bad)
        overlap = overlapping_parts({label: obj_tris for obj_tris, _, label in pairs if label in owners})
        if overlap is None or overlap:        # overlapping, or impossible to tell: refuse, as before
            raise DegenerateGeometryError(
                f"Cannot export STL: {len(shared_bad)} edge(s) are shared by more than two triangles. STL describes a surface "
                f"where exactly two faces meet at every edge, the same way two sheets of material can only ever have one seam "
                f"between them -- three or more meeting at once means some part of the mesh genuinely overlaps itself, which a "
                f"slicer cannot resolve into a real solid. This usually means duplicate or redundant geometry was generated for "
                f"the same patch of material. {_owner_note(owners, 'those edges')}")

    def normal(tri):
        a,b,c = [Vec3(*v) for v in tri]
        ab=b-a; ac=c-a
        n=Vec3(ab.y*ac.z-ab.z*ac.y, ab.z*ac.x-ab.x*ac.z, ab.x*ac.y-ab.y*ac.x)
        l=n.length()
        return (n.x/l, n.y/l, n.z/l) if l>1e-10 else (0,0,1)

    # tris are now right-handed Y-up; rotate (proper rotation, det +1) to Z-up, the slicer convention.
    # Composed with the mirror above, DM (x, y, z) lands at STL (x, z, y): DM's forward becomes STL's +Y.
    stl_v = _rh_to_stl_point
    def stl_n(n): return (n[0], -n[2], n[1])

    header = (b'DwarvenModeller STL export' + b'\x00'*54)[:80]
    buf    = [header, struct.pack('<I', len(tris))]
    for tri in tris:
        nx,ny,nz = normal(tri)
        cnx,cny,cnz = stl_n((nx,ny,nz))
        buf.append(struct.pack('<fff', cnx,cny,cnz))
        for v in tri: buf.append(struct.pack('<fff', *stl_v(v)))
        buf.append(struct.pack('<H', 0))
    with open(out_path, 'wb') as f:
        for b in buf: f.write(b)

    # STL cannot hold a camera either: the view goes beside it, in the STL's own axes (Z up), the same mapping as the geometry.
    sidecar = _write_camera_sidecar(scene, out_path, lambda p: _rh_to_stl_point(_dm_to_rh_point(p)))
    return f"Exported STL: {out_path} ({len(tris)} triangles). Camera view: {sidecar}."


# -- X3D ----------------------------------------------------------------------

def export_x3d(scene, out_path):
    """Export scene as X3D - browser-viewable 3D (every shape is written as an IndexedFaceSet of its world-space mesh)."""
    vp = scene.active_viewpoint()
    carved, gone = {}, set()
    jobs = carvings(scene)
    if jobs:       # carved shapes come from the shared carving (or, if it cannot be done, a note on stderr and the old output)
        triples = tessellate_scene(scene)
        carved = {label: tris for tris, _, label in triples if label in jobs}
        gone   = {c for c in empty_space(scene, jobs) if c not in {label for _, _, label in triples}}      # only what really was subtracted

    def h2x3d(h):
        r,g,b=_hex_to_rgb(h); return f'{r/255:.3f} {g/255:.3f} {b/255:.3f}'

    # The camera is DM's own view (View) put through the same z mirror as the geometry. It used to be written
    # from pitch alone at a fixed distance of 50, so every yaw, roll, look-at and explicit position looked identical.
    ax, ay, az, ang = _rotation_to_axis_angle(*_camera_axes_rh(vp))
    px, py, pz = _dm_to_rh_point(_camera_position(scene, vp))
    cx, cy, cz = _dm_to_rh_point(_look_at(vp))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE X3D PUBLIC "ISO//Web3D//DTD X3D 3.3//EN"',
        '  "http://www.web3d.org/specifications/x3d-3.3.dtd">',
        '<X3D version="3.3">',
        '<head>',
        f'  <meta name="generator" content="DwarvenModeller"/>',
        f'  <meta name="created"   content="{_now()[:19]}"/>',
        *([f'  <meta name="title" content="{_xml_attr(scene.title)}"/>'] if scene.title else []),
        *([f'  <meta name="description" content="{_xml_attr(scene.description)}"/>'] if scene.description else []),
        '</head>',
        '<Scene>',
        f'  <Viewpoint position="{px:.5f} {py:.5f} {pz:.5f}" orientation="{ax:.6f} {ay:.6f} {az:.6f} {ang:.6f}" '
        f'centerOfRotation="{cx:.5f} {cy:.5f} {cz:.5f}" description="default"/>',
        '',
    ]

    def emit(obj, parent_M=None):
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M
        if _skip_in_emit(obj) or obj.id in gone:
            for child in obj.children: emit(child, world_M)
            return
        mat = obj.material
        fill= h2x3d(mat.fill)
        t   = obj.type

        # Geometry ALWAYS comes from the shared world-space tessellation, like every other format.
        # X3D's native Box/Cylinder/Sphere were dropped: that path wrote the object's translation and
        # scale but never its ROTATION, and the mesh path wrapped vertices that were ALREADY in world
        # space in a Transform translated by the object's position, moving every shape by its own
        # position twice. The Transform is therefore the identity.
        tris = carved[obj.id] if obj.id in carved else tessellate_object(_obj_no_children(obj), parent_M)

        lines.append(f'  <!-- {obj.id} ({t}) -->')
        lines.append(f'  <Transform>')
        lines.append(f'    <Shape DEF=\"{obj.id}\">')
        lines.append(f'      <Appearance>')
        lines.append(f'        <Material diffuseColor=\"{fill}\" '
                     f'transparency=\"{1-mat.opacity:.3f}\" shininess=\"{mat.shininess:.3f}\"/>')
        lines.append(f'      </Appearance>')
        if tris:
            all_v=[v for tri in _dm_to_rh_tris(tris) for v in tri]
            coords=' '.join(f'{v[0]:.3f} {v[1]:.3f} {v[2]:.3f}' for v in all_v)
            indices=' '.join(f'{i*3} {i*3+1} {i*3+2} -1' for i in range(len(tris)))
            lines.append(f'      <IndexedFaceSet solid=\"true\" coordIndex=\"{indices}\">')
            lines.append(f'        <Coordinate point=\"{coords}\"/>')
            lines.append(f'      </IndexedFaceSet>')

        lines.extend([f'    </Shape>', f'  </Transform>', ''])
        for child in obj.children: emit(child, world_M)

    for obj in scene.objects: emit(obj)
    lines += ['</Scene>', '</X3D>']
    with open(out_path, 'w', encoding='utf-8') as f: f.write('\n'.join(lines))
    n = len([o for o in scene.all_objects() if not _should_skip(o)])
    return f"Exported X3D: {out_path} ({n} objects)."


# -- glTF --------------------------------------------------------------------─

def export_gltf(scene, out_path, subdivisions=None):
    """Export scene as glTF 2.0 with embedded binary. Works in Blender, web, games.

    #doc COORDINATE SYSTEM: DM is Y-up, Z-toward-viewer (az=0).
    glTF is Y-up, Z-backward. Mesh vertices export correctly (world-space Y-up).
    Camera position is converted: glTF cam_z = -DM cam_z (Z-axis flip).
    A camera node is embedded using the scene's stored viewpoint so Blender
    opens at the correct angle automatically.
    """
    vp   = scene.active_viewpoint()
    pairs = tessellate_scene(scene, subdivisions)
    gltf = {
        'asset': {'version':'2.0','generator':'DwarvenModeller'},
        'scene': 0,
        'scenes': [{'nodes': list(range(len(pairs))) + [-2]}],  # -2 = camera node added at end
        'nodes': [], 'meshes': [], 'materials': [],
        'cameras': [],
        'accessors': [], 'bufferViews': [], 'buffers': [],
    }
    if scene.title: gltf['scenes'][0]['name'] = scene.title
    if scene.description: gltf['asset']['extras'] = {'description': scene.description}
    bin_data = bytearray()

    def add_buffer_view(data_bytes, target):
        offset = len(bin_data); bin_data.extend(data_bytes)
        while len(bin_data)%4: bin_data.append(0)
        gltf['bufferViews'].append({'buffer':0,'byteOffset':offset,
                                    'byteLength':len(data_bytes),'target':target})
        return len(gltf['bufferViews'])-1

    def add_accessor(bv_idx, comp_type, count, acc_type, mins, maxs):
        gltf['accessors'].append({'bufferView':bv_idx,'byteOffset':0,
                                   'componentType':comp_type,'count':count,
                                   'type':acc_type,'min':mins,'max':maxs})
        return len(gltf['accessors'])-1

    ARRAY_BUFFER=34962; ELEMENT_BUFFER=34963; FLOAT=5126; UINT=5125

    for i,(tris,mat,label) in enumerate(pairs):
        if not tris: continue
        verts=[v for tri in _dm_to_rh_tris(tris) for v in tri]; n_v=len(verts)
        pos_bytes=bytearray()
        for v in verts: pos_bytes+=struct.pack('<fff', v[0], v[1], v[2])
        xs=[v[0] for v in verts]; ys=[v[1] for v in verts]; zs=[v[2] for v in verts]
        pos_bv =add_buffer_view(bytes(pos_bytes),ARRAY_BUFFER)
        pos_acc=add_accessor(pos_bv,FLOAT,n_v,'VEC3',[min(xs),min(ys),min(zs)],[max(xs),max(ys),max(zs)])
        idx_bytes=bytearray()
        for j in range(n_v): idx_bytes+=struct.pack('<I',j)
        idx_bv =add_buffer_view(bytes(idx_bytes),ELEMENT_BUFFER)
        idx_acc=add_accessor(idx_bv,UINT,n_v,'SCALAR',[0],[n_v-1])
        r,g,b=_hex_to_rgb(mat.fill)
        gltf['materials'].append({'name':f'mat_{i}','pbrMetallicRoughness':{
            'baseColorFactor':[r/255,g/255,b/255,mat.opacity],
            'metallicFactor':mat.shininess,'roughnessFactor':1.0-mat.shininess},
            'alphaMode':'BLEND' if mat.opacity<1.0 else 'OPAQUE'})
        gltf['meshes'].append({'name':f'mesh_{i}','primitives':[{
            'attributes':{'POSITION':pos_acc},'indices':idx_acc,'material':i}]})
        gltf['nodes'].append({'mesh':i,'name':label})

    # -- Camera node ----------------------------------------------------------─
    # DM: Y-up, Z-toward-viewer (az=0 = camera at -Z looking toward +Z)
    # glTF: Y-up, Z-backward (camera looks along its local -Z axis)
    # Conversion: X unchanged, Y unchanged, Z negated.
    lx, ly, lz = _look_at(vp)
    dm_cx, dm_cy, dm_cz = _camera_position(scene, vp)

    # The camera is DM's own view put through the same z mirror as the geometry (see export_x3d). The old hand-rolled
    # look-at took right = cross(up, forward), the NEGATIVE of the right-handed right, so its rotation was a mirror
    # and the quaternion was not even unit length; it also could not express roll.
    gcx, gcy, gcz = _dm_to_rh_point((dm_cx, dm_cy, dm_cz))
    qx, qy, qz, qw = _rotation_to_quaternion(*_camera_axes_rh(vp))

    gltf['cameras'].append({'type':'perspective',
                             'perspective':{'yfov':0.698,'aspectRatio':1.0,
                                            'znear':0.1,'zfar':1000.0}})
    cam_node_idx = len(gltf['nodes'])
    gltf['nodes'].append({
        'name': 'DwarvenCamera',
        'camera': 0,
        'translation': [round(gcx,4), round(gcy,4), round(gcz,4)],
        'rotation':    [round(qx,6),  round(qy,6),  round(qz,6), round(qw,6)],
        'extras':      {'look_at': [lx, ly, -lz]},
    })
    gltf['scenes'][0]['nodes'] = [i for i in gltf['scenes'][0]['nodes'] if i != -2] + [cam_node_idx]

    b64=base64.b64encode(bytes(bin_data)).decode('ascii')
    gltf['buffers']=[{'byteLength':len(bin_data),
                      'uri':f'data:application/octet-stream;base64,{b64}'}]

    if out_path.lower().endswith('.glb'):
        # GLB binary container format
        json_bytes = json.dumps(gltf, separators=(',',':')).encode('utf-8')
        # Pad JSON chunk to 4-byte boundary with spaces
        while len(json_bytes) % 4: json_bytes += b' '
        # GLB header: magic(4) + version(4) + total_length(4)
        # JSON chunk: length(4) + type(4=0x4E4F534A "JSON") + data
        # BIN chunk:  length(4) + type(4=0x004E4942 "BIN\0") + data
        # For self-contained GLB with base64 buffer, just write JSON chunk only
        chunk_json = struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
        total_len  = 12 + len(chunk_json)
        header     = struct.pack('<III', 0x46546C67, 2, total_len)
        with open(out_path, 'wb') as f: f.write(header + chunk_json)
    else:
        with open(out_path, 'w', encoding='utf-8') as f: json.dump(gltf, f, indent=2)
    n=len([p for p in pairs if p[0]])
    return f"Exported glTF: {out_path} ({n} meshes, {sum(len(t) for t,_,_ in pairs)} triangles)."


# -- CSS 3D ------------------------------------------------------------------─

def export_css3d(scene, out_path, size=600):
    """
    Export scene as HTML/CSS 3D. Sphere → border-radius:50% div.
    Renders in any browser with zero dependencies.
    """
    vp       = scene.active_viewpoint()
    all_objs = scene.all_objects()
    if not all_objs: return "Scene is empty."
    positions = [scene.world_pos(o) for o in all_objs]
    cx=sum(p.x for p in positions)/len(positions)
    cy=sum(p.y for p in positions)/len(positions)
    cz=sum(p.z for p in positions)/len(positions)
    radii = [scene.world_radius(o) for o in all_objs]
    max_r = max((abs(p.x-cx)+r for p,r in zip(positions,radii)), default=1)
    scale = (size*0.4)/max(max_r,1)

    html = [
        '<!DOCTYPE html><html>',
        '<head><meta charset="UTF-8">',
        f'<title>{os.path.basename(out_path)} - DwarvenModeller CSS 3D</title>',
        '<style>',
        'body{margin:0;background:#1a1a2e;display:flex;justify-content:center;align-items:center;height:100vh}',
        f'.scene{{width:{size}px;height:{size}px;perspective:800px;perspective-origin:50% 50%}}',
        f'.world{{width:{size}px;height:{size}px;position:relative;transform-style:preserve-3d;',
        f'        transform:rotateX({-vp.el:.1f}deg) rotateY({-(vp.az+45):.1f}deg)}}',
        '.obj{position:absolute;transform-style:preserve-3d;transform-origin:center center}',
        '.sphere{border-radius:50%}',
        '</style></head><body>',
        '<div class="scene"><div class="world">',
    ]

    for obj in all_objs:
        if _should_skip(obj): continue
        wp  = scene.world_pos(obj)
        r   = scene.world_radius(obj)
        sc  = obj.transform.scale
        mat = obj.material
        tx  =  (wp.x-cx)*scale
        ty  = -(wp.y-cy)*scale
        tz  = -(wp.z-cz)*scale
        sw  = r*2*scale*sc.x; sh=r*2*scale*sc.y
        shape = 'sphere' if obj.type in ('sphere','icosahedron','octahedron',
                                          'tetrahedron','dodecahedron') else 'obj'
        op_s  = f'opacity:{mat.opacity};' if mat.opacity<1 else ''
        html.append(
            f'  <div class="obj {shape}" title="{obj.id}" style="'
            f'width:{sw:.1f}px;height:{sh:.1f}px;background:{mat.fill};'
            f'border:1px solid {mat.stroke};{op_s}'
            f'transform:translate3d({tx-sw/2:.1f}px,{ty-sh/2:.1f}px,{tz:.1f}px) '
            f'rotateX({obj.transform.rotate.x:.1f}deg) '
            f'rotateY({obj.transform.rotate.y:.1f}deg) '
            f'rotateZ({obj.transform.rotate.z:.1f}deg);"></div>')

    html += ['</div></div></body></html>']
    with open(out_path,'w',encoding='utf-8') as f: f.write('\n'.join(html))
    n = len([o for o in all_objs if not _should_skip(o)])
    return f"Exported CSS 3D: {out_path} ({n} elements). Open in any browser."


# -- Spatial text (Braille / screen reader) ----------------------------------─

def export_spatial_text(scene, out_path):
    """
    Export a structured prose spatial description.
    No visual output - designed for screen readers, Braille displays, JAWS, NVDA.
    Pipe to any text-to-speech system or Braille terminal.
    """
    all_objs = scene.all_objects()
    lines    = [
        'DWARVEN MODELLER - SPATIAL SCENE DESCRIPTION',
        '=' * 50, '',
        f'Scene contains {len(all_objs)} objects.', '',
    ]
    if all_objs:
        positions=[scene.world_pos(o) for o in all_objs]
        radii    =[scene.world_radius(o) for o in all_objs]
        min_x=min(p.x-r for p,r in zip(positions,radii)); max_x=max(p.x+r for p,r in zip(positions,radii))
        min_y=min(p.y-r for p,r in zip(positions,radii)); max_y=max(p.y+r for p,r in zip(positions,radii))
        min_z=min(p.z-r for p,r in zip(positions,radii)); max_z=max(p.z+r for p,r in zip(positions,radii))
        lines.append(f'Dimensions: {max_x-min_x:.1f} wide, {max_y-min_y:.1f} tall, {max_z-min_z:.1f} deep.')
        lines.append('')

    TYPE_NAMES = {
        'sphere':'smooth sphere','icosahedron':'sphere (icosahedron)',
        'cube':'box','cylinder':'cylinder','tetrahedron':'tetrahedron (4-sided pyramid)',
        'octahedron':'octahedron (8-faced diamond)','dodecahedron':'dodecahedron (12 faces)',
        'plane':'flat plane','torus':'torus (ring)','null':'container (invisible)',
        'cone':'cone (tapered cylinder)','capsule':'capsule (cylinder with rounded caps)',
    }
    lines += ['OBJECTS', '-'*30, '']

    def describe(obj, depth=0, parent_M=None):
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M
        wp  = world_M * Vec3(0,0,0)
        sc  = obj.transform.scale
        r   = obj.get_param('radius', obj.get_param('width', 1.0))
        eff_r = scene.world_radius(obj)
        mat = obj.material
        ind = '  '*depth
        lines.append(f'{ind}Object: {obj.id}')
        lines.append(f'{ind}  Type: {TYPE_NAMES.get(obj.type, obj.type)}')
        if sc.x==sc.y==sc.z:
            lines.append(f'{ind}  Size: radius {eff_r:.2f} units ({_size_description(eff_r)}).')
        else:
            lines.append(f'{ind}  Size: base radius {r:.2f}, stretched x={sc.x:.2f} y={sc.y:.2f} z={sc.z:.2f}.')
        lines.append(f'{ind}  Position: {wp.x:.2f} right, {wp.y:.2f} up, {wp.z:.2f} forward.')
        rr,gg,bb=_hex_to_rgb(mat.fill)
        op_s=f', {int(mat.opacity*100)}% opaque' if mat.opacity<1 else ''
        lines.append(f'{ind}  Color: {_approximate_colour_name(rr,gg,bb)} ({mat.fill}){op_s}.')
        rot=obj.transform.rotate
        if rot.x or rot.y or rot.z:
            lines.append(f'{ind}  Rotated: x={Transform.display_angle(rot.x):.1f}° y={Transform.display_angle(rot.y):.1f}° z={Transform.display_angle(rot.z):.1f}°.')
        if obj.attach_point:
            ap=obj.attach_point
            lines.append(f'{ind}  Attached at local ({ap.x:.2f}, {ap.y:.2f}, {ap.z:.2f}).')
        if obj.tags: lines.append(f'{ind}  Tags: {", ".join(obj.tags)}.')
        lines.append('')
        for child in obj.children: describe(child, depth+1, world_M)

    for obj in scene.objects: describe(obj)

    lines += ['SPATIAL RELATIONSHIPS', '-'*30, '']
    flat = scene.all_objects()
    for i,a in enumerate(flat):
        for b in flat[i+1:]:
            pa=scene.world_pos(a); pb=scene.world_pos(b)
            d=_dist(pa,pb); off=Vec3(pb.x-pa.x,pb.y-pa.y,pb.z-pa.z)
            lines.append(f'  {b.id} is {d:.1f} units from {a.id} ({_direction_name(off)} {a.id}).')
    lines += ['', 'END OF SCENE DESCRIPTION', '='*50]

    with open(out_path,'w',encoding='utf-8') as f: f.write('\n'.join(lines))
    return f"Exported spatial text: {out_path} ({len(flat)} objects described)."


# -- SVG via POV-Ray (opt 4) --------------------------------------------------─

def export_svg_povray(scene, out_path, size=512):
    """Export scene as SVG by rendering via POV-Ray and embedding the PNG.
    Correct for ALL geometry including interpenetrating objects.
    The SVG is a standards-compliant wrapper; the image is base64-embedded.
    """
    import tempfile, subprocess, os, base64 as _b64

    # Write POV file to temp location
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False) as pf:
        pov_path = pf.name
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as imgf:
        png_path = imgf.name

    try:
        result = export_povray(scene, pov_path)
        if 'Error' in result or 'error' in result:
            return f"SVG(POV) failed at POV export: {result}"

        err = _run_povray(pov_path, png_path, size)
        if err: return f"SVG(POV) failed: {err}"

        # Embed PNG as base64 in SVG
        with open(png_path, 'rb') as f:
            png_b64 = _b64.b64encode(f.read()).decode('ascii')

        svg = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{size}" height="{size}" '
            f'viewBox="0 0 {size} {size}">\n'
            f'  <image x="0" y="0" width="{size}" height="{size}" '
            f'xlink:href="data:image/png;base64,{png_b64}"/>\n'
            '</svg>\n'
        )

        svg = _label_svg(svg, scene)
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(svg)

        kb = len(svg) // 1024
        return f"Exported SVG(POV): {out_path} ({size}×{size}px, {kb}KB)."

    finally:
        _discard_files(pov_path, png_path)


def _trace_png(vtracer, png_path, out_path):
    """Trace a PNG into a vector SVG with vtracer. The trace settings live here, once. vtracer 1.x takes them in a Config and has no
    convert_image_to_svg_py; 0.6.x takes the same settings as keywords and calls the colour mode 'colormode'. Same picture either way."""
    settings = dict(hierarchical='stacked', mode='spline', filter_speckle=4, color_precision=6, layer_difference=16,
                    corner_threshold=60, length_threshold=4.0, max_iterations=10, splice_threshold=45, path_precision=3)
    if _caps.vtracer_api(vtracer) == 'config': vtracer.convert_file(png_path, out_path, vtracer.Config(clustering='color-cluster', **settings))
    else: vtracer.convert_image_to_svg_py(png_path, out_path, colormode='color', **settings)


def export_svg_trace(scene, out_path, size=512):
    """Export scene as TRUE VECTOR SVG via POV-Ray render + vtracer polygon trace.
    Pipeline: scene → POV-Ray render → PNG → vtracer → vector SVG paths.
    Result is fully scalable with no embedded raster. Works for ALL geometry.
    Requires: povray, vtracer (pip install vtracer)
    """
    import tempfile, subprocess, os

    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False) as pf:
        pov_path = pf.name
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as imgf:
        png_path = imgf.name

    try:
        # Step 1: POV-Ray render
        result = export_povray(scene, pov_path)
        if 'Error' in result or 'error' in result:
            return f"SVG(trace) failed at POV stage: {result}"

        # Check vtracer BEFORE spending seconds on a render that could not be used.
        try:
            import vtracer
        except ImportError:
            return _caps.missing_message('vtracer')
        if _caps.vtracer_api(vtracer) is None: return _caps.missing_message('vtracer')      # installed, but it offers no call DM knows
        err = _run_povray(pov_path, png_path, size)
        if err: return f"SVG(trace) failed: {err}"

        _trace_png(vtracer, png_path, out_path)

        if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
            return "SVG(trace) failed: vtracer produced no output."

        import re
        content = open(out_path, encoding='utf-8').read()
        labelled = _label_svg(content, scene)
        if labelled != content:
            with open(out_path, 'w', encoding='utf-8') as f: f.write(labelled)
            content = labelled
        n_paths = len(re.findall('<path', content))
        kb = os.path.getsize(out_path) // 1024
        return f"Exported SVG(trace): {out_path} ({n_paths} paths, {kb}KB, true vector)."

    finally:
        _discard_files(pov_path, png_path)


def export_png_native(scene, out_path, size=512):
    """Export scene as PNG using Pillow -- no POV-Ray required.

    Uses IDENTICAL projection to ansi_render so the output is guaranteed
    to match the ANSI feedback view exactly. Sphere-based rasteriser with
    per-pixel z-buffer and simple diffuse+ambient lighting.

    Supports all primitive types (spheres, cubes, cylinders, etc.) via
    bounding-sphere approximation for non-sphere shapes. Not as
    photorealistic as POV-Ray but dependency-free and orientation-correct.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return _caps.missing_message('pillow')

    import math as _math

    vp       = scene.active_viewpoint()
    all_objs = scene.all_objects()
    if not all_objs:
        img = Image.new('RGBA', (size, size), (0,0,0,0))
        img.save(out_path)
        return f"Exported PNG (native): {out_path} ({size}x{size}px, empty scene)."

    sc   = vp.scale
    _vw  = View(vp)

    def _view(x, y, z):
        return _vw.project(x, y, z, sc)

    def _hex_rgb(h):
        h = h.lstrip('#')
        return (int(h[0:2],16), int(h[2:4],16), int(h[4:6],16))

    def _shade(rgb, normal_z, ambient=LIGHT_AMBIENT, diffuse=LIGHT_DIFFUSE):
        """Simple lighting: ambient + diffuse from camera direction."""
        t = max(0.0, normal_z)
        r = int(min(255, rgb[0] * (ambient + diffuse*t)))
        g = int(min(255, rgb[1] * (ambient + diffuse*t)))
        b = int(min(255, rgb[2] * (ambient + diffuse*t)))
        return (r, g, b)

    # Project all objects
    projected = []
    for obj in all_objs:
        if _should_skip(obj): continue
        wp  = scene.world_pos(obj)
        sx, sy, depth = _view(wp.x, wp.y, wp.z)
        world_r = max(0.1, scene.world_radius(obj))
        r   = max(0.5, world_r * sc)
        rgb = _hex_rgb(obj.material.fill)
        projected.append({
            'sx': sx, 'sy': sy, 'depth': depth,
            'r': r, 'world_r': world_r, 'rgb': rgb,
            'opacity': obj.material.opacity,
            'id': obj.id,
            'type': obj.type,
            'label': obj.params.get('content') if obj.type == 'text' else None,
            'font_size': float(obj.params.get('size', 5.0)) if obj.type == 'text' else None,
        })

    if not projected:
        img = Image.new('RGBA', (size, size), (0,0,0,0))
        img.save(out_path)
        return f"Exported PNG (native): {out_path} ({size}x{size}px, no visible objects)."

    # Fixed canvas centred on look_at (which _view() maps to screen origin 0,0).
    # Use scene extent to determine scale, same as POV's angle-45 camera.
    # This matches POV framing: look_at is always at image centre.
    all_r = [p['r'] for p in projected]
    all_sx = [p['sx'] for p in projected]
    all_sy = [p['sy'] for p in projected]
    # Extent: furthest object edge from screen origin
    extent = max(
        max(abs(sx)+r for sx,r in zip(all_sx,all_r)),
        max(abs(sy)+r for sy,r in zip(all_sy,all_r)),
        1.0
    )
    # The sphere-based extent above assumes world_pos()+world_radius() is a
    # reasonable bounding circle for the object. That assumption breaks for
    # a CURVED prism: world_pos() returns the pre-curve local origin, which
    # is NOT the geometric centre of the resulting loop (confirmed directly:
    # for length=300, curve=360, the loop's true centre sits ~47 units away
    # from world_pos()'s reported position) -- so the frame can end up
    # centred on empty space with the actual ring cropped outside it.
    # Fix: additionally check real tessellated vertex extents for any
    # object whose type can bend away from its nominal position (currently
    # just 'prism' with curve set), and widen extent to cover them too.
    # Purely additive -- never SHRINKS the frame, only grows it if needed.
    for obj in all_objs:
        if _should_skip(obj): continue
        if obj.type != 'prism' or abs(float(obj.params.get('curve', 0.0))) < 1e-9:
            continue
        parent = scene.find_parent(obj.id)
        parent_M = scene.world_matrix_of(parent.id) if parent else None
        try:
            real_tris = tessellate_object(_obj_no_children(obj), parent_M, subdivisions=0)
        except ValueError:          # a geometry refusal: the render pass reports it. A real bug must not hide here.
            continue
        for tri in real_tris:
            for v in tri:
                vsx, vsy, _ = _view(v[0], v[1], v[2])
                extent = max(extent, abs(vsx), abs(vsy))
    pad_frac = 1.08   # 8% padding each side
    half = extent * pad_frac
    # half maps to size/2 pixels
    rw = rh = half * 2

    def to_px(sx, sy):
        x = (sx + half) / rw * size
        y = (sy + half) / rh * size
        return x, y

    def r_px(r):
        return max(2, int(r / rw * size))

    # Build image -- pure painter's algorithm (back-to-front)
    W = H = size
    img = Image.new('RGBA', (W, H), (0,0,0,0))
    draw_img = ImageDraw.Draw(img)

    # Sort back-to-front: largest depth painted first
    projected.sort(key=lambda p: p['depth'], reverse=True)

    # Z-buffer for tessellated geometry (cubes etc)
    import numpy as _np
    zbuf   = _np.full((H, W), _math.inf)
    pixels = _np.zeros((H, W, 4), dtype=_np.uint8)

    # -- Tessellated pass: cubes and other non-sphere primitives --
    # -- Tessellated pass: all geometry types except null/text --
    # Collect all triangles across all objects, project to screen, sort back-to-front
    _do_tess = size >= 128

    if _do_tess:
        # Build flat list of (d_avg, ax,ay, bx,by, cx,cy, r,g,b,a) for all front-facing tris
        # Was: iterate scene objects individually and call
        # tessellate_object() per object directly. That bypasses
        # tessellate_scene()'s weld-bridge generation and fused-group
        # combining entirely -- a welded pair's connecting geometry
        # was silently missing from every PNG-native render (confirmed
        # by direct triangle-count comparison: 1020 vs the correct
        # 1046 on a real welded test scene, exactly the 26-triangle
        # bridge gap), the same class of bug the POV-Ray exporter had
        # and was fixed for back when weld/fuse were unified -- this
        # exporter just never got the same fix at the time. Also gets
        # per-member colour preservation across a weld for free via
        # _origin_mats_out, the same mechanism export_svg uses.
        side_tags_by_id   = {}
        seam_map_by_id    = {}
        origin_mats_by_id = {}
        pairs = tessellate_scene(scene, subdivisions=1, _side_tags_out=side_tags_by_id,
                                  _seam_map_out=seam_map_by_id, _origin_mats_out=origin_mats_by_id, carving='quiet')
        tri_data = []
        for tris, mat, label in pairs:
            if not tris: continue
            tags = side_tags_by_id.get(label)
            origin_mats = origin_mats_by_id.get(label)  # only set for a fused (welded) group
            smap = seam_map_by_id.get(label, {})
            default_rgb = _hex_to_rgb(mat.fill) if mat.fill else (128,128,128)
            alpha = int(mat.opacity * 255)
            # Per-material expanded-colours cache, same reasoning as
            # export_svg: a fused group can carry more than one
            # distinct origin material, each with its own
            # side_colours, resolved once per distinct material rather
            # than once per pair (which would silently keep using the
            # GROUP's single representative material for every
            # triangle regardless of which member it actually came
            # from).
            _expanded_cache = {}
            def _expanded_for(m):
                key = id(m)
                if key not in _expanded_cache:
                    ec = dict(m.side_colours) if m.side_colours else None
                    if ec:
                        for k0, colour in list(m.side_colours.items()):
                            k = smap.get(k0); seen = {k0}
                            while k is not None and k not in seen:
                                ec.setdefault(k, colour); seen.add(k); k = smap.get(k)
                    _expanded_cache[key] = ec
                return _expanded_cache[key]
            for tri_idx, tri in enumerate(tris):
                tri_mat = origin_mats[tri_idx] if origin_mats is not None else mat
                tri_default_rgb = _hex_to_rgb(tri_mat.fill) if tri_mat.fill else default_rgb
                tri_alpha = int(tri_mat.opacity * 255) if origin_mats is not None else alpha
                if tags is not None:
                    side_k = tags[tri_idx]
                    tri_expanded = _expanded_for(tri_mat)
                    override = tri_expanded.get(side_k) if (tri_expanded and side_k is not None) else None
                    rgb = _hex_to_rgb(override) if override else tri_default_rgb
                else:
                    rgb = tri_default_rgb
                alpha_use = tri_alpha
                # Project vertices
                pts = [_view(v[0], v[1], v[2]) for v in tri]
                ax,ay = to_px(pts[0][0], pts[0][1])
                bx,by = to_px(pts[1][0], pts[1][1])
                cx2,cy2 = to_px(pts[2][0], pts[2][1])
                # Back-face cull
                if (bx-ax)*(cy2-ay) - (by-ay)*(cx2-ax) >= 0: continue
                d_avg = (pts[0][2] + pts[1][2] + pts[2][2]) / 3
                # Face normal shading
                rnz2 = _view_normal_z(tri, _vw)
                if rnz2 is None: continue
                sr,sg,sb = _shade(rgb, rnz2)
                tri_data.append((d_avg, ax,ay, bx,by, cx2,cy2, sr,sg,sb,alpha_use))

        # Sort back-to-front (painter's order -- larger depth = further away)
        tri_data.sort(key=lambda t: -t[0])

        # Rasterise all tris -- one meshgrid call per tri (fast at 256px, ok at 512px)
        for d_avg, ax,ay, bx,by, cx2,cy2, sr,sg,sb,alpha in tri_data:
            minx = max(0, int(min(ax,bx,cx2)))
            maxx = min(W-1, int(max(ax,bx,cx2))+1)
            miny = max(0, int(min(ay,by,cy2)))
            maxy = min(H-1, int(max(ay,by,cy2))+1)
            if minx > maxx or miny > maxy: continue
            denom = (by-cy2)*(ax-cx2) + (cx2-bx)*(ay-cy2)
            if abs(denom) < 1e-10: continue
            pxs = _np.arange(minx, maxx+1)
            pys = _np.arange(miny, maxy+1)
            gx, gy = _np.meshgrid(pxs, pys)
            w1 = ((by-cy2)*(gx-cx2) + (cx2-bx)*(gy-cy2)) / denom
            w2 = ((cy2-ay)*(gx-cx2) + (ax-cx2)*(gy-cy2)) / denom
            inside = (w1>=0) & (w2>=0) & (w1+w2<=1)
            closer = d_avg < zbuf[miny:maxy+1, minx:maxx+1]
            mask   = inside & closer
            if not mask.any(): continue
            zbuf  [miny:maxy+1, minx:maxx+1][mask] = d_avg
            pixels[miny:maxy+1, minx:maxx+1][mask] = (sr, sg, sb, alpha)

    # Composite tessellated geometry onto image
    tess_mask = zbuf < _math.inf
    if _do_tess and tess_mask.any():
        img_arr = _np.array(img)
        img_arr[tess_mask] = pixels[tess_mask]
        img = Image.fromarray(img_arr, 'RGBA')

    # -- Sphere pass: text labels only (everything else tessellated) --
    for p in projected:
        if _do_tess and p.get('type') != 'text': continue
        cx, cy = to_px(p['sx'], p['sy'])
        rp = r_px(p['r'])
        rgb = p['rgb']
        alpha = int(p['opacity'] * 255)
        rgba = (rgb[0], rgb[1], rgb[2], alpha)

        if p['label'] is not None:
            # Text primitive -- render as label with background rect
            label = p['label']
            font_px = max(10, int(p['font_size'] / rw * size * 8))
            try:
                from PIL import ImageFont
                font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', font_px)
            except Exception:
                try:
                    font = ImageFont.load_default()
                except Exception:
                    font = None
            if font:
                bbox = draw_img.textbbox((0,0), label, font=font)
            else:
                bbox = (0, 0, len(label)*font_px//2, font_px)
            tw = bbox[2] - bbox[0]; th = bbox[3] - bbox[1]
            tx = int(cx) - tw//2; ty = int(cy) - th//2
            pad2 = 3
            draw_img.rectangle([tx-pad2, ty-pad2, tx+tw+pad2, ty+th+pad2], fill=rgba)
            lum = 0.299*rgb[0] + 0.587*rgb[1] + 0.114*rgb[2]
            text_col = (0,0,0,255) if lum > 128 else (255,255,255,255)
            draw_img.text((tx, ty), label, font=font, fill=text_col)
        else:
            # Sphere primitive -- draw pixel by pixel
            x0 = max(0, int(cx - rp))
            x1 = min(W, int(cx + rp) + 1)
            y0 = max(0, int(cy - rp))
            y1 = min(H, int(cy + rp) + 1)
            for py in range(y0, y1):
                for px in range(x0, x1):
                    dx = px - cx; dy = py - cy
                    dist2 = dx*dx + dy*dy
                    if dist2 > rp*rp: continue
                    nz = _math.sqrt(max(0.0, 1.0 - dist2/(rp*rp)))
                    col = _shade(rgb, nz)
                    img.putpixel((px, py), (col[0], col[1], col[2], alpha))

    img.save(out_path)

    import os
    kb = os.path.getsize(out_path) // 1024
    return f"Exported PNG (native/Pillow): {out_path} ({size}x{size}px, {kb}KB)."


def export_png(scene, out_path, size=512):
    """Export scene as PNG.
    Uses POV-Ray if available for photorealistic output.
    Falls back to native Pillow renderer (no external dependencies).
    """
    if _caps.available('povray'):
        return _export_png_povray(scene, out_path, size)
    return export_png_native(scene, out_path, size)


def _export_png_povray(scene, out_path, size=512):
    """Export scene as PNG via POV-Ray (photorealistic, requires povray)."""
    import tempfile, subprocess, os
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False) as pf:
        pov_path = pf.name
    try:
        result = export_povray(scene, pov_path)
        if 'Error' in result or 'error' in result:
            return f"PNG export failed at POV stage: {result}"
        err = _run_povray(pov_path, out_path, size)
        if err: return f"PNG export failed: {err}"
        kb = os.path.getsize(out_path) // 1024
        return f"Exported PNG: {out_path} ({size}x{size}px, {kb}KB)."
    finally:
        _discard_files(pov_path)


# -- Export dispatcher --------------------------------------------------------─

def _export_disabled(scene, out_path, **kwargs):
    """Stub for not-yet-implemented exporters."""
    fmt = out_path.rsplit('.', 1)[-1].upper() if '.' in out_path else '?'
    return (f"Export '{fmt}' is not yet implemented. "
            f"Use an invalid format name to see all available formats.")


# -- BRAILLE ------------------------------------------------------------------

# Grade 1 (uncontracted) English Braille -- Unicode cell mapping.
# Each character maps to its Unicode Braille equivalent (U+2800-U+28FF).
# Compatible with all modern Braille displays and screen readers.
_BRAILLE_MAP = {
    'a':'\u2801','b':'\u2803','c':'\u2809','d':'\u2819','e':'\u2811',
    'f':'\u280b','g':'\u281b','h':'\u2813','i':'\u280a','j':'\u281a',
    'k':'\u2805','l':'\u2807','m':'\u280d','n':'\u281d','o':'\u2815',
    'p':'\u280f','q':'\u281f','r':'\u2817','s':'\u280e','t':'\u281e',
    'u':'\u2825','v':'\u2827','w':'\u283a','x':'\u282d','y':'\u283d',
    'z':'\u2835',
    ' ':'\u2800', '\n':'\u2800\n', '\t':'\u2800\u2800',
    '.':'\u2832', ',':'\u2802', ':':'\u2812', ';':'\u2806',
    '!':'\u2816', '?':'\u2826', '-':'\u2824', '/':'\u280c',
    '(':'\u2836', ')':'\u2836', '\'':'\u2804', '"':'\u2804',
    '=':'\u2836', '+':'\u2816', '*':'\u2814', '#':'\u283c', '@':'\u2801',
    '0':'\u281a','1':'\u2802','2':'\u2806','3':'\u2812','4':'\u2832',
    '5':'\u2822','6':'\u2816','7':'\u2836','8':'\u2826','9':'\u2814',
}
_BRAILLE_NUM_IND = '\u283c'   # number indicator

def _text_to_braille(text):
    """Convert plain text to Unicode Grade 1 Braille."""
    out = []; in_num = False
    for ch in text:
        if ch.isdigit():
            if not in_num:
                out.append(_BRAILLE_NUM_IND); in_num = True
            out.append(_BRAILLE_MAP.get(ch, ch))
        else:
            in_num = False
            out.append(_BRAILLE_MAP.get(ch.lower(), ch))
    return ''.join(out)


def _build_scene_text(scene):
    """Build plain-text scene description (shared by txt and braille exporters)."""
    all_objs = scene.all_objects()
    lines = [
        'DWARVEN MODELLER - SPATIAL SCENE DESCRIPTION',
        '=' * 50, '',
        f'Scene contains {len(all_objs)} objects.', '',
    ]
    if all_objs:
        positions=[scene.world_pos(o) for o in all_objs]
        radii    =[scene.world_radius(o) for o in all_objs]
        min_x=min(p.x-r for p,r in zip(positions,radii)); max_x=max(p.x+r for p,r in zip(positions,radii))
        min_y=min(p.y-r for p,r in zip(positions,radii)); max_y=max(p.y+r for p,r in zip(positions,radii))
        min_z=min(p.z-r for p,r in zip(positions,radii)); max_z=max(p.z+r for p,r in zip(positions,radii))
        lines.append(f'Dimensions: {max_x-min_x:.1f} wide, {max_y-min_y:.1f} tall, {max_z-min_z:.1f} deep.')
        lines.append('')
    lines += ['OBJECTS', '-'*30, '']
    for obj in all_objs:
        wp    = scene.world_pos(obj)
        eff_r = scene.world_radius(obj)
        lines.append(f'Object: {obj.id}')
        lines.append(f'  Type: {obj.type}')
        lines.append(f'  Size: radius {eff_r:.2f} units.')
        lines.append(f'  Position: {wp.x:.2f} right, {wp.y:.2f} up, {wp.z:.2f} forward.')
        if obj.material.fill:
            lines.append(f'  Color: {obj.material.fill}.')
        lines.append('')
    return all_objs, '\n'.join(lines)


def export_braille_text(scene, out_path):
    """Export scene description as Unicode Braille.
    Uses touchmap (Grade 2 contracted) if available, else Grade 1 fallback.
    Output uses Unicode Braille cells (U+2800-U+28FF).
    Compatible with all modern Braille displays and screen readers.
    """
    all_objs, plain_text = _build_scene_text(scene)

    # Try Grade 2 (contracted) via touchmap first -- preferred for readability
    try:
        from touchmap.encoder import text_to_braille as _t2b
        braille_text = _t2b(plain_text, grade=2, characterError=False)
        grade_note = 'Grade 2 contracted via touchmap'
    except ImportError:
        import sys
        print("WARNING: touchmap not installed -- falling back to Grade 1 uncontracted Braille.\n"
              "         For Grade 2 contracted Braille: pip install touchmap", file=sys.stderr)
        braille_text = _text_to_braille(plain_text)
        grade_note = 'Grade 1 uncontracted (install touchmap for Grade 2)'

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(braille_text)
    return f"Exported Braille ({grade_note}): {out_path} ({len(all_objs)} objects)."


def export_braille_render(scene, out_path, size=512):
    """Export scene as Braille dot-matrix art -- a tactile render for terminal/Braille display.
    Renders the scene to PNG via the native renderer, then converts to Braille cells
    using brailleart. Each 2x4 pixel block maps to one Braille cell.
    Useful for blind users: the Braille cell pattern approximates the visual scene layout.
    """
    import tempfile, os
    try:
        from brailleart.converter import convert as _ba_convert
    except ImportError:
        return _caps.missing_message('brailleart')

    # Render to temp PNG first
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
        tmp_path = tmp.name
    try:
        export_png_native(scene, tmp_path, size=size)
        braille_art = _ba_convert(tmp_path, width=80)
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(braille_art)
        lines = braille_art.count('\n')
        return f"Exported Braille render: {out_path} ({lines} lines, 80 cols)."
    finally:
        os.unlink(tmp_path)


EXPORT_FORMATS = {
    # -- ACTIVE --
    'povray': export_povray, 'pov': export_povray,
    'png':        export_png,
    'png_native': export_png_native,
    # -- SVG (true vector via POV+vtracer, requires povray+vtracer) --
    'svg':        export_svg_trace,
    'svg_trace':  export_svg_trace,
    'obj':        export_obj,
    'stl':        export_stl,
    'x3d':        export_x3d,
    'gltf':       export_gltf,     'glb':    export_gltf,
    'txt':        export_spatial_text, 'text': export_spatial_text,
    'spatial':    export_spatial_text,
    'braille':    export_braille_text,
    'braille_render': export_braille_render,
}

# Names people type that are not the registered name. Hyphen and underscore are
# interchangeable (svg-trace, png-native); braille-art is the PACKAGE that braille_render needs.
FORMAT_ALIASES = {'braille_art': 'braille_render'}


def _resolve_format(fmt):
    """The registered format name for whatever the user typed (case, hyphens, known aliases)."""
    f = fmt.strip().lower().replace('-', '_')
    return FORMAT_ALIASES.get(f, f)


def run_export(scene, fmt, out_path, size=512, subdivisions=None):
    """Dispatch to the correct exporter. Returns result string."""
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise ValueError(f"size must be a whole number of pixels, got {size!r}.") from None
    if not MIN_IMAGE_SIZE <= size <= MAX_IMAGE_SIZE:
        raise ValueError(f"size must be between {MIN_IMAGE_SIZE} and {MAX_IMAGE_SIZE} pixels per side, got {size}. "
                         f"(An image needs memory and time that grow with the square of its size.)")
    fmt = _resolve_format(fmt)
    fn = EXPORT_FORMATS.get(fmt)
    if not fn:
        known = ', '.join(_caps.annotate_formats(sorted(set(EXPORT_FORMATS.keys()))))
        raise ValueError(f"Unknown export format '{fmt}'.{did_you_mean(fmt, EXPORT_FORMATS.keys())} Use: {known}")
    blocked = _caps.unavailable_message(fmt)              # say why BEFORE any work is done
    if blocked:
        return blocked
    # Pass size/subdivisions only to functions that accept them
    import inspect
    sig = inspect.signature(fn)
    kwargs = {}
    if 'size'         in sig.parameters and size is not None:         kwargs['size']         = size
    if 'subdivisions' in sig.parameters and subdivisions is not None: kwargs['subdivisions'] = subdivisions
    result = fn(scene, out_path, **kwargs)
    note = _caps.degraded_note(fmt)                        # e.g. png fell back to the built-in renderer
    return f"{result}\n{note}" if note and result.startswith('Exported') else result


# ═════════════════════════════════════════════════════════════════════════════


def _get_pixel_data(img):
    """Return a flat list of pixel tuples for `img`.

    Pillow >= 12 exposes `get_flattened_data()` as the replacement for the
    deprecated `getdata()` (removal targeted for Pillow 14, 2027-10-15).
    Falls back to `getdata()` on older Pillow that lacks the new method.
    """
    if hasattr(img, 'get_flattened_data'):
        return img.get_flattened_data()
    return list(img.getdata())


def ansi_render(scene, char_w=72, char_h=32):
    """ANSI truecolour half-block render. Delegates to export_png_native
    at 256px then resizes to char_w x char_h*2 and converts to half-blocks.
    Guarantees ANSI and PNG renders are identical in content.
    """
    import tempfile as _tf, os as _os
    from PIL import Image as _PILImage
    pw, ph = char_w, char_h * 2
    with _tf.NamedTemporaryFile(suffix='.png', delete=False) as _tmp:
        tmp_path = _tmp.name
    try:
        export_png_native(scene, tmp_path, size=256)
        img = _PILImage.open(tmp_path).convert('RGBA').resize((pw, ph), _PILImage.LANCZOS)
    finally:
        _os.unlink(tmp_path)

    pixels = _get_pixel_data(img)
    BG = (18, 18, 18)
    def fg(r,g,b): return f'\033[38;2;{r};{g};{b}m'
    def bg(r,g,b): return f'\033[48;2;{r};{g};{b}m'
    RST = '\033[0m'
    out = []
    for cy in range(char_h):
        line = ''
        for cx in range(pw):
            ur,ug,ub,ua = pixels[cy*2*pw + cx]
            lr,lg,lb,la = pixels[(cy*2+1)*pw + cx]
            if ua < 10: ur,ug,ub = BG
            if la < 10: lr,lg,lb = BG
            line += fg(ur,ug,ub) + bg(lr,lg,lb) + '▀'
        out.append(line + RST)
    seen = {}
    for obj in scene.all_objects():
        if obj.id not in seen and obj.material.fill:
            r,g,b = _hex_to_rgb(obj.material.fill)
            seen[obj.id] = (r,g,b)
    legend = '  ' + ' '.join(f'\033[38;2;{r};{g};{b}m●\033[0m {oid}'
                               for oid,(r,g,b) in list(seen.items())[:10])
    out.append(legend)
    return '\n'.join(out)


# ═════════════════════════════════════════════════════════════════════════════
# § EXPORTERS
