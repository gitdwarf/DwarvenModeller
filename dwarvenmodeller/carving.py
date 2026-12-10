"""Carving for mesh exports and pictures: subtract each cavity from the shape it carves.

`hollow` makes a cavity object and ties it to its target with tags (the target gets deformed_by=<cavity> and carve=true,
the cavity gets pressed_into=<target>). The POV-Ray picture has always subtracted it (difference{}); every mesh export wrote
the cavity as a SECOND SOLID, so a hollow ball came out the same as a solid one and a 3D printer would have printed it solid.

This module does the same subtraction on triangles, using exactly the tags POV-Ray uses, so one switch (carve=true) controls
both. It needs the package manifold3d, which DM depends on. Nothing here runs for a scene that has
nothing carved, and nothing here ever fails silently: see carve_triples for what happens when the package is missing.
"""
from __future__ import annotations
import sys
from .surface import plane_to_world

__all__ = ['carvings', 'empty_space', 'clips', 'remove_clips', 'adopt_hidden_cutters', 'carve_triples', 'overlapping_parts',
           'CarvingUnavailable', 'CARVE_FIX', 'manifold_problem']

CARVE_FIX = 'pip install manifold3d (it is one of DM\'s dependencies)'


class CarvingUnavailable(Exception):
    """A scene has carved shapes but they cannot be subtracted here. `.jobs` is {shape id: [cavity ids]}; str() says what to do."""
    def __init__(self, jobs, why, kind='shape'):
        self.jobs = jobs
        self.kind = kind                    # 'missing': manifold3d is not installed; 'broken': it is installed but does not work; 'shape': a shape that cannot be carved or cut
        def what(cavities): return f"carved by {', '.join(repr(c) for c in cavities)}" if cavities else 'cut by a plane'
        listing = '; '.join(f"'{base}' is {what(cavities)}" for base, cavities in sorted(jobs.items()))
        super().__init__(f"{listing}, and {why}")


def carvings(scene):
    """{shape id: [cavity ids]} for every shape the POV-Ray picture would subtract from: an object tagged carve=true,
    with each deformed_by=<id> whose cavity still exists. The rule is the exporter's own, so pictures and meshes agree."""
    jobs = {}
    for obj in scene.all_objects():
        if 'carve=true' not in obj.tags: continue
        cavities = [tag.split('=', 1)[1].strip() for tag in obj.tags if tag.startswith('deformed_by=')]
        cavities = [c for c in cavities if scene.find_object(c) is not None]
        if cavities: jobs[obj.id] = cavities
    return jobs


def _parse_clip(tag):
    """((nx, ny, nz), d) from a tag 'clip=nx:ny:nz:d', or None when the tag is not a plane (a tag is free text). One parser, so clips()
    and remove_clips() can never disagree about what a cut plane is."""
    if not tag.startswith('clip='): return None
    try: nx, ny, nz, d = (float(v) for v in tag[5:].split(':'))
    except ValueError: return None
    return (nx, ny, nz), d


def clips(scene):
    """{shape id: [(normal, offset)]}: the cut planes of every sliced shape, read from its tags 'clip=nx:ny:nz:d' (colons, because a
    tag cannot hold a comma). Each plane is in the shape's OWN frame and keeps the side where normal . p <= offset, so it moves, turns
    and scales with the shape. A tag that does not parse is ignored, and an older DM that does not know 'clip' keeps the tag through
    a re-save and shows the whole shape."""
    out = {}
    for obj in scene.all_objects():
        for tag in obj.tags:
            plane = _parse_clip(tag)
            if plane: out.setdefault(obj.id, []).append(plane)
    return out


def remove_clips(obj):
    """Take every cut plane off a shape (and nothing else, not even a 'clip=' tag that is not a plane); returns how many.
    Internal: there is deliberately no command for it."""
    kept = [t for t in obj.tags if _parse_clip(t) is None]
    n = len(obj.tags) - len(kept); obj.tags = kept
    return n


def empty_space(scene, jobs):
    """The ids among the subtractors in `jobs` that are EMPTY SPACE (a hollow's cavity): never drawn, never exported as a part.
    A subtractor tagged pressed_part=true (what `press` sets on the shape it presses in) is a real part sitting in the socket,
    so it stays. Old files have no such tag, and until now only hollow carved, so for them every subtractor is a cavity."""
    out = set()
    for cavities in jobs.values():
        for c in cavities:
            obj = scene.find_object(c)
            if obj is not None and 'pressed_part=true' not in obj.tags: out.add(c)
    return out


def _inside(scene, oid, ancestor_id):
    p = scene.find_parent(oid)
    while p is not None:
        if p.id == ancestor_id: return True
        p = scene.find_parent(p.id)
    return False


def adopt_hidden_cutters(scene):
    """Bring a scene made by an older DM up to date, in memory, as it loads: a hollow's cavity used to be a separate top-level object,
    which a move, scale or turn of its shape left behind (the hollow silently vanished). Every HIDDEN cutter (empty space:
    the same rule empty_space uses, so a pressed part is never touched) that is not already inside the shape it cuts is moved under it,
    keeping its exact world position and turn, so the file carves exactly as before and now follows the shape. Only when that can be
    kept exact: both unscaled, turned alike, beside each other, and not named in a saved pose. Otherwise it is left alone and the
    returned note says why. Returns the notes (a list of sentences); idempotent."""
    notes, jobs = [], carvings(scene)
    hidden = empty_space(scene, jobs)
    posed = {oid for pose in scene.poses.values() for oid in pose}
    near = lambda a, b: abs(a - b) < 1e-9
    unit = lambda v: near(v.x, 1) and near(v.y, 1) and near(v.z, 1)
    for base_id, cavities in jobs.items():
        base = scene.find_object(base_id)
        for cid in cavities:
            if cid not in hidden or _inside(scene, cid, base_id): continue
            cav = scene.find_object(cid)
            why = None
            if scene.find_parent(cid) is not scene.find_parent(base_id): why = f"it is not beside '{base_id}'"
            elif not (unit(base.transform.scale) and unit(cav.transform.scale)): why = "one of them is scaled, so it cannot be moved inside without changing the carve"
            elif any(not near(a % 360.0, b % 360.0) for a, b in zip(
                    (base.transform.rotate.x, base.transform.rotate.y, base.transform.rotate.z),
                    (cav.transform.rotate.x, cav.transform.rotate.y, cav.transform.rotate.z))): why = "it is turned differently from its shape"
            elif cid in posed: why = "a saved pose names it"
            if why:
                notes.append(f"'{cid}' stays beside '{base_id}' ({why}), so moving '{base_id}' will leave the hollow behind: hollow it again to fix that.")
                continue
            inside_pos = scene.world_matrix_of(base_id).inverse() * scene.world_pos(cav)
            parent = scene.find_parent(cid)
            (parent.children if parent else scene.objects).remove(cav)
            cav.transform.translate = inside_pos
            cav.transform.rotate = type(cav.transform.rotate)(0, 0, 0)
            base.children.append(cav)
            notes.append(f"'{cid}' now sits inside '{base_id}', so the hollow moves with the shape. The file keeps its old layout until it is next saved.")
    return notes


def _load_manifold():
    """The one place the optional package is imported (tests replace this to simulate it missing)."""
    import manifold3d
    return manifold3d


def _label_of(oid, labels):
    """The triangle blob an object lives in: its own label, or the fused label ('pa+pb') of the welded group it belongs to."""
    if oid in labels: return oid
    for label in labels:
        if '+' in label and oid in label.split('+'): return label
    return None


def _solid(mf, np, tris, name, first_id):
    """A manifold from DM's triangles, each tagged with a face id (first_id, first_id+1, ...) that the library carries through
    every subtraction, so each triangle of the result can be traced back to the one it came from. DM is left-handed, the
    library is not, so each triangle is wound the other way."""
    verts = np.array([v for tri in tris for v in tri], dtype=np.float64).reshape(-1, 3)
    faces = np.arange(len(verts), dtype=np.uint64).reshape(-1, 3)[:, ::-1].copy()
    ids = np.arange(first_id, first_id + len(tris), dtype=np.uint64)
    mesh = mf.Mesh64(vert_properties=verts, tri_verts=faces, face_id=ids)
    joined = mesh.merge()                                  # DM writes every triangle with its own corners; join the ones that coincide
    if isinstance(joined, mf.Mesh64): mesh = joined        # manifold3d 4 hands back the joined copy; 3.x joins in place and answers True
    try: solid = mf.Manifold(mesh)
    except getattr(mf, 'ManifoldError', ()): raise _not_closed(name) from None      # manifold3d 4 raises for a mesh it cannot use; 3.x sets a status
    if solid.status() != mf.Error.NoError: raise _not_closed(name)
    return solid


def _not_closed(name):
    return ValueError(f"'{name}' is not a closed solid (its mesh has an open edge, for example a prism with an end left open), so it cannot be carved or cut")


# A unit cube as DM writes triangles (every triangle has its own corners), wound in DM's hand. What manifold_problem builds.
_CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
_FACES = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 5, 1), (0, 4, 5), (1, 6, 2), (1, 5, 6), (2, 7, 3), (2, 6, 7), (3, 4, 0), (3, 7, 4)]


def manifold_problem():
    """None when manifold3d works the way carving uses it (it builds a unit cube as a solid), else a short reason. The one place that
    question is answered: dm --syscheck asks it, and so does carving when something unexpected goes wrong, to tell the library's fault
    from DM's own. It asks _solid, the real code path, so the answer and the carving cannot disagree."""
    try: mf = _load_manifold()
    except Exception as e: return f"it would not load ({type(e).__name__}: {e})"
    try: import numpy as np
    except ImportError: return None                      # numpy is reported on its own line
    try: solid = _solid(mf, np, [tuple(_CORNERS[i] for i in f) for f in _FACES], 'probe', 0)
    except Exception as e: return f"it could not build a solid from a cube ({type(e).__name__}: {e})"
    return None if abs(solid.volume() - 1.0) < 1e-6 else f"it built a solid of volume {solid.volume()} from a unit cube"


def _triangles(np, solid):
    """(triangles, face ids) of a manifold, the triangles wound back to DM's hand."""
    mesh = solid.to_mesh64()
    verts = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    out = [(tuple(map(float, verts[a])), tuple(map(float, verts[c])), tuple(map(float, verts[b]))) for a, b, c in np.asarray(mesh.tri_verts)]
    return out, [int(i) for i in np.asarray(mesh.face_id)]


def _remap(table, label, ids, n_base, fill):
    """Re-line a per-triangle table (side tags, per-member materials) with the carved triangles: a triangle that came from the
    shape keeps its entry, one that came from the cavity (the new inner surface) gets `fill`. No table, or one that did not
    line up to begin with, is dropped rather than left pointing at the wrong triangles."""
    old = table.get(label)
    if old is None: return
    if len(old) != n_base or len(ids) == 0: table.pop(label, None); return
    table[label] = [old[i] if i < n_base else fill for i in ids]


def overlapping_parts(parts):
    """Which of these parts share VOLUME, as [(label_a, label_b, shared volume)]; parts that merely touch (an eye sitting in its
    carved socket) share none. `parts` is {label: DM triangles}. Returns None when it cannot be decided (no manifold3d, or a part
    that is not a closed solid), so a caller that wants to be safe can treat 'unknown' as 'overlapping'."""
    try: mf = _load_manifold()
    except ImportError: return None
    import numpy as np
    try: solids = {label: _solid(mf, np, tris, label, 0) for label, tris in parts.items()}
    except ValueError: return None
    out, labels = [], sorted(solids)
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            shared = (solids[a] ^ solids[b]).volume()                       # ^ is intersection in the library
            if shared > 1e-6 * min(solids[a].volume(), solids[b].volume()): out.append((a, b, shared))
    return out


def carve_triples(scene, triples, mode='warn', side_tags=None, origin_mats=None):
    """Return `triples` ((triangles, material, label) per object, as tessellate_scene makes them) with every carved shape
    replaced by the shape minus its cavities, and the cavity objects that are empty space removed (a pressed part stays).
    A shape that was welded into a group is carved through the group's one triangle blob (its label looks like 'a+b').

    mode says what happens when the subtraction cannot be done (manifold3d missing or broken, or a shape that is not a closed solid):
      'warn'   export as before (the cavity as a second solid) and say so on stderr, naming the shapes and the fix
      'quiet'  export as before, say nothing (pictures: they have always shown the cavity as solid)
      'strict' raise CarvingUnavailable (STL: a printer would print it solid, so refuse)
    side_tags and origin_mats are tessellate_scene's per-triangle tables (side colours; per-member materials of a welded
    group). They are re-lined with the carved triangles, never left pointing at the wrong ones."""
    jobs = carvings(scene)
    labels = {label for _, _, label in triples}
    plan = {}                                              # blob label -> [(cavity id, cavity blob label)]
    for base, cavities in jobs.items():
        blob = _label_of(base, labels)
        if blob is None: continue
        for c in cavities:
            if c in labels and c != blob: plan.setdefault(blob, []).append(c)
    cuts, welded = clips(scene), []
    for base in cuts:
        blob = _label_of(base, labels)
        if blob is None: continue
        plan.setdefault(blob, [])
        if blob != base: welded.append(base)
    if not plan: return triples
    shown = {b: cs for b, cs in jobs.items() if _label_of(b, labels) in plan}
    for base in cuts:
        if _label_of(base, labels) in plan: shown.setdefault(base, [])

    def cannot(why, kind='shape'):
        why = why.rstrip('.')
        if mode == 'strict': raise CarvingUnavailable(shown, why, kind)
        if mode == 'warn': print(f"Note: {CarvingUnavailable(shown, why, kind)}; it is exported as a second solid instead of a hole.", file=sys.stderr)
        return triples

    if welded: return cannot(f"{', '.join(repr(b) for b in welded)} is welded into a group, and a cut plane would cut the whole group")
    try: mf = _load_manifold()
    except ImportError: return cannot(f"subtracting needs the package manifold3d: {CARVE_FIX}", 'missing')
    import numpy as np
    by_label = {label: (tris, mat) for tris, mat, label in triples}
    gone = empty_space(scene, jobs)
    result, spent = {}, set()
    try:
        for blob, cavities in plan.items():
            tris, mat = by_label[blob]
            n_base, next_id = len(tris), len(tris)
            shape = _solid(mf, np, tris, blob, 0)
            for c in cavities:
                ctris = by_label[c][0]
                shape = shape - _solid(mf, np, ctris, c, next_id); next_id += len(ctris)
            for normal, offset in (plane_to_world(scene.world_matrix_of(blob).m, nl, dl) for nl, dl in cuts.get(blob, [])):
                shape = shape.trim_by_plane(tuple(-v for v in normal), -offset)         # trim keeps the side the normal points to
            spent.update(c for c in cavities if c in gone)
            result[blob] = None if shape.is_empty() else (*_triangles(np, shape), n_base, mat)
    except ValueError as e:
        return cannot(str(e))
    except Exception:
        why = manifold_problem()
        if why is None: raise                              # the library is fine, so this is not its doing: let the real error show
        return cannot(f"manifold3d is installed but DM could not use it: {why}. Run 'dm --syscheck' to see the fix", 'broken')
    out = []
    for tris, mat, label in triples:
        if label in spent: continue
        if label in result:
            if result[label] is None:                      # carved away entirely
                for table in (side_tags, origin_mats):
                    if table is not None: table.pop(label, None)
                continue
            tris, ids, n_base, base_mat = result[label]
            if side_tags  is not None: _remap(side_tags,  label, ids, n_base, None)
            if origin_mats is not None: _remap(origin_mats, label, ids, n_base, base_mat)
        out.append((tris, mat, label))
    return out
