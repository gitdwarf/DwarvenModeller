"""DwarvenModeller -- basic test suite."""
import sys, os, tempfile, shutil, struct, json, re, pathlib
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import dwarvenmodeller as dm

SAMPLES = os.path.join(os.path.dirname(__file__), '..', 'dwarvenmodeller', 'assets')

# The validated edge-adjacency orientability checker lives in tools/, a
# sibling of dwarvenmodeller/ and tests/ -- not part of the installed
# package, so it needs its own explicit load rather than a normal import.
import importlib.util as _ilu
_orient_path = os.path.join(os.path.dirname(__file__), '..', 'tools', 'orientability_check.py')
_orient_spec = _ilu.spec_from_file_location('orientability_check', _orient_path)
_orient_mod = _ilu.module_from_spec(_orient_spec)
_orient_spec.loader.exec_module(_orient_mod)
check_orientability = _orient_mod.check_orientability



def load_sample(name):
    path = os.path.join(SAMPLES, name)
    if not path.endswith('.dms'): path += '.dms'
    return dm.Scene.load(path)


def test_import():
    assert hasattr(dm, 'Scene')
    assert hasattr(dm, 'op_add')
    assert hasattr(dm, 'generate_feedback')
    assert hasattr(dm, 'export_png_native')
    assert hasattr(dm, 'export_povray')
    assert hasattr(dm, 'ansi_render')
    assert dm.__version__


def test_new_scene():
    scene = dm.Scene.new()
    assert len(scene.all_objects()) == 0
    vp = scene.active_viewpoint()
    assert vp.az == 180.0  # faces user by default


def test_add_primitives():
    scene = dm.Scene.new()
    for ptype in ['sphere', 'cube', 'cylinder', 'cone', 'capsule']:
        r = dm.op_add(scene, {'type': ptype, 'id': ptype, 'radius': '5'})
        assert ptype in r
    assert len(scene.all_objects()) == 5


def test_colour_names():
    assert dm._norm_colour('red') == '#ff0000'
    assert dm._norm_colour('navy') == '#000080'
    assert dm._norm_colour('#c1a377') == '#c1a377'


def test_feedback_box3():
    scene = load_sample('box3')
    fb = dm.generate_feedback(scene, tty=False)
    assert 'Scene:' in fb
    assert 'yaw=' in fb
    assert 'Attached to' in fb


def test_feedback_aldric():
    scene = load_sample('aldric-test')
    fb = dm.generate_feedback(scene, tty=False)
    assert 'Scene:' in fb
    assert len(scene.all_objects()) == 30


def test_png_native():
    scene = load_sample('box3')
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        path = f.name
    try:
        result = dm.export_png_native(scene, path, size=256)
        assert os.path.exists(path)
        # Threshold lowered 1000 -> 500: box3.dms was deliberately rebuilt
        # (real folded net + tape, fake hinge-panel objects and the
        # loose document props dropped) as a plainer, flat-shaded sealed
        # box -- fewer distinct colour regions compresses smaller in PNG.
        # Checked the actual render by eye first, not just the byte count:
        # it's a correct, non-blank box with a visible tape seam, just a
        # smaller file because the scene itself is simpler now.
        assert os.path.getsize(path) > 500
        assert '256x256' in result
    finally:
        os.unlink(path)


def test_pov_export():
    scene = load_sample('box3')
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False, mode='w') as f:
        path = f.name
    try:
        dm.export_povray(scene, path)
        with open(path) as f:
            pov = f.read()
        assert 'camera' in pov
        assert 'mesh2' in pov
        assert 'colors.inc' not in pov  # was causing brightness bug
    finally:
        os.unlink(path)


def test_ansi_render():
    scene = load_sample('box3')
    result = dm.ansi_render(scene)
    assert '▀' in result
    assert len(result.splitlines()) == 33


def test_op_move():
    scene = load_sample('box3')
    vp = scene.active_viewpoint()
    old_y = vp.look_at.y if vp.look_at else 0
    dm.op_move(scene, {'up': '3'})
    # look_at should have shifted
    new_y = vp.look_at.y if vp.look_at else 0
    assert abs(new_y - old_y) > 0


def test_op_colour():
    # Guards against a real, subtle failure mode: if 'target' doesn't
    # exist in the scene, the loop below never matches and the assert
    # never runs -- a silent vacuous pass, not a failure. This is
    # exactly what would have happened unnoticed here after box3.dms
    # was rebuilt (the old target, 'panel_front', no longer exists) if
    # not caught by checking directly rather than assuming the fix
    # was complete. found=True makes a missing target a real failure.
    # box_body no longer exists -- box3 was rebuilt as a
    # real hinge chain (4 separate wall panels), not one fused prism.
    scene = load_sample('box3')
    dm.op_color(scene, {'target': 'wall0', 'fill': 'red'})
    found = False
    for obj in scene.all_objects():
        if obj.id == 'wall0':
            found = True
            assert obj.material.fill == '#ff0000'
    assert found, "'wall0' not found in box3 -- test target is stale"


def test_viewpoint_aliases():
    scene = load_sample('box3')
    dm.op_viewpoint(scene, {'yaw': '90', 'pitch': '15', 'zoom': '1.0'})
    vp = scene.active_viewpoint()
    assert vp.az == 90.0
    assert vp.el == 15.0


def test_obj_export():
    scene = load_sample('box3')
    with tempfile.NamedTemporaryFile(suffix='.obj', delete=False) as f:
        path = f.name
    try:
        dm.export_obj(scene, path)
        assert os.path.exists(path)
        assert os.path.getsize(path) > 100
    finally:
        os.unlink(path)


def test_dms_save_load_roundtrip():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'head', 'radius': '10', 'fill': 'coral'})
    dm.op_add(scene, {'type': 'cube', 'id': 'body', 'width': '6', 'height': '8', 'depth': '5'})
    with tempfile.NamedTemporaryFile(suffix='.dms', delete=False) as f:
        path = f.name
    try:
        scene.save(path)
        scene2 = dm.Scene.load(path)
        assert len(scene2.all_objects()) == 2
        for obj in scene2.all_objects():
            if obj.id == 'head':
                assert obj.material.fill == '#ff7f50'  # coral
    finally:
        os.unlink(path)


def test_press_rejects_coincident_centres():
    # Regression test: press() used to silently discard a user-specified
    # at= coordinate and relocate to an arbitrary +Z offset when target
    # and into shared a centre. It must now raise instead of guessing.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    dm.op_add(scene, {'type': 'cylinder', 'id': 'cavity', 'radius': '4', 'height': '8',
                       'at': '0,0,0'})
    threw = False
    try:
        dm.op_press(scene, {'target': 'cavity', 'into': 'body', 'depth': '3'})
    except ValueError as e:
        threw = True
        assert 'axis=' in str(e)
        assert 'hollow' in str(e)
    assert threw, "press() must reject coincident centres, not silently relocate"


def test_press_axis_override_works():
    # With axis= given explicitly, coincident centres are no longer an error.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    dm.op_add(scene, {'type': 'cylinder', 'id': 'cavity', 'radius': '4', 'height': '8',
                       'at': '0,0,0'})
    result = dm.op_press(scene, {'target': 'cavity', 'into': 'body',
                                  'depth': '3', 'axis': 'z'})
    assert 'pressed' in result


def test_hollow_cylinder_produces_open_shell():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    result = dm.op_hollow(scene, {'target': 'body', 'wall': '1', 'open': 'top'})
    assert 'body_cavity' in result

    body = next(o for o in scene.all_objects() if o.id == 'body')
    cavity = next(o for o in scene.all_objects() if o.id == 'body_cavity')

    assert 'deformed_by=body_cavity' in body.tags
    assert 'carve=true' in body.tags
    assert 'pressed_into=body' in cavity.tags

    # Cavity must be narrower than body by exactly wall on the radius
    assert abs(cavity.get_param('radius') - (body.get_param('radius') - 1.0)) < 1e-9
    # Cavity must be concentric -- same local translate as body
    assert cavity.transform.translate.x == body.transform.translate.x
    assert cavity.transform.translate.z == body.transform.translate.z
    # open=top must breach the target's top: cavity top must exceed body top
    body_top   = body.transform.translate.y   + body.get_param('height')   / 2
    cavity_top = cavity.transform.translate.y + cavity.get_param('height') / 2
    assert cavity_top > body_top


def test_hollow_sealed_cavity_stays_inside():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    dm.op_hollow(scene, {'target': 'body', 'wall': '1'})  # open=none default
    body   = next(o for o in scene.all_objects() if o.id == 'body')
    cavity = next(o for o in scene.all_objects() if o.id == 'body_cavity')
    body_top    = body.transform.translate.y   + body.get_param('height')   / 2
    body_bottom = body.transform.translate.y   - body.get_param('height')   / 2
    cavity_top    = cavity.transform.translate.y + cavity.get_param('height') / 2
    cavity_bottom = cavity.transform.translate.y - cavity.get_param('height') / 2
    assert cavity_top < body_top
    assert cavity_bottom > body_bottom


def test_hollow_rejects_wall_too_thick():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    threw = False
    try:
        dm.op_hollow(scene, {'target': 'body', 'wall': '10'})
    except ValueError:
        threw = True
    assert threw, "hollow() must reject a wall thickness that leaves no material"


def test_hollow_rejects_unsupported_type():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'plane', 'id': 'floor', 'width': '10', 'depth': '10'})
    threw = False
    try:
        dm.op_hollow(scene, {'target': 'floor', 'wall': '1'})
    except ValueError as e:
        threw = True
        assert 'not hollowable' in str(e)
    assert threw, "hollow() must reject non-hollowable primitive types"


def test_hollow_prism_shrinks_radius_and_length():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '6', 'radius': '2', 'length': '10'})
    result = dm.op_hollow(scene, {'target': 'rod', 'wall': '0.3'})
    assert 'rod_cavity' in result

    rod    = scene.find_object('rod')
    cavity = scene.find_object('rod_cavity')
    assert abs(cavity.get_param('radius') - (rod.get_param('radius') - 0.3)) < 1e-9
    # sealed (open=none default): shrunk on both ends too
    assert abs(cavity.get_param('length') - (rod.get_param('length') - 0.6)) < 1e-9
    # cross-section shape must carry over unchanged, not default back to 4
    assert cavity.get_param('sides') == rod.get_param('sides')


def test_hollow_prism_open_uses_start_end_not_top_bottom():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'pipe', 'sides': '8', 'radius': '2', 'length': '10'})
    # prism's own vocabulary (matches op_open/op_punt) must be accepted
    result = dm.op_hollow(scene, {'target': 'pipe', 'wall': '0.3', 'open': 'start'})
    assert 'open at start' in result

    # cylinder's vocabulary must be rejected for a prism target, with a
    # clear, type-specific error rather than a silent wrong result
    scene2 = dm.Scene.new()
    dm.op_add(scene2, {'type': 'prism', 'id': 'p2', 'sides': '4', 'radius': '2', 'length': '10'})
    try:
        dm.op_hollow(scene2, {'target': 'p2', 'wall': '0.3', 'open': 'top'})
        assert False, "expected ValueError -- prism uses start/end, not top/bottom"
    except ValueError as e:
        assert 'start/end' in str(e)

    # and the reverse: prism's vocabulary must be rejected for a cylinder
    scene3 = dm.Scene.new()
    dm.op_add(scene3, {'type': 'cylinder', 'id': 'c3', 'radius': '2', 'height': '10'})
    try:
        dm.op_hollow(scene3, {'target': 'c3', 'wall': '0.3', 'open': 'start'})
        assert False, "expected ValueError -- cylinder uses top/bottom, not start/end"
    except ValueError as e:
        assert 'top/bottom' in str(e)


def test_hollow_prism_cavity_follows_twist_and_curve():
    # The whole point of extending hollow to prism: the inner wall must
    # follow the SAME twisted/curved path as the outer shell, not cut a
    # plain straight circular hole through a shape that isn't straight.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'twisty', 'sides': '6', 'radius': '2',
                       'length': '10', 'segments': '24'})
    dm.op_twist(scene, {'target': 'twisty', 'angle': '90deg'})
    dm.op_curve(scene, {'target': 'twisty', 'angle': '180deg'})
    dm.op_hollow(scene, {'target': 'twisty', 'wall': '0.3', 'open': 'start'})
    cavity = scene.find_object('twisty_cavity')
    assert cavity.get_param('twist') == 90.0
    assert cavity.get_param('curve') == 180.0
    assert cavity.get_param('segments') == 24.0


def test_hollow_prism_rejects_tapered_target():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'vase', 'sides': '8', 'radius': '2', 'length': '10'})
    dm.op_taper(scene, {'target': 'vase', 'profile': '0:1,1:2'})
    try:
        dm.op_hollow(scene, {'target': 'vase', 'wall': '0.3'})
        assert False, "expected ValueError -- tapered wall-thickness scaling isn't implemented"
    except ValueError as e:
        assert 'taper' in str(e).lower()


def test_hollow_prism_is_carved_and_hollow_cylinder_keeps_difference_block():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'pipe', 'sides': '8', 'radius': '2', 'length': '10'})
    dm.op_hollow(scene, {'target': 'pipe', 'wall': '0.3', 'open': 'start'})
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False) as f:
        path = f.name
    try:
        dm.export_povray(scene, path)
        with open(path) as f:
            content = f.read()
        # A prism is a mesh2, which POV-Ray's difference{} cannot subtract (that picture used to be EMPTY): it is
        # carved on triangles and written as one closed mesh. The cylinder below is a native shape and keeps difference{}.
        assert 'difference' not in content and '// pipe (carved by: pipe_cavity)' in content
    finally:
        os.unlink(path)



    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'body', 'radius': '5', 'height': '10'})
    dm.op_hollow(scene, {'target': 'body', 'wall': '1', 'open': 'top'})
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False, mode='w') as f:
        path = f.name
    try:
        dm.export_povray(scene, path)
        with open(path) as f:
            pov = f.read()
        assert 'difference {' in pov
        assert 'body_cavity' in pov
    finally:
        os.unlink(path)


def test_install_samples_finds_all_bundled_files():
    # Regression test: _install_samples() previously looked in the wrong
    # directory (the package code dir itself) instead of assets/, so on
    # a fresh install only files that happened to already exist by
    # coincidence would ever appear under the samples dir -- reported as
    # "only benchmark-text.dms shows up, nothing else does."
    import subprocess
    fake_home = tempfile.mkdtemp()
    try:
        env = dict(os.environ)
        env['HOME'] = fake_home
        env.pop('XDG_DATA_HOME', None)
        repo_root = os.path.join(os.path.dirname(__file__), '..')
        result = subprocess.run(
            [sys.executable, '-m', 'dwarvenmodeller', '--file', 'box3', '--feedback'],
            cwd=repo_root, env=env, capture_output=True, text=True, timeout=30)
        samples_dir = os.path.join(fake_home, '.local', 'share', 'dwarvenmodeller', 'samples')
        found = set(os.listdir(samples_dir)) if os.path.isdir(samples_dir) else set()
        expected = {'aldric.dms', 'aldric-test.dms', 'bench.dms',
                    'benchmark.dms', 'benchmark-text.dms', 'box3.dms'}
        assert expected.issubset(found), f"missing samples: {expected - found}"
        assert result.returncode == 0, result.stderr
    finally:
        shutil.rmtree(fake_home, ignore_errors=True)


def test_install_samples_never_overwrites_existing_file():
    # Regression test: the per-file existence check must actually be
    # per-file, not a bulk copy that would clobber user modifications.
    fake_home = tempfile.mkdtemp()
    try:
        os.environ_backup = dict(os.environ)
        os.environ['HOME'] = fake_home
        os.environ.pop('XDG_DATA_HOME', None)
        import importlib
        import dwarvenmodeller.cli as cli_mod
        importlib.reload(cli_mod)
        cli_mod._install_samples()
        target = cli_mod._samples_dir() / 'box3.dms'
        target.write_text('USER MODIFIED CONTENT')
        cli_mod._install_samples()
        assert target.read_text() == 'USER MODIFIED CONTENT'
    finally:
        os.environ.clear()
        os.environ.update(os.environ_backup)
        shutil.rmtree(fake_home, ignore_errors=True)


def _mesh_edge_distribution(tris):
    """Round vertex coords and count how many triangles share each edge.
    A closed, watertight 2-manifold must have every edge shared by
    EXACTLY 2 triangles -- any other count means the mesh has a hole,
    a self-duplicated face, or a non-manifold seam."""
    def rk(v): return (round(v[0], 5), round(v[1], 5), round(v[2], 5))
    edge_counts = Counter()
    for tri in tris:
        a, b, c = rk(tri[0]), rk(tri[1]), rk(tri[2])
        for e in [(a, b), (b, c), (c, a)]:
            edge_counts[frozenset(e)] += 1
    return edge_counts


def test_prism_is_watertight_across_sides():
    # The 'mobius' primitive was removed in favour of a general 'prism'
    # primitive -- a Mobius strip is now an emergent composition of
    # prism + twist + curve + merge (see ops.py), not a hardcoded shape.
    # Every edge in a valid closed manifold must be shared by exactly 2
    # triangles. Test across a spread of sides, not just one case.
    for sides in (3, 4, 5, 6, 8, 12):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                           'radius': '0.5', 'length': '6', 'segments': '16'})
        obj = scene.find_object('rod')
        tris = dm.tessellate_object(obj)
        edge_counts = Counter(_mesh_edge_distribution(tris).values())
        assert set(edge_counts.keys()) == {2}, (
            f"prism sides={sides} is not watertight: edge share-count "
            f"distribution was {dict(edge_counts)}, expected every edge "
            f"shared by exactly 2 triangles")


def test_prism_sides_param_genuinely_read():
    # Regression test for the op_add hardcoded-whitelist bug: sides= and
    # length= were silently discarded because op_add only copied numeric
    # kwargs found in a hardcoded tuple of param names, not driven from
    # PARAM_DEFAULTS. A prism with sides=6 must actually produce a
    # hexagonal cross-section (6 distinct corner angles at a given ring),
    # not silently fall back to the default of 4.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '6',
                       'radius': '0.5', 'length': '6', 'segments': '4'})
    obj = scene.find_object('rod')
    assert obj.get_param('sides') == 6, (
        f"sides kwarg was not applied to the object, got {obj.get_param('sides')}")
    tris = dm.tessellate_object(obj)
    # Bottom ring (y == -L/2) should show 6 distinct corner points.
    ring_pts = set()
    for tri in tris:
        for v in tri:
            if abs(v[1] - (-3.0)) < 1e-6:
                pt = (round(v[0], 5), round(v[2], 5))
                if pt != (0.0, 0.0):  # exclude the cap-fan centre vertex
                    ring_pts.add(pt)
    assert len(ring_pts) == 6, f"expected 6 distinct corners for sides=6, got {len(ring_pts)}"


def test_prism_sides_floor_behaviour():
    # sides<3 must floor to 3, not 2 -- sides=2 is a degenerate
    # zero-thickness line that produces broken, non-watertight geometry
    # (every edge shared by 4 triangles instead of 2). A real Mobius strip
    # is always a thin rectangular solid (4 faces), never truly 2D.
    for requested in (0, 1, 2):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(requested),
                           'radius': '0.5', 'length': '6', 'segments': '4'})
        obj = scene.find_object('rod')
        tris = dm.tessellate_object(obj)
        edge_counts = Counter(_mesh_edge_distribution(tris).values())
        assert set(edge_counts.keys()) == {2}, (
            f"prism sides={requested} (should floor to 3) is not watertight: "
            f"{dict(edge_counts)}")


def test_prism_twist_is_watertight():
    # Watertightness across a spread of sides AND a spread of twist angles,
    # including deliberately non-"clean" arbitrary angles (137 deg), not
    # just multiples of 360/sides. Arbitrary twist values are explicitly
    # valid -- a naive implementation that only handles clean angles is
    # incomplete, not "good enough".
    for sides in (3, 4, 5, 6, 8, 12):
        for twist in (0, 90, 180, 360/sides, 137, 179):
            scene = dm.Scene.new()
            dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                               'radius': '0.5', 'length': '6', 'segments': '16',
                               'twist': str(twist)})
            obj = scene.find_object('rod')
            tris = dm.tessellate_object(obj)
            edge_counts = Counter(_mesh_edge_distribution(tris).values())
            assert set(edge_counts.keys()) == {2}, (
                f"prism sides={sides} twist={twist} is not watertight: "
                f"{dict(edge_counts)}")


def test_prism_twist_actual_rotation_angle():
    # Watertightness alone does not prove the twist actually rotates
    # anything -- a silently-ignored twist param would still produce a
    # watertight, but untwisted, straight prism. Verify the real angular
    # offset between the bottom and top rings matches the requested twist,
    # tracked for one SPECIFIC corner (not just "does the point set match",
    # which is a false negative at symmetric twists: e.g. rotating a
    # 4-sided prism's ring by exactly 90 deg leaves the ring's point SET
    # unchanged, since the corners just permute onto each other's former
    # positions -- min()-of-angle-set style comparisons degenerate to 0 in
    # that case even though every individual corner genuinely rotated).
    #
    # The end-cap fan triangles are appended in a fixed, known order
    # (bottom-cap[k], top-cap[k] for k=0..sides-1, alternating, as the
    # very last 2*sides triangles) -- exploit that ordering to pick out
    # corner index 0 specifically in each ring, rather than re-deriving
    # correspondence from raw coordinates.
    #
    # Caveat: atan2 can return values very close to +/-180 with floating
    # point noise, and taking % 360 before rounding can make two
    # really-identical corners appear as 0.0 and 360.0. Round first, then
    # mod, to avoid that test-code artifact.
    import math as _m

    def angle_of(pt):
        return round(_m.degrees(_m.atan2(pt[2], pt[0])), 5) % 360

    for sides, twist in [(4, 90), (4, 137), (6, 60), (5, 179)]:
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                           'radius': '0.5', 'length': '6', 'segments': '2',
                           'twist': str(twist)})
        obj = scene.find_object('rod')
        tris = dm.tessellate_object(obj)
        cap_tris = tris[-2*sides:]           # last 2*sides tris are the caps
        bottom_tri0 = cap_tris[0]            # (centre, bottom[1], bottom[0])
        top_tri0    = cap_tris[1]            # (centre, top[0],    top[1])
        bottom_corner0 = bottom_tri0[2]
        top_corner0    = top_tri0[1]
        diff = (angle_of(top_corner0) - angle_of(bottom_corner0)) % 360
        expected = twist % 360
        assert min(abs(diff - expected), abs(diff - expected - 360), abs(diff - expected + 360)) < 1e-3, (
            f"sides={sides} twist={twist}: expected rotation ~{expected} deg, "
            f"measured {diff} deg")


def test_prism_curve_is_watertight():
    # Watertightness across a spread of sides, twist, and curve angles,
    # including non-"clean" combinations. Excludes curve=360 (an exact
    # full loop) with arbitrary twist: a full loop's two ends only end up
    # watertight "for free" (via coincident rounded coordinates) when the
    # ring positions happen to line up by symmetry (twist=0, or a twist
    # that's an exact multiple of 360/sides). For a general twist, welding
    # the two coincident-but-index-mismatched ends is 'merge's job (not
    # yet implemented) -- curve alone only guarantees a correctly-shaped,
    # still-open tube in that case. See test_prism_curve_360_closes_the_loop
    # for the "ends coincide in position" check that curve alone DOES
    # guarantee, and test_prism_curve_360_watertight_when_twist_aligned
    # below for the symmetric cases where it happens to self-close.
    for sides in (3, 4, 6, 8):
        for twist in (0, 90, 137):
            for curve in (0, 90, 180, 270, 137):  # 360 excluded, see above
                scene = dm.Scene.new()
                dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                                   'radius': '0.5', 'length': '6', 'segments': '16',
                                   'twist': str(twist), 'curve': str(curve)})
                obj = scene.find_object('rod')
                tris = dm.tessellate_object(obj)
                edge_counts = Counter(_mesh_edge_distribution(tris).values())
                assert set(edge_counts.keys()) == {2}, (
                    f"prism sides={sides} twist={twist} curve={curve} is not "
                    f"watertight: {dict(edge_counts)}")


def test_prism_curve_360_watertight_when_twist_aligned():
    # When curve=360 AND the twist is either 0 or an exact multiple of
    # 360/sides, the two ends' corner POSITIONS coincide as a set (even if
    # individual corner indices are permuted for the nonzero-twist case),
    # so the mesh closes up and is watertight without needing 'merge' at
    # all. This is a special case, not the general one (see the exclusion
    # note in test_prism_curve_is_watertight above).
    for sides in (3, 4, 5, 6):
        for twist in (0, 360/sides, 2*360/sides):
            scene = dm.Scene.new()
            dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                               'radius': '0.5', 'length': '6', 'segments': '16',
                               'twist': str(twist), 'curve': '360'})
            obj = scene.find_object('rod')
            tris = dm.tessellate_object(obj)
            edge_counts = Counter(_mesh_edge_distribution(tris).values())
            assert set(edge_counts.keys()) == {2}, (
                f"prism sides={sides} twist={twist} curve=360 (aligned) is not "
                f"watertight: {dict(edge_counts)}")


def test_prism_curve_reduces_to_straight_at_zero():
    # curve=0 must reproduce the exact same mesh as the original straight
    # prism formula (this is a regression check on the curve rewrite of
    # the branch that also handles the twist-only case).
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '5', 'radius': '0.5',
                       'length': '6', 'segments': '8', 'twist': '72', 'curve': '0'})
    obj = scene.find_object('rod')
    tris_curve0 = dm.tessellate_object(obj)

    obj.set_param('curve', 0.0)  # already 0, but exercise the same code path
    tris_again = dm.tessellate_object(obj)

    def rk(p): return (round(p[0], 6), round(p[1], 6), round(p[2], 6))
    a = sorted(tuple(rk(v) for v in tri) for tri in tris_curve0)
    b = sorted(tuple(rk(v) for v in tri) for tri in tris_again)
    assert a == b


def test_prism_curve_360_closes_the_loop():
    # A curve of exactly 360 degrees must bend the rod so its two open
    # ends coincide (same position AND matching tangent direction) --
    # exactly the precondition 'merge' needs to weld them together. At
    # curve=360 the mesh has NO end caps (see primitives.py: capping both
    # coincident ends would create an overlapping non-manifold defect),
    # so extract corner 0 of the first and last ring from the wall
    # triangles' own known generation order instead of from cap triangles.
    sides, segs = 4, 32
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides), 'radius': '0.5',
                       'length': '6', 'segments': str(segs), 'curve': '360'})
    obj = scene.find_object('rod')
    tris = dm.tessellate_object(obj)
    assert len(tris) == 2 * segs * sides, "expected no cap triangles at curve=360"
    first_wall_tri = tris[0]                          # (ra[0], ra[1], rb[0]) at i=0
    last_wall_tri  = tris[2*sides*(segs-1)]            # (ra[0], ra[1], rb[0]) at i=segs-1
    bottom_corner0 = first_wall_tri[0]                 # ring[0][0]
    top_corner0    = last_wall_tri[2]                  # ring[-1][0]
    dist = sum((a-b)**2 for a, b in zip(bottom_corner0, top_corner0)) ** 0.5
    assert dist < 1e-6, f"curve=360 ends did not coincide, distance={dist}"


def test_op_twist_and_op_curve_angle_spec():
    # The dedicated twist/curve ops (as opposed to setting twist=/curve=
    # directly at add time) go through _parse_angle_spec, so a fraction, a
    # percent, and a literal-degrees suffix must all agree with each other.
    for spec, expected_deg in [('0.5', 180.0), ('50%', 180.0), ('180deg', 180.0),
                                ('1', 360.0), ('25%', 90.0), ('0.5deg', 0.5)]:
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '4',
                           'radius': '0.5', 'length': '6'})
        dm.op_twist(scene, {'target': 'rod', 'angle': spec})
        obj = scene.find_object('rod')
        assert abs(obj.get_param('twist') - expected_deg) < 1e-9, (
            f"twist angle={spec}: expected {expected_deg}, got {obj.get_param('twist')}")

        scene2 = dm.Scene.new()
        dm.op_add(scene2, {'type': 'prism', 'id': 'rod', 'sides': '4',
                            'radius': '0.5', 'length': '6'})
        dm.op_curve(scene2, {'target': 'rod', 'angle': spec})
        obj2 = scene2.find_object('rod')
        assert abs(obj2.get_param('curve') - expected_deg) < 1e-9, (
            f"curve angle={spec}: expected {expected_deg}, got {obj2.get_param('curve')}")


def _all_scene_tris(scene):
    return [tri for tris, _mat, _label in dm.tessellate_scene(scene) for tri in tris]


def test_taper_watertight_and_radius_varies():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'vase', 'sides': '8', 'radius': '0.3',
                       'length': '6', 'segments': '20'})
    dm.op_taper(scene, {'target': 'vase', 'profile': '0:0.2,0.5:1.0,1:0.2'})
    obj = scene.find_object('vase')
    tris = dm.tessellate_object(obj)
    edge_counts = Counter(_mesh_edge_distribution(tris).values())
    assert set(edge_counts.keys()) == {2}, f"tapered prism not watertight: {dict(edge_counts)}"

    # mid-length ring should be visibly wider than the end rings
    def ring_radius(y_target):
        pts = [v for tri in tris for v in tri if abs(v[1]-y_target) < 0.05]
        return max((v[0]**2+v[2]**2)**0.5 for v in pts) if pts else 0.0
    r_end = ring_radius(-3.0)
    r_mid = ring_radius(0.0)
    assert r_mid > r_end * 2, f"taper profile not applied: end r={r_end}, mid r={r_mid}"


def test_taper_rejects_non_prism():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'ball'})
    try:
        dm.op_taper(scene, {'target': 'ball', 'profile': '0:0.1,1:0.5'})
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_pierce_creates_open_boundary_and_removes_geometry():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'body', 'sides': '12', 'radius': '1.0',
                       'length': '6', 'segments': '24'})
    unpierced_tris = dm.tessellate_object(scene.find_object('body'))
    dm.op_pierce(scene, {'target': 'body', 'at': '0.5', 'angle': '0', 'radius': '0.6'})
    pierced_tris = dm.tessellate_object(scene.find_object('body'))

    assert len(pierced_tris) < len(unpierced_tris), "pierce did not remove any wall geometry"

    loops = dm._boundary_loops(pierced_tris)
    # capped both ends -> the only open boundary should be the hole itself
    assert len(loops) == 1, f"expected exactly 1 open boundary (the hole), got {len(loops)}"


def test_open_leaves_genuinely_open_ends():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'pipe', 'sides': '6', 'radius': '0.4',
                       'length': '4', 'segments': '10'})
    dm.op_open(scene, {'target': 'pipe', 'which': 'both'})
    obj = scene.find_object('pipe')
    tris = dm.tessellate_object(obj)
    loops = dm._boundary_loops(tris)
    assert len(loops) == 2, f"expected 2 open boundaries (both ends), got {len(loops)}"
    edge_counts = Counter(_mesh_edge_distribution(tris).values())
    # An open tube is NOT fully watertight by itself (that's the point --
    # it's waiting for weld) -- boundary edges should show up as count 1.
    assert 1 in edge_counts, "open ends did not actually remove the cap geometry"


def test_weld_two_prisms_end_to_end_is_watertight():
    # Deliberately mismatched sides counts (6 vs 8) so the two boundary
    # loops do NOT already coincide vertex-for-vertex by chance -- this
    # forces weld's actual resample+bridge machinery to do real work,
    # rather than testing a degenerate case where the loops would have
    # self-closed by coincidence anyway (see the merge-alignment bug
    # earlier in this file for why identical, already-coincident loops
    # are a poor test of a general bridging mechanism).
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'a', 'sides': '6', 'radius': '0.5',
                       'length': '4', 'segments': '10'})
    dm.op_open(scene, {'target': 'a', 'which': 'end'})
    dm.op_add(scene, {'type': 'prism', 'id': 'b', 'sides': '8', 'radius': '0.45',
                       'length': '4', 'segments': '10'})
    dm.op_open(scene, {'target': 'b', 'which': 'start'})
    dm.op_move(scene, {'target': 'b', 'to': '0,4,0'})  # butt b's start against a's end
    dm.op_weld(scene, {'target': 'b', 'to': 'a'})

    all_tris = _all_scene_tris(scene)
    edge_counts = Counter(_mesh_edge_distribution(all_tris).values())
    assert set(edge_counts.keys()) == {2}, f"welded pair not watertight: {dict(edge_counts)}"


def test_weld_self_and_to_equals_target_are_the_same_self_weld_path():
    # Per the merge/weld/fuse unification: 'to' omitted and 'to' equal to
    # target are the SAME self-weld case, not "welding to itself" being
    # rejected -- that used to raise, deliberately, before the
    # unification. Both now succeed identically for a genuinely closed
    # loop, and both fail identically (same error) for one that isn't --
    # confirming they really are one code path, not two that happen to
    # agree on this particular object.
    def _closed_loop_prism(id_):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': id_, 'sides': '3',
                           'radius': '0.5', 'length': '4', 'segments': '24'})
        dm.op_curve(scene, {'target': id_, 'angle': '1'})
        dm.op_twist(scene, {'target': id_, 'angle': '0.333333'})
        return scene

    scene_a = _closed_loop_prism('a')
    dm.op_weld(scene_a, {'target': 'a'})  # 'to' omitted
    assert scene_a.find_object('a').params.get('merged') == 1.0

    scene_b = _closed_loop_prism('b')
    dm.op_weld(scene_b, {'target': 'b', 'to': 'b'})  # 'to' == target
    assert scene_b.find_object('b').params.get('merged') == 1.0

    # Not a closed loop -- self-weld must still refuse, same error either way.
    scene_c = dm.Scene.new()
    dm.op_add(scene_c, {'type': 'prism', 'id': 'c', 'sides': '4', 'radius': '0.5', 'length': '4'})
    for kwargs in ({'target': 'c'}, {'target': 'c', 'to': 'c'}):
        try:
            dm.op_weld(scene_c, kwargs)
            assert False, f"expected ValueError -- 'c' has no closed loop to self-weld ({kwargs})"
        except ValueError as e:
            assert 'closed loop' in str(e)


def test_pierce_and_weld_prevents_the_earlier_self_intersection():
    # Reproduces the exact failure mode from the manual investigation that
    # motivated pierce/weld: a tube naively positioned to cross a torus's
    # wall used to land 912/1200 vertices INSIDE the torus's solid tube
    # (genuine, measured overlap). With pierce cutting real clearance and
    # weld closing the join properly instead of just moving the object
    # into place, no vertex of the connecting neck should end up inside
    # the body's remaining solid wall.
    #
    # Pierce at frac=0.25 (a clean quarter-point around the ring, away
    # from frac=0/1 where the merge seam sits) at angle=90 (the local
    # z-offset axis, which is untouched by the curve bend and so always
    # points along world +Z regardless of position on the ring -- "the
    # top of the tube"). The hole's centre is computed analytically from
    # the same surface-point formula primitives.py itself uses (u =
    # curve_rad*(frac-0.5), spine = (R(1-cos u), (R-x)sin u), x/z from
    # radius*cos/sin(angle)) rather than guessed, so the neck is placed
    # exactly where the hole actually is.
    R_body, r_body = 3.0, 0.4
    frac, angle_deg = 0.25, 90.0
    import math
    u = math.pi * (frac - 0.5) * 2
    x_local = r_body * math.cos(math.radians(angle_deg))
    z_local = r_body * math.sin(math.radians(angle_deg))
    hole_x = R_body*(1 - math.cos(u)) + x_local*math.cos(u)
    hole_y = (R_body - x_local) * math.sin(u)
    hole_z = z_local
    # "outward" at angle=90 is the z_local axis, always world +Z

    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'body', 'sides': '16', 'radius': str(r_body),
                       'length': '18.8496', 'segments': '48'})  # major radius ~3
    dm.op_curve(scene, {'target': 'body', 'angle': '1'})
    dm.op_merge(scene, {'target': 'body'})
    dm.op_pierce(scene, {'target': 'body', 'at': str(frac), 'angle': str(angle_deg), 'radius': '0.45'})

    neck_len = 2.0
    dm.op_add(scene, {'type': 'prism', 'id': 'neck', 'sides': '8', 'radius': '0.15',
                       'length': str(neck_len), 'segments': '10'})
    dm.op_open(scene, {'target': 'neck', 'which': 'start'})
    dm.op_rotate(scene, {'target': 'neck', 'x': '90', 'force': 'true'})
    # after x=90 rotation, local start (frac=0) sits neck_len/2 in -Z from
    # the object's own centre, so centre the object neck_len/2 further
    # out in +Z than the hole itself, so 'start' lands exactly on the hole
    # and the tube extends outward from there.
    centre_z = hole_z + neck_len/2
    dm.op_move(scene, {'target': 'neck', 'to': f'{hole_x},{hole_y},{centre_z}', 'force': 'true'})
    dm.op_weld(scene, {'target': 'neck', 'to': 'body'})

    body_tris_after = dm.tessellate_object(scene.find_object('body'))
    neck_tris = dm.tessellate_object(scene.find_object('neck'))
    inside = 0
    for tri in neck_tris:
        for v in tri:
            d = ((v[0]**2+v[1]**2)**0.5 - R_body)**2 + v[2]**2
            if d < r_body*r_body:
                inside += 1
    assert inside == 0, f"{inside} neck vertices found inside body's solid tube (self-intersection)"

    all_tris = _all_scene_tris(scene)
    edge_counts = Counter(_mesh_edge_distribution(all_tris).values())
    # 1 remaining open loop expected: the neck's own outward mouth (its
    # 'end' was never opened or capped -- wait, it's capped by default,
    # so the whole assembly should in fact be fully watertight now.
    assert set(edge_counts.keys()) == {2}, f"assembly not watertight: {dict(edge_counts)}"


def test_op_merge_watertight_arbitrary_twist():
    # The whole point of 'merge': weld a curve=360 loop even when twist is
    # NOT aligned to a multiple of 360/sides (the case
    # test_prism_curve_is_watertight deliberately excludes, because curve
    # alone can't close a mismatched seam -- only merge can).
    for sides in (3, 4, 5, 6):
        for twist in (17, 90, 137, 200):
            scene = dm.Scene.new()
            dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': str(sides),
                               'radius': '0.5', 'length': '6', 'segments': '16'})
            dm.op_twist(scene, {'target': 'rod', 'angle': f'{twist}deg'})
            dm.op_curve(scene, {'target': 'rod', 'angle': '1'})
            dm.op_merge(scene, {'target': 'rod'})
            obj = scene.find_object('rod')
            tris = dm.tessellate_object(obj)
            edge_counts = Counter(_mesh_edge_distribution(tris).values())
            assert set(edge_counts.keys()) == {2}, (
                f"merged prism sides={sides} twist={twist} is not watertight: "
                f"{dict(edge_counts)}")


def test_op_merge_genuine_mobius_is_single_sided():
    # sides=3, twist=~120 (one corner-shift, gcd(1,3)=1) is a genuine
    # single-surface Mobius-family band: closed and watertight (Euler 0,
    # a torus-genus tube -- the underlying triangle mesh is still an
    # orientable double-cover representation of triangles, but the
    # physical surface it describes has the single-loop topology verified
    # earlier by hand for N=3 and N=5). Confirm it stays watertight and
    # keeps the same vertex/edge/face relationship as the aligned case,
    # i.e. merge doesn't silently break the closed-tube property for a
    # non-symmetric shift.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '3', 'radius': '0.5',
                       'length': '6', 'segments': '24'})
    dm.op_twist(scene, {'target': 'rod', 'angle': f'{360/3}deg'})
    dm.op_curve(scene, {'target': 'rod', 'angle': '1'})
    dm.op_merge(scene, {'target': 'rod'})
    obj = scene.find_object('rod')
    tris = dm.tessellate_object(obj)

    def rk(v): return (round(v[0], 5), round(v[1], 5), round(v[2], 5))
    verts, edges = set(), set()
    for tri in tris:
        a, b, c = rk(tri[0]), rk(tri[1]), rk(tri[2])
        verts.update([a, b, c])
        for e in [(a, b), (b, c), (c, a)]:
            edges.add(frozenset(e))
    euler = len(verts) - len(edges) + len(tris)
    assert euler == 0, f"expected Euler characteristic 0 (closed tube), got {euler}"


def test_op_merge_rejects_non_prism():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'ball'})
    try:
        dm.op_merge(scene, {'target': 'ball'})
        assert False, "expected ValueError for non-prism merge target"
    except ValueError:
        pass


def test_op_merge_rejects_unclosed_curve():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '4', 'radius': '0.5', 'length': '6'})
    for bad_curve in ('0', '90', '180'):
        dm.op_curve(scene, {'target': 'rod', 'angle': f'{bad_curve}deg'})
        try:
            dm.op_merge(scene, {'target': 'rod'})
            assert False, f"expected ValueError merging an unclosed curve={bad_curve} loop"
        except ValueError:
            pass


def test_prism_pov_export_no_crash():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'rod', 'sides': '4',
                       'radius': '0.5', 'length': '6'})
    with tempfile.NamedTemporaryFile(suffix='.pov', delete=False, mode='w') as f:
        path = f.name
    try:
        dm.export_povray(scene, path)
        with open(path) as f:
            pov = f.read()
        assert 'rod' in pov or 'mesh2' in pov
    finally:
        os.unlink(path)


def _make_welded_scene():
    """Body prism with a pierced hole, neck prism with an open end welded
    onto it -- the standard shape used to prove weld-bridge geometry
    actually reaches an exporter's output, not just tessellate_scene()
    in isolation. Shared by every export test that checks weld coverage.

    The pierce is NOT incidental: op_weld's own docstring is explicit
    that cross-object weld "requires both objects to actually have an
    open boundary somewhere -- an unpierced, uncurved, capped prism has
    none." Body needs its own open boundary (the pierced hole) for weld
    to have something to bridge onto on that side; removing it (tried
    briefly while investigating the STL watertightness guard below)
    doesn't make the scene "more valid" -- it silently breaks the
    weld's cross-object fusion entirely, which is a worse bug than the
    one being chased. Kept as originally built.
    """
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'body', 'sides': '8',
                       'radius': '5', 'length': '10'})
    dm.op_add(scene, {'type': 'prism', 'id': 'neck', 'sides': '8',
                       'radius': '2', 'length': '6', 'at': '0,0,10'})
    dm.op_pierce(scene, {'target': 'body', 'at': '0.9', 'angle': '0', 'radius': '2.2'})
    dm.op_open(scene, {'target': 'neck', 'which': 'start'})
    dm.op_weld(scene, {'target': 'neck', 'to': 'body'})
    return scene


# -- STL export ---------------------------------------------------------------

def _make_stl_smoke_scene():
    """A small, deliberately boring, guaranteed-watertight scene for tests
    that only care about STL's binary format and float sanity -- not
    about any particular sample's content. Previously these tests loaded
    the 'box3' sample directly; that broke the moment box3 itself became
    a genuine in-progress rebuild with real open boundaries (exactly the
    kind of non-watertight state STL export now correctly refuses). A
    format test shouldn't be coupled to a sample file's current state --
    a couple of ordinary solid primitives are a more robust fixture.
    """
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'ball', 'radius': '2'})
    dm.op_add(scene, {'type': 'cube', 'id': 'block', 'width': '3',
                       'height': '2', 'depth': '1', 'at': '5,0,0'})
    return scene


def test_stl_export_basic():
    scene = _make_stl_smoke_scene()
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        result = dm.export_stl(scene, path)
        with open(path, 'rb') as f:
            data = f.read()
        # Binary STL: 80-byte header + 4-byte uint32 triangle count,
        # then 50 bytes (12 floats + 2-byte attr) per triangle.
        assert len(data) >= 84
        n_tri = struct.unpack('<I', data[80:84])[0]
        assert n_tri > 0
        assert len(data) == 84 + n_tri * 50, \
            "file size must exactly match header-declared triangle count"
        assert f'{n_tri} triangles' in result
        # A camera sidecar should always be written alongside the mesh.
        sidecar = path.rsplit('.', 1)[0] + '.camera.json'
        assert os.path.exists(sidecar)
        with open(sidecar) as f:
            cam = json.load(f)
        assert 'cam' in cam and 'look_at' in cam
        os.unlink(sidecar)
    finally:
        os.unlink(path)


def test_stl_export_triangle_geometry_is_finite():
    # Regression: catches silently corrupt vertex/normal data (NaN, inf,
    # degenerate zero-length normals) that a bare "file exists" check
    # would never notice.
    scene = _make_stl_smoke_scene()
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        dm.export_stl(scene, path)
        with open(path, 'rb') as f:
            data = f.read()
        n_tri = struct.unpack('<I', data[80:84])[0]
        offset = 84
        for i in range(n_tri):
            vals = struct.unpack('<12f', data[offset:offset+48])
            for v in vals:
                assert v == v, f"NaN found in triangle {i}"          # NaN != NaN
                assert abs(v) < 1e6, f"absurd magnitude in triangle {i}: {v}"
            nx, ny, nz = vals[0:3]
            n_len = (nx*nx + ny*ny + nz*nz) ** 0.5
            assert n_len > 1e-6, f"degenerate zero-length normal in triangle {i}"
            offset += 50
    finally:
        os.unlink(path)


def test_stl_export_includes_weld_bridge():
    # Regression for the export_obj-era bug pattern: an exporter with its
    # own dedicated per-object walker can silently bypass tessellate_scene()
    # and drop weld-bridge geometry. STL must include it.
    #
    # The bridge's presence is measured via tessellate_scene() directly for
    # BOTH states (with/without weld), not via two separate export_stl()
    # calls: the "without weld" state genuinely has two open boundaries
    # (that's the whole point of the comparison) and STL export correctly
    # refuses to export that now. The one export_stl() call here is on the
    # real, final, genuinely watertight welded state.
    scene = _make_welded_scene()
    pairs = dm.tessellate_scene(scene)
    tri_with_weld = sum(len(tris) for tris, _, _ in pairs)

    scene.find_object('neck').set_param('weld_to', '')
    pairs = dm.tessellate_scene(scene)
    tri_without_weld = sum(len(tris) for tris, _, _ in pairs)

    assert tri_with_weld > tri_without_weld, \
        "weld bridge produced zero extra triangles"

    welded_scene = _make_welded_scene()
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        dm.export_stl(welded_scene, path)
        with open(path, 'rb') as f:
            data = f.read()
        n_tri = struct.unpack('<I', data[80:84])[0]
        assert n_tri == tri_with_weld, \
            "STL export must include the same weld-bridge geometry tessellate_scene() produces"
    finally:
        os.unlink(path)


def test_stl_export_refuses_non_watertight_scene():
    # The actual enforcement point for "zero-thickness/open geometry
    # cannot be 3D printed" -- validation.py can only check named
    # dimension params; a bend profile with no thickness param, or a
    # prism left 'open' and never welded shut, has nothing for that
    # layer to catch. This is the real gate.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'p', 'sides': '6', 'radius': '2', 'length': '4'})
    dm.op_open(scene, {'target': 'p', 'which': 'both'})  # never welded shut
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        try:
            dm.export_stl(scene, path)
        except dm.DegenerateGeometryError as e:
            assert 'watertight' in str(e).lower()
        else:
            raise AssertionError(
                "export_stl allowed a genuinely open (non-watertight) "
                "mesh through -- this is the check that's supposed to "
                "catch exactly what 'open=both, never welded' produces")
    finally:
        if os.path.exists(path):
            os.unlink(path)

    # A genuinely closed (capped) prism must still export fine -- the
    # guard must not be so broad it blocks ordinary solids.
    scene2 = dm.Scene.new()
    dm.op_add(scene2, {'type': 'prism', 'id': 'p', 'sides': '6', 'radius': '2', 'length': '4'})
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path2 = f.name
    try:
        dm.export_stl(scene2, path2)  # must not raise
    finally:
        os.unlink(path2)
        sidecar = path.rsplit('.', 1)[0] + '.camera.json'
        if os.path.exists(sidecar): os.unlink(sidecar)


# -- glTF / GLB export ---------------------------------------------------------

def test_gltf_export_basic():
    scene = load_sample('box3')
    with tempfile.NamedTemporaryFile(suffix='.gltf', delete=False) as f:
        path = f.name
    try:
        result = dm.export_gltf(scene, path)
        with open(path) as f:
            g = json.load(f)
        assert g['asset']['version'] == '2.0'
        n_scene_objs = len([o for o in scene.all_objects()])
        assert len(g['meshes']) > 0
        assert len(g['meshes']) == len(g['nodes']) - 1  # -1 for the camera node
        assert any(n.get('name') == 'DwarvenCamera' for n in g['nodes'])
        assert len(g['cameras']) == 1
        assert f"{len(g['meshes'])} meshes" in result
    finally:
        os.unlink(path)


def test_glb_export_binary_structure():
    scene = load_sample('box3')
    with tempfile.NamedTemporaryFile(suffix='.glb', delete=False) as f:
        path = f.name
    try:
        dm.export_gltf(scene, path)
        with open(path, 'rb') as f:
            data = f.read()
        magic, version, total_len = struct.unpack('<III', data[:12])
        assert magic == 0x46546C67, "wrong GLB magic number"
        assert version == 2
        assert total_len == len(data), "declared length must match actual file size"
        chunk_len, chunk_type = struct.unpack('<II', data[12:20])
        assert chunk_type == 0x4E4F534A, "first chunk must be type JSON"
        json_chunk = data[20:20+chunk_len]
        g = json.loads(json_chunk)  # must parse without error
        assert len(g['meshes']) > 0
    finally:
        os.unlink(path)


def test_gltf_export_includes_weld_bridge():
    # A cross-object weld must produce exactly ONE combined mesh node,
    # not the member objects as separate nodes plus a floating bridge
    # labelled as if it were its own object -- welding always produces
    # one seamless piece, never two pieces that happen to touch.
    scene = _make_welded_scene()
    with tempfile.NamedTemporaryFile(suffix='.gltf', delete=False) as f:
        path = f.name
    try:
        dm.export_gltf(scene, path)
        with open(path) as f:
            g = json.load(f)
        node_names = [n.get('name') for n in g['nodes']]
        assert 'body+neck' in node_names, \
            "welded pair should collapse into one combined mesh node"
        assert 'neck' not in node_names and 'body' not in node_names, \
            "welded members must not also appear as separate top-level nodes"
    finally:
        os.unlink(path)


def test_stl_gltf_triangle_counts_agree():
    # Both formats tessellate the same scene via the same tessellate_scene()
    # call -- their reported triangle counts must match exactly. A mismatch
    # means one exporter's tuple-unpacking or filtering has drifted from
    # the other's.
    scene = _make_welded_scene()
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as fs, \
         tempfile.NamedTemporaryFile(suffix='.gltf', delete=False) as fg:
        stl_path, gltf_path = fs.name, fg.name
    try:
        dm.export_stl(scene, stl_path)
        with open(stl_path, 'rb') as f:
            stl_tri = struct.unpack('<I', f.read(84)[80:84])[0]

        dm.export_gltf(scene, gltf_path)
        with open(gltf_path) as f:
            g = json.load(f)
        gltf_tri = sum(a['count'] // 3 for a in g['accessors'] if a['type'] == 'SCALAR')

        assert stl_tri == gltf_tri
    finally:
        os.unlink(stl_path); os.unlink(gltf_path)
        sidecar = stl_path.rsplit('.', 1)[0] + '.camera.json'
        if os.path.exists(sidecar): os.unlink(sidecar)


def test_bend_builds_open_profile():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'channel'})
    r1 = dm.op_bend(scene, {'target': 'channel', 'length': '4', 'angle': '0'})
    assert '1 segment' in r1
    r2 = dm.op_bend(scene, {'target': 'channel', 'length': '2', 'angle': '90'})
    assert '2 segments' in r2
    obj = scene.find_object('channel')
    assert obj.params.get('profile') == '4.0:0.0;2.0:90.0'


def test_bend_first_segment_centred_on_origin():
    # A single bend call must produce a SYMMETRIC ribbon around the
    # spine, not one edge sitting on the axis itself -- verified as a
    # real, necessary fix (an uncentred first segment
    # produced a degenerate corner that sits exactly on the spine for
    # every frac, collapsing the ribbon into a fan rather than a strip).
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'ribbon', 'length': '4'})
    dm.op_bend(scene, {'target': 'ribbon', 'length': '1.0', 'angle': '0'})
    tris = dm.tessellate_object(scene.find_object('ribbon'))
    xs = [v[0] for t in tris for v in t]
    assert min(xs) < -0.4 and max(xs) > 0.4, \
        "first bend segment must span both sides of the spine, not start at it"


def test_bend_rejects_non_prism_target():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'ball', 'radius': '1'})
    try:
        dm.op_bend(scene, {'target': 'ball', 'length': '1'})
        assert False, "expected ValueError -- bend only applies to prisms"
    except ValueError as e:
        assert 'prism' in str(e)


def test_bend_rejects_zero_or_negative_length():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'p'})
    for bad in ('0', '-1'):
        try:
            dm.op_bend(scene, {'target': 'p', 'length': bad})
            assert False, f"expected ValueError for length={bad}"
        except ValueError:
            pass


def test_bend_profile_rejects_taper_pierce_and_punt():
    # All three are defined in terms of a single scalar radius, which a
    # custom cross-section doesn't have -- must refuse with a clear
    # error rather than silently produce wrong geometry, regardless of
    # which order the conflicting ops were called in.
    for setup in (
        lambda s: dm.op_taper(s, {'target': 'p', 'profile': '0:1,1:2'}),
        lambda s: dm.op_pierce(s, {'target': 'p', 'at': '0.5', 'angle': '0', 'radius': '0.1'}),
        lambda s: dm.op_punt(s, {'target': 'p', 'which': 'start', 'height': '0.2', 'hole': '0.1'}),
    ):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'p'})
        setup(scene)
        dm.op_bend(scene, {'target': 'p', 'length': '1'})
        try:
            dm.tessellate_object(scene.find_object('p'))
            assert False, "expected ValueError combining a bend profile with taper/pierce/punt"
        except ValueError as e:
            assert 'bend profile' in str(e)


def test_open_profile_prism_unaffected_when_profile_unset():
    # profile='' (default, the vast majority of prisms) must produce
    # byte-for-byte the same geometry as before bend/profile existed --
    # regression guard on the shared code that change touched
    # (_bridge_rings, is_aligned, both cap loops, the wall loop).
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'p', 'sides': '6', 'radius': '2', 'length': '8'})
    tris = dm.tessellate_object(scene.find_object('p'))
    assert len(tris) > 0
    result = check_orientability(tris)
    assert result['orientable'] is True
    assert result['boundary_edges'] == 0  # sealed by default, same as always


def _build_mobius_scene(segments=32, ribbon_len=1.0, twist_deg=180.0):
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'm', 'length': '10', 'radius': '3',
                       'segments': str(segments)})
    dm.op_bend(scene, {'target': 'm', 'length': str(ribbon_len), 'angle': '0'})
    dm.op_curve(scene, {'target': 'm', 'angle': '1'})
    dm.op_twist(scene, {'target': 'm', 'angle': str(twist_deg / 360.0)})
    dm.op_weld(scene, {'target': 'm'})
    return scene


def test_bend_curve_weld_produces_no_degenerate_triangles_at_seam():
    # Real bug caught: the merge seam of a twisted open
    # ribbon can produce near-zero-area triangles where two corners
    # computed via different paths (twisted-at-frac=1 vs untwisted-at-
    # frac=0) land within floating-point noise of each other. Fixed
    # generally in _bridge_rings; guarded here so it can't come back.
    tris = dm.tessellate_object(_build_mobius_scene().find_object('m'))
    def is_degenerate(tri, eps=1e-9):
        a, b, c = tri
        def close(p, q): return all(abs(p[i]-q[i]) < eps for i in range(3))
        return close(a, b) or close(a, c) or close(b, c)
    assert not any(is_degenerate(t) for t in tris)


def test_bend_mobius_construction_is_non_orientable():
    # The actual point of this whole feature: a ribbon built purely from
    # bend + curve + twist + weld -- no special-casing anywhere in the
    # exporter or checker -- must come back genuinely non-orientable at
    # an odd half-twist. This is DM's first construction that ever does.
    scene = _build_mobius_scene(twist_deg=180.0)
    tris = dm.tessellate_object(scene.find_object('m'))
    result = check_orientability(tris)
    assert result['orientable'] is False
    assert result['non_orientable_components'] == 1
    assert result['boundary_edges'] > 0  # one continuous open edge, not sealed


def test_bend_mobius_odd_even_twist_rule():
    # Matches the theoretical prediction worked out earlier in the same
    # session, now checked against a real construction rather than just
    # argued: odd half-twists (180, 540) are non-orientable; even ones
    # (360, 720 -- a whole extra twist) are orientable, same as a full
    # rotation trivially returning to the untwisted case.
    for twist_deg, expect_orientable in ((180.0, False), (360.0, True),
                                          (540.0, False), (720.0, True)):
        scene = _build_mobius_scene(twist_deg=twist_deg)
        tris = dm.tessellate_object(scene.find_object('m'))
        result = check_orientability(tris)
        assert result['orientable'] is expect_orientable, \
            f"twist={twist_deg}: expected orientable={expect_orientable}, got {result['orientable']}"


def test_bend_mobius_robust_across_segment_counts_and_widths():
    # Orientability is a topological property -- must not depend on
    # discretisation fineness or the ribbon's physical width.
    for segs in (16, 32, 64):
        r = check_orientability(dm.tessellate_object(_build_mobius_scene(segments=segs).find_object('m')))
        assert r['orientable'] is False, f"segments={segs}"
    for width in (0.3, 1.0, 2.5):
        r = check_orientability(dm.tessellate_object(_build_mobius_scene(ribbon_len=width).find_object('m')))
        assert r['orientable'] is False, f"width={width}"


def test_bend_close_produces_closed_watertight_shape():
    # A custom N-segment profile closed via close=true should behave
    # like a closed polygon: fully sealed, orientable (rotation-only
    # self-weld gluing on a closed loop is always orientable, verified
    # earlier the same session for regular polygons -- this checks it
    # holds for an arbitrary custom shape too, not assumed from that).
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'pentagon', 'length': '10'})
    for i in range(4):
        dm.op_bend(scene, {'target': 'pentagon', 'length': '2', 'angle': '0' if i == 0 else '72'})
    r = dm.op_bend(scene, {'target': 'pentagon', 'length': '2', 'angle': '72', 'close': 'true'})
    assert 'Closed into a loop' in r
    obj = scene.find_object('pentagon')
    assert obj.params.get('profile_closed') == 1.0
    tris = dm.tessellate_object(obj)
    result = check_orientability(tris)
    assert result['orientable'] is True
    assert result['boundary_edges'] == 0
    assert result['non_manifold_edges'] == 0


def test_bend_close_uses_n_segments_as_n_corners_not_n_plus_1():
    # N bend segments closed must give N corners (matching sides=N's
    # own convention directly), not N+1 -- the walk's own final
    # endpoint is redundant once closed, playing the same role the
    # start point already does. Checked via triangle count matching a
    # genuinely regular N-sided closed prism built the ordinary way,
    # not just checking it doesn't crash.
    scene_bend = dm.Scene.new()
    dm.op_add(scene_bend, {'type': 'prism', 'id': 'hexb', 'length': '4', 'segments': '8'})
    for i in range(5):
        dm.op_bend(scene_bend, {'target': 'hexb', 'length': '2', 'angle': '0' if i == 0 else '60'})
    dm.op_bend(scene_bend, {'target': 'hexb', 'length': '2', 'angle': '60', 'close': 'true'})
    tris_bend = dm.tessellate_object(scene_bend.find_object('hexb'))

    scene_reg = dm.Scene.new()
    dm.op_add(scene_reg, {'type': 'prism', 'id': 'hexr', 'sides': '6', 'length': '4', 'segments': '8'})
    tris_reg = dm.tessellate_object(scene_reg.find_object('hexr'))

    assert len(tris_bend) == len(tris_reg)


def test_bend_close_is_aligned_shortcut_not_wrongly_applied():
    # A CLOSED custom profile has no general rotational symmetry the
    # way a regular polygon does -- the sides/radius "aligned" fast
    # path (skip explicit bridging, assume coincidence) must not fire
    # for it just because is_open_profile is False. twist=90 is chosen
    # deliberately: under the WRONG (sides-based) formula with the
    # object's stale default sides=4, period=360/4=90 and 90%90==0,
    # so it would incorrectly report "aligned" and skip bridging,
    # leaving a real gap at the seam. Under the correct (custom-
    # profile) formula only an exact multiple of a full 360 counts as
    # aligned, so 90 correctly takes the explicit bridge path. A twist
    # that's "not aligned" under either formula (37, say) wouldn't
    # actually discriminate between the two -- checked, not assumed,
    # by first writing this test with 37 and finding it passed even
    # with the bug reintroduced.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'tri', 'length': '10', 'segments': '16'})
    dm.op_bend(scene, {'target': 'tri', 'length': '2', 'angle': '0'})
    dm.op_bend(scene, {'target': 'tri', 'length': '2', 'angle': '120'})
    dm.op_bend(scene, {'target': 'tri', 'length': '2', 'angle': '120', 'close': 'true'})
    dm.op_curve(scene, {'target': 'tri', 'angle': '1'})
    dm.op_twist(scene, {'target': 'tri', 'angle': str(90.0 / 360.0)})
    dm.op_weld(scene, {'target': 'tri'})
    tris = dm.tessellate_object(scene.find_object('tri'))
    result = check_orientability(tris)
    assert result['boundary_edges'] == 0, "misaligned twist on a closed custom profile must still be fully bridged"
    assert result['non_manifold_edges'] == 0


def test_bend_close_seam_map_uses_n_corners_not_stale_sides():
    # seam_map computation must use the profile's actual corner count,
    # not the unrelated (possibly stale default) 'sides' param -- a
    # custom profile has nothing to do with sides, and using it would
    # either crash or silently produce a wrong/truncated map.
    scene = dm.Scene.new()
    # sides left at its default (4) while the real profile has 6 corners
    dm.op_add(scene, {'type': 'prism', 'id': 'hex', 'length': '12', 'segments': '8'})
    for i in range(5):
        dm.op_bend(scene, {'target': 'hex', 'length': '2', 'angle': '0' if i == 0 else '60'})
    dm.op_bend(scene, {'target': 'hex', 'length': '2', 'angle': '60', 'close': 'true'})
    dm.op_curve(scene, {'target': 'hex', 'angle': '1'})
    dm.op_twist(scene, {'target': 'hex', 'angle': str(60.0 / 360.0)})
    dm.op_weld(scene, {'target': 'hex'})
    seam_map = {}
    dm.tessellate_scene(scene, subdivisions=4, _seam_map_out=seam_map)
    m = seam_map.get('hex', {})
    assert all(0 <= k < 6 and 0 <= v < 6 for k, v in m.items()), \
        f"seam_map entries out of range for a 6-corner profile: {m}"


def test_bend_open_mobius_unaffected_by_closed_profile_changes():
    # Regression guard: fixing the closed-profile path (n_corners,
    # is_aligned, _prism_ring's gate) touched shared code the open
    # Mobius construction also depends on -- must still come back
    # exactly as verified earlier the same session.
    scene = _build_mobius_scene()
    result = check_orientability(dm.tessellate_object(scene.find_object('m')))
    assert result['orientable'] is False
    assert result['boundary_edges'] > 0


def _build_open_channel_scene():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'ch', 'length': '10', 'segments': '16'})
    dm.op_bend(scene, {'target': 'ch', 'length': '1', 'angle': '0'})
    dm.op_bend(scene, {'target': 'ch', 'length': '1', 'angle': '120'})
    dm.op_bend(scene, {'target': 'ch', 'length': '1', 'angle': '120'})
    dm.op_curve(scene, {'target': 'ch', 'angle': '1'})
    dm.op_twist(scene, {'target': 'ch', 'angle': str(120.0 / 360.0)})
    dm.op_weld(scene, {'target': 'ch'})
    return scene


def test_seam_map_works_for_open_profile_not_just_closed():
    # Colour-seam propagation across a self-welded OPEN profile's twist
    # junction -- previously skipped entirely for is_open_profile.
    # Turned out the underlying nearest-position matching is purely
    # geometric and generalises fine; the one real bug was that an open
    # profile has n_corners-1 real walls, not n_corners (corner
    # n_corners-1 is a dangling rail end that starts no wall), and the
    # naive fix populated seam_map with an entry pointing at a wall
    # index that had zero triangles in the actual tessellated mesh --
    # caught by testing directly, not anticipated in advance.
    scene = _build_open_channel_scene()
    side_tags = {}
    seam_map = {}
    pairs = dm.tessellate_scene(scene, subdivisions=8, _side_tags_out=side_tags, _seam_map_out=seam_map)
    tris, mat, label = pairs[0]
    tags = side_tags['ch']
    real_wall_ids = set(t for t in tags if t is not None)
    sm = seam_map.get('ch', {})
    assert len(sm) > 0, "expected at least one seam correspondence for this profile/twist"
    for k, v in sm.items():
        assert k in real_wall_ids, f"seam_map key {k} references a wall with zero triangles in the mesh"
        assert v in real_wall_ids, f"seam_map value {v} references a wall with zero triangles in the mesh"


def test_seam_map_open_profile_mapping_is_spatially_adjacent():
    # Not just numerically valid -- the two walls a seam_map entry
    # connects must actually touch (zero distance between their
    # geometry somewhere), confirming the mapping means what it claims
    # rather than just avoiding a crash.
    scene = _build_open_channel_scene()
    side_tags = {}
    seam_map = {}
    pairs = dm.tessellate_scene(scene, subdivisions=8, _side_tags_out=side_tags, _seam_map_out=seam_map)
    tris, mat, label = pairs[0]
    tags = side_tags['ch']
    sm = seam_map.get('ch', {})
    assert len(sm) > 0
    for k1, k2 in sm.items():
        pts_k1 = [pt for i, t in enumerate(tris) for pt in t if tags[i] == k1]
        pts_k2 = [pt for i, t in enumerate(tris) for pt in t if tags[i] == k2]
        best = min(((a[0]-b[0])**2 + (a[1]-b[1])**2 + (a[2]-b[2])**2) for a in pts_k1 for b in pts_k2)
        assert best < 1e-6, f"wall {k1} and wall {k2} don't actually touch (min sq dist {best})"


def _build_welded_two_colour_scene():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'body', 'sides': '8', 'radius': '5', 'length': '10'})
    dm.op_add(scene, {'type': 'prism', 'id': 'neck', 'sides': '8', 'radius': '2', 'length': '6', 'at': '0,0,10'})
    dm.op_pierce(scene, {'target': 'body', 'at': '0.9', 'angle': '0', 'radius': '2.2'})
    dm.op_open(scene, {'target': 'neck', 'which': 'start'})
    dm.op_weld(scene, {'target': 'neck', 'to': 'body'})
    dm.op_color(scene, {'target': 'body', 'fill': '#3355ff'})
    dm.op_color(scene, {'target': 'neck', 'fill': '#ff3355'})
    return scene


def test_tessellate_scene_origin_mats_covers_every_triangle_with_both_colours():
    scene = _build_welded_two_colour_scene()
    origin_mats = {}
    pairs = dm.tessellate_scene(scene, subdivisions=2, _origin_mats_out=origin_mats)
    tris, mat, label = pairs[0]
    assert label == 'body+neck'
    oms = origin_mats.get(label)
    assert oms is not None
    assert len(oms) == len(tris)
    assert {m.fill for m in oms} == {'#3355ff', '#ff3355'}


def test_tessellate_scene_side_tags_populated_for_fused_label_not_just_member_ids():
    # Real bug found: a fused group's combined label
    # (e.g. 'body+neck') never matched any key _side_tags_out actually
    # populated (only per-member ids like 'body'/'neck' were ever set),
    # silently losing even a member's OWN per-side colouring the moment
    # it became part of a weld group -- not just cross-member colour.
    scene = _build_welded_two_colour_scene()
    side_tags = {}
    pairs = dm.tessellate_scene(scene, subdivisions=2, _side_tags_out=side_tags)
    tris, mat, label = pairs[0]
    assert label in side_tags, f"combined label {label!r} missing from side_tags -- only per-member keys present: {list(side_tags.keys())}"
    assert len(side_tags[label]) == len(tris)


def test_svg_export_preserves_per_member_colour_after_weld():
    # Checks actual RGB channel dominance rather than exact hex string
    # matches -- the exporter shades every fill by face normal before
    # writing it (shade_face()), so the unshaded base hex like
    # '#3355ff' essentially never appears verbatim in real output; a
    # literal string-match assertion here failed on the first real
    # render even though the underlying fix was correct, caught by
    # running it against a real render rather than trusting the logic
    # alone. Blue-dominant (body) and red-dominant (neck) fills must
    # BOTH appear -- if per-member colour weren't preserved, every
    # face would shade from the SAME representative material's single
    # base hue instead.
    scene = _build_welded_two_colour_scene()
    dm.op_turn(scene, {'left': '40'})
    dm.op_tilt(scene, {'toward': '15'})
    with tempfile.NamedTemporaryFile(suffix='.svg', delete=False) as f:
        path = f.name
    try:
        dm.export_svg(scene, path)
        with open(path) as f:
            content = f.read()
        fills = re.findall(r'fill="(#[0-9a-fA-F]{6})"', content)
        assert len(fills) > 0, "expected visible polygons at this camera angle"
        reds  = [c for c in fills if int(c[1:3], 16) > int(c[5:7], 16)]
        blues = [c for c in fills if int(c[5:7], 16) > int(c[1:3], 16)]
        assert reds, f"no red-dominant (neck) fills found among {fills}"
        assert blues, f"no blue-dominant (body) fills found among {fills}"
    finally:
        os.unlink(path)


def test_png_native_includes_weld_bridge_geometry():
    # Real bug found: export_png_native iterated scene
    # objects individually via tessellate_object(), bypassing
    # tessellate_scene()'s weld-bridge generation entirely -- a welded
    # pair's connecting geometry was silently missing from every
    # PNG-native render (confirmed directly: 1020 triangles gathered
    # the old way vs the correct 1046 via tessellate_scene, exactly
    # the 26-triangle bridge gap). Checked here via the same triangle-
    # count comparison, not just "doesn't crash".
    scene = _build_welded_two_colour_scene()
    pairs = dm.tessellate_scene(scene, subdivisions=1)
    correct_total = sum(len(t) for t, _, _ in pairs)
    all_objs = [o for o in scene.all_objects() if o.type not in ('null', 'text')]
    old_way_total = sum(len(dm.tessellate_object(dm._obj_no_children(o))) for o in all_objs)
    assert correct_total > old_way_total, \
        "expected tessellate_scene's weld bridge to add triangles beyond the naive per-object sum"
    # And the actual export must succeed and produce real output.
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        path = f.name
    try:
        r = dm.export_png_native(scene, path, size=200)
        assert 'Exported' in r
        assert os.path.getsize(path) > 0
    finally:
        os.unlink(path)


def test_png_native_shading_produces_a_real_brightness_range():
    # Real bug found and fixed, unrelated to any of the
    # three flagged follow-ups -- caught only because the user compared
    # a real render against a known-good reference image. The
    # tessellated-triangle shading pass negated its own lighting term
    # (_shade(rgb, -rnz2) instead of _shade(rgb, rnz2)) while every
    # OTHER use of _shade in this file (the sphere pass, e.g.) already
    # used the positive-for-lit convention correctly -- confirmed via
    # direct instrumentation that rnz2 itself was consistently positive
    # across every visible triangle in a real multi-faced scene (a
    # cube's various faces), meaning the negated value was always <= 0
    # and every triangle clamped to the same minimum brightness
    # (ambient with zero diffuse contribution), regardless of actual
    # face orientation -- flat, uniform shading on every render,
    # regardless of object or camera angle, not something that shows
    # up as a crash or a wrong colour value, only as "looks washed
    # out". A box viewed at an angle has faces at genuinely different
    # orientations relative to camera+light, so a real render's pixel
    # colours must span a real range of brightness, not cluster at one
    # value.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cube', 'id': 'b', 'width': '4', 'height': '4', 'depth': '4'})
    dm.op_color(scene, {'target': 'b', 'fill': '#c1a377'})
    dm.op_turn(scene, {'left': '30'})
    dm.op_tilt(scene, {'toward': '20'})
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        path = f.name
    try:
        dm.export_png_native(scene, path, size=200)
        from PIL import Image
        im = Image.open(path).convert('RGBA')
        w, h = im.size
        # Sample only actually-rendered pixels (alpha > 0) -- naively
        # converting to RGB first drops alpha, turning a transparent
        # background into opaque black, which falsely inflated the
        # apparent brightness spread and let this exact test pass even
        # with the bug reintroduced the first time it was written,
        # caught by checking what those "black" pixels really were
        # rather than trusting the first version of this test.
        samples = set()
        for y in range(0, h, 2):
            for x in range(0, w, 2):
                c = im.getpixel((x, y))
                if c[3] > 0:
                    samples.add(c[:3])
        assert len(samples) > 1, "expected more than one distinct shaded colour on a multi-faced box"
        brightness = [sum(c) for c in samples]
        spread = max(brightness) - min(brightness)
        assert spread > 60, f"shading brightness range too narrow ({spread}) -- looks like flat/uniform shading"
    finally:
        os.unlink(path)


def test_world_radius_accounts_for_custom_bend_profile():
    # Real bug found and fixed, discovered while rebuilding
    # box3 as a properly-folded box: world_radius()'s prism branch only
    # ever looked at 'radius' (and radius_profile for taper) -- a custom
    # bend profile leaves 'radius' at its unrelated default (0.5), so a
    # bent object's computed radius bore no relation to its real size.
    # Confirmed directly: a folded box roughly 27 units across reported
    # a world_radius of ~4.4 (matching a plain default-radius prism of
    # the same length), used directly by _camera_dist for framing --
    # every PNG-native/SVG render of a bend-based object was liable to
    # be badly mis-framed as a result, not just this one box.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box', 'length': '8.7', 'segments': '2'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '0'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90', 'close': 'true'})
    obj = scene.find_object('box')
    r = scene.world_radius(obj)
    # A plain radius=0.5 prism of the same length would report roughly
    # sqrt((8.7/2)**2 + 0.5**2) =~ 4.4 -- the profile's real corners
    # reach much further than that from the local origin (up to
    # roughly 26.7*sqrt(2) =~ 29 in this un-recentred profile), so the
    # real, measured radius must be well above the stale-default value.
    assert r > 15, f"world_radius={r} still looks like it's using the stale default 'radius' param, not the real bend profile extent"


# ─── 0.8.6: DM must refuse to create geometry that cannot physically exist ───
# "zero thickness walls can not exist in 3d space! dm should not allow zero
# thickness anythings!! as per the philosophy: Digital clay, not CAD."

def _expect_degenerate(fn, what):
    try:
        fn()
    except dm.DegenerateGeometryError:
        return
    except Exception as e:
        raise AssertionError(
            f"{what}: expected DegenerateGeometryError, got "
            f"{type(e).__name__}: {e}")
    raise AssertionError(f"{what}: was ALLOWED, but must be refused")


def test_zero_extent_refused_on_every_primitive_that_has_one():
    # Each of these previously produced a real SceneObject that
    # tessellated, rendered, exported and measured as if it were a solid.
    cases = [
        ('cube',     {'width': '0', 'height': '2', 'depth': '2'}),
        ('cube',     {'width': '2', 'height': '0', 'depth': '2'}),
        ('cube',     {'width': '2', 'height': '2', 'depth': '0'}),
        ('sphere',   {'radius': '0'}),
        ('cylinder', {'radius': '1', 'height': '0'}),
        ('cylinder', {'radius': '0', 'height': '2'}),
        ('prism',    {'length': '0'}),
        ('prism',    {'radius': '0'}),
        ('plane',    {'width': '0', 'depth': '10'}),
        ('text',     {'content': 'hi', 'size': '0'}),
        ('text',     {'content': 'hi', 'size': '5', 'depth': '0'}),
        ('torus',    {'outer_radius': '2', 'inner_radius': '0'}),
        ('cone',     {'base_radius': '0', 'height': '2'}),
        ('cone',     {'base_radius': '1', 'height': '0'}),
        ('capsule',  {'radius': '0', 'height': '2'}),
    ]
    for obj_type, params in cases:
        kwargs = dict(params); kwargs.update({'type': obj_type, 'id': 'x'})
        _expect_degenerate(
            lambda k=kwargs: dm.op_add(dm.Scene.new(), dict(k)),
            f"add type={obj_type} {params}")


def test_negative_extent_refused():
    # Previously silently absorbed: width=-2 built a normal 2-unit cube,
    # so a typed minus sign produced geometry that looked correct.
    _expect_degenerate(
        lambda: dm.op_add(dm.Scene.new(), {'type': 'cube', 'id': 'x',
                                           'width': '-2', 'height': '2',
                                           'depth': '2'}),
        "add type=cube width=-2")
    _expect_degenerate(
        lambda: dm.op_add(dm.Scene.new(), {'type': 'sphere', 'id': 'x',
                                           'radius': '-1'}),
        "add type=sphere radius=-1")


def test_cone_point_is_not_treated_as_degenerate():
    # Guards against over-blocking. top_radius=0 is a cone's POINT -- the
    # solid still encloses a volume. It is also the shipped default, so
    # blocking it would break every plain 'add type=cone'.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cone', 'id': 'spike', 'base_radius': '1',
                       'top_radius': '0', 'height': '2'})
    obj = scene.find_object('spike')
    assert obj is not None, "cone with a point was refused but must be allowed"
    tris = dm.tessellate_object(obj)
    vs = [v for t in tris for v in t[:3]]
    for axis, name in ((0, 'x'), (1, 'y'), (2, 'z')):
        extent = max(v[axis] for v in vs) - min(v[axis] for v in vs)
        assert extent > 0.1, f"cone collapsed on {name}: extent {extent}"
    # ...but a cone cannot have a NEGATIVE top radius.
    _expect_degenerate(
        lambda: dm.op_add(dm.Scene.new(), {'type': 'cone', 'id': 'x',
                                           'base_radius': '1',
                                           'top_radius': '-1',
                                           'height': '2'}),
        "add type=cone top_radius=-1")


def test_param_cannot_collapse_an_existing_object():
    # The back door: create legally, then flatten it afterwards.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'sphere', 'id': 'ball', 'radius': '1'})
    _expect_degenerate(
        lambda: dm.op_param(scene, {'target': 'ball', 'radius': '0'}),
        "param target=ball radius=0")
    assert scene.find_object('ball').get_param('radius') == 1.0, (
        "refused param still mutated the object -- validation must happen "
        "BEFORE any set_param, or a rejected op leaves a half-applied change")


def test_scale_cannot_flatten_or_invert_an_object():
    # Three separate routes into transform.scale, plus deform's stretch.
    for kwargs, what in (
        ({'target': 'b', 'y': '0'},            "scale y=0"),
        ({'target': 'b', 'uniform': '0'},      "scale uniform=0"),
        ({'target': 'b', 'by': '1,0,1'},       "scale by=1,0,1"),
        ({'target': 'b', 'x': '-1'},           "scale x=-1"),
        ({'target': 'b', 'uniform': '-1'},     "scale uniform=-1"),
    ):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'cube', 'id': 'b', 'width': '2',
                           'height': '2', 'depth': '2'})
        _expect_degenerate(lambda s=scene, k=kwargs: dm.op_scale(s, dict(k)), what)
        sc = scene.find_object('b').transform.scale
        assert (sc.x, sc.y, sc.z) == (1.0, 1.0, 1.0), (
            f"{what} was refused but still mutated scale to "
            f"({sc.x}, {sc.y}, {sc.z})")

    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cube', 'id': 'b', 'width': '2',
                       'height': '2', 'depth': '2'})
    _expect_degenerate(
        lambda: dm.op_deform(scene, {'target': 'b', 'axis': 'y', 'scale': '0'}),
        "deform axis=y scale=0")


def test_legitimate_thin_and_large_geometry_still_allowed():
    # The rule is "must exist", not "must be chunky". Thin is fine.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cube', 'id': 'foil', 'width': '0.001',
                       'height': '20', 'depth': '20'})
    assert scene.find_object('foil') is not None
    dm.op_scale(scene, {'target': 'foil', 'y': '0.001'})
    assert scene.find_object('foil').transform.scale.y == 0.001
    dm.op_deform(scene, {'target': 'foil', 'axis': 'x', 'scale': '3'})
    assert scene.find_object('foil').transform.scale.x == 3.0


def test_hollow_open_end_seals_the_OTHER_end_exactly():
    # Real bug, found by measurement while fixing something else entirely.
    # 'open=top' overshot the cavity by a fixed symmetric amount then
    # nudged its centre only partway toward the requested end -- the end
    # that was supposed to stay SEALED still breached, just by a smaller
    # margin than the open end. Confirmed on cylinder/capsule/cone/prism.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cylinder', 'id': 'mug', 'radius': '2', 'height': '6'})
    wall = 0.5
    dm.op_hollow(scene, {'target': 'mug', 'wall': str(wall)})
    sealed_ref = dm.tessellate_object(scene.find_object('mug_cavity'))
    sealed_ymin = min(v[1] for t in sealed_ref for v in t)

    scene2 = dm.Scene.new()
    dm.op_add(scene2, {'type': 'cylinder', 'id': 'mug', 'radius': '2', 'height': '6'})
    dm.op_hollow(scene2, {'target': 'mug', 'wall': str(wall), 'open': 'top'})
    cav = dm.tessellate_object(scene2.find_object('mug_cavity'))
    ymin = min(v[1] for t in cav for v in t)
    ymax = max(v[1] for t in cav for v in t)
    body_ymax, body_ymin = 3.0, -3.0  # cylinder height=6, centred

    # Bottom must be genuinely SEALED: inset by exactly `wall`, matching
    # the fully-enclosed case's own bottom exactly -- not merely "closer
    # to sealed than the top is".
    assert abs(ymin - sealed_ymin) < 1e-6, (
        f"open=top: bottom moved to {ymin}, expected exactly the sealed "
        f"value {sealed_ymin} (bottom must stay sealed when only the top "
        f"is opened)")
    assert ymin > body_ymin, f"open=top: bottom breached the shell (ymin={ymin})"
    # Top must genuinely BREACH the shell's own top face.
    assert ymax > body_ymax, f"open=top: top did not breach the shell (ymax={ymax})"


def test_hollow_bend_profile_cavity_is_genuinely_inset():
    # OWED FROM 0.8.5 -- that fix shipped without a regression test.
    # 'hollow' predates 'bend': cavity creation only knew how to shrink the
    # scalar 'radius' param, which a bend-profile prism never sets. The
    # cavity came out as a degenerate sliver near the origin at the stale
    # default radius, with its own 'profile' param left empty.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4',
                       'radius': '0.5', 'length': '8.7', 'segments': '4'})
    for _ in range(3):
        dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90',
                        'close': 'true'})
    wall = 0.4
    dm.op_hollow(scene, {'target': 'box', 'wall': str(wall)})

    cavity = scene.find_object('box_cavity')
    assert cavity is not None, "hollow did not create the cavity object"
    assert cavity.get_param('profile', ''), (
        "cavity 'profile' param is empty -- this is the exact 0.8.5 bug: "
        "the bend profile was never copied, so the cavity fell back to the "
        "stale default scalar radius")

    def extents(obj):
        vs = [v for t in dm.tessellate_object(obj) for v in t[:3]]
        return [(min(v[a] for v in vs), max(v[a] for v in vs)) for a in (0, 1, 2)]

    outer = extents(scene.find_object('box'))
    inner = extents(cavity)
    for axis, name in enumerate('xyz'):
        (olo, ohi), (ilo, ihi) = outer[axis], inner[axis]
        span = ohi - olo
        assert span > 1.0, f"outer box collapsed on {name}: span {span}"
        # The cavity must sit INSIDE the shell by exactly one wall thickness,
        # not be a sliver parked near the local origin.
        assert abs((ilo - olo) - wall) < 0.05, (
            f"cavity {name} min is {ilo:.3f}, outer {olo:.3f} -- inset "
            f"{ilo - olo:.3f}, expected {wall}")
        assert abs((ohi - ihi) - wall) < 0.05, (
            f"cavity {name} max is {ihi:.3f}, outer {ohi:.3f} -- inset "
            f"{ohi - ihi:.3f}, expected {wall}")


# -- 0.8.6: thickened closed bend profiles ("cardboard, not hollowed plates") -

def _make_box_shell(wall='0.4'):
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4', 'radius': '0.5',
                       'length': '8.7', 'segments': '4'})
    for _ in range(3):
        dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90',
                        'close': 'true', 'wall': wall})
    return scene


def test_closed_bend_profile_without_wall_is_refused():
    # The actual box3 bug: a closed profile with no wall= at all is a
    # genuine zero-thickness sheet, however solid its bounding box looks.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4', 'radius': '0.5',
                       'length': '8.7', 'segments': '4'})
    for _ in range(3):
        dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90', 'close': 'true'})
    obj = scene.find_object('box')
    # No wall= given -> must NOT be routed to the thickened builder, and
    # must fall back to the ordinary (zero-thickness, single-rail) path
    # rather than silently doing nothing or crashing.
    assert not dm._is_thickened_closed_prism(obj.params)
    tris = dm.tessellate_object(obj)  # must not raise -- old behaviour intact
    assert len(tris) > 0


def test_thickened_closed_profile_is_watertight_with_zero_settings():
    # The corrected design: the wall loop is watertight and printable by
    # construction, with nothing to configure -- no open= to get wrong.
    # (An earlier version of this feature mistakenly borrowed prism's
    # own open=start/end/both vocabulary for this cap; measured directly
    # that neither setting ever filled the interior -- the cap is only
    # ever the material's own wall-width rim, never a floor -- so that
    # vocabulary was removed rather than shipped half-right.)
    scene = _make_box_shell(wall='0.4')
    tris = dm.tessellate_object(scene.find_object('box'))
    assert len(tris) > 0, "no geometry produced at all -- a watertight check on an empty mesh passes vacuously"
    gaps = dm._boundary_loops(tris)
    assert gaps == [], f"wall loop must be watertight with no settings, found {len(gaps)} gap(s)"
    # Watertight alone isn't enough to prove this: a plain closed profile
    # with no open= is ALSO watertight as a solid, fully-filled brick (no
    # hollow interior at all) -- found this directly while proving this
    # very test with a genuine revert (routing away from the thickened
    # builder still passed here, because the fallback happened to be a
    # solid, not because thickness was preserved). Must also confirm an
    # actual hollow shell: distinct inner and outer rail positions.
    xs = sorted(set(round(v[0], 3) for t in tris for v in t))
    assert len(xs) == 4, f"expected 4 distinct rail planes (genuinely hollow), got {xs}"

    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        dm.export_stl(scene, path)  # must not raise
    finally:
        os.unlink(path)


def test_thickened_closed_profile_wall_is_exact():
    scene = _make_box_shell(wall='0.4')
    tris = dm.tessellate_object(scene.find_object('box'))
    xs = sorted(set(round(v[0], 3) for t in tris for v in t))
    # Four distinct X planes: outer-left, inner-left, inner-right, outer-right,
    # each pair exactly `wall` apart.
    assert len(xs) == 4, f"expected 4 distinct X rail planes, got {xs}"
    assert abs((xs[1] - xs[0]) - 0.4) < 1e-6, f"left wall thickness off: {xs[1]-xs[0]}"
    assert abs((xs[3] - xs[2]) - 0.4) < 1e-6, f"right wall thickness off: {xs[3]-xs[2]}"


def test_thickened_closed_profile_supports_twist_and_curve():
    # Extended after the fact: _surface_point_xz/_prism_ring's custom-
    # profile ring logic was extracted into standalone _swept_point/
    # _swept_ring (verified as a PURE extraction -- identical triangle
    # count and a byte-identical position checksum on the existing
    # Mobius sample before and after, and the full suite green with no
    # behaviour change to the single-rail branch that still owns them
    # for every other shape). That let the thickened closed-profile
    # branch reuse the exact same sweep math for both of its rails
    # instead of needing its own twist/curve trig -- so a genuinely
    # solid twisted or curved shell is now buildable, not a bug fix.
    def build(extra):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4', 'radius': '0.5',
                           'length': '8.7', 'segments': '8'})
        for _ in range(3):
            dm.op_bend(scene, {'target': 'box', 'length': '4', 'angle': '90'})
        dm.op_bend(scene, {'target': 'box', 'length': '4', 'angle': '90',
                            'close': 'true', 'wall': '0.4'})
        if extra:
            dm.op_param(scene, dict({'target': 'box'}, **extra))
        return dm.tessellate_object(scene.find_object('box'))

    flat_tris = build(None)
    flat_yext = max(v[1] for t in flat_tris for v in t) - min(v[1] for t in flat_tris for v in t)

    for extra in ({'twist': '90'}, {'curve': '180'}):
        tris = build(extra)
        assert len(tris) > 0, f"{extra}: no geometry produced"
        bad = dm._non_manifold_edges(tris)
        assert bad == [], f"{extra}: {len(bad)} non-manifold edge(s)"
        gaps = dm._boundary_loops(tris)
        assert gaps == [], f"{extra}: expected a watertight shell, found {len(gaps)} gap(s)"
        # Prove the sweep was actually APPLIED, not silently ignored (a
        # flat fallback that ignores twist/curve entirely is ALSO
        # watertight -- found this exact gap in a first version of this
        # test, caught only by a genuine revert: forcing the dispatch to
        # skip the new sweep code still passed every check above).
        if 'curve' in extra:
            yext = max(v[1] for t in tris for v in t) - min(v[1] for t in tris for v in t)
            assert abs(yext - flat_yext) > 0.5, (
                f"curve=180 should measurably change the shell's Y-extent "
                f"vs a straight build, got {yext:.2f} vs flat {flat_yext:.2f} "
                f"-- looks like curve was ignored")
        else:
            xs = sorted(round(v[0], 3) for t in tris for v in t)
            flat_xs = sorted(round(v[0], 3) for t in flat_tris for v in t)
            assert xs != flat_xs, "twist=90 produced identical X positions to the untwisted build"


def test_flap_combined_with_twist_or_curve_still_refused():
    # A twisted/curved BOTTOM FLAP is genuinely unexplored (there's no
    # settled meaning for "fold inward" once the spine itself curves) --
    # this narrower combination stays refused even though plain
    # twist/curve (no flap) now works.
    for extra in ({'twist': '30'}, {'curve': '90'}):
        scene = dm.Scene.new()
        dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4', 'radius': '0.5',
                           'length': '8.7', 'segments': '4'})
        dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '0', 'flap': 'true'})
        for _ in range(2):
            dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
        dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90',
                            'close': 'true', 'wall': '0.4'})
        dm.op_param(scene, dict({'target': 'box'}, **extra))
        try:
            dm.tessellate_object(scene.find_object('box'))
        except ValueError as e:
            assert 'flap' in str(e).lower()
        else:
            raise AssertionError(f"expected a clear refusal for flap+{extra}, got none")


def test_bend_wall_rejects_zero_and_negative():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box'})
    for bad in ('0', '-1'):
        try:
            dm.op_bend(scene, {'target': 'box', 'length': '2', 'angle': '0', 'wall': bad})
        except dm.DegenerateGeometryError:
            continue
        else:
            raise AssertionError(f"bend wall={bad} was allowed")


# -- folding bottom flaps: one continuous mesh, not separate hinged objects --

def _make_flapped_box(wall='0.4'):
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'box', 'sides': '4', 'radius': '0.5',
                       'length': '8.7', 'segments': '4'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '0', 'flap': 'true'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90', 'flap': 'true'})
    dm.op_bend(scene, {'target': 'box', 'length': '26.7', 'angle': '90',
                        'close': 'true', 'wall': wall})
    return scene


def test_folded_flaps_produce_one_watertight_component():
    # The actual requirement: the bottom is hinged flaps that
    # are the SAME continuous mesh as their walls, not a separate object
    # (unlike the shipped box3.dms's disconnected bottom_panel, which was
    # never attached to anything at all -- found by reading the actual
    # file, not assumed).
    scene = _make_flapped_box()
    tris = dm.tessellate_object(scene.find_object('box'))
    assert len(tris) > 0
    bad = dm._non_manifold_edges(tris)
    assert bad == [], f"found {len(bad)} non-manifold edge(s) -- overlapping/duplicate geometry"
    gaps = dm._boundary_loops(tris)  # raises if genuinely non-simple; must not raise here
    assert gaps == [], f"two opposite flaps should close the floor exactly, found {len(gaps)} gap(s)"
    with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as f:
        path = f.name
    try:
        dm.export_stl(scene, path)  # must not raise
    finally:
        os.unlink(path)


def test_folded_flaps_reach_centroid_not_offset_by_half():
    # Real bug found by measurement: a shared reach distance applied to
    # both the already-offset inner rail point and outer rail point
    # overshot/undershot the centroid by half the wall thickness, so two
    # opposite flaps' far edges landed NEAR each other but didn't
    # actually coincide -- 8 leftover boundary edges instead of 0.
    scene = _make_flapped_box()
    tris = dm.tessellate_object(scene.find_object('box'))
    xs = [v[0] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    # The flap tips should reach exactly to the footprint's own centre
    # line (z=13.35 for this box), not z=13.15 or z=13.55 (centre +/-
    # half=0.2, the exact signature of the half-offset bug).
    assert any(abs(z - 13.35) < 1e-6 for z in zs), \
        "no vertex reaches the exact centre line z=13.35 -- flaps are still offset by half"


def test_boundary_loops_fails_loud_on_branching_gap():
    # A single vertex used as the start of two DIFFERENT boundary edges
    # (a non-simple, branching gap) previously made the naive dict-based
    # walker silently drop one of them -- check_orientability reported
    # real nonzero boundary edges on a mesh this function claimed was
    # fully closed. Must now refuse to guess rather than under-report.
    branching_tris = [
        ((0, 0, 0), (1, 0, 0), (0, 1, 0)),   # boundary edges: all three
        ((0, 0, 0), (1, 0, 0), (2, 0, 0)),   # (0,0,0)-(1,0,0) shared by
                                              # both triangles in a way
                                              # that leaves (0,0,0) as the
                                              # start of two other,
                                              # different open edges
    ]
    try:
        dm._boundary_loops(branching_tris)
    except ValueError as e:
        assert 'boundary' in str(e).lower() or 'branch' in str(e).lower()
    else:
        raise AssertionError(
            "expected _boundary_loops to refuse a branching boundary "
            "structure rather than silently return a (possibly wrong) "
            "loop count")


def test_non_manifold_edges_detected_independently_of_boundary_loops():
    # Real gap found by measurement: _boundary_loops only ever looks at
    # count==1 edges and silently ignores count>2 (non-manifold) ones --
    # a mesh can report zero open gaps while still having a genuine
    # self-overlap defect. This is why the STL guard needs both checks.
    a, b, c = (0,0,0), (1,0,0), (0,1,0)
    d = (0,0,1)
    # Three triangles all sharing edge (a,b) -- a genuine non-manifold edge.
    tris = [(a,b,c), (a,b,d), (a,b,(1,1,0))]
    bad = dm._non_manifold_edges(tris)
    assert len(bad) == 1, f"expected exactly 1 non-manifold edge, found {len(bad)}"


def test_shipped_box3_sample_is_watertight_and_exports():
    # REWRITTEN along with box3.dms itself -- a real
    # architecture change, not a tweak, so the test changes with it
    # rather than being bent to keep passing. box3 is no longer one
    # fused 'box_body' prism (which passed a single-mesh watertightness
    # check but could never be un-folded again -- the explicit test: "take that model, export it to Blender, literally unbuild
    # it back to a net" -- a fused mesh fails that by construction, no
    # matter how clean its geometry is). It's now a genuine hinge chain:
    # 4 separate wall panels, each with its own bottom/top flap panel
    # hinged to it via a null, a glue flap hinged past wall3, closing
    # into a real net that folds up the same way real cardboard does.
    # A single-mesh watertight check doesn't apply across separate
    # objects any more (by design -- that separateness IS the
    # reversibility), so this checks what actually matters instead:
    # real wall thickness, a genuinely sealed (not just visually
    # placed) bottom, a genuinely open (not flat) top matching
    # box3_legacy, and real separateness in the export.
    scene = load_sample('box3')
    walls = [scene.find_object(f'wall{k}') for k in range(4)]
    assert all(w is not None for w in walls), "box3's 4 wall panels must exist (wall0..wall3)"
    assert all(w.get_param('depth', 0.0) > 0 for w in walls), \
        "box3's walls must have real thickness, not a zero-thickness placeholder"

    # Bottom must be genuinely SEALED: each bottom flap, once folded,
    # should sit in a thin band right at the rim height (not still
    # hanging at its unfolded position) -- checked on actual tessellated
    # world-space geometry, not the authored rotation value, so a wrong
    # hinge axis or sign would be caught here rather than assumed correct.
    for k in range(4):
        bflap = scene.find_object(f'bflap{k}')
        assert bflap is not None, f"bottom flap bflap{k} must exist"
        wm = scene._world_matrix(bflap)
        tris = dm.tessellate_object(bflap, world_matrix=wm)
        ys = [v[1] for tri in tris for v in tri]
        assert max(ys) - min(ys) < 1.0, \
            f"bflap{k} must be folded flat (thin Y-band at the rim), not still standing"

    # Top must be genuinely OPEN, matching box3_legacy's splayed-flap
    # look -- an open flap's Y-extent should span its full folded length
    # at an angle, not collapse to a thin flat band the way a closed
    # flap does.
    for k in range(4):
        tflap = scene.find_object(f'tflap{k}')
        assert tflap is not None, f"top flap tflap{k} must exist"
        wm = scene._world_matrix(tflap)
        tris = dm.tessellate_object(tflap, world_matrix=wm)
        ys = [v[1] for tri in tris for v in tri]
        # Threshold is 2.0, not the flap's own ~6.7 length: tflap0 (the
        # front flap, measured at 70 degrees from vertical -- the
        # shallowest of the 4, closest to standing straight up) only
        # spans ~2.67 in Y. A genuinely closed/flat flap is ~0.4 (wall
        # thickness) regardless of angle, so 2.0 still safely separates
        # "open at some real angle" from "folded flat shut" for all 4,
        # including the shallowest one -- caught by this exact case
        # when the angles were corrected from eyeballed guesses to the
        # ones actually measured off box3_legacy's geometry.
        assert max(ys) - min(ys) > 2.0, \
            f"tflap{k} must be open/angled (matching box3_legacy), not folded flat shut"

    assert scene.find_object('glue_flap') is not None
    assert scene.find_object('tape_bottom') is not None
    # No top tape -- the top is deliberately open, unlike the sealed,
    # taped bottom (a packing/moving box -- the
    # underside is structurally taped shut, the top is left open).
    assert scene.find_object('tape_top') is None

    # No disconnected bottom_panel-style object should exist any more.
    assert scene.find_object('bottom_panel') is None
    assert scene.find_object('box_body') is None, \
        "box3 no longer has one fused box_body prism -- it's a real hinge chain now"

    # Whole-scene STL export deliberately NOT checked here any more.
    # export_stl's watertightness check is built for ONE fused printable
    # solid; box3 is now an assembly of separate touching solids (each
    # panel is its own small closed box), and two independently-closed
    # solids that merely touch along a shared boundary are not a single
    # valid 2-manifold surface together -- each contributes its own 2
    # uses of that boundary edge, so the merged scene legitimately shows
    # 4 uses, not 2. That's not a defect in the geometry, it's what
    # "separate solids sitting next to each other" actually looks like;
    # expecting the merged assembly to satisfy a single-solid check
    # would mean going back to a fused mesh, exactly what this rebuild
    # was for NOT doing. Checked instead: each individual panel is
    # itself a real, valid, exportable solid on its own.
    for oid in ('wall0', 'wall1', 'wall2', 'wall3', 'glue_flap',
                'bflap0', 'bflap1', 'bflap2', 'bflap3',
                'tflap0', 'tflap1', 'tflap2', 'tflap3'):
        obj = scene.find_object(oid)
        wm = scene._world_matrix(obj)
        # _obj_no_children: tessellate_object recurses into children by
        # design (that's what makes the hinge chain work at all for
        # rendering/export), so checking "is this one panel a valid
        # solid" needs the no-children view -- otherwise "wall0" pulls
        # in its entire downstream chain (every other wall, every flap)
        # and this assertion is checking almost the whole scene, not
        # one panel. Caught by running it and getting a wrong-looking
        # failure, not by assuming tessellate_object was shallow.
        tris = dm.tessellate_object(dm._obj_no_children(obj), wm)
        assert dm._non_manifold_edges(tris) == [], f"{oid} must be a valid solid on its own"

    # The actual reversibility property under test: OBJ export must
    # keep every panel as its own separate object (real 'o' entries per
    # panel), not fused into one mesh -- this is what makes "select the
    # glue flap in Blender and rotate it back" possible at all.
    with tempfile.NamedTemporaryFile(suffix='.obj', delete=False) as f:
        obj_path = f.name
    try:
        dm.export_obj(scene, obj_path)
        with open(obj_path) as fh:
            obj_names = {line.split()[1] for line in fh if line.startswith('o ')}
        for expected in ('wall0', 'wall1', 'wall2', 'wall3', 'glue_flap',
                          'bflap0', 'bflap1', 'bflap2', 'bflap3',
                          'tflap0', 'tflap1', 'tflap2', 'tflap3'):
            assert expected in obj_names, \
                f"'{expected}' must be its own separate object in the OBJ export"
    finally:
        os.unlink(obj_path)


# -- 0.9.2: shape-narrative feedback -------------------------------------------

def test_feedback_describes_side_count_and_twist_facet_cycling():
    # The actual gap this was built for: --feedback previously described
    # ONLY extrinsic stats (position, size, colour) -- a user could not
    # learn side count, twist, or curve-closure from it at all, only by
    # manually parsing raw op history. Real example that exposed this: a
    # user-supplied file named "mobius-5sided-singlesided.dms" (sides=5,
    # twist=72, curve=360, merged) -- checked with the orientability tool
    # directly and confirmed orientable (a solid polygon cross-section's
    # boundary is always orientable; only a true zero-area profile can be
    # otherwise) -- the file's own name was wrong, and old --feedback gave
    # no way to notice that OR even learn it had 5 sides and was twisted.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'strip', 'sides': '5', 'radius': '0.5',
                       'length': '9.42', 'segments': '64'})
    dm.op_param(scene, {'target': 'strip', 'twist': '72', 'curve': '360'})
    out = dm.generate_feedback(scene, tty=False)
    assert '5-sided' in out or '5 flat facets' in out, \
        "side count must be stated in plain terms, not left to raw op history"
    assert 'closed loop' in out or 'joins back into itself' in out, \
        "a full curve=360 must be described as closing into a loop"
    assert '72°' in out, "twist rate must be stated"
    # The facet-cycling fact: twist=72 on a 5-sided closed loop means
    # step=1 (72/72=1), gcd(1,5)=1, so it takes all 5 laps for one facet
    # to return to itself -- a real, checkable, non-obvious consequence
    # of the twist/side-count relationship, not a vague "it twists" line.
    assert '5 laps' in out, \
        "the twist/side-count relationship (facet cycling) must be worked out, not just twist angle restated"
    # Must NOT report orientability as a labelled property/verdict --
    # explicit instruction: that's not what a hand feels, and it isn't
    # this function's job to adjudicate.
    assert 'orientable' not in out.lower(), \
        "feedback must not report an orientability verdict as a property"


def test_feedback_describes_open_arc_and_straight_spine():
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'prism', 'id': 'straight', 'sides': '4',
                       'radius': '0.5', 'length': '6'})
    dm.op_add(scene, {'type': 'prism', 'id': 'arc', 'sides': '4',
                       'radius': '0.4', 'length': '4'})
    dm.op_param(scene, {'target': 'arc', 'curve': '90'})
    out = dm.generate_feedback(scene, tty=False)
    assert 'straight' in out and '6.00 units long' in out
    assert 'open arc' in out and 'not closed into a loop' in out
    assert '90°' in out


def test_feedback_reports_installed_version():
    # Real support issue this fixes: a user ran an old, stale install and
    # --feedback showed a shape that had already been rebuilt and fixed
    # in the current codebase, with nothing in the output to reveal that
    # they weren't looking at the current build at all. dm.__version__
    # is the single source of truth (defined once in constants.py, not
    # duplicated) so this can never silently drift out of sync with the
    # actual installed package.
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cube', 'id': 'c'})
    out = dm.generate_feedback(scene, tty=False)
    assert dm.__version__ in out, \
        "the installed version must appear in --feedback output so a stale install is self-diagnosing"


def test_cli_prints_version_on_every_invocation():
    # Not just --version or --feedback -- ANY launch, per direct
    # instruction: bare invocation, --philosophy, --help-ops, and any
    # real -f/-o run must all print the version as the very first line,
    # so a stale install is visible no matter how DM was actually run.
    import io, contextlib, dwarvenmodeller.cli as cli

    def run(argv):
        old_argv = sys.argv
        sys.argv = ['dwarvenmodeller'] + argv
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                cli.main()
        finally:
            sys.argv = old_argv
        return buf.getvalue()

    for argv in ([], ['--version'], ['--philosophy'], ['--help-ops']):
        out = run(argv)
        assert out.startswith(dm.version_banner()), \
            f"argv={argv}: expected the version line first, got: {out[:80]!r}"

    with tempfile.TemporaryDirectory() as td:
        scene_path = os.path.join(td, 't.dms')
        dm.Scene.new().save(scene_path)
        out = run(['-f', scene_path, '-o', 'add type=cube id=c'])
        assert out.startswith(dm.version_banner()), \
            f"a real op run must also lead with the version line, got: {out[:80]!r}"


def test_version_banner_is_the_single_shared_source():
    # Mantra: modularity is life -- one function, one place, called from
    # both call sites, not two independent f-strings that could drift
    # apart (which is exactly what happened first: the CLI printed
    # "DwarvenModeller v0.9.x" while --feedback's own header printed
    # "Version 0.9.x" for the identical fact). Both must now produce the
    # literal output of dm.version_banner(), not just something that
    # happens to contain the version number.
    banner = dm.version_banner()
    assert banner == f'DwarvenModeller v{dm.__version__}'

    scene = dm.Scene.new()
    dm.op_add(scene, {'type': 'cube', 'id': 'c'})
    feedback_out = dm.generate_feedback(scene, tty=False)
    assert banner in feedback_out, \
        "--feedback's version line must be the exact shared banner, not a separately-formatted string"

    import io, contextlib, dwarvenmodeller.cli as cli
    old_argv = sys.argv
    sys.argv = ['dwarvenmodeller', '--version']
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            cli.main()
    finally:
        sys.argv = old_argv
    assert buf.getvalue().strip() == banner, \
        "--version's output must be exactly the shared banner, not a separately-formatted string"


def test_stale_sample_refreshes_on_version_upgrade_not_forever():
    # Real bug that actually bit the user: a shipped sample (box3.dms,
    # fixed several times) could sit stale in a user's XDG
    # data dir through every reinstall, because the old logic was "never
    # overwrite an existing file, ever" -- no path back to sync at all.
    # Fix: a small marker file records which DM version last wrote the
    # samples; a version mismatch triggers a ONE-TIME refresh (not a
    # blind overwrite on every run, which would silently destroy a
    # user's own in-place edits between upgrades).
    import dwarvenmodeller.cli as cli
    with tempfile.TemporaryDirectory() as td:
        old_xdg = os.environ.get('XDG_DATA_HOME')
        os.environ['XDG_DATA_HOME'] = td
        try:
            samples_dir = pathlib.Path(td) / 'dwarvenmodeller' / 'samples'
            samples_dir.mkdir(parents=True)
            stale_path = samples_dir / 'box3.dms'
            stale_path.write_text('STALE-CONTENT-NOT-A-REAL-SAMPLE')

            # First run: no marker present -> must refresh the stale file.
            cli._install_samples()
            refreshed_content = stale_path.read_text()
            assert 'STALE-CONTENT-NOT-A-REAL-SAMPLE' not in refreshed_content, \
                "stale sample was never refreshed -- the original bug is back"
            marker = samples_dir / '.samples_version'
            assert marker.exists() and marker.read_text().strip() == dm.__version__

            # Second run, same version: must NOT touch a since-edited file
            # again (idempotent -- refresh happens once per upgrade only).
            stale_path.write_text('USER-EDIT-AFTER-FIRST-REFRESH')
            cli._install_samples()
            assert stale_path.read_text() == 'USER-EDIT-AFTER-FIRST-REFRESH', \
                "a second run at the same version must not re-refresh and clobber a user's own edit"
        finally:
            if old_xdg is None:
                os.environ.pop('XDG_DATA_HOME', None)
            else:
                os.environ['XDG_DATA_HOME'] = old_xdg



# -- 0.9.14: ring-sweep primitives share ONE implementation (mantra #1) ---------

def _tess(ptype, **params):
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': ptype, 'id': 'a', **{k: str(v) for k, v in params.items()}})
    obj = scene.all_objects()[0]
    return dm.tessellate_object(dm._obj_no_children(obj), scene._world_matrix(obj))


def test_cylinder_is_exactly_a_frustum_with_equal_radii():
    # A cylinder is not its own kind of thing: it is a cone whose two radii
    # match. Same triangles, same order, same floats.
    cyl  = _tess('cylinder', radius=1.3, height=2.7, segments=7)
    cone = _tess('cone', base_radius=1.3, top_radius=1.3, height=2.7, segments=7)
    assert cyl == cone


def test_ring_sweep_primitives_are_closed_solids():
    # Cylinder and a true frustum (top_radius > 0) are closed. NOT asserted
    # here, because they are known pre-existing defects (identical in 0.9.13
    # before the ring-sweep refactor), tracked as open items rather than
    # enshrined by a test: a cone with top_radius=0 emits a zero-area
    # triangle per segment at the apex, and a capsule's pole ring has radius
    # ~6e-17 (not 0) so its pole vertices are near-coincident but unwelded.
    for ptype, params in (
        ('cylinder', dict(radius=1, height=2, segments=9)),
        ('cone',     dict(base_radius=1, top_radius=0.4, height=2, segments=9)),
    ):
        tris = _tess(ptype, **params)
        assert tris, f"{ptype} produced no triangles"
        assert dm._non_manifold_edges(tris) == [], f"{ptype} must be a closed solid"


def test_ring_stepping_math_is_not_copy_pasted_into_tessellate_object():
    # Guard for the duplication this refactor removed. The one remaining
    # inline ring-stepping site is the torus (it sweeps a ring along a
    # circular path, a different shape of problem); cylinder, cone and
    # capsule must go through _ring / _strip_tris / _frustum_tris / _capsule_tris.
    import inspect
    src = inspect.getsource(dm.tessellate_object)
    assert src.count('2*math.pi*i/segs') <= 1, "ring-stepping math is being duplicated again"


# -- 0.9.14: exports must face OUTWARD in every format --------------------------
# Regression for a real bug. glTF/OBJ/X3D negated Z (a mirror) without reversing
# winding, and DM's tessellators do not share one winding convention, so solids
# came out inside-out in Blender depending on which primitive they were. Shapes
# are deliberately OFF-CENTRE (a Z-centred shape hid the bug). The volume oracle
# below is intentionally independent of the exporter's own _signed_volume.

def _signed_volume(tris):
    total = 0.0
    for a, b, c in tris:
        cx = (b[1]*c[2]-b[2]*c[1], b[2]*c[0]-b[0]*c[2], b[0]*c[1]-b[1]*c[0])
        total += a[0]*cx[0] + a[1]*cx[1] + a[2]*cx[2]
    return total / 6.0


def _offcentre_scene(ptype, **params):
    scene = dm.Scene.new()
    dm.op_add(scene, {'type': ptype, 'id': 'a', **{k: str(v) for k, v in params.items()}})
    dm.op_move(scene, {'target': 'a', 'by': '10,20,30'})
    return scene


def _read_obj_tris(path):
    V = [[float(x) for x in l.split()[1:4]] for l in open(path) if l.startswith('v ')]
    F = [[int(x.split('/')[0]) - 1 for x in l.split()[1:]] for l in open(path) if l.startswith('f ')]
    return [(V[f[0]], V[f[k]], V[f[k+1]]) for f in F for k in range(1, len(f) - 1)]


def _read_gltf(path):
    import json, base64, struct
    g = json.load(open(path))
    buf = base64.b64decode(g['buffers'][0]['uri'].split(',', 1)[1])
    acc = g['accessors'][g['meshes'][0]['primitives'][0]['attributes']['POSITION']]
    off = g['bufferViews'][acc['bufferView']].get('byteOffset', 0)
    P = [struct.unpack_from('<fff', buf, off + 12 * i) for i in range(acc['count'])]
    return [tuple(P[i:i+3]) for i in range(0, len(P), 3)], P, acc


def _read_stl_tris(path):
    import struct
    b = open(path, 'rb').read()
    n = struct.unpack_from('<I', b, 80)[0]
    out = []
    for i in range(n):
        f = struct.unpack_from('<12fH', b, 84 + 50 * i)
        out.append((f[3:6], f[6:9], f[9:12]))
    return out


# Every closed primitive (the dodecahedron and capsule were defective until 0.9.14).
_CLOSED = [('cube', dict(width=2, height=1, depth=3)), ('sphere', {}), ('tetrahedron', {}),
           ('octahedron', {}), ('icosahedron', {}), ('dodecahedron', {}), ('cylinder', {}),
           ('cone', dict(top_radius=0.4)), ('capsule', {}), ('prism', dict(sides=5)), ('torus', {})]


def test_outward_flips_only_what_a_right_handed_file_would_read_as_inside_out():
    dm_wound = _tess('cube', width=2, height=1, depth=3)           # DM convention: negative right-handed volume
    assert _signed_volume(dm_wound) < 0
    flipped = dm.exporters._outward(dm_wound)
    assert abs(_signed_volume(flipped) + _signed_volume(dm_wound)) < 1e-9      # exactly negated
    already_positive = [(a, c, b) for a, b, c in dm_wound]
    assert dm.exporters._outward(already_positive) is already_positive         # left untouched, not copied
    sheet = _tess('plane')                                         # open sheet: orientation is meaningless
    assert dm.exporters._outward(sheet) is sheet


def test_handedness_helper_mirrors_z_and_faces_outward():
    for ptype, params in _CLOSED:
        tris = _tess(ptype, **params)
        out = dm.exporters._dm_to_rh_tris(tris)
        assert _signed_volume(out) > 0, f"{ptype}: converted mesh must face outward"
        zs_in  = sorted(round(v[2], 6) for t in tris for v in t)
        zs_out = sorted(round(-v[2], 6) for t in out for v in t)
        assert zs_in == zs_out, f"{ptype}: Z must be negated (a real mirror)"


def test_every_closed_primitive_exports_outward_in_every_format():
    import tempfile, os
    for ptype, params in _CLOSED:
        scene = _offcentre_scene(ptype, **params)
        with tempfile.TemporaryDirectory() as d:
            obj, gltf, stl = (os.path.join(d, 't.' + e) for e in ('obj', 'gltf', 'stl'))
            dm.export_obj(scene, obj); dm.export_gltf(scene, gltf); dm.export_stl(scene, stl)
            for fmt, tris in (('OBJ', _read_obj_tris(obj)), ('glTF', _read_gltf(gltf)[0]),
                              ('STL', _read_stl_tris(stl))):
                assert _signed_volume(tris) > 0, f"{ptype} exported inside-out to {fmt}"


def test_gltf_declared_bounds_match_the_data():
    import tempfile, os
    scene = _offcentre_scene('cube', width=2, height=1, depth=3)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.gltf'); dm.export_gltf(scene, path)
        _, P, acc = _read_gltf(path)
    for axis in range(3):
        assert abs(min(p[axis] for p in P) - acc['min'][axis]) < 1e-4
        assert abs(max(p[axis] for p in P) - acc['max'][axis]) < 1e-4


def test_x3d_mesh_branch_is_outward_facing():
    import tempfile, os, re
    # Honest limit: this guards against REGRESSION but cannot tell old code from new. Every primitive that
    # takes X3D's IndexedFaceSet path is inside-out at the source, so the old un-swapped mirror was
    # accidentally right for it, and every outward-at-source primitive (cube, sphere, icosahedron) is
    # written as a native X3D Box/Sphere instead. The other formats' tests carry the discriminating power.
    scene = _offcentre_scene('tetrahedron')     # not a native X3D shape, so it takes the IndexedFaceSet path
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.x3d'); dm.export_x3d(scene, path); text = open(path).read()
    pts = [float(t) for t in re.search(r'point="([^"]+)"', text).group(1).split()]
    P = [tuple(pts[i:i+3]) for i in range(0, len(pts), 3)]
    idx = [int(t) for t in re.search(r'coordIndex="([^"]+)"', text).group(1).split()]
    tris = [tuple(P[j] for j in idx[i:i+3]) for i in range(0, len(idx), 4)]
    assert tris and _signed_volume(tris) > 0.0


def test_obj_faces_belong_to_their_own_object():
    # Regression: all 'f' lines used to be written after the last object, so any
    # OBJ reader (Blender included) merged the whole scene into that one object.
    import tempfile, os
    scene = dm.Scene.new()
    for oid, ptype in (('a', 'cube'), ('b', 'cylinder'), ('c', 'tetrahedron')):
        dm.op_add(scene, {'type': ptype, 'id': oid})
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.obj'); dm.export_obj(scene, path); lines = open(path).read().splitlines()
    current, first_v, n_v, faces_of = None, {}, {}, {}
    vcount = 0
    for l in lines:
        if l.startswith('o '): current = l[2:].strip(); first_v[current] = vcount + 1; n_v[current] = 0; faces_of[current] = []
        elif l.startswith('v '): vcount += 1; n_v[current] += 1
        elif l.startswith('f '): faces_of[current].append([int(x.split('/')[0]) for x in l.split()[1:]])
    assert set(faces_of) == {'a', 'b', 'c'} and all(faces_of[k] for k in faces_of)
    for name, faces in faces_of.items():
        lo, hi = first_v[name], first_v[name] + n_v[name] - 1
        assert all(lo <= i <= hi for f in faces for i in f), f"object {name} has faces pointing at another object's vertices"


# -- 0.9.14: shape defects found by measuring (dodecahedron, capsule, cone apex, icosahedron) --
# The edge oracle is independent of the code under test: a closed, consistently
# wound mesh uses every DIRECTED edge exactly once, with its reverse present.

def _edge_defects(tris):
    import collections
    key = lambda v: (round(v[0], 4), round(v[1], 4), round(v[2], 4))
    directed, degenerate = collections.Counter(), 0
    for a, b, c in tris:
        a, b, c = key(a), key(b), key(c)
        if len({a, b, c}) < 3: degenerate += 1; continue
        for e in ((a, b), (b, c), (c, a)): directed[e] += 1
    same_direction = sum(1 for n in directed.values() if n > 1)
    unpaired = sum(1 for e in directed if (e[1], e[0]) not in directed)
    return same_direction, unpaired, degenerate


def test_dodecahedron_is_a_real_closed_regular_dodecahedron():
    # It used to be 24 triangles built from the wrong face directions (holes, volume 0.19).
    import math
    for r in (1.0, 2.5):
        tris = _tess('dodecahedron', radius=r)
        assert len(tris) == 36                                   # 12 pentagons x 3 triangles
        assert _edge_defects(tris) == (0, 0, 0)
        edge = 4 * r / (math.sqrt(3) * (1 + math.sqrt(5)))
        analytic = (15 + 7 * math.sqrt(5)) / 4 * edge ** 3
        assert abs(_signed_volume(tris) + analytic) < 1e-6 * analytic      # negative: DM's left-handed 'outward'


def test_capsule_spans_shaft_plus_two_radii_and_is_a_closed_solid():
    # The bottom hemisphere used to fold UP into the barrel (y range [-1, 2] instead of [-2, 2]).
    import math
    r, h = 1.0, 2.0
    tris = _tess('capsule', radius=r, height=h, segments=64)
    ys = [v[1] for t in tris for v in t]
    assert abs(min(ys) + (h / 2 + r)) < 1e-9 and abs(max(ys) - (h / 2 + r)) < 1e-9
    assert _edge_defects(tris) == (0, 0, 0)                       # closed, one winding, no pole slivers
    analytic = math.pi * r * r * h + 4 / 3 * math.pi * r ** 3
    assert abs(abs(_signed_volume(tris)) - analytic) < 0.01 * analytic


def test_cone_apex_has_no_zero_area_slivers():
    for top in (0.0, 0.4):
        tris = _tess('cone', base_radius=1, top_radius=top, height=2, segments=9)
        assert _edge_defects(tris) == (0, 0, 0), f"cone top_radius={top}"


def test_quad_split_drops_a_collapsed_side():
    a, b, c = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0)
    assert len(dm.primitives._quad_tris(a, b, c, c)) == 1        # collapsed to a point: one triangle, not a sliver
    assert len(dm.primitives._quad_tris(a, b, (1.0, 1.0, 0.0), (0.0, 1.0, 0.0))) == 2


def test_icosahedron_is_not_exported_as_a_sphere_and_subdivisions_is_honoured():
    import tempfile, os, re
    for extra, expect in (({'subdivisions': 0}, 20), ({}, 320), ({'subdivisions': 1}, 80)):
        scene = _offcentre_scene('icosahedron', **extra)
        with tempfile.TemporaryDirectory() as d:
            obj, x3d, pov = (os.path.join(d, 't.' + e) for e in ('obj', 'x3d', 'pov'))
            dm.export_obj(scene, obj); dm.export_x3d(scene, x3d); dm.export_povray(scene, pov)
            faces = sum(1 for l in open(obj) if l.startswith('f '))
            x, pv = open(x3d).read(), open(pov).read()
        assert faces == expect, f"{extra}: {faces} faces, expected {expect}"
        assert 'IndexedFaceSet' in x and '<Sphere' not in x
        assert 'mesh2' in pv and re.search(r'^\s*sphere \{', pv, re.M) is None
    sph = _offcentre_scene('sphere', subdivisions=1)               # the setting must reach exports for a real sphere too
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.obj'); dm.export_obj(sph, path)
        assert sum(1 for l in open(path) if l.startswith('f ')) == 80


def test_x3d_mesh_branch_is_outward_facing_for_an_outward_source_shape():
    # Now discriminating: the icosahedron is outward at the source and used to be written as a native Sphere.
    import tempfile, os, re
    scene = _offcentre_scene('icosahedron', subdivisions=0)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.x3d'); dm.export_x3d(scene, path); text = open(path).read()
    pts = [float(t) for t in re.search(r'point="([^"]+)"', text).group(1).split()]
    P = [tuple(pts[i:i+3]) for i in range(0, len(pts), 3)]
    idx = [int(t) for t in re.search(r'coordIndex="([^"]+)"', text).group(1).split()]
    tris = [tuple(P[j] for j in idx[i:i+3]) for i in range(0, len(idx), 4)]
    assert len(tris) == 20 and _signed_volume(tris) > 0.0


def test_pov_camera_declares_the_image_aspect_and_a_sphere_renders_round():
    # A square render used to be squeezed to 3/4 width because POV-Ray assumed 4:3.
    import tempfile, os, shutil
    scene = dm.Scene.new(); dm.op_add(scene, {'type': 'sphere', 'id': 's', 'radius': '1'})
    with tempfile.TemporaryDirectory() as d:
        pov = os.path.join(d, 't.pov'); dm.export_povray(scene, pov)
        assert 'right x*image_width/image_height' in open(pov).read()
        if shutil.which('povray'):
            from PIL import Image
            png = os.path.join(d, 't.png'); dm.export_png(scene, png, size=256)
            im = Image.open(png).convert('RGBA'); px = im.load(); bg = px[0, 0]
            hit = [(x, y) for y in range(im.height) for x in range(im.width)
                   if (px[x, y][3] > 10 if bg[3] < 10 else sum(abs(px[x, y][i] - bg[i]) for i in range(3)) > 12)]
            w = max(x for x, _ in hit) - min(x for x, _ in hit) + 1
            h = max(y for _, y in hit) - min(y for _, y in hit) + 1
            assert abs(w / h - 1.0) < 0.02, f"sphere silhouette is {w}x{h}"


def test_crease_shading_keeps_polyhedron_edges_crisp_and_curved_surfaces_smooth():
    cube = dm.exporters._crease_smoothed_mesh(_tess('cube', width=1, height=1, depth=1))
    assert len(cube[0]) == 24                                       # 8 corners x 3 faces: duplicated across every crease
    assert all(abs(abs(c) - 1.0) < 1e-6 for n in cube[1] for c in n if abs(c) > 1e-6)   # axis-aligned normals only
    sphere = dm.exporters._crease_smoothed_mesh(_tess('sphere', subdivisions=3))
    assert len(sphere[0]) == 642                                    # one vertex per position: fully smooth


# -- 0.9.14: handedness must agree across every 3D format, and the CLI must tell the truth --
# DM is left-handed (x right, y up, z forward); glTF, OBJ and STL are right-handed. Each must
# mirror exactly once. The STL exporter used a pure rotation, so STL came out as the MIRROR
# IMAGE of the glTF/OBJ of the same scene (a 3D print of a mirrored model). The determinant of
# three points is invariant under rotation, so it can be read in each file's own raw frame.

def _component_centres(tris):
    key = lambda v: (round(v[0], 4), round(v[1], 4), round(v[2], 4))
    parent = {}
    def find(a):
        while parent.setdefault(a, a) != a: parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for t in tris:
        ks = [key(v) for v in t]; find(ks[0])
        for k in ks[1:]: parent[find(k)] = find(ks[0])
    groups = {}
    for k in list(parent): groups.setdefault(find(k), []).append(k)
    return [tuple(sum(p[i] for p in pts) / len(pts) for i in range(3)) for pts in groups.values()]


def _det3(a, b, c):
    return (a[0]*(b[1]*c[2]-b[2]*c[1]) - a[1]*(b[0]*c[2]-b[2]*c[0]) + a[2]*(b[0]*c[1]-b[1]*c[0]))


def _read_gltf_all(path):
    import json, base64, struct
    g = json.load(open(path)); buf = base64.b64decode(g['buffers'][0]['uri'].split(',', 1)[1]); tris = []
    for m in g['meshes']:
        acc = g['accessors'][m['primitives'][0]['attributes']['POSITION']]
        off = g['bufferViews'][acc['bufferView']].get('byteOffset', 0)
        P = [struct.unpack_from('<fff', buf, off + 12 * i) for i in range(acc['count'])]
        tris += [tuple(P[i:i+3]) for i in range(0, len(P), 3)]
    return tris


def test_obj_gltf_and_stl_agree_on_handedness():
    import tempfile, os
    scene = dm.Scene.new()
    for oid, at in (('a', '3,0,0'), ('b', '0,2,0'), ('c', '0,0,1')):
        dm.op_add(scene, {'type': 'sphere', 'id': oid, 'radius': '0.4', 'subdivisions': '1'})
        dm.op_move(scene, {'target': oid, 'by': at})
    with tempfile.TemporaryDirectory() as d:
        obj, gltf, stl = (os.path.join(d, 't.' + e) for e in ('obj', 'gltf', 'stl'))
        dm.export_obj(scene, obj); dm.export_gltf(scene, gltf); dm.export_stl(scene, stl)
        read = {'OBJ': _read_obj_tris(obj), 'glTF': _read_gltf_all(gltf), 'STL': _read_stl_tris(stl)}
    for fmt, tris in read.items():
        centres = sorted(_component_centres(tris), key=lambda c: -(c[0]**2 + c[1]**2 + c[2]**2))
        assert len(centres) == 3, f"{fmt}: expected 3 separate spheres, found {len(centres)}"
        a, b, c = centres
        # DM (3,0,0),(0,2,0),(0,0,1) seen in a right-handed frame has determinant -6. +6 would be a mirror image.
        assert abs(_det3(a, b, c) + 6.0) < 0.2, f"{fmt} is mirrored or wrong: det={_det3(a, b, c):+.2f}"


def _run_cli(argv, run_export=None):
    import io, sys, contextlib
    from unittest import mock
    from dwarvenmodeller import cli
    out, err = io.StringIO(), io.StringIO()
    patches = [mock.patch.object(sys, 'argv', ['dwarvenmodeller'] + argv)]
    if run_export is not None: patches.append(mock.patch.object(cli, 'run_export', run_export))
    with contextlib.ExitStack() as st:
        for pt in patches: st.enter_context(pt)
        st.enter_context(contextlib.redirect_stdout(out)); st.enter_context(contextlib.redirect_stderr(err))
        code = cli.main()
    return code, out.getvalue(), err.getvalue()


def test_cli_reports_export_success_and_fails_loudly_on_failure():
    # The result string was assigned to a local nothing printed, so a failed export looked
    # identical to a successful one: banner only, exit code 0, no file.
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 's'); _run_cli(['--new', path]); _run_cli(['--file', path, '--op', 'add type=cube id=a'])
        code, out, err = _run_cli(['--file', path, '--export', f'format=obj out={os.path.join(d, "t.obj")}'])
        assert code == 0 and 'Exported OBJ' in out and err == ''
        code, out, err = _run_cli(['--file', path, '--export', 'format=svg out=/nowhere.svg'],
                                  run_export=lambda *a, **k: 'SVG(trace) failed: vtracer not installed. Run: pip install vtracer')
        assert code == 1 and 'vtracer not installed' in err and 'vtracer' not in out


def test_every_closed_primitive_follows_dms_winding_convention():
    # DM's world is LEFT-handed, so "outward" is a NEGATIVE right-handed signed volume. The native PNG
    # renderer relies on it (it keeps a face by screen-space area and lights it by its normal): cube,
    # sphere, icosahedron and dodecahedron were wound the other way and were drawn inside-out there.
    for ptype, params in _CLOSED:
        tris = _tess(ptype, **params)
        assert _signed_volume(tris) < 0, f"{ptype} is wound against DM's convention"
        assert _edge_defects(tris) == (0, 0, 0), f"{ptype} is not one closed, consistently wound surface"
    convex = [t for t in _CLOSED if t[0] != 'torus']
    for ptype, params in convex:                                    # and locally, triangle by triangle
        tris = _tess(ptype, **params)
        cx, cy, cz = (sum(v[i] for t in tris for v in t) / (3 * len(tris)) for i in range(3))
        for a, b, c in tris:
            ab = (b[0]-a[0], b[1]-a[1], b[2]-a[2]); ac = (c[0]-a[0], c[1]-a[1], c[2]-a[2])
            n = (ab[1]*ac[2]-ab[2]*ac[1], ab[2]*ac[0]-ab[0]*ac[2], ab[0]*ac[1]-ab[1]*ac[0])
            if sum(x * x for x in n) < 1e-18: continue
            out = ((a[0]+b[0]+c[0])/3 - cx, (a[1]+b[1]+c[1])/3 - cy, (a[2]+b[2]+c[2])/3 - cz)
            assert n[0]*out[0] + n[1]*out[1] + n[2]*out[2] < 0, f"{ptype}: a triangle winds against DM's convention"


def test_view_normal_z_lights_the_face_that_looks_at_the_camera():
    # One shared function shades both the native PNG and the POV cube. At yaw 0, pitch 0 the camera sits on
    # the -Z side looking toward +Z, so the cube's z=-hd face must come out lit (+1) and its z=+hd face
    # unlit (-1). The POV cube used to carry its own copy with a stray minus sign tuned to the old winding.
    from dwarvenmodeller.feedback import View
    vp = dm.Scene.new().active_viewpoint(); vp.az = 0.0; vp.el = 0.0; vp.roll = 0.0
    view = View(vp)
    tris = _tess('cube', width=1, height=1, depth=1)
    near = [t for t in tris if all(abs(v[2] + 0.5) < 1e-9 for v in t)]
    far  = [t for t in tris if all(abs(v[2] - 0.5) < 1e-9 for v in t)]
    assert len(near) == 2 and len(far) == 2
    for t in near: assert abs(dm.exporters._view_normal_z(t, view) - 1.0) < 1e-9
    for t in far:  assert abs(dm.exporters._view_normal_z(t, view) + 1.0) < 1e-9
    assert dm.exporters._view_normal_z(((0, 0, 0), (1, 0, 0), (2, 0, 0)), view) is None   # zero-area sliver


def test_x3d_places_moved_and_rotated_shapes_exactly_where_obj_does():
    # X3D wrote native Box/Cylinder/Sphere with translation and scale but NO rotation, and wrapped mesh
    # shapes (already in world space) in a Transform translated by their own position again. Moved or
    # rotated scenes were wrong in any X3D viewer. OBJ is the proven referee: same points, same order.
    import tempfile, os, re
    scene = dm.Scene.new()
    for oid, ptype, params, rot, at in (
        ('bx', 'cube', dict(width=2, height=1, depth=3), dict(x=30, y=40, z=50), '4,1,2'),
        ('cy', 'cylinder', dict(radius=0.5, height=2), dict(x=60, z=20), '0,3,-2'),
        ('co', 'cone', dict(base_radius=1, top_radius=0, height=2), dict(y=70, z=35), '-4,0,2'),
        ('sp', 'sphere', dict(radius=0.7, subdivisions=1), dict(x=10), '1,-2,5')):
        dm.op_add(scene, {'type': ptype, 'id': oid, **{k: str(v) for k, v in params.items()}})
        dm.op_rotate(scene, {'target': oid, **{k: str(v) for k, v in rot.items()}})
        dm.op_move(scene, {'target': oid, 'by': at})
    with tempfile.TemporaryDirectory() as d:
        obj, x3d = os.path.join(d, 't.obj'), os.path.join(d, 't.x3d')
        dm.export_obj(scene, obj); dm.export_x3d(scene, x3d)
        text, obj_lines = open(x3d).read(), open(obj).read().splitlines()
    assert not re.search(r'<(Box|Cylinder|Sphere|Cone)\b', text)          # one geometry path, no native special cases
    assert 'translation=' not in text and 'rotation=' not in text          # identity transforms only
    per, cur = {}, None
    for l in obj_lines:
        if l.startswith('o '): cur = l[2:].strip(); per[cur] = []
        elif l.startswith('v '): per[cur].append([float(v) for v in l.split()[1:4]])
    for m in re.finditer(r'<!-- (\w+) \(\w+\) -->(.*?)</Transform>', text, re.S):
        oid, body = m.group(1), m.group(2)
        pts = [float(v) for v in re.search(r'point="([^"]+)"', body).group(1).split()]
        P = [pts[i:i+3] for i in range(0, len(pts), 3)]
        assert len(P) == len(per[oid]), oid
        worst = max(abs(a - b) for p, q in zip(P, per[oid]) for a, b in zip(p, q))
        assert worst < 2e-3, f"{oid}: X3D differs from OBJ by {worst}"


# -- 0.9.14: missing dependencies are explained, never silent --------------------------------
# A failed svg export used to look identical to a working one (banner only, exit 0, no file), and
# a missing POV-Ray either crashed with a raw "[Errno 2] ... 'povray'" or quietly fell back to a
# weaker renderer. Every message now says what is missing, why DM wants it, and how to fix it.

import contextlib as _ctx
from unittest import mock as _mock

def _without(povray=False, vtracer=False, pillow=False, brailleart=False, numpy=False):
    """Make the named needs look uninstalled, for the duration of a with-block."""
    from dwarvenmodeller import capabilities as caps
    gone_programs = {'povray'} if povray else set()
    gone_modules = {m for flag, m in ((vtracer, 'vtracer'), (pillow, 'PIL'), (brailleart, 'brailleart'), (numpy, 'numpy')) if flag}
    real_which, real_find = caps.shutil.which, caps.importlib.util.find_spec
    stack = _ctx.ExitStack()
    stack.enter_context(_mock.patch.object(caps.shutil, 'which', lambda n, *a, **k: None if n in gone_programs else real_which(n, *a, **k)))
    stack.enter_context(_mock.patch.object(caps.importlib.util, 'find_spec', lambda n, *a, **k: None if n in gone_modules else real_find(n, *a, **k)))
    return stack


def _everything_present():
    """Make every needed program and module look installed, so a test of the 'all present' case does not depend on
    what the machine running it really has (two tests failed on any machine without POV-Ray)."""
    from dwarvenmodeller import capabilities as caps
    stack = _ctx.ExitStack()
    stack.enter_context(_mock.patch.object(caps.shutil, 'which', lambda n, *a, **k: '/usr/bin/' + n))
    stack.enter_context(_mock.patch.object(caps.importlib.util, 'find_spec', lambda n, *a, **k: object()))
    return stack


def test_unavailable_message_says_what_why_and_how_to_fix():
    from dwarvenmodeller import capabilities as caps
    with _without(povray=True, vtracer=True):
        msg = caps.unavailable_message('svg')
        assert msg.startswith("Cannot export 'svg'")
        for needle in ('POV-Ray was not found', 'renders the scene', 'apt install povray', 'brew install povray',
                       'vtracer is not installed', 'pip install vtracer', "dm --syscheck"):
            assert needle in msg, needle
        assert caps.unavailable_message('obj') is None                 # formats that need nothing are never blocked
    with _everything_present():
        assert caps.unavailable_message('svg') is None                 # and nothing is reported when all is present


def test_png_prefers_povray_falls_back_to_pillow_and_says_so():
    from dwarvenmodeller import capabilities as caps
    with _without(povray=True):
        assert caps.unavailable_message('png') is None                 # still works: Pillow is the fallback
        note = caps.degraded_note('png')
        assert note.startswith('Note: POV-Ray was not found') and 'built-in renderer' in note and 'apt install povray' in note
    with _without(povray=True, pillow=True):
        msg = caps.unavailable_message('png')                          # an any-of group: neither alternative is left
        assert msg.startswith("Cannot export 'png'") and 'Neither POV-Ray nor' in msg
    with _everything_present():
        assert caps.degraded_note('png') is None                       # nothing to warn about when POV-Ray is there


def test_run_export_refuses_before_doing_any_work():
    import tempfile, os
    scene = dm.Scene.new(); dm.op_add(scene, {'type': 'cube', 'id': 'a'})
    def never(*a, **k): raise AssertionError('POV-Ray was started even though the export could not succeed')
    with tempfile.TemporaryDirectory() as d, _without(vtracer=True), _mock.patch('subprocess.run', never):
        msg = dm.run_export(scene, 'svg', os.path.join(d, 't.svg'), 128)
    assert msg.startswith("Cannot export 'svg'") and 'pip install vtracer' in msg


def test_png_without_povray_still_exports_and_adds_a_heads_up():
    import tempfile, os
    scene = dm.Scene.new(); dm.op_add(scene, {'type': 'cube', 'id': 'a'})
    with tempfile.TemporaryDirectory() as d, _without(povray=True):
        path = os.path.join(d, 't.png'); msg = dm.run_export(scene, 'png', path, 128)
        assert os.path.getsize(path) > 0
    assert msg.startswith('Exported PNG') and '\nNote: POV-Ray was not found' in msg


def test_run_povray_explains_each_way_it_can_fail():
    import subprocess, tempfile, os
    run_povray = dm.exporters._run_povray
    with tempfile.TemporaryDirectory() as d:
        pov, out = os.path.join(d, 'a.pov'), os.path.join(d, 'a.png')
        with _mock.patch('subprocess.run', side_effect=FileNotFoundError(2, 'No such file or directory')):
            msg = run_povray(pov, out, 64)
        assert 'POV-Ray was not found' in msg and 'apt install povray' in msg and 'Errno' not in msg
        with _mock.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('povray', 60)):
            msg = run_povray(pov, out, 64)
        # The time grows with the SQUARE of the size, so the useful advice is to halve it (a quarter of the time), not 'size=256'.
        assert 'did not finish within 60 seconds' in msg and 'half' in msg and 'square' in msg and 'size=256' not in msg, msg
        noisy = b'\n'.join([b'Persistence of Vision(tm) Ray Tracer', b'banner line two'] + [b'noise'] * 10 +
                            [b'Parse Error: Expected a colour', b'Fatal error in parser: cannot continue'])
        with _mock.patch('subprocess.run', return_value=subprocess.CompletedProcess([], 1, b'', noisy)):
            msg = run_povray(pov, out, 64)
        assert 'Fatal error in parser' in msg and 'Parse Error' in msg      # the LAST lines are the reason
        assert 'Persistence of Vision' not in msg                           # not the licence banner at the top


def test_unknown_format_lists_formats_and_marks_the_unavailable_ones():
    scene = dm.Scene.new()
    with _without(povray=True, vtracer=True):
        try:
            dm.run_export(scene, 'nope', '/tmp/x', 64); assert False, 'expected ValueError'
        except ValueError as e:
            text = str(e)
    assert "svg (unavailable here: needs POV-Ray, the Python package vtracer)" in text
    assert ', obj,' in text and 'obj (unavailable' not in text        # working formats are listed plainly


def test_syscheck_reports_status_and_exits_zero():
    code, out, err = _run_cli(['--syscheck'])
    assert code == 0 and 'environment check' in out and 'Always available' in out
    with _without(vtracer=True):
        code, out, err = _run_cli(['--syscheck'])
    assert code == 0 and 'MISSING The Python package vtracer' in out and 'Fix: pip install vtracer' in out


def _fake_vtracer(**offers):
    """A stand-in for an installed vtracer that offers only what is named."""
    import types, importlib.machinery
    mod = types.ModuleType('vtracer'); mod.__spec__ = importlib.machinery.ModuleSpec('vtracer', None)
    for name, value in offers.items(): setattr(mod, name, value)
    return mod


def test_vtracer_api_says_which_call_the_installed_vtracer_offers():
    from dwarvenmodeller.capabilities import vtracer_api
    assert vtracer_api(_fake_vtracer(Config=object, convert_file=object)) == 'config'           # vtracer 1.x
    assert vtracer_api(_fake_vtracer(convert_image_to_svg_py=object)) == 'keywords'             # vtracer 0.6.x
    assert vtracer_api(_fake_vtracer(Config=object)) is None and vtracer_api(_fake_vtracer()) is None


def test_syscheck_does_not_say_ok_for_a_vtracer_that_is_installed_but_offers_no_call_dm_knows(monkeypatch):
    import sys
    from dwarvenmodeller import capabilities as caps
    monkeypatch.setitem(sys.modules, 'vtracer', _fake_vtracer())
    with _everything_present():
        assert caps.available('vtracer') is False
        report = caps.syscheck_report(['svg'], 'x')
        assert 'BROKEN  The Python package vtracer' in report and 'OK      The Python package vtracer' not in report, report
        assert 'is installed but' in caps.missing_message('vtracer') and 'is not installed' not in caps.missing_message('vtracer')
        msg = caps.unavailable_message('svg')
        assert "Cannot export 'svg'" in msg and 'is installed but' in msg and 'dm --syscheck' in msg, msg


def test_syscheck_does_not_say_ok_for_a_manifold3d_that_cannot_build_a_solid(monkeypatch):
    import dwarvenmodeller.carving as carving
    from dwarvenmodeller import capabilities as caps
    with _everything_present():
        assert caps.available('manifold3d') is True                      # the real one builds a solid
        def cannot(*a, **k): raise RuntimeError('a later manifold3d changed again')
        monkeypatch.setattr(carving, '_solid', cannot)                    # the probe asks the real carving code, so this is what it sees
        assert caps.available('manifold3d') is False
        assert 'is installed but' in caps.missing_message('manifold3d') and 'changed again' in caps.missing_message('manifold3d')
        assert 'BROKEN  The Python package manifold3d' in caps.syscheck_report(['stl'], 'x')


def test_svg_trace_says_so_in_words_when_vtracer_offers_no_call_dm_knows(monkeypatch, tmp_path):
    import sys
    from dwarvenmodeller.exporters import export_svg_trace
    monkeypatch.setitem(sys.modules, 'vtracer', _fake_vtracer())
    msg = export_svg_trace(load_sample('box3'), str(tmp_path / 'x.svg'))
    assert 'is installed but' in msg and 'AttributeError' not in msg, msg


def test_cli_names_the_exception_type_for_unexpected_export_errors():
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 's'); _run_cli(['--new', path])
        def boom(*a, **k): raise RuntimeError('disk exploded')
        code, out, err = _run_cli(['--file', path, '--export', 'format=obj out=/x.obj'], run_export=boom)
    assert code == 1 and 'Export error (RuntimeError): disk exploded' in err


def test_the_version_is_one_literal_line_in_pyproject_and_the_code_reads_it():
    # The version lives ONCE, as a literal `version = "X.Y.Z"` in pyproject.toml: the place every build tool and script reads.
    # (0.9.15 to 0.9.17 had moved it into the code and left pyproject without a version line, so a build script that reads
    # that line got "dwarvenmodeller.constants.__version__" instead of a number; before that pyproject said 0.8.5 for many
    # releases, so wheels of 0.9.x code were built and named 0.8.5.) The code has no literal of its own: it reads this one.
    import pathlib, re
    root = pathlib.Path(dm.__file__).resolve().parent.parent
    toml = (root / 'pyproject.toml').read_text(encoding='utf-8')
    lines = re.findall(r'^version\s*=\s*"([^"]+)"', toml, re.M)
    assert len(lines) == 1 and re.fullmatch(r'\d+\.\d+\.\d+', lines[0]), f'pyproject needs exactly one literal version line, found {lines}'
    assert len(re.findall(r'^version', toml, re.M)) == 1, 'a second line starting with "version" would confuse a script that greps for it'
    assert 'dynamic' not in toml.split('[project.urls]')[0] and '[tool.setuptools.dynamic]' not in toml
    consts = (root / 'dwarvenmodeller' / 'constants.py').read_text(encoding='utf-8')
    assert not re.search(r'__version__\s*=\s*[\'"]\d', consts), 'constants.py states a version of its own'
    assert dm.__version__ == lines[0], (dm.__version__, lines[0])
    try:
        import tomllib
    except ImportError:
        return                                                          # Python 3.10 has no tomllib; the rest is checked on newer Pythons
    cfg = tomllib.loads(toml); proj = cfg['project']
    assert proj['version'] == lines[0]                                  # a toml reader and a grep agree
    assert 'vtracer' in {d.split('>')[0].lower() for d in proj['dependencies']}      # svg is a headline format: installed by default
    assert 'braille-art' not in {d.split('>')[0].lower() for d in proj['dependencies']}   # ~130 MB for one format: an extra
    assert 'numpy' in {d.split('>')[0].lower() for d in proj['dependencies']}           # the built-in renderer (the baseline PNG path) imports it
    setuptools_req = [r for r in cfg['build-system']['requires'] if r.startswith('setuptools')][0]
    assert int(setuptools_req.split('>=')[1].split('.')[0]) >= 77       # license-files under [project] needs setuptools 77+


# -- 0.9.14: an operation must refuse parameters it ignores --------------------------------
# `scale target=a factor=2` reported success and changed nothing; `rotate by=60` did nothing;
# `param rdius=3` stored a junk parameter on the object. Parameters are now tracked: any the
# user supplied that nothing read is an error, and a rejected command changes nothing.

def _scene_text(scene):
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's.dms'); scene.save(p); return open(p, encoding='utf-8').read()


def _cube_scene():
    sc = dm.Scene.new(); dm.op_add(sc, {'type': 'cube', 'id': 'a', 'width': '2', 'height': '1', 'depth': '3'}); return sc


def test_tracked_args_remembers_every_kind_of_read():
    from dwarvenmodeller.ops import _TrackedArgs
    def touched(fn):
        a = _TrackedArgs({'p': 1, 'q': 2, 'r': 3}); fn(a); return a.touched
    assert touched(lambda a: a['p']) == {'p'}
    assert touched(lambda a: a.get('q')) == {'q'}
    assert touched(lambda a: 'r' in a) == {'r'}
    assert touched(lambda a: a.pop('p')) == {'p'}
    assert touched(lambda a: a.setdefault('x', 1)) == {'x'}
    for bulk in (lambda a: list(a.items()), lambda a: list(a.keys()), lambda a: list(a.values()),
                 lambda a: list(a), lambda a: a.copy()):
        assert touched(bulk) == {'p', 'q', 'r'}                    # open-ended operations read everything
    assert touched(lambda a: len(a)) == set()                      # merely counting is not reading


def test_call_op_refuses_unknown_parameters_and_leaves_the_scene_alone():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _cube_scene(); before = _scene_text(sc)
    try:
        call_op('scale', OPERATIONS['scale'], sc, {'target': 'a', 'factor': '2'}); assert False, 'factor must be rejected'
    except ValueError as e:
        msg = str(e)
    assert "unknown parameter 'factor'" in msg and 'Nothing was changed' in msg
    assert 'Parameters documented for scale:' in msg and 'uniform' in msg
    try:                                                           # valid + junk: must be atomic, NOT half applied
        call_op('color', OPERATIONS['color'], sc, {'target': 'a', 'fill': '#ff0000', 'banana': '1'}); assert False
    except ValueError:
        pass
    assert _scene_text(sc) == before                               # neither rejected command touched the scene
    assert 'colour updated' in call_op('color', OPERATIONS['color'], sc, {'target': 'a', 'fill': '#ff0000'})
    assert sc.find_object('a').material.fill == '#ff0000'          # the valid form still works


def test_a_bare_value_is_called_out_instead_of_a_cryptic_missing_parameter():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    try:
        call_op('rotate', OPERATIONS['rotate'], _cube_scene(), {'_0': 'a', '_1': '30'}); assert False
    except ValueError as e:
        msg = str(e)
    assert "unexpected values 'a', '30'" in msg and 'key=value' in msg


def test_param_rejects_a_typo_instead_of_storing_it():
    sc = _cube_scene(); obj = sc.find_object('a')
    try:
        dm.op_param(sc, {'target': 'a', 'wdith': '3'}); assert False
    except ValueError as e:
        msg = str(e)
    assert "no parameter 'wdith'" in msg and "Did you mean 'width'" in msg and 'wdith' not in obj.params
    dm.op_param(sc, {'target': 'a', 'width': '3'}); assert float(obj.params['width']) == 3.0


def test_every_documented_example_passes_the_ignored_parameter_check():
    # Guard against false positives (a legitimate parameter wrongly rejected) AND against the docs
    # advertising a parameter that its operation actually ignores.
    import re, copy, io, contextlib
    from dwarvenmodeller.ops import OPERATIONS, parse_op, call_op
    examples = []
    for verb, fn in sorted(OPERATIONS.items()):
        for line in (fn.__doc__ or '').splitlines():
            t = line.strip(); first = t.split(' ', 1)[0].lower() if t else ''
            if first == verb and '=' in t and not re.search(r'[<>\[\]|]', t.split('#')[0]) and '...' not in t and '--' not in t:
                examples.append((verb, t.split('  #')[0].strip()))
    examples = list(dict.fromkeys(examples))
    ids = set()
    for _, e in examples: ids |= set(re.findall(r'(?:target|id|to|from|child|parent|with|into|onto|a|b)=([A-Za-z_]\w*)', e))
    base = dm.Scene.new()
    for n, i in enumerate(sorted(x for x in ids if x not in ('true', 'false', 'yes', 'no'))):
        dm.op_add(base, {'type': 'prism', 'id': i, 'sides': '4', 'radius': '0.5', 'length': '1'})
        dm.op_move(base, {'target': i, 'to': f'{(n % 6) * 4},{(n // 6) * 4},0', 'force': 'true'})
    clean = 0
    for verb, ex in examples:
        sc = copy.deepcopy(base); v, kw = parse_op(ex)
        try:
            with contextlib.redirect_stdout(io.StringIO()): call_op(v, OPERATIONS[v], sc, kw)
            clean += 1
        except ValueError as e:
            assert 'Nothing was changed' not in str(e), f"documented example rejected: {ex!r}: {e}"
        except Exception:
            pass                                                   # ordinary failures (placeholders, setup) are not this test
    assert clean >= 30, f"only {clean} documented examples ran; the guard has stopped being meaningful"


def _help_block(title):
    """The lines under one h2 heading of `--help-ops`, up to the next heading. These blocks are hand written in
    cli.py, so the per-docstring guard above cannot see them (that is how FIX-01/02/03 got through)."""
    lines = _run_cli(['--help-ops'])[1].splitlines()
    i = next(n for n, l in enumerate(lines) if l.startswith(title))
    j = next((n for n in range(i + 2, len(lines) - 1) if lines[n].strip() and set(lines[n + 1]) == {'-'}), len(lines))
    return lines[i + 2:j]


def test_turntable_help_block_only_promises_what_the_ops_accept():
    import re
    from dwarvenmodeller.ops import OPERATIONS, call_op
    block = _help_block('TURNTABLE CONTROLS')
    controls = {}                                                    # verb -> every key the help says it takes
    for line in block:
        m = re.match(r'^\s{2}(\w+)\s+(\S.*?)\s+--', line)
        if m: controls[m.group(1)] = [k for g in re.findall(r'((?:[a-z]+/)*[a-z]+)=N', m.group(2)) for k in g.split('/')]
    assert set(controls) >= {'turn', 'tilt', 'zoom', 'move', 'roll'}, controls
    def accepted(verb, kw):
        try: call_op(verb, OPERATIONS[verb], _cube_scene(), dict(kw))
        except ValueError as e: assert 'unknown parameter' not in str(e), f"help promises {verb} {kw}: {e}"
    for verb, keys in controls.items():
        for k in keys: accepted(verb, {k: '5'})
    m = re.search(r'Add target=<id> to (.+?) to (?:act on|move) an object', ' '.join(l.strip() for l in block))
    assert m, 'the help block no longer says which controls take target=; update this test with it'
    named = list(controls) if m.group(1).strip() == 'any of these' else re.split(r',\s*|\s+or\s+', m.group(1).strip())
    for verb in named:
        for k in controls[verb]: accepted(verb, {'target': 'a', k: '5'})


def test_shapes_help_block_lists_every_primitive_and_its_parameters_work():
    import re
    from dwarvenmodeller.ops import OPERATIONS, call_op
    from dwarvenmodeller.constants import PRIMITIVES
    shapes = {}
    for line in _help_block('SHAPES'):
        if not line.strip(): break
        name, *toks = line.split(); shapes[name] = toks
    assert set(shapes) == PRIMITIVES, f"help lists {sorted(set(shapes) ^ PRIMITIVES)} differently from PRIMITIVES"
    for name, toks in shapes.items():
        kw = {'type': name, 'id': 's'}
        for t in toks:
            m = re.fullmatch(r'\[?([a-z_]+)=(N|<string>)\]?', t)
            if m: kw[m.group(1)] = 'hi' if m.group(2) == '<string>' else ('1' if m.group(1) == 'inner_radius' else '4')
        try: call_op('add', OPERATIONS['add'], dm.Scene.new(), kw)
        except ValueError as e: assert 'unknown parameter' not in str(e), f"help lists {name} {kw}: {e}"


def test_move_directions_land_where_the_view_says_they_do():
    # Referee: feedback.View, which agrees with the rendered pictures (native PNG before/after a 'move right' at
    # yaw 0/90/180/270). ops.py used to build its own camera basis with the azimuth sign flipped and the wrong pitch
    # sign: at yaw 90 and 270 'right' went LEFT, and at the default pitch 25 'away' also drifted up the screen.
    import itertools
    from dwarvenmodeller.feedback import View
    want = {'right': (1, 0, 0), 'left': (-1, 0, 0), 'up': (0, 1, 0), 'down': (0, -1, 0),
            'away': (0, 0, 1), 'towards': (0, 0, -1)}
    for az, el in itertools.product((0, 45, 90, 135, 180, 270), (0, 25, 60)):
        for word, w in want.items():
            sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el = float(az), float(el)
            t = sc.find_object('a').transform.translate; b = (t.x, t.y, t.z)
            dm.op_move(sc, {'target': 'a', word: '1', 'force': 'true'})
            t = sc.find_object('a').transform.translate
            d = View(vp).direction(t.x - b[0], t.y - b[1], t.z - b[2])
            assert max(abs(d[i] - w[i]) for i in range(3)) < 1e-6, f'yaw {az} pitch {el} move {word}: got {tuple(round(x, 3) for x in d)}'
        for word in ('right', 'left', 'up', 'down'):                 # the no-target form pans the view centre the same way
            sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el = float(az), float(el)
            dm.op_move(sc, {word: '1'}); la = vp.look_at
            d = View(vp).direction(la.x, la.y, la.z)
            assert max(abs(d[i] - want[word][i]) for i in range(3)) < 1e-6, f'yaw {az} pitch {el} pan {word}: got {tuple(round(x, 3) for x in d)}'


def test_nudge_directions_land_where_the_view_says_they_do():
    # Same referee as the move test. op_nudge had its own horizontal-only basis: 'away' went TOWARD you at every
    # yaw, and the elevation its docstring promises ('relative to viewpoint az/el') was ignored.
    import itertools
    from dwarvenmodeller.feedback import View
    want = {'right': (1, 0, 0), 'left': (-1, 0, 0), 'up': (0, 1, 0), 'down': (0, -1, 0),
            'away': (0, 0, 1), 'toward': (0, 0, -1)}
    for az, el in itertools.product((0, 45, 90, 135, 180, 270), (0, 25, 60)):
        for word, w in want.items():
            sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el = float(az), float(el)
            dm.op_nudge(sc, {'target': 'a', word: '1', 'force': 'true'})
            t = sc.find_object('a').transform.translate
            d = View(vp).direction(t.x, t.y, t.z)
            assert max(abs(d[i] - w[i]) for i in range(3)) < 1e-6, f'yaw {az} pitch {el} nudge {word}: got {tuple(round(x, 3) for x in d)}'


def test_stl_refusals_name_the_objects_responsible():
    # FIX-12: both STL refusals used to say 'inspect the object that produced this mesh' without saying which.
    # An AI or a blind user cannot hunt through 30 objects, so the message must name them.
    import pytest, tempfile, os
    def stl_error(ops):
        sc = dm.Scene.new()
        for op in ops:
            v, kw = dm.parse_op(op); kw.setdefault('force', 'true'); dm.OPERATIONS[v](sc, kw)
        with tempfile.TemporaryDirectory() as d, pytest.raises(dm.DegenerateGeometryError) as e:
            dm.run_export(sc, 'stl', os.path.join(d, 'x.stl'), 64)
        return str(e.value)
    # two cubes occupying the same place: every edge is shared by four triangles, owned by exactly these two objects
    msg = stl_error(['add type=cube id=twin_a width=1 height=1 depth=1', 'add type=cube id=twin_b width=1 height=1 depth=1',
                     'add type=sphere id=innocent radius=1 at=5,0,0'])
    assert "'twin_a'" in msg and "'twin_b'" in msg and "innocent" not in msg, msg
    # an open prism end: the gap belongs to that prism, not to the cube next to it
    msg = stl_error(['add type=prism id=pipe sides=6 radius=1 length=2', 'open target=pipe which=end',
                     'add type=cube id=bystander width=1 height=1 depth=1 at=6,0,0'])
    assert 'not watertight' in msg and "'pipe'" in msg and 'bystander' not in msg, msg


def test_camera_sits_behind_the_look_point_along_the_views_own_forward_axis():
    # View.camera_position had the pitch sign flipped: at DM's default pitch (25, looking DOWN on the scene) the camera
    # sat BELOW it. Found with Blender as the referee (an exported camera rendered nothing useful). Oracle: forward from
    # the analytic axes(), which the move tests already tie to the rendered pictures.
    import itertools
    from dwarvenmodeller.feedback import View
    from dwarvenmodeller.scene import Vec3
    for az, el, look in itertools.product((0, 45, 90, 180, 270), (25, 0, -30, 60), (None, (1, 2, 3))):
        sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el = float(az), float(el)
        if look: vp.look_at = Vec3(*look)
        v = View(vp); fwd = v.axes()[0]; d = 12.5; cp = v.camera_position(d)
        want = tuple(l - d * f for l, f in zip(v.look, fwd))
        assert max(abs(a - b) for a, b in zip(cp, want)) < 1e-9, (az, el, look, cp, want)


def test_view_camera_frame_is_the_inverse_of_the_views_own_direction_maths():
    # camera_frame() = (right, up, forward) in world axes, roll included. Property: the view must see each of its own
    # axes exactly where it says they are. Cross-check against axes() (the analytic, roll-free derivation).
    import itertools
    from dwarvenmodeller.feedback import View
    for az, el, roll in itertools.product((0, 45, 90, 180, 270), (0, 25, -30, 60), (0, 20, -75)):
        sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el, vp.roll = float(az), float(el), float(roll)
        v = View(vp); right, up, fwd = v.camera_frame()
        for axis, want in ((right, (1, 0, 0)), (up, (0, 1, 0)), (fwd, (0, 0, 1))):
            d = v.direction(*axis)
            assert max(abs(d[i] - want[i]) for i in range(3)) < 1e-9, (az, el, roll, axis, d)
        if roll == 0:
            f2, r2, u2 = v.axes()
            assert all(abs(a - b) < 1e-9 for p, q in ((right, r2), (up, u2), (fwd, f2)) for a, b in zip(p, q))


def test_x3d_viewpoint_shows_the_scene_from_where_the_views_camera_is():
    # FIX-15: the X3D camera was written from pitch alone at a fixed distance, so every yaw, roll, look-at and
    # explicit position gave the identical picture (27 of 30 views disagreed with DM's own, checked in Blender).
    # X3D geometry is DM mirrored in z (_dm_to_rh_tris), so the camera must be the View's camera mirrored the same way.
    import itertools, math, os, re, tempfile
    from dwarvenmodeller.feedback import View
    from dwarvenmodeller.scene import Vec3
    from dwarvenmodeller.exporters import _camera_dist
    def rodrigues(axis, ang):                                        # independent of the code under test
        n = math.sqrt(sum(a * a for a in axis)); x, y, z = (a / n for a in axis); c, s = math.cos(ang), math.sin(ang); C = 1 - c
        return [[c + x*x*C, x*y*C - z*s, x*z*C + y*s], [y*x*C + z*s, c + y*y*C, y*z*C - x*s], [z*x*C - y*s, z*y*C + x*s, c + z*z*C]]
    mir = lambda v: (v[0], v[1], -v[2])
    cases = [(az, el, roll, None, None) for az, el, roll in itertools.product((0, 90, 180, 270, 45), (25, 0, -30), (0, 20))]
    cases += [(300, 10, 15, (1, 2, 3), None), (10, 5, 0, (0, 1, 0), None)]
    for az, el, roll, look, pos in cases:
        sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el, vp.roll = float(az), float(el), float(roll)
        if look: vp.look_at = Vec3(*look)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.x3d'); dm.run_export(sc, 'x3d', p, 64); text = open(p).read()
        m = re.search(r'<Viewpoint position="([^"]+)" orientation="([^"]+)"', text); assert m, text[:400]
        position = [float(v) for v in m.group(1).split()]; ox, oy, oz, ang = (float(v) for v in m.group(2).split())
        R = rodrigues((ox, oy, oz), ang); cam = lambda e: tuple(sum(R[r][c] * e[c] for c in range(3)) for r in range(3))
        right, up, fwd = View(vp).camera_frame()
        dist = _camera_dist(sc, vp)
        # The camera sits behind the look point along the view's forward axis; nothing can move it (you never move).
        want_pos = mir(tuple(l - dist * f for l, f in zip(View(vp).look, View(vp).axes()[0])))
        tag = (az, el, roll, look, pos)
        assert max(abs(a - b) for a, b in zip(position, want_pos)) < 2e-3, (tag, position, want_pos)
        for got, want, name in ((cam((1, 0, 0)), mir(right), 'right'), (cam((0, 1, 0)), mir(up), 'up'),
                                (cam((0, 0, 1)), tuple(-c for c in mir(fwd)), 'back')):
            assert max(abs(a - b) for a, b in zip(got, want)) < 2e-3, (tag, name, got, want)


def test_gltf_camera_is_a_real_rotation_and_shows_the_scene_from_the_views_camera():
    # FIX-17: the glTF camera used right = cross(up, forward), the NEGATIVE of the right-handed right, so its rotation was
    # a mirror (determinant -0.99) and the quaternion came out of length 0.707 (not a rotation at all); it also ignored
    # roll. glTF and X3D share one convention (right-handed, Y-up, looking down -Z), so both use the same mirrored frame.
    import itertools, json, math, os, tempfile
    from dwarvenmodeller.feedback import View
    from dwarvenmodeller.scene import Vec3
    from dwarvenmodeller.exporters import _camera_dist
    def quat_matrix(q):                                              # independent of the code under test
        x, y, z, w = q
        return [[1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)], [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
                [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)]]
    mir = lambda v: (v[0], v[1], -v[2])
    cases = [(az, el, roll, None) for az, el, roll in itertools.product((0, 90, 180, 270, 45), (25, 0, -30), (0, 20))] + [(300, 10, 15, (1, 2, 3))]
    for az, el, roll, look in cases:
        sc = _cube_scene(); vp = sc.active_viewpoint(); vp.az, vp.el, vp.roll = float(az), float(el), float(roll)
        if look: vp.look_at = Vec3(*look)
        for ext in ('gltf', 'glb'):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, 'g.' + ext); dm.run_export(sc, ext, p, 64)
                raw = open(p, 'rb').read()
                g = json.loads(raw if ext == 'gltf' else raw[20:20 + int.from_bytes(raw[12:16], 'little')])
            node = next(n for n in g['nodes'] if n.get('name') == 'DwarvenCamera'); q = node['rotation']
            tag = (az, el, roll, look, ext)
            assert abs(math.sqrt(sum(c * c for c in q)) - 1) < 1e-4, ('not a unit quaternion', tag, q)
            R = quat_matrix(q); cam = lambda e: tuple(sum(R[r][c] * e[c] for c in range(3)) for r in range(3))
            right, up, fwd = View(vp).camera_frame(); dist = _camera_dist(sc, vp)
            want_pos = mir(tuple(l - dist * f for l, f in zip(View(vp).look, View(vp).axes()[0])))
            assert max(abs(a - b) for a, b in zip(node['translation'], want_pos)) < 2e-3, (tag, node['translation'], want_pos)
            for got, want, name in ((cam((1, 0, 0)), mir(right), 'right'), (cam((0, 1, 0)), mir(up), 'up'),
                                    (cam((0, 0, 1)), tuple(-c for c in mir(fwd)), 'back')):
                assert max(abs(a - b) for a, b in zip(got, want)) < 2e-3, (tag, name, got, want)


def _guard_scene(*specs):
    sc = dm.Scene.new()
    for spec in specs:
        v, kw = dm.parse_op('add type=' + spec); kw['force'] = 'true'; dm.OPERATIONS[v](sc, kw)
    return sc


def test_native_renderer_needs_numpy_and_the_capability_model_says_so():
    # FIX-19: the built-in renderer imports numpy; DM said Pillow was enough, so on a clean install without POV-Ray no PNG
    # could be made at all and the error was a bare ModuleNotFoundError after the work had started.
    from dwarvenmodeller import capabilities as caps
    with _without(numpy=True):
        m = caps.unavailable_message('png_native')
        assert m and 'numpy' in m and 'pip install numpy' in m and "Cannot export 'png_native'" in m, m
    with _without(povray=True, numpy=True):                     # no ray-tracer to fall back from, no renderer to fall back to
        m = caps.unavailable_message('png')
        assert m and 'numpy' in m and "Cannot export 'png'" in m, m
    with _without(numpy=True):                                  # POV-Ray present: png does not need the built-in renderer
        assert caps.unavailable_message('png') is None
    with _without(povray=True):                                 # POV-Ray gone but the built-in renderer is whole: still works, with a note
        assert caps.unavailable_message('png') is None and caps.degraded_note('png')
    assert 'numpy' in caps.syscheck_report(['png_native', 'png'], 'x')


def test_running_out_of_memory_is_reported_in_plain_words():
    # A MemoryError used to print 'Export error (MemoryError):' with nothing after the colon, or numpy jargon.
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        sc = dm.Scene.new(); dm.OPERATIONS['add'](sc, dm.parse_op('add type=cube id=c')[1]); p = os.path.join(d, 's.dms'); sc.save(p)
        with _mock.patch('dwarvenmodeller.cli.run_export', side_effect=MemoryError()):
            code, out, err = _run_cli(['--file', p, '--export', f'format=png_native out={os.path.join(d, "x.png")} size=8192'])
    assert code == 1 and 'not enough memory' in err.lower() and 'size' in err and 'smaller' in err and err.strip().rstrip('.') != 'Export error (MemoryError):', err


def test_readme_and_license_have_one_source_and_the_flags_show_it():
    # FIX-22: README.md and LICENSE were copied into the package folder. The README copy went stale (it lacked the paragraph
    # about export requirements and dm --syscheck), and `dm --readme` preferred the stale copy. One source: the files at the
    # project root; an installed copy reads what pip recorded from them in the package metadata at build time.
    import os, re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ('README.md', 'LICENSE'):
        assert not os.path.exists(os.path.join(root, 'dwarvenmodeller', name)), f'{name} is copied into the package folder'
    toml = open(os.path.join(root, 'pyproject.toml'), encoding='utf-8').read()
    assert not re.search(r'package-data[^\[]*(README|LICENSE)', toml), 'pyproject copies README or LICENSE into the package'
    readme = open(os.path.join(root, 'README.md'), encoding='utf-8').read(); license_ = open(os.path.join(root, 'LICENSE'), encoding='utf-8').read()
    body = lambda out: re.sub(r'^DwarvenModeller v[0-9.]+\n', '', out).strip()          # the CLI prints a version banner first
    assert body(_run_cli(['--readme'])[1]) == readme.strip(), '--readme does not show the root README'
    assert body(_run_cli(['--license'])[1]) == license_.strip(), '--license does not show the root LICENSE'
    with _mock.patch('importlib.metadata.distribution', side_effect=RuntimeError('no installed metadata')):   # the checkout alone must do
        assert body(_run_cli(['--readme'])[1]) == readme.strip(), '--readme needs the installed metadata even in a checkout'
        assert body(_run_cli(['--license'])[1]) == license_.strip(), '--license needs the installed metadata even in a checkout'
    from dwarvenmodeller import cli
    assert cli._LICENSE_TEXT.strip() == license_.strip(), 'the embedded fallback licence text has drifted from LICENSE'


def test_every_third_party_import_is_declared_or_guarded():
    # FIX-19: export_png_native imported numpy, which was neither declared nor guarded, so on a clean install the built-in
    # renderer (and the 'png' fallback when POV-Ray is missing) failed with "No module named 'numpy'". It only worked on
    # machines that happened to have numpy. Rule: a third-party import must be declared in pyproject.toml (core or an
    # extra), or sit inside a try/except ImportError (a genuinely optional module with a fallback).
    import ast, glob, os, re, sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    toml = open(os.path.join(root, 'pyproject.toml'), encoding='utf-8').read()
    declared = set()
    for spec in re.findall(r'"([A-Za-z0-9_.-]+)\s*(?:[<>=!~][^"]*)?"', toml.split('dependencies', 1)[1].split('[project.urls]')[0] + toml.split('[project.optional-dependencies]', 1)[1]):
        declared.add({'pillow': 'PIL', 'braille-art': 'brailleart'}.get(spec.lower(), spec.lower().replace('-', '_')))
    def guarded(node, parents):
        while node in parents:
            node = parents[node]
            if isinstance(node, ast.Try) and any(h.type is None or any(n in ast.dump(h.type) for n in ('ImportError', 'ModuleNotFoundError', 'Exception')) for h in node.handlers): return True
        return False
    bad = []
    for path in sorted(glob.glob(os.path.join(root, 'dwarvenmodeller', '*.py'))):
        tree = ast.parse(open(path, encoding='utf-8').read()); parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        for node in ast.walk(tree):
            names = [a.name.split('.')[0] for a in node.names] if isinstance(node, ast.Import) else ([node.module.split('.')[0]] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [])
            for n in names:
                if n not in sys.stdlib_module_names and n != 'dwarvenmodeller' and n not in declared and not guarded(node, parents):
                    bad.append(f'{os.path.basename(path)}:{node.lineno} imports {n}')
    assert not bad, f"imported but neither declared in pyproject.toml nor guarded by try/except ImportError: {bad}"


def test_exact_guard_allows_what_only_the_boxes_overlap_and_refuses_real_overlaps():
    # FIX-07: the guard compared boxes, so it refused a bead in the empty hole of a ring and anything near a sphere's
    # corner. It now compares the real triangle meshes. Surfaces that only TOUCH are not an overlap.
    from dwarvenmodeller.ops import _find_intersections as hit
    ring = 'torus id=ring outer_radius=3 inner_radius=0.5'
    assert hit(_guard_scene(ring, 'sphere id=p radius=0.5 at=0,0,0'), 'p') == []            # in the hole, touching nothing
    assert hit(_guard_scene(ring, 'sphere id=p radius=0.5 at=1.5,0,0'), 'p') == []          # still clear of the tube
    assert hit(_guard_scene(ring, 'sphere id=p radius=0.5 at=3,0,0'), 'p') == ['ring']      # in the tube
    assert hit(_guard_scene(ring, 'sphere id=p radius=0.5 at=2.8,0,0.3'), 'p') == ['ring']
    # a sphere's bounding box has empty corners: a small cube in the corner of the box does not touch the sphere
    assert hit(_guard_scene('sphere id=s radius=2', 'cube id=c width=0.4 height=0.4 depth=0.4 at=1.7,1.7,1.7'), 'c') == []
    # real overlaps between curved shapes
    assert hit(_guard_scene('sphere id=a radius=1', 'sphere id=b radius=1 at=1.5,0,0'), 'b') == ['a']
    assert hit(_guard_scene('sphere id=a radius=1', 'sphere id=b radius=1 at=2.5,0,0'), 'b') == []


def test_exact_guard_agrees_with_analytic_overlap_for_random_spheres_and_cubes():
    # An oracle that is not DM: sphere/sphere, box/box and sphere/box overlap have closed forms. 150 random pairs,
    # fixed seed; pairs too close to the borderline (tessellated spheres are inscribed polyhedra) are skipped.
    import random, sys, os
    sys.path.insert(0, os.path.dirname(__file__)); import overlap_oracle as oo
    from dwarvenmodeller.ops import _find_intersections as hit
    rnd = random.Random(20261021); judged = 0
    for _ in range(150):
        a, b = oo.random_shape(rnd, 'a'), oo.random_shape(rnd, 'b'); g = oo.clearly_decided(a, b)
        if g is None: continue
        judged += 1
        assert (hit(_guard_scene(a['spec'], b['spec']), 'b') == ['a']) == (g < 0), (g, a['spec'], b['spec'])
    assert judged > 100, judged


def test_exact_guard_treats_touching_as_not_overlapping_and_a_sliver_as_overlapping():
    from dwarvenmodeller.ops import _find_intersections as hit
    cube = lambda i, at: f'cube id={i} width=2 height=2 depth=2 at={at}'
    assert hit(_guard_scene(cube('a', '0,0,0'), cube('b', '2,0,0')), 'b') == []              # flush face to face
    assert hit(_guard_scene(cube('a', '0,0,0'), cube('b', '2,1,1')), 'b') == []              # flush, shifted sideways
    assert hit(_guard_scene(cube('a', '0,0,0'), cube('b', '2,2,2')), 'b') == []              # sharing only a corner
    assert hit(_guard_scene(cube('a', '0,0,0'), cube('b', '1.9,0,0')), 'b') == ['a']         # 0.1 deep
    assert hit(_guard_scene(cube('a', '0,0,0'), cube('b', '1.999,0,0')), 'b') == ['a']       # a thin sliver still counts


def test_exact_guard_finds_overlaps_with_no_vertex_inside_the_other_shape():
    from dwarvenmodeller.ops import _find_intersections as hit
    # two crossing blades: every vertex of each is outside the other, only edges pass through faces
    cross = _guard_scene('cube id=a width=4 height=0.2 depth=0.2', 'cube id=b width=0.3 height=4 depth=0.3')
    assert hit(cross, 'b') == ['a']
    # a thin blade through the middle of a big sphere, ends poking out the far sides
    assert hit(_guard_scene('sphere id=s radius=1', 'cube id=r width=5 height=0.1 depth=0.1'), 'r') == ['s']


def test_exact_guard_finds_one_shape_entirely_inside_another():
    from dwarvenmodeller.ops import _find_intersections as hit
    assert hit(_guard_scene('sphere id=big radius=3', 'sphere id=small radius=0.5'), 'small') == ['big']
    assert hit(_guard_scene('sphere id=big radius=3', 'sphere id=small radius=0.5'), 'big') == ['small']
    assert hit(_guard_scene('sphere id=big radius=3', 'sphere id=small radius=0.5 at=0,2.9,0'), 'small') == ['big']   # inside, near the wall


def test_overlap_guard_boxes_match_the_real_size_of_every_shape():
    # FIX-16: _obb_from_object read only width/height/depth or radius (halved), so only the cube was right: a torus
    # was a 1x1x1 cube, spheres half size, a prism ignored its length. Oracle: analytic extents, not DM's own mesh.
    from dwarvenmodeller.ops import _obb_from_object
    cases = (('sphere radius=1', (1, 1, 1)), ('cube width=2 height=4 depth=6', (1, 2, 3)),
             ('torus outer_radius=3 inner_radius=0.5', (3.5, 0.5, 3.5)), ('cylinder radius=2 height=5', (2, 2.5, 2)),
             ('cone base_radius=2 height=4', (2, 2, 2)), ('capsule radius=1 height=6', (1, 4, 1)),
             ('prism sides=6 radius=2 length=8', (2, 4, 1.732)))
    for spec, true in cases:
        sc = dm.Scene.new(); v, kw = dm.parse_op('add type=' + spec + ' id=o'); dm.OPERATIONS[v](sc, kw)
        _, half, _ = _obb_from_object(sc.find_object('o'), sc.world_matrix_of('o'))
        assert all(abs(h - t) <= 0.06 * t for h, t in zip(half, true)), f"{spec}: guard box {half}, real {true}"


def test_overlap_refusals_say_how_the_check_works_and_how_to_override():
    # The guard compares the real triangle meshes (a box test is only the cheap first look); say so, and how to override.
    import pytest
    for op, kw in ((dm.op_move, {'to': '0,0,0'}), (dm.op_rotate, {'z': '45'})):
        sc = dm.Scene.new()
        for spec in ('cube id=a width=2 height=2 depth=2', 'cube id=b width=2 height=2 depth=2 at=2.2,0,0' if op is dm.op_rotate else 'cube id=b width=2 height=2 depth=2 at=9,0,0'):
            v, k = dm.parse_op('add type=' + spec); k['force'] = 'true'; dm.OPERATIONS[v](sc, k)
        with pytest.raises(ValueError) as e: op(sc, {'target': 'b', **kw})
        m = str(e.value)
        assert 'would intersect a' in m and 'force=true' in m and 'triangle mesh' in m and 'touch' in m and 'bounding box' not in m, m


def test_cached_guard_bounds_equal_freshly_measured_bounds_for_every_sample_object():
    import os
    from dwarvenmodeller.ops import _local_bounds, _measure_bounds, _GEOMETRY_CACHE
    d = os.path.expanduser('~/.local/share/dwarvenmodeller/samples')
    names = [f for f in sorted(os.listdir(d)) if f.endswith('.dms')]
    assert names, 'no sample scenes found'
    for f in names:
        sc = dm.Scene.load(os.path.join(d, f))
        for o in sc.all_objects():
            _GEOMETRY_CACHE.clear()
            assert _local_bounds(o) == _measure_bounds(o) == _local_bounds(o), f"{f}: {o.id}"
    sc = _cube_scene(); o = sc.find_object('a'); before = _local_bounds(o)
    o.params['width'] = '9'                                                  # a parameter change must miss the cache
    assert _local_bounds(o) != before


def test_overlap_guard_catches_real_overlaps_between_non_cube_shapes():
    from dwarvenmodeller.ops import _find_intersections
    def scene(*specs):
        sc = dm.Scene.new()
        for spec in specs:
            v, kw = dm.parse_op('add type=' + spec); kw['force'] = 'true'; dm.OPERATIONS[v](sc, kw)
        return sc
    # two radius-1 spheres 1.5 apart overlap by half a unit; 2.5 apart they do not
    assert _find_intersections(scene('sphere id=s1 radius=1', 'sphere id=s2 radius=1 at=1.5,0,0'), 's2') == ['s1']
    assert _find_intersections(scene('sphere id=s1 radius=1', 'sphere id=s2 radius=1 at=2.5,0,0'), 's2') == []
    # a sphere sitting in the torus tube (x=3) touches it; one far away does not
    assert _find_intersections(scene('torus id=ring outer_radius=3 inner_radius=0.5', 'sphere id=p radius=0.5 at=3,0,0'), 'p') == ['ring']
    assert _find_intersections(scene('torus id=ring outer_radius=3 inner_radius=0.5', 'sphere id=p radius=0.5 at=10,0,0'), 'p') == []
    # an invisible anchor has no volume and must never be reported as something you collided with
    assert _find_intersections(scene('cube id=c width=1 height=1 depth=1', 'null id=anchor'), 'c') == []


def test_roll_clockwise_and_anticlockwise_are_aliases_of_right_and_left():
    # The help advertised clockwise/anticlockwise; they are aliases (clockwise = right, since
    # feedback defines +ve roll as clockwise). The scene-level roll and the per-object roll must agree.
    from dwarvenmodeller.ops import OPERATIONS, call_op
    def roll(sc, **kw): call_op('roll', OPERATIONS['roll'], sc, {k: str(v) for k, v in kw.items()})
    sc = dm.Scene.new(); vp = sc.active_viewpoint(); vp.roll = 0.0
    roll(sc, clockwise=10);          assert vp.roll == 10.0
    roll(sc, anticlockwise=10);      assert vp.roll == 0.0
    roll(sc, clockwise=30, left=10); assert vp.roll == 20.0          # aliases and the originals add up
    roll(sc, right=5, anticlockwise=5); assert vp.roll == 20.0       # and cancel
    sc = _cube_scene(); obj = sc.find_object('a'); obj.transform.rotate.z = 0.0
    roll(sc, target='a', clockwise=15);     assert obj.transform.rotate.z == 15.0
    roll(sc, target='a', anticlockwise=15); assert obj.transform.rotate.z == 0.0


def test_cli_rejects_unknown_parameters_without_touching_the_scene_file():
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 's'); _run_cli(['--new', path]); _run_cli(['--file', path, '--op', 'add type=cube id=a'])
        code, out, err = _run_cli(['--file', path, '--op', 'scale target=a factor=2'])
        assert code == 1 and "unknown parameter 'factor'" in err and 'Nothing was changed' in err
        assert [h.op for h in dm.Scene.load(path + '.dms').history] == ['add type=cube id=a']
        code, out, err = _run_cli(['--file', path, '--op', 'scale target=a uniform=2'])
        assert code == 0
        assert [h.op for h in dm.Scene.load(path + '.dms').history][-1] == 'scale target=a uniform=2'


def test_cli_unknown_operation_suggests_the_closest_name():
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 's'); _run_cli(['--new', path]); _run_cli(['--file', path, '--op', 'add type=cube id=a'])
        code, out, err = _run_cli(['--file', path, '--op', 'mov target=a up=1'])
    assert code == 1 and "Unknown operation 'mov'. Did you mean 'move'?" in err


def test_did_you_mean_is_strict_for_short_words_and_forgiving_for_long_ones():
    from dwarvenmodeller.validation import did_you_mean
    assert did_you_mean('rdius', ['radius', 'height']) == " Did you mean 'radius'?"
    assert did_you_mean('by', ['x', 'y', 'z', 'set']) == ''        # two letters match anything: no noise
    assert did_you_mean('zzzzzz', ['radius', 'height']) == ''
    assert "'braille_render'" in did_you_mean('braille-art', ['braille', 'braille_render'])


def test_export_format_names_forgive_hyphens_and_braille_art_points_at_the_package():
    resolve = dm.exporters._resolve_format
    assert resolve('SVG-Trace') == 'svg_trace' and resolve('png-native') == 'png_native'
    assert resolve('braille-art') == 'braille_render' and resolve('braille_art') == 'braille_render'
    scene = dm.Scene.new()
    with _without(brailleart=True):
        msg = dm.run_export(scene, 'braille-art', '/tmp/x', 64)
    assert msg.startswith("Cannot export 'braille_render'") and 'pip install braille-art' in msg
    try:
        dm.run_export(scene, 'braile', '/tmp/x', 64); assert False
    except ValueError as e:
        assert "Did you mean 'braille'" in str(e)


# -- 0.9.14: a sweep for latent crashes and silent damage (found by fuzzing every input surface) -----
# Every item below reached a user as a raw traceback or as a silently corrupted scene file.

def _tmp_cli_scene(*ops):
    import tempfile, os
    d = tempfile.mkdtemp(); path = os.path.join(d, 's'); _run_cli(['--new', path])
    for op in ops: _run_cli(['--file', path, '--op', op])
    return path


def test_no_name_is_used_without_being_defined():
    # Three crashes (difflib x2, copy) hid in error paths no test reached, because a module had stopped
    # leaking its imports through `from x import *`. pyflakes finds them all statically.
    try:
        from pyflakes import api, messages
    except ImportError:
        return                                                      # a dev dependency; the check runs wherever it is installed
    import ast, glob, importlib, os
    pkg = os.path.dirname(dm.__file__)
    def exports(m):
        mod = importlib.import_module(f'dwarvenmodeller.{m}')
        return set(getattr(mod, '__all__', None) or [n for n in dir(mod) if not n.startswith('_')])
    bad = []
    for f in sorted(glob.glob(os.path.join(pkg, '*.py'))):
        src = open(f, encoding='utf-8').read(); tree = ast.parse(src)
        stars = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and any(a.name == '*' for a in n.names) and n.level == 1]
        provided = set().union(*[exports(m) for m in stars]) if stars else set(); found = []
        api.check(src, f, reporter=type('R', (), {'unexpectedError': lambda s, *a: None, 'syntaxError': lambda s, *a: None,
                                                 'flake': lambda s, m: found.append(m)})())
        for m in found:
            if isinstance(m, messages.UndefinedName) or (isinstance(m, messages.ImportStarUsage) and m.message_args[0] not in provided):
                bad.append(f"{os.path.basename(f)}:{m.lineno} {m.message_args[0]}")
    assert not bad, f"names used but never defined or exported: {bad}"


def test_a_mistyped_object_id_or_primitive_gets_a_suggestion_not_a_traceback():
    path = _tmp_cli_scene('add type=cube id=head', 'add type=cube id=body')
    code, out, err = _run_cli(['--file', path, '--op', 'move target=hed by=1,0,0'])
    assert code == 1 and "No object named 'hed'. Did you mean 'head'?" in err
    code, out, err = _run_cli(['--file', path, '--op', 'add type=cubee id=x'])
    assert code == 1 and "Unknown primitive type 'cubee'. Did you mean 'cube'?" in err


def test_merge_brings_another_scene_in_with_a_namespace():
    import tempfile, os
    a = _tmp_cli_scene('add type=cube id=body'); b = _tmp_cli_scene('add type=sphere id=wheel')
    code, out, err = _run_cli(['--file', a, '--merge', b + '.dms'])
    assert code == 0 and 'Merged 1 object' in out, (out, err)
    assert sorted(o.id for o in dm.Scene.load(a + '.dms').all_objects()) == sorted(['body', next(i for i in [o.id for o in dm.Scene.load(a + '.dms').all_objects()] if i.endswith('::wheel'))])


def test_undo_says_which_operations_it_could_not_replay():
    # Undo used to drop un-replayable history entries silently, then report "Scene reverted and saved".
    from dwarvenmodeller.scene import HistoryEntry
    sc = dm.Scene.new()
    for op in ('add type=cube id=a', 'add type=cube id=b'):
        v, kw = dm.parse_op(op); dm.OPERATIONS[v](sc, kw); sc.history.append(HistoryEntry(op))
    for op in ('frobnicate target=a', 'move target=ghost by=1,0,0', 'add type=sphere id=last'): sc.history.append(HistoryEntry(op))
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), 's'); sc.save(path + '.dms')
    code, out, err = _run_cli(['--file', path, '--undo'])
    assert code == 0 and 'Undone' in out
    assert 'Warning: 2 earlier operations could not be replayed' in err
    assert "frobnicate target=a   (unknown operation 'frobnicate')" in err and 'move target=ghost' in err
    path2 = _tmp_cli_scene('add type=cube id=a', 'add type=cube id=b')             # a clean history must stay quiet
    code, out, err = _run_cli(['--file', path2, '--undo']); assert code == 0 and err == ''


def test_nudging_a_child_of_a_rotated_scaled_parent_moves_it_by_the_world_delta():
    # The parent-aware branch called scene._felt_desc, which does not exist; the AttributeError was swallowed
    # so every child was moved in its parent's local space instead.
    import math
    def build():
        sc = dm.Scene.new()
        for op in ('add type=cube id=p width=2 height=2 depth=2', 'rotate target=p y=40', 'scale target=p uniform=1.5',
                   'add type=cube id=c width=0.5 height=0.5 depth=0.5', 'attach child=c to=p at=0,2,0',
                   'add type=cube id=free width=0.5 height=0.5 depth=0.5'):
            v, kw = dm.parse_op(op); kw.setdefault('force', 'true'); dm.OPERATIONS[v](sc, kw)
        return sc
    for call in ({'right': '1'}, {'up': '0.5'}, {'away': '2'}, {'left': '1', 'toward': '1'}):
        sc = build(); c, free = sc.find_object('c'), sc.find_object('free')
        cb, fb = sc.world_pos(c), sc.world_pos(free)
        dm.op_nudge(sc, {'target': 'c', **call}); dm.op_nudge(sc, {'target': 'free', **call})
        cd = (sc.world_pos(c).x - cb.x, sc.world_pos(c).y - cb.y, sc.world_pos(c).z - cb.z)
        fd = (sc.world_pos(free).x - fb.x, sc.world_pos(free).y - fb.y, sc.world_pos(free).z - fb.z)
        assert all(abs(a - b) < 1e-9 for a, b in zip(cd, fd)), f"{call}: child moved {cd}, a free object moved {fd}"


def test_temp_file_cleanup_ignores_missing_files_but_not_ctrl_c():
    import tempfile, os
    from unittest import mock
    d = tempfile.mkdtemp(); real = os.path.join(d, 'x'); open(real, 'w').write('1')
    dm.exporters._discard_files(real, os.path.join(d, 'never_existed'))      # a missing file is fine
    assert not os.path.exists(real)
    with mock.patch('os.unlink', side_effect=KeyboardInterrupt):             # the old bare `except:` swallowed this
        try:
            dm.exporters._discard_files(real); assert False, 'KeyboardInterrupt must propagate'
        except KeyboardInterrupt:
            pass


def test_frame_sizing_tolerates_malformed_profile_text():
    sc = dm.Scene.new(); dm.op_add(sc, {'type': 'prism', 'id': 'a', 'sides': '5'})
    o = sc.find_object('a'); fallback = sc.world_radius(o)
    for key, bad in (('radius_profile', 'garbage'), ('radius_profile', '0:x,1:2'), ('profile', 'xyz')):
        o.params[key] = bad
        assert sc.world_radius(o) > 0, f"{key}={bad!r}"                      # best-effort sizing: never a crash on bad text
        o.params.pop(key)


def test_image_size_is_checked_with_a_clear_message():
    import tempfile, os
    scene = dm.Scene.new(); dm.op_add(scene, {'type': 'cube', 'id': 'a'}); out = os.path.join(tempfile.mkdtemp(), 'x.png')
    for bad, expect in ((0, 'between 8 and 8192'), (-5, 'between 8 and 8192'), (100000, 'between 8 and 8192'), ('abc', 'whole number')):
        try:
            dm.run_export(scene, 'png_native', out, bad); assert False, bad
        except ValueError as e:
            assert expect in str(e), (bad, str(e))
    path = _tmp_cli_scene('add type=cube id=a')
    code, o, err = _run_cli(['--file', path, '--export', 'format=png size=abc out=/tmp/x.png'])
    assert code == 1 and "size must be a whole number of pixels, got 'abc'" in err
    code, o, err = _run_cli(['--file', path, '--export', 'format=braille_render size=0 out=/tmp/x.txt'])
    assert code == 1 and 'between 8 and 8192' in err


def test_filesystem_trouble_is_one_clear_line():
    code, out, err = _run_cli(['--new', '/no/such/dir/x'])
    assert code == 1 and "Error: cannot access '/no/such/dir/x.dms': No such file or directory." in err and 'Traceback' not in err
    path = _tmp_cli_scene('add type=cube id=a')
    code, out, err = _run_cli(['--file', path, '--export', 'format=obj out=/no/such/dir/x.obj'])
    assert code == 1 and "Export error: cannot access '/no/such/dir/x.obj'" in err


def test_feedback_angles_must_be_finite_numbers_and_a_batch_must_be_text():
    import tempfile, os
    path = _tmp_cli_scene('add type=cube id=a')
    for arg, expect in (('az=abc', 'az must be a number'), ('az=nan', 'az must be a finite number'), ('el=inf', 'el must be a finite number')):
        code, out, err = _run_cli(['--file', path, '--feedback', arg])
        assert code == 1 and expect in err, (arg, err)
    binary = os.path.join(tempfile.mkdtemp(), 'ops.txt'); open(binary, 'wb').write(bytes(range(128, 256)) * 4)
    code, out, err = _run_cli(['--file', path, '--batch', binary])
    assert code == 1 and 'is not a text file' in err


def test_a_command_can_never_store_an_unusable_number():
    # nan, inf and 1e308 were accepted AND SAVED, after which every later command on that scene crashed.
    path = _tmp_cli_scene('add type=cube id=a')
    for op in ('viewpoint yaw=nan', 'viewpoint yaw=inf', 'scale target=a uniform=inf', 'add type=sphere id=s radius=nan',
               'add type=cube id=w width=1e308', 'param target=a width=nan', 'param target=a width=inf', 'param target=a width=1e308'):
        code, out, err = _run_cli(['--file', path, '--op', op])
        assert code == 1 and 'unusable number' in err and 'Nothing was changed' in err, (op, err)
    text = open(path + '.dms', encoding='utf-8').read()
    assert 'nan' not in text.lower().replace('<?xml', '') and 'inf' not in text.lower().replace('info', '')   # nothing was stored
    code, out, err = _run_cli(['--file', path, '--op', 'add type=text id=t content=nan'])          # text stays text
    assert code == 0, err
    code, out, err = _run_cli(['--file', path, '--feedback', '']); assert code == 0                 # scene still usable


def test_an_already_damaged_scene_can_still_be_repaired():
    # The guard compares against what is already in the scene, so a file poisoned by an older version is not locked.
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = dm.Scene.new(); dm.op_add(sc, {'type': 'cube', 'id': 'a'}); sc.find_object('a').params['width'] = 'nan'
    assert 'params' in call_op('param', OPERATIONS['param'], sc, {'target': 'a', 'width': '2'})    # the repair is accepted
    try:
        call_op('param', OPERATIONS['param'], sc, {'target': 'a', 'height': 'nan'}); assert False
    except ValueError as e:
        assert 'unusable number' in str(e)


def test_param_converts_and_validates_numeric_values():
    sc = dm.Scene.new(); dm.op_add(sc, {'type': 'sphere', 'id': 'a'})
    try:
        dm.op_param(sc, {'target': 'a', 'radius': 'abc'}); assert False
    except ValueError as e:
        assert "radius must be a number, got 'abc'" in str(e)
    dm.op_param(sc, {'target': 'a', 'radius': '0.75', 'subdivisions': '2'})
    p = sc.find_object('a').params
    assert p['radius'] == 0.75 and p['subdivisions'] == 2 and isinstance(p['subdivisions'], int)   # stored as numbers


def test_value_errors_never_escape_the_cli_as_a_traceback():
    path = _tmp_cli_scene('add type=cube id=a')
    def boom(*a, **k): raise ValueError('something specific went wrong')
    code, out, err = _run_cli(['--file', path, '--export', 'format=obj out=/tmp/x.obj'], run_export=boom)
    assert code == 1 and 'something specific went wrong' in err and 'Traceback' not in err


def test_intersection_guard_refuses_only_the_overlaps_a_command_creates():
    # The guard tested the END STATE only, so a sphere that already overlapped a cube (made with force=true)
    # could not even be spun in place: "Rotation refused: 's' would intersect c", which was false.
    from dwarvenmodeller.ops import OPERATIONS, parse_op, call_op
    def run(sc, op):
        v, kw = parse_op(op)
        try: call_op(v, OPERATIONS[v], sc, kw); return None
        except ValueError as e: return str(e)
    sc = dm.Scene.new()
    for op in ('add type=cube id=c width=2 height=2 depth=2', 'add type=sphere id=s radius=0.8', 'move target=s to=1,0,0 force=true',
               'add type=cube id=far width=1 height=1 depth=1', 'move target=far to=10,0,0'):
        assert run(sc, op) is None, op
    for op in ('rotate target=s y=10 x=20', 'move target=s by=0.01,0,0', 'move target=s by=-1,0,0'):
        assert run(sc, op) is None, f"{op} only touches an overlap that already existed"
    assert 'would intersect far' in run(sc, 'move target=s to=10,0,0')               # a NEW overlap is still refused
    assert 'would intersect c' in run(sc, 'move target=far to=1,0.5,0')              # so is pushing a clean object in
    assert run(sc, 'move target=far to=1,0.5,0 force=true') is None                   # and force=true still overrides


def test_vector_svg_exporter_draws_small_shapes_and_keeps_the_camera_side():
    # export_svg (the dependency-free vector exporter) said "Nothing visible" for any scene whose shapes were
    # smaller than a few units: its "tiny face" cull used an absolute 2.0 in world units. And its back-face
    # cull kept the FAR side of every solid, contradicting its own shading.
    import re, tempfile, os
    def polys(ptype, az, el):
        sc = dm.Scene.new(); dm.op_add(sc, {'type': ptype, 'id': 'a'})
        vp = sc.active_viewpoint(); vp.az = az; vp.el = el
        msg = dm.export_svg(sc, os.path.join(tempfile.mkdtemp(), 'x.svg'))
        m = re.search(r'\((\d+) polygons\)', msg); assert m, msg
        return int(m.group(1))
    assert polys('cube', 180.0, 25.0) == 2        # front and top, each merged from two triangles
    assert polys('cube', 30.0, 40.0) == 3         # three faces of a cube are visible at once, never more
    for ptype in ('sphere', 'cylinder', 'cone', 'tetrahedron', 'octahedron', 'icosahedron', 'dodecahedron', 'capsule', 'torus'):
        assert polys(ptype, 180.0, 25.0) > 0, ptype


# -- 0.9.14: the words in --feedback must agree with the picture ------------------------------------
# The felt-position text carried a private copy of the view rotation with the azimuth sign flipped, so 8 of
# 20 "to your left / near side" descriptions disagreed with what every renderer drew, including at yaw 180,
# DM's DEFAULT view. A blind user reads only the words, so the PICTURE is the oracle here.

def _felt_words(path):
    import re
    code, out, err = _run_cli(['--file', path, '--feedback', ''])
    assert code == 0, err
    felt, cur = {}, None
    for line in out.splitlines():
        m = re.match(r"^(\w+)  \(\w+\)", line)
        if m: cur = m.group(1)
        m = re.search(r"Felt position: (.*)\.$", line)
        if m and cur: felt[cur] = set(m.group(1).split(', ')); cur = None
    return felt


def _picture_scene(placements, yaw, pitch=0, focus=None):
    """A scene of coloured spheres at given world positions, viewed from yaw; returns (path, native PNG pixels)."""
    import tempfile, os
    from PIL import Image
    sc = dm.Scene.new()
    for name, (pos, colour, radius) in placements.items():
        dm.op_add(sc, {'type': 'sphere', 'id': name, 'radius': str(radius)})
        dm.op_move(sc, {'target': name, 'to': ','.join(str(c) for c in pos), 'force': 'true'}); dm.op_color(sc, {'target': name, 'fill': colour})
    f = f" focus={focus[0]},{focus[1]},{focus[2]}" if focus else ''
    v, kw = dm.parse_op(f"viewpoint yaw={yaw} pitch={pitch}{f}"); dm.OPERATIONS[v](sc, kw)
    d = tempfile.mkdtemp(); path = os.path.join(d, 's'); sc.save(path + '.dms')
    dm.run_export(sc, 'png_native', os.path.join(d, 'p.png'), 256)
    return path, Image.open(os.path.join(d, 'p.png')).convert('RGB')


def _centroid(img, hue):
    """Centroid of the pixels of one colour. The renderer SHADES surfaces, so a blue sphere is never exactly
    (0, 0, 255); classify by dominant hue instead of matching an exact colour."""
    is_hue = {'red':    lambda r, g, b: r > 70 and g < 0.45 * r and b < 0.45 * r,
              'blue':   lambda r, g, b: b > 70 and r < 0.45 * b and g < 0.45 * b,
              'green':  lambda r, g, b: g > 70 and r < 0.45 * g and b < 0.45 * g,
              'yellow': lambda r, g, b: r > 70 and g > 70 and b < 0.45 * min(r, g)}[hue]
    px = img.load(); xs, ys = [], []
    for y in range(img.height):
        for x in range(img.width):
            if is_hue(*px[x, y]): xs.append(x); ys.append(y)
    assert xs, f"no {hue} pixels in the picture"
    return sum(xs) / len(xs), sum(ys) / len(ys)


def test_felt_left_right_and_up_down_agree_with_the_picture_at_every_yaw():
    for yaw in (0, 90, 180, 270):
        # Side by side on screen needs the pair on the axis that is HORIZONTAL in this view: east-west at yaw 0 and
        # 180, north-south at 90 and 270 (there east-west points along the line of sight and one sphere hides the other).
        a, b = ((5, 0, 0), (-5, 0, 0)) if yaw in (0, 180) else ((0, 0, 5), (0, 0, -5))
        path, img = _picture_scene({'one': (a, '#ff0000', 0.8), 'two': (b, '#0000ff', 0.8),
                                    'high': ((0, 5, 0), '#00ff00', 0.8), 'low': ((0, -5, 0), '#ffff00', 0.8)}, yaw)
        felt = _felt_words(path)
        ox, oy = _centroid(img, 'red'); tx, ty = _centroid(img, 'blue')
        hx, hy = _centroid(img, 'green'); lx, ly = _centroid(img, 'yellow')
        one_left = ox < tx
        assert abs(ox - tx) > 20, f"yaw {yaw}: the pair should be clearly side by side"
        assert ('to your left' in felt['one']) == one_left and ('to your right' in felt['one']) != one_left, f"yaw {yaw}: {felt['one']}, picture says left={one_left}"
        assert ('to your right' in felt['two']) == one_left and ('to your left' in felt['two']) != one_left, f"yaw {yaw}: {felt['two']}"
        assert 'above centre' in felt['high'] and 'below centre' in felt['low'] and hy < ly


def test_felt_near_and_far_agree_with_which_object_the_picture_draws_on_top():
    for yaw, a, b in ((0, (0, 0, -4), (0, 0, 4)), (180, (0, 0, -4), (0, 0, 4)), (90, (-4, 0, 0), (4, 0, 0)), (270, (-4, 0, 0), (4, 0, 0))):
        path, img = _picture_scene({'ra': (a, '#ff0000', 2), 'rb': (b, '#0000ff', 2)}, yaw)
        felt = _felt_words(path); r, g, bl = img.getpixel((img.width // 2, img.height // 2))
        nearer, further = ('ra', 'rb') if r > bl else ('rb', 'ra')    # the nearer sphere is drawn on top
        assert 'near side' in felt[nearer] and 'far side' in felt[further], f"yaw {yaw}: {felt}, nearer is {nearer}"


def test_felt_position_is_measured_from_the_view_centre_and_honours_pitch():
    # Positions were taken from the world origin, so "above centre" was wrong whenever the view was centred elsewhere.
    path, img = _picture_scene({'here': ((4, 0, 0), '#ff0000', 0.5), 'beside': ((5.5, 0, 0), '#0000ff', 0.5), 'top': ((4, 5, 0), '#00ff00', 0.5)},
                               yaw=0, focus=(4, 0, 0))
    felt = _felt_words(path)
    assert felt['here'] == {'at centre of scene'}                       # the focus point IS the centre
    assert 'to your right' in felt['beside'] and 'above centre' in felt['top']
    path, img = _picture_scene({'far_up': ((0, 6, 0), '#ff0000', 0.5), 'anchor': ((0, 0, 0), '#0000ff', 0.5)}, yaw=180, pitch=60)
    felt = _felt_words(path)                                            # tilted view from above: 'up' is still up on screen
    _, ay = _centroid(img, 'blue'); _, fy = _centroid(img, 'red')
    assert ('above centre' in felt['far_up']) == (fy < ay)


# -- 0.9.14: --feedback tells the truth about size, direction, the map and the camera -----------------
def _feedback_text(scene):
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), 's'); scene.save(path + '.dms')
    code, out, err = _run_cli(['--file', path, '--feedback', '']); assert code == 0, err
    return out


def test_feedback_states_real_dimensions_not_a_bounding_radius():
    # A capsule built with radius 1.3 read as "radius 4.50" (its bounding reach), a cylinder of radius 3 as
    # "radius 3.61", and none of them said how long they were.
    sc = dm.Scene.new()
    for op in ('add type=capsule id=cap radius=1.3 height=6.4', 'add type=cylinder id=cyl radius=3 height=4',
               'add type=torus id=tor', 'add type=cone id=con base_radius=1 top_radius=0 height=2'):
        v, kw = dm.parse_op(op); kw['force'] = 'true'; dm.OPERATIONS[v](sc, kw)
    for i, o in enumerate(('cap', 'cyl', 'tor', 'con')):
        dm.op_move(sc, {'target': o, 'to': f'{i * 12},0,0', 'force': 'true'})
    out = ' '.join(_feedback_text(sc).split())      # long lines may wrap: compare the words, not the line breaks
    assert 'Dimensions: 9.00 long overall (a 6.40 straight section plus two rounded ends of radius 1.30), 2.60 across.' in out
    assert 'Dimensions: 4.00 tall, radius 3.00 (6.00 across).' in out
    assert 'ring radius 2.00 (measured to the middle of the tube), tube radius 0.50, so 5.00 across and 1.00 thick' in out
    assert 'Dimensions: 2.00 tall, ending in a point, base radius 1.00.' in out
    assert 'radius 4.50' not in out and 'radius 3.61' not in out
    assert 'it reaches 4.50 from its centre' in out                            # the bounding reach, honestly named


def test_feedback_axis_direction_agrees_with_the_picture():
    # "which way does the rod point" must match what is drawn: compare the words with where the top and bottom
    # halves of the rod land in the native render.
    import tempfile, os
    from PIL import Image
    for yaw, leans in ((180, 'to your right'), (0, 'to your left')):
        sc = dm.Scene.new()
        dm.op_add(sc, {'type': 'capsule', 'id': 'rod', 'radius': '0.6', 'height': '5'}); dm.op_color(sc, {'target': 'rod', 'fill': '#ff0000'})
        dm.op_rotate(sc, {'target': 'rod', 'z': '25'})
        v, kw = dm.parse_op(f'viewpoint yaw={yaw} pitch=0'); dm.OPERATIONS[v](sc, kw)
        out = _feedback_text(sc)
        assert 'Axis: runs up and down; its upper end leans ' + leans in out, (yaw, out)
        assert '(world direction -0.42, 0.91, 0.00)' in ' '.join(out.split())      # (-sin 25, cos 25, 0), exact; the line may wrap
        p = os.path.join(tempfile.mkdtemp(), 'p.png'); dm.run_export(sc, 'png_native', p, 256)
        img = Image.open(p).convert('RGB'); px = img.load()
        pts = [(x, y) for y in range(img.height) for x in range(img.width) if px[x, y][0] > 70 and px[x, y][1] < 40]
        mid = sum(y for _, y in pts) / len(pts)
        top = [x for x, y in pts if y < mid]; bottom = [x for x, y in pts if y >= mid]
        top_is_right = sum(top) / len(top) > sum(bottom) / len(bottom)
        assert top_is_right == (leans == 'to your right'), f"yaw {yaw}: the picture disagrees with the words"


def test_a_cone_says_where_its_tip_points():
    sc = dm.Scene.new()
    dm.op_add(sc, {'type': 'cone', 'id': 'c', 'base_radius': '1', 'top_radius': '0', 'height': '2'})
    dm.op_rotate(sc, {'target': 'c', 'z': '180'})
    out = _feedback_text(sc)
    assert 'Its tip points straight down.' in out


def test_map_labels_are_unique_and_keyed():
    # idx_prox, idx_mid and idx_tip were all drawn as "IDX_", and palm/thumb collided into "PALMT".
    sc = dm.Scene.new()
    for i, oid in enumerate(('idx_prox', 'idx_mid', 'idx_tip', 'palm')):
        dm.op_add(sc, {'type': 'sphere', 'id': oid, 'radius': '0.5'}); dm.op_move(sc, {'target': oid, 'to': f'{i * 3},0,0', 'force': 'true'})
    text = dm.text_layout_summary(sc)
    assert 'IDX_' not in text
    assert 'Numbered because their first letters clash: IDX1 = idx_prox, IDX2 = idx_mid, IDX3 = idx_tip.' in text
    assert 'PALM' in text and 'PALM =' not in text                              # a unique label needs no numbering


def test_camera_wording_is_honest():
    # vp.scale is a ZOOM factor: it was printed as "distance=1.0" and "Scene is 1.0 units away".
    out = _feedback_text(_cube_scene())
    assert 'zoom=' in out and 'Zoom 1.0 (a bigger number is closer).' in out
    assert 'units away' not in out and 'distance=' not in out
    assert 'View model: orthographic' in out and '45 degree perspective camera' in ' '.join(out.split())     # the line may wrap
    assert 'Turned half way round (180°).' in out and 'Yaw right 180' not in out

if __name__ == '__main__':
    tests = [v for k,v in sorted(globals().items()) if k.startswith('test_')]
    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"  OK  {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  ERR {t.__name__}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)


def test_a_documented_parameter_that_does_not_apply_is_not_called_unknown_or_suggested_back():
    # `add type=cube size=2`: size is documented for add (text only). It used to be called "unknown" and the hint
    # offered the same word back ("Did you mean 'size'?").
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _cube_scene()
    try:
        call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'q', 'size': '2'}); assert False, 'size must be rejected'
    except ValueError as e:
        msg = str(e)
    assert "unknown parameter 'size'" not in msg and "Did you mean 'size'" not in msg, msg
    assert "'size' does not apply" in msg and 'Nothing was changed' in msg, msg
    try:                                                     # a genuinely unknown name keeps the old wording and hint
        call_op('scale', OPERATIONS['scale'], sc, {'target': 'a', 'unifrom': '2'}); assert False
    except ValueError as e:
        assert "unknown parameter 'unifrom'" in str(e) and "Did you mean 'uniform'" in str(e), str(e)


def test_syscheck_lists_each_format_once_per_tool():
    code, out, err = _run_cli(['--syscheck'])
    for line in out.splitlines():
        if 'Used by:' in line:
            used = [u.strip() for u in line.split('Used by:')[1].rstrip('.').split(',')]
            assert len(used) == len(set(used)), line


# -- Design principle: you are a sculptor, the clay turns, you never move (inverse of CAD). --
# A camera position (viewpoint pos=) contradicts that, made POV-Ray disagree with the native picture, and put exported
# cameras out of frame. It is removed; only the clay turns (yaw, pitch, roll), zoom and focus remain.

def test_viewpoint_has_no_camera_position():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    from dwarvenmodeller.scene import Viewpoint
    assert not hasattr(Viewpoint(), 'pos')
    try:
        call_op('viewpoint', OPERATIONS['viewpoint'], _cube_scene(), {'yaw': '10', 'pos': '1,2,3'}); assert False, 'pos must be refused'
    except ValueError as e:
        assert "unknown parameter 'pos'" in str(e) and 'Nothing was changed' in str(e), str(e)
    from dwarvenmodeller.ops import op_viewpoint
    assert 'pos=' not in op_viewpoint.__doc__ and 'exact position' not in op_viewpoint.__doc__


def test_an_old_file_carrying_pos_loads_and_looks_exactly_like_one_without(tmp_path):
    # Files saved before pos was removed may hold pos="x,y,z" on the viewpoint. They must still load, ignore it,
    # give the same picture and the same exported camera as the clean file, and drop it on the next save.
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.scene import Scene
    sc = _cube_scene(); sc.viewpoints[0].az = 330.0; sc.viewpoints[0].el = 25.0
    clean = tmp_path / 'clean.dms'; sc.save(str(clean))
    text = clean.read_text(encoding='utf-8'); assert '<viewpoint ' in text
    old = tmp_path / 'old.dms'; old.write_text(text.replace('<viewpoint ', '<viewpoint pos="10.0,5.0,-20.0" ', 1), encoding='utf-8')
    assert 'pos="10.0,5.0,-20.0"' in old.read_text(encoding='utf-8')
    a, b = Scene.load(str(clean)), Scene.load(str(old))
    assert not hasattr(b.active_viewpoint(), 'pos')
    assert ex._camera_position(a, a.active_viewpoint()) == ex._camera_position(b, b.active_viewpoint())
    for name, fn in (('gltf', ex.export_gltf), ('png', ex.export_png_native), ('pov', ex.export_povray)):
        pa, pb = tmp_path / f'a.{name}', tmp_path / f'b.{name}'
        fn(a, str(pa)); fn(b, str(pb))
        ta, tb = pa.read_bytes(), pb.read_bytes()
        if name == 'pov': ta, tb = [t.split(b'\n', 1)[1] for t in (ta, tb)]       # first line is a timestamp
        assert ta == tb, f'{name} differs between a file with and without pos'
    resaved = tmp_path / 'resaved.dms'; b.save(str(resaved))
    assert 'pos=' not in resaved.read_text(encoding='utf-8')


def test_viewpoint_help_states_the_real_default_once():
    # The help claimed two different defaults (yaw=180 pitch=0, and yaw=330 pitch=25) and listed the starting points twice;
    # a new scene really starts at yaw=180 pitch=25.
    import re
    from dwarvenmodeller.ops import op_viewpoint
    from dwarvenmodeller.scene import Viewpoint
    doc, real = op_viewpoint.__doc__, Viewpoint()
    assert doc.count('Common starting points') == 1, 'the starting points must be listed once'
    claims = re.findall(r'default[^\n]*?(?:yaw|az)=(\d+)\s+(?:pitch|el)=(\d+)', doc, re.I)
    assert claims, 'the help must say what the default is'
    for yaw, pitch in claims:
        assert (float(yaw), float(pitch)) == (real.az, real.el), (yaw, pitch, real.az, real.el)


# -- CLI conveniences: --list-ops, plain-word zoom, no quotes, short --export, --syscheck --------------

def test_doctor_still_works_as_a_hidden_alias_of_syscheck():
    import subprocess, sys
    a = _run_cli(['--syscheck']); b = _run_cli(['--doctor'])
    assert a == b and a[0] == 0 and 'environment check' in a[1], (a[0], b[0])
    out = subprocess.run([sys.executable, '-m', 'dwarvenmodeller', '--help'], capture_output=True, text=True).stdout
    assert '--syscheck' in out and 'doctor' not in out.lower() and '--list-ops' in out       # the real name is shown, the old one is not


def test_list_ops_is_a_short_plain_list_of_every_operation():
    import re
    from dwarvenmodeller.ops import OPERATIONS, OP_SUMMARIES, op_groups
    groups = op_groups()
    assert set(OP_SUMMARIES) == {primary for primary, _, _ in groups}, 'every operation needs exactly one summary'
    for primary, summary in OP_SUMMARIES.items():
        assert 8 <= len(summary) <= 50 and summary.isascii() and '--' not in summary, (primary, summary)
    code, out, err = _run_cli(['--list-ops'])
    assert code == 0 and err == ''
    lines = [l for l in out.splitlines()[1:] if l.strip()]            # the first line is the version banner
    assert len(lines) == len(groups), 'one line per operation'
    words = set(re.findall(r'[a-z_]+', out))
    assert set(OPERATIONS) <= words, set(OPERATIONS) - words           # every name, aliases included
    assert all(len(l) <= 79 and l.isascii() for l in lines), [l for l in lines if len(l) > 79 or not l.isascii()]
    assert len(lines) * 8 < len(_run_cli(['--help-ops'])[1].splitlines()), 'the list must be far shorter than --help-ops'
    code, out, err = _run_cli(['--list-ops', '--file', '/no/such/file.dms'])    # needs no scene
    assert code == 0


def test_zoom_takes_plain_words_and_signed_numbers():
    from dwarvenmodeller.ops import OPERATIONS, call_op, parse_op
    def ratio(text):
        sc = _cube_scene(); before = sc.active_viewpoint().scale
        verb, kw = parse_op(text); call_op(verb, OPERATIONS[verb], sc, kw)
        return sc.active_viewpoint().scale / before
    cases = {'zoom in=3': 3, 'zoom out=3': 1/3, 'zoom in 7': 7, 'zoom out 7': 1/7, 'zoom 7': 7, 'zoom +7': 7,
             'zoom -7': 1/7, 'zoom 2.5': 2.5, 'zoom -2.5': 1/2.5, 'zoom in': 2, 'zoom out': 1/2}
    for text, want in cases.items(): assert abs(ratio(text) - want) < 1e-9, (text, ratio(text), want)
    assert ratio('zoom 0') == 1                                          # says why, changes nothing
    for bad in ('zoom sideways', 'zoom in 7 8', 'zoom in x'):
        try: ratio(bad); assert False, f'{bad!r} must be refused'
        except ValueError as e: assert 'zoom' in str(e), (bad, str(e))


def test_op_and_export_need_no_quotes_and_export_needs_no_format_word():
    import tempfile, os
    from dwarvenmodeller.scene import Scene
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's'); f = p + '.dms'; _run_cli(['--new', p])
        assert _run_cli(['-f', f, '-o', 'add', 'type=cube', 'id=a'])[0] == 0
        assert _run_cli(['-f', f, '-o', 'add', 'type=text', 'id=t', 'content=hello world'])[0] == 0     # a spaced value survives
        text = [o for o in Scene.load(f).all_objects() if o.id == 't'][0]; assert text.params['content'] == 'hello world'
        code, out, err = _run_cli(['-f', f, '-o', 'zoom', 'in', '3']); assert code == 0 and 'scale now 3.0' in out, (out, err)
        code, out, err = _run_cli(['-f', f, '-o', 'zoom', '-3']);       assert code == 0 and 'scale now 1.0' in out, (out, err)
        assert _run_cli(['-f', f, '-o', 'move target=a up=1'])[0] == 0                                    # the quoted form still works
        o1 = os.path.join(d, 'x.obj')
        code, out, err = _run_cli(['-f', f, '-e', 'obj', f'out={o1}', '--feedback'])
        assert code == 0 and os.path.exists(o1) and out.index('Exported OBJ') < out.index('Scene Report'), (out[:300], err)
        o2 = os.path.join(d, 'y.obj'); assert _run_cli(['-f', f, '--export', f'format=obj out={o2}'])[0] == 0 and os.path.exists(o2)
        for argv in (['-f', f, '--export'], ['--export'], ['-f', f, '-e', 'format=']):                   # an empty request lists the formats
            code, out, err = _run_cli(argv)
            assert code == 0 and err == '' and all(w in out for w in ('obj', 'png', 'gltf', 'svg')), (argv, code, out, err)
        assert all(l.strip() for l in out.splitlines()[1:] if l)                                           # one format per line, plain
        code, out, err = _run_cli(['-f', f, '-e', 'bogus'])
        assert code == 1 and 'bogus' in err and 'obj' in err, (code, out, err)


def test_export_and_feedback_run_in_the_order_typed_whichever_way_export_is_spelled():
    # Only the long --export was recognised when ordering, so with the short -e the feedback always ran first.
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's'); f = p + '.dms'; _run_cli(['--new', p]); _run_cli(['-f', f, '-o', 'add', 'type=cube', 'id=a'])
        for flag in ('-e', '--export'):
            o = os.path.join(d, 'x.obj')
            _, out, _ = _run_cli(['-f', f, flag, 'obj', f'out={o}', '--feedback'])
            assert out.index('Exported OBJ') < out.index('Scene Report'), (flag, 'export typed first must run first')
            _, out, _ = _run_cli(['-f', f, '--feedback', flag, 'obj', f'out={o}'])
            assert out.index('Scene Report') < out.index('Exported OBJ'), (flag, 'feedback typed first must run first')


# -- push and pull were confusing aliases: push zoomed the view, pull pressed clay IN. Retired; dent is the name. ----------

def test_push_is_retired_pull_is_a_new_gesture_and_old_scenes_still_undo():
    import re, tempfile, os
    from dwarvenmodeller.ops import OPERATIONS, RETIRED_OPS
    from dwarvenmodeller.scene import Scene, HistoryEntry
    assert 'push' not in OPERATIONS and set(RETIRED_OPS) == {'push'}
    assert 'pull' in OPERATIONS and 'dent' in OPERATIONS and 'zoom' in OPERATIONS
    assert not re.search(r'\bpush\b', _run_cli(['--list-ops'])[1]), '--list-ops must not name push as an operation'
    helptext = _run_cli(['--help-ops'])[1]
    assert 'dent target=<id> into=<id>' in helptext and 'pull target=<id> into=' not in helptext
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's'); f = p + '.dms'; _run_cli(['--new', p])
        _run_cli(['-f', f, '-o', 'add', 'type=cube', 'id=a']); _run_cli(['-f', f, '-o', 'add', 'type=cube', 'id=b'])
        code, out, err = _run_cli(['-f', f, '-o', 'push', 'in=2'])
        assert code == 1 and "retired" in err and "'zoom'" in err and 'Nothing' not in out, (code, err)
        code, out, err = _run_cli(['-f', f, '-o', 'pull', 'target=a', 'into=b'])          # the OLD pull: told where it went
        assert code == 1 and "'dent'" in err and 'into' in err, (code, err)
        sc = Scene.load(f)                                                                 # an old history must still undo
        for text in ('push in=2', 'pull target=a into=b depth=0.5', 'pull target=a up=1', 'comment text=last'): sc.history.append(HistoryEntry(text))
        sc.save(f)
        code, out, err = _run_cli(['-f', f, '--undo'])
        assert code == 0, (code, out, err)
        after = Scene.load(f); ops = [h.op for h in after.history]
        assert any(o.startswith('zoom in=2') for o in ops) and any(o.startswith('dent target=a') for o in ops), ops
        assert any(o.startswith('pull target=a up=1') for o in ops), 'a NEW pull must stay a pull'
        assert not any(o.startswith('push') or o.startswith('pull target=a into') for o in ops), ops


def test_a_reader_that_stops_early_is_not_an_error():
    # `dm -f scene --feedback | head -1`: head closing the pipe is the reader's choice. It used to print
    # "Error: cannot access: Broken pipe." and exit 1, because a closed pipe is an OSError.
    import subprocess, sys, shlex, tempfile, os
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, 'big.dms')
        _run_cli(['--new', os.path.join(d, 'big')])
        for i in range(60): _run_cli(['-f', f, '-o', 'add', 'type=cube', f'id=c{i}', 'at=%d,0,0' % (i * 3)])
        for flag in ('--feedback', '--list'):
            cmd = f"{shlex.quote(sys.executable)} -m dwarvenmodeller -f {shlex.quote(f)} {flag} | head -1; exit ${{PIPESTATUS[0]}}"
            r = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True)
            assert r.stderr == '' and r.returncode == 0, (flag, r.returncode, r.stderr[:200])


def test_zoom_is_recorded_in_the_form_every_version_can_replay():
    # `zoom in 3` / `zoom -2` / `zoom 4` were stored in history exactly as typed. An older DM replaying that history on --undo
    # ignored them without a word (a scene that should end at zoom 6.0 ended at 1.0). History now keeps the keyword form.
    import tempfile, os
    from dwarvenmodeller.ops import parse_op
    from dwarvenmodeller.scene import Scene
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's'); f = p + '.dms'; _run_cli(['--new', p]); _run_cli(['-f', f, '-o', 'add', 'type=cube', 'id=a'])
        for words in (['zoom', 'in', '3'], ['zoom', '-2'], ['zoom', '4'], ['zoom', 'out'], ['zoom', 'in=5'], ['move', 'target=a', 'up=1']):
            assert _run_cli(['-f', f, '-o', *words])[0] == 0, words
        recorded = [h.op for h in Scene.load(f).history]
        assert recorded[1:] == ['zoom in=3', 'zoom out=2', 'zoom in=4', 'zoom out=2', 'zoom in=5', 'move target=a up=1'], recorded
        assert all('_0' not in parse_op(t)[1] for t in recorded), 'no positional words may be left in history'
        want = Scene.load(f).active_viewpoint().scale
        assert _run_cli(['-f', f, '-o', 'comment', 'text=x'])[0] == 0 and _run_cli(['-f', f, '--undo'])[0] == 0
        assert abs(Scene.load(f).active_viewpoint().scale - want) < 1e-9, 'undo must replay to the same zoom'


# -- pull: draw a feature out, like a nose or an ear ---------------------------------------------------

def _pull_scene():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); sc.active_viewpoint().az = 180.0; sc.active_viewpoint().el = 0.0       # up is world up, right is world right
    def op(verb, **kw): return call_op(verb, OPERATIONS[verb], sc, {k: str(v) for k, v in kw.items()})
    return sc, op


def _span(sc, oid, axis):
    """(lowest, highest) world coordinate of an object's real mesh along x, y or z."""
    from dwarvenmodeller.ops import _world_triangles
    i = 'xyz'.index(axis); vs = [v[i] for t in _world_triangles(sc.find_object(oid), sc.world_matrix_of(oid)) for v in t]
    return min(vs), max(vs)


def test_pull_draws_a_feature_out_and_the_far_end_stays_put():
    sc, op = _pull_scene()
    op('add', type='sphere', id='n', radius=1)
    lo0, hi0 = _span(sc, 'n', 'y')
    msg = op('pull', target='n', up=2)
    lo, hi = _span(sc, 'n', 'y')
    assert abs(lo - lo0) < 1e-6 and abs(hi - (hi0 + 2)) < 1e-6, (lo0, hi0, lo, hi)      # base fixed, tip 2 further up
    assert abs(sc.find_object('n').transform.scale.y - 2.0) < 1e-9 and 'stays put' in msg and "'n'" in msg, msg
    op('pull', target='n', down=1)                                                       # the other way: the top now stays
    lo2, hi2 = _span(sc, 'n', 'y'); assert abs(hi2 - hi) < 1e-6 and abs(lo2 - (lo - 1)) < 1e-6, (lo, hi, lo2, hi2)
    xlo, xhi = _span(sc, 'n', 'x'); assert abs((xhi - xlo) - 2.0) < 1e-6, 'the other directions are untouched'


def test_pull_follows_the_objects_own_axis_even_when_it_is_turned():
    sc, op = _pull_scene()
    op('add', type='cylinder', id='c', radius=0.5, height=2)
    op('rotate', target='c', z=90)                                                       # now it lies along world x
    lo0, hi0 = _span(sc, 'c', 'x'); assert abs((hi0 - lo0) - 2.0) < 1e-6
    from dwarvenmodeller.ops import _view_delta
    toward_plus_x = _view_delta(sc.active_viewpoint(), {'right': '3'})[0] > 0        # DM's left and right are mirrored: ask the view, not a guess
    msg = op('pull', target='c', right=3)
    lo, hi = _span(sc, 'c', 'x')
    if toward_plus_x: assert abs(lo - lo0) < 1e-6 and abs(hi - (hi0 + 3)) < 1e-6, (lo0, hi0, lo, hi)
    else:             assert abs(hi - hi0) < 1e-6 and abs(lo - (lo0 - 3)) < 1e-6, (lo0, hi0, lo, hi)
    assert 'degrees' not in msg, 'an exact alignment needs no warning'
    op('rotate', target='c', set='0,0,45')                                               # 45 degrees: the nearest own axis is used and it SAYS so
    assert 'own' in op('pull', target='c', up=1) and 'degrees from the direction you asked' in op('pull', target='c', up=1)


def test_pull_out_goes_away_from_what_the_feature_is_attached_to():
    sc, op = _pull_scene()
    op('add', type='sphere', id='head', radius=5); op('add', type='sphere', id='nose', radius=1)
    op('attach', child='nose', to='head', at='0,0,0'); op('move', target='nose', to='6,0,0')
    lo0, hi0 = _span(sc, 'nose', 'x'); msg = op('pull', target='nose', out=2)
    lo, hi = _span(sc, 'nose', 'x'); assert abs(lo - lo0) < 1e-6 and abs(hi - (hi0 + 2)) < 1e-6, (lo0, hi0, lo, hi)
    try: op('pull', target='head', out=1); assert False, 'a root object has nothing to pull away from'
    except ValueError as e: assert 'attached' in str(e) or 'parent' in str(e), str(e)


def test_pull_refuses_to_push_through_a_neighbour_and_changes_nothing():
    sc, op = _pull_scene()
    op('add', type='sphere', id='n', radius=1); op('add', type='cube', id='wall', width=1, height=1, depth=1); op('move', target='wall', to='0,4,0')
    before = (sc.find_object('n').transform.scale.y, sc.find_object('n').transform.translate.y)
    try: op('pull', target='n', up=5); assert False, 'must refuse'
    except ValueError as e: assert 'wall' in str(e), str(e)
    assert (sc.find_object('n').transform.scale.y, sc.find_object('n').transform.translate.y) == before, 'a refusal changes nothing'
    assert 'WARNING' in op('pull', target='n', up=5, force='true')


def test_pull_says_what_is_wrong_with_a_bad_request():
    sc, op = _pull_scene(); op('add', type='sphere', id='n', radius=1)
    for kw, word in (({}, 'which way'), ({'up': 0}, 'which way'), ({'out': -1}, 'out'), ({'up': 1, 'out': 1}, 'one'), ({'into': 'x', 'up': 1}, 'dent')):
        try: op('pull', target='n', **kw); assert False, kw
        except ValueError as e: assert word in str(e).lower(), (kw, str(e))


# -- --feedback was quadratic in the object count (60 s at 400 objects): every question about an object's world position
#    searched the whole tree again. While a report is read, positions are now remembered. -----------------------------------

def _aldric_path():
    import os, dwarvenmodeller
    return os.path.join(os.path.dirname(dwarvenmodeller.__file__), 'assets', 'aldric.dms')


def test_feedback_work_grows_with_the_object_count_not_its_square():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback
    from dwarvenmodeller.ops import OPERATIONS, call_op
    def build(n):
        sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'head', 'radius': '5'})
        for i in range(n):
            call_op('add', OPERATIONS['add'], sc, {'type': 'cylinder', 'id': f's{i}', 'radius': '0.05', 'height': '2', 'at': f'{(i % 10) - 5},6,{i // 10 - 2}'})
        return sc
    def searches(sc):
        # a "step" is one recursive hop down the scene tree: the search the report used to repeat for every question
        calls = [0]; saved = (Scene._parent_chain, Scene.find_parent, Scene.find_object)
        def counted(fn):
            def wrapper(self, oid, *a, **k):
                if a or k: calls[0] += 1                      # the recursive form: search_list/chain/parent given
                return fn(self, oid, *a, **k)
            return wrapper
        Scene._parent_chain, Scene.find_parent, Scene.find_object = (counted(f) for f in saved)
        try: generate_feedback(sc, tty=False)
        finally: Scene._parent_chain, Scene.find_parent, Scene.find_object = saved
        return calls[0]
    small, big = searches(build(20)), searches(build(40))
    assert big <= 41 * 3, f'{big} tree-walking steps to describe 41 objects'
    assert big <= max(small, 1) * 3, (small, big)


def test_the_report_reads_the_same_with_and_without_the_cache_and_the_cache_does_not_outlive_it():
    import contextlib
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene.load(_aldric_path())
    def reports(): return [generate_feedback(sc, tty=False), generate_feedback(sc, tty=False, mode='skeleton'),
                           generate_feedback(sc, tty=False, target_id=sc.all_objects()[0].id)]
    cached = reports(); assert sc._reading is None, 'the cache must be gone when the report is done'
    real = Scene.reading; Scene.reading = lambda self: contextlib.nullcontext()          # the old, searching path
    try: plain = reports()
    finally: Scene.reading = real
    assert cached == plain
    call_op('move', OPERATIONS['move'], sc, {'target': sc.all_objects()[0].id, 'up': '1', 'force': 'true'})
    moved = generate_feedback(sc, tty=False); assert moved != cached[0], 'a later report must see the change'
    real = Scene.reading; Scene.reading = lambda self: contextlib.nullcontext()
    try: assert moved == generate_feedback(sc, tty=False)
    finally: Scene.reading = real


def test_attach_surface_puts_the_child_at_the_nearest_surface_point_to_where_it_is():
    # Documented: "uses child's current world position to find the closest surface point". The child was removed from the
    # scene BEFORE its position was read, so it always counted as sitting at the origin and every child landed on top
    # (0, 5, 0) of a sphere whatever its real position or normal.
    sc, op = _pull_scene()
    op('add', type='sphere', id='head', radius=5)
    for oid, spot, want in (('a', '6,0,0', (5, 0, 0)), ('b', '0,0,7', (0, 0, 5)), ('c', '-9,0,0', (-5, 0, 0)), ('d', '0,-5.5,0', (0, -5, 0))):
        op('add', type='prism', id=oid, radius=0.1, length=1); op('move', target=oid, place=spot)
        msg = op('attach', child=oid, to='head', surface='true')
        w = sc.world_pos(sc.find_object(oid)); assert all(abs(g - e) < 0.15 for g, e in zip((w.x, w.y, w.z), want)), (oid, spot, (w.x, w.y, w.z), want, msg)
    op('add', type='cube', id='box', width=1, height=1, depth=1); op('move', target='box', place='0,0,9')       # already a child elsewhere: its world spot still counts
    op('attach', child='box', to='a', world_at='0,0,9'); op('attach', child='box', to='head', surface='true', normal='0,0,1')
    w = sc.world_pos(sc.find_object('box')); assert abs(w.z - 5) < 0.15 and abs(w.x) < 0.2, (w.x, w.y, w.z)
    n = sc.find_object('box').attach_normal; assert (round(n.x, 6), round(n.y, 6), round(n.z, 6)) == (0, 0, 1)


# -- Carving in mesh exports. hollow makes a cavity object tied to its target by tags; only the POV-Ray picture
#    subtracted it, so STL, OBJ, glTF, X3D and the built-in pictures wrote the cavity as a SECOND SOLID (a hollow ball was
#    2,560 triangles against 1,280 for a solid one, and a printer would have printed it solid). ----------------------------

def _carve_scene(add, hollow=None):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in add.items()})
    if hollow: call_op('hollow', OPERATIONS['hollow'], sc, {k: str(v) for k, v in hollow.items()})
    return sc


def _volume(triples):
    """Absolute enclosed volume of DM's triangles (summed signed tetrahedra; the sign only says which way they are wound)."""
    total = 0.0
    for tris, _, _ in triples:
        for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in tris:
            total += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6.0
    return abs(total)


def _no_manifold(monkeypatch):
    import dwarvenmodeller.carving as carving
    def missing(): raise ImportError('manifold3d')
    monkeypatch.setattr(carving, '_load_manifold', missing)


def _loose_cube(leave_out=0):
    """The 12 triangles of a unit cube the way DM writes them (every triangle has its own corners), wound in DM's hand.
    `leave_out` drops that many triangles from the end, which leaves the cube open."""
    corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    faces = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 5, 1), (0, 4, 5), (1, 6, 2), (1, 5, 6), (2, 7, 3), (2, 6, 7), (3, 4, 0), (3, 7, 4)]
    return [tuple(corners[i] for i in f) for f in faces][:len(faces) - leave_out]


def test_a_closed_shape_written_as_loose_triangles_is_built_as_one_solid():
    import pytest
    mf = pytest.importorskip('manifold3d'); np = pytest.importorskip('numpy')
    from dwarvenmodeller.carving import _solid
    solid = _solid(mf, np, _loose_cube(), 'cube', 0)
    assert solid.status() == mf.Error.NoError and abs(solid.volume() - 1.0) < 1e-9, (solid.status(), solid.volume())


def test_a_shape_with_an_open_edge_is_refused_in_plain_words_not_with_a_library_error():
    import pytest
    mf = pytest.importorskip('manifold3d'); np = pytest.importorskip('numpy')
    from dwarvenmodeller.carving import _solid
    with pytest.raises(ValueError) as e: _solid(mf, np, _loose_cube(leave_out=1), 'cube', 0)
    assert "'cube' is not a closed solid" in str(e.value) and 'cannot be carved or cut' in str(e.value), str(e.value)


def test_a_hollow_is_subtracted_in_every_mesh_export_when_manifold3d_is_present(tmp_path):
    import json, pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.primitives import tessellate_scene
    from dwarvenmodeller import exporters as ex
    ball = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5}, {'target': 'ball', 'wall': 1})
    solid = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5})
    triples = tessellate_scene(ball)
    assert [label for _, _, label in triples] == ['ball'], 'the cavity is subtracted, not written as a second solid'
    v_solid, v_wall = _volume(tessellate_scene(solid)), _volume(triples)
    assert abs(v_solid - 519.09) < 1.0 and abs(v_wall - 253.3) < 1.0, (v_solid, v_wall)      # solid minus the cavity (r 4), hand-checked
    assert triples[0][1].fill == ball.find_object('ball').material.fill, 'the shell keeps its own colour'
    ex.export_stl(ball, str(tmp_path / 'b.stl')); ex.export_obj(ball, str(tmp_path / 'b.obj')); ex.export_x3d(ball, str(tmp_path / 'b.x3d'))
    ex.export_gltf(ball, str(tmp_path / 'b.gltf'))
    assert len(json.load(open(tmp_path / 'b.gltf'))['meshes']) == 1
    assert (tmp_path / 'b.stl').stat().st_size == 84 + 50 * 2560, 'an outer shell and an inner void: 2 x 1280 triangles, nothing else'
    assert open(tmp_path / 'b.obj').read().count('\no ') + open(tmp_path / 'b.obj').read().startswith('o ') == 1


def test_an_open_vessel_is_cut_open_and_keeps_its_floor_and_walls():
    import pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.primitives import tessellate_scene
    mug = _carve_scene({'type': 'cylinder', 'id': 'mug', 'radius': 3, 'height': 6}, {'target': 'mug', 'wall': 0.5, 'open': 'top'})
    full = _carve_scene({'type': 'cylinder', 'id': 'mug', 'radius': 3, 'height': 6})
    v_full, v_mug = _volume(tessellate_scene(full)), _volume(tessellate_scene(mug))
    assert abs(v_full - 165.3) < 1.0 and 58.0 < v_mug < 62.0, (v_full, v_mug)       # wall plus floor is about 61.6 for a smooth cylinder


def test_pictures_show_the_hollow_too_and_a_scene_with_nothing_carved_is_untouched():
    import pytest, os, tempfile
    pytest.importorskip('manifold3d')
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.primitives import tessellate_scene
    mug = _carve_scene({'type': 'cylinder', 'id': 'mug', 'radius': 3, 'height': 6}, {'target': 'mug', 'wall': 0.5, 'open': 'top'})
    full = _carve_scene({'type': 'cylinder', 'id': 'mug', 'radius': 3, 'height': 6})
    for sc in (mug, full): sc.active_viewpoint().el = 70.0
    with tempfile.TemporaryDirectory() as d:
        ex.export_png_native(mug, os.path.join(d, 'm.png'), 96); ex.export_png_native(full, os.path.join(d, 'f.png'), 96)
        assert open(os.path.join(d, 'm.png'), 'rb').read() != open(os.path.join(d, 'f.png'), 'rb').read(), 'looking down into a mug must not look like a solid'
    plain = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5})
    assert tessellate_scene(plain, carving='off') == tessellate_scene(plain), 'nothing carved, nothing changed'


def test_without_manifold3d_stl_refuses_other_exports_say_so_and_pictures_stay_as_they_were(tmp_path, monkeypatch, capsys):
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.primitives import tessellate_scene
    ball = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5}, {'target': 'ball', 'wall': 1})
    _no_manifold(monkeypatch)
    try: ex.export_stl(ball, str(tmp_path / 'b.stl')); assert False, 'a printer would have printed it solid: refuse'
    except Exception as e:
        msg = str(e); assert 'ball' in msg and 'ball_cavity' in msg and 'manifold3d' in msg and 'pip install manifold3d' in msg, msg
    assert not (tmp_path / 'b.stl').exists()
    capsys.readouterr(); ex.export_obj(ball, str(tmp_path / 'b.obj')); err = capsys.readouterr().err
    assert 'ball_cavity' in err and 'manifold3d' in err and 'second solid' in err, err        # exported as before, but told
    capsys.readouterr(); triples = tessellate_scene(ball, carving='quiet'); assert capsys.readouterr().err == '' and len(triples) == 2
    capsys.readouterr(); ex.export_png_native(ball, str(tmp_path / 'p.png'), 64); assert capsys.readouterr().err == '', 'a picture does not nag'
    plain = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5})                        # nothing carved: manifold3d is never even asked for
    ex.export_stl(plain, str(tmp_path / 'ok.stl')); assert (tmp_path / 'ok.stl').exists()


def test_press_carves_its_socket_the_pressed_part_stays_and_unpress_undoes_it(tmp_path):
    import pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    from dwarvenmodeller.primitives import tessellate_scene
    from dwarvenmodeller import exporters as ex
    def pressed():
        sc = Scene()
        for oid, r in (('head', 5), ('eye', 1)): call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': oid, 'radius': str(r)})
        call_op('move', OPERATIONS['move'], sc, {'target': 'eye', 'place': '0,0,7'})
        call_op('press', OPERATIONS['press'], sc, {'target': 'eye', 'into': 'head', 'depth': '0.5'}); return sc
    sc = pressed(); head, eye = sc.find_object('head'), sc.find_object('eye')
    assert 'carve=true' in head.tags and 'pressed_part=true' in eye.tags
    solid = _volume(tessellate_scene(_carve_scene({'type': 'sphere', 'id': 'head', 'radius': 5})))
    triples = tessellate_scene(sc); assert [l for _, _, l in triples] == ['head', 'eye'], 'the pressed part is a part: it stays'
    vol = {t[2]: _volume([t]) for t in triples}
    assert 0.2 < solid - vol['head'] < 1.2, (solid, vol)                      # the lens the eye overlaps, about 0.57 for smooth spheres
    p = tmp_path / 'x.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
    assert text.count('difference {') == 1 and 'socket carved by: eye' in text and '// eye (sphere)' in text
    call_op('unpress', OPERATIONS['unpress'], sc, {'target': 'eye'})
    assert 'carve=true' not in head.tags and 'pressed_part=true' not in eye.tags
    assert abs(_volume(tessellate_scene(sc, carving='quiet')[:1]) - solid) < 1e-6, 'unpressed: the head is whole again'
    old = pressed(); old.find_object('head').tags = ['deformed_by=eye']; old.find_object('eye').tags = ['pressed_into=head']   # a file made before press carved
    assert abs(_volume(tessellate_scene(old)[:1]) - solid) < 1e-6 and len(tessellate_scene(old)) == 2, 'old press files read exactly as before'



def test_a_cavity_that_misses_the_shape_leaves_it_whole_and_syscheck_describes_the_optional_piece(monkeypatch):
    import pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.primitives import tessellate_scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5}, {'target': 'ball', 'wall': 1})
    call_op('move', OPERATIONS['move'], sc, {'target': 'ball_cavity', 'place': '40,0,0', 'force': 'true'})
    triples = tessellate_scene(sc); assert [l for _, _, l in triples] == ['ball'] and abs(_volume(triples) - 519.09) < 1.0
    import dwarvenmodeller.capabilities as caps
    text = caps.syscheck_report(['stl'], 'x')
    assert 'OK' in [l for l in text.splitlines() if 'manifold3d' in l][0] and 'hollowed or carved shapes' in text and 'cuts hollows' in text
    real = caps.available; monkeypatch.setattr(caps, 'available', lambda key: False if key == 'manifold3d' else real(key))
    text = caps.syscheck_report(['stl'], 'x'); line = [l for l in text.splitlines() if 'manifold3d' in l][0]
    assert 'MISSING' in line and 'pip install manifold3d' in text, text


def test_the_pov_picture_hides_the_cavity_it_subtracts_but_still_shows_a_pressed_part(tmp_path):
    # The POV file built difference{ shape - cavity } and then ALSO emitted the cavity as a solid, so every hollow object
    # looked filled in (and a mug grew a lid). The cavity is empty space, not a part. A pressed part (an eye) IS a part.
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.carving import carvings
    from dwarvenmodeller.ops import OPERATIONS, call_op
    for add, hol, cavity in (({'type': 'sphere', 'id': 'ball', 'radius': 5}, {'target': 'ball', 'wall': 1}, 'ball_cavity'),
                             ({'type': 'cylinder', 'id': 'mug', 'radius': 3, 'height': 6}, {'target': 'mug', 'wall': 0.5, 'open': 'top'}, 'mug_cavity')):
        sc = _carve_scene(add, hol); assert carvings(sc) == {add['id']: [cavity]}
        p = tmp_path / 'x.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
        assert text.count('difference {') == 1 and f'socket carved by: {cavity}' in text, text
        assert f'// {cavity} (' not in text, f'{cavity} must not be drawn as a solid part'
    sc = _carve_scene({'type': 'sphere', 'id': 'head', 'radius': 5}); call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'eye', 'radius': '1'})
    call_op('move', OPERATIONS['move'], sc, {'target': 'eye', 'place': '0,0,7'}); call_op('press', OPERATIONS['press'], sc, {'target': 'eye', 'into': 'head', 'depth': '0.5'})
    p = tmp_path / 'y.pov'; ex.export_povray(sc, str(p)); assert '// eye (sphere)' in p.read_text(), 'a pressed part is still a part'


def _pov_silhouette(pov_path, size=200):
    """How many pixels POV-Ray paints for this file (alpha above 20). 0 means the picture is empty."""
    import subprocess, shutil
    from PIL import Image
    png = str(pov_path) + '.png'
    subprocess.run([shutil.which('povray'), f'+I{pov_path}', f'+O{png}', f'+W{size}', f'+H{size}', '+UA', '-D', '-V'], capture_output=True, check=True)
    im = Image.open(png).convert('RGBA'); a = im.getchannel('A')
    return sum(1 for v in a.tobytes() if v > 20)


def _pov_disc_fill(pov_path, size=200):
    """How much of its own bounding box a picture fills (a disc fills pi/4 = 0.785). Needs no second picture, so it does not
    depend on how the camera frames the scene (a cutter changes the framing)."""
    import subprocess, shutil
    from PIL import Image
    png = str(pov_path) + '.png'
    subprocess.run([shutil.which('povray'), f'+I{pov_path}', f'+O{png}', f'+W{size}', f'+H{size}', '+UA', '-D', '-V'], capture_output=True, check=True)
    a = Image.open(png).convert('RGBA').getchannel('A').point(lambda v: 255 if v > 20 else 0)
    box = a.getbbox()
    return sum(1 for v in a.tobytes() if v) / ((box[2] - box[0]) * (box[3] - box[1])) if box else 0.0


def _tag_scene(base, tool, press=False):
    """A shape and a tool shape overlapping it, tied by the tags hollow/press write. press=True keeps the tool as a part."""
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for spec in (base, tool): call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in spec.items()})
    adds = ['carve=true', f"deformed_by={tool['id']}"]
    call_op('tag', OPERATIONS['tag'], sc, {'target': base['id'], 'add': ','.join(adds)})
    call_op('tag', OPERATIONS['tag'], sc, {'target': tool['id'], 'add': f"pressed_into={base['id']}" + (',pressed_part=true' if press else '')})
    return sc


_FLAT = {'cube': {'width': 10, 'height': 10, 'depth': 10}, 'tetrahedron': {'radius': 6}, 'octahedron': {'radius': 6},
         'dodecahedron': {'radius': 6}, 'icosahedron': {'radius': 6}, 'prism': {}}


def test_pov_picture_of_a_hollowed_flat_faced_solid_is_not_empty(tmp_path):
    # Found by LOOKING at a rendered scoop: a hollowed cube, tetrahedron, octahedron, dodecahedron,
    # icosahedron or prism drew NOTHING. POV-Ray's difference{} needs solid objects, and a mesh2 is a set of patches, not a solid
    # (the cube is even several). Shapes that are mesh2 are carved on triangles instead (the same carve the STL gets) and written
    # as one closed mesh; native shapes (sphere, cylinder, ...) keep difference{}. A closed cavity cannot be seen from outside, so
    # the hollowed picture must paint what the plain one paints.
    import shutil
    from dwarvenmodeller import exporters as ex
    for kind, dims in _FLAT.items():
        sc = _carve_scene({'type': kind, 'id': 'b', **dims}, {'target': 'b', 'wall': 0.1})
        p = tmp_path / f'{kind}.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
        assert 'difference {' not in text, f'{kind}: a mesh2 shape must not be handed to difference{{}}'
        assert '// b (carved' in text, f'{kind}: the carved shape should be written as its own mesh'
        if shutil.which('povray'):
            plain = tmp_path / f'plain_{kind}.pov'; ex.export_povray(_carve_scene({'type': kind, 'id': 'b', **dims}), str(plain))
            full, carved = _pov_silhouette(plain), _pov_silhouette(p)
            assert full > 0 and abs(carved - full) <= 0.01 * full, f'{kind}: plain paints {full} pixels, hollowed paints {carved}'


def test_pov_a_mesh_tool_carving_a_native_shape_is_not_handed_to_difference(tmp_path):
    # the other half of the same defect: the CUTTER being a mesh2 (a cube scooping a sphere) fails in difference{} too
    import shutil
    from dwarvenmodeller import exporters as ex
    sc = _tag_scene({'type': 'sphere', 'id': 'b', 'radius': 6}, {'type': 'cube', 'id': 't', 'width': 5, 'height': 5, 'depth': 5, 'at': '0,6,0'})
    p = tmp_path / 'scoop.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
    assert 'difference {' not in text and '// b (carved' in text
    assert '// t (' not in text, 'the tool is empty space: it must not be drawn'
    if shutil.which('povray'):
        fill = _pov_disc_fill(p)
        assert 0.74 <= fill <= 0.80, f'a sphere with a small pit should still fill a disc (0.785): got {fill:.3f}'


def test_pov_a_pressed_part_stays_beside_its_carved_flat_faced_socket(tmp_path):
    # press keeps the pressing shape as a part (pressed_part=true): the cube must show AND the sphere sitting in it
    import shutil
    from dwarvenmodeller import exporters as ex
    sc = _tag_scene({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10}, {'type': 'sphere', 'id': 't', 'radius': 2, 'at': '0,5,0'}, press=True)
    p = tmp_path / 'press.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
    assert '// b (carved' in text and '// t (sphere)' in text, text
    if shutil.which('povray'):
        plain = tmp_path / 'cube.pov'; ex.export_povray(_carve_scene({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10}), str(plain))
        assert _pov_silhouette(p) >= 0.99 * _pov_silhouette(plain), 'the cube vanished from the pressed picture'


def test_pov_a_native_shape_keeps_its_difference_block(tmp_path):
    # what already worked must not move: sphere and cylinder stay on POV-Ray's own subtraction
    from dwarvenmodeller import exporters as ex
    for kind, dims in {'sphere': {'radius': 6}, 'cylinder': {'radius': 5, 'height': 12}}.items():
        sc = _carve_scene({'type': kind, 'id': 'b', **dims}, {'target': 'b', 'wall': 1})
        p = tmp_path / f'{kind}.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
        assert text.count('difference {') == 1 and 'socket carved by' in text, kind


def test_x3d_carves_too_and_says_so_when_it_cannot(tmp_path, capsys, monkeypatch):
    import pytest
    from dwarvenmodeller import exporters as ex
    ball = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5}, {'target': 'ball', 'wall': 1})
    plain = _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5})
    capsys.readouterr(); ex.export_x3d(plain, str(tmp_path / 'p.x3d')); assert capsys.readouterr().err == ''
    try: import manifold3d; have = True
    except ImportError: have = False
    if have:
        capsys.readouterr(); ex.export_x3d(ball, str(tmp_path / 'b.x3d')); assert capsys.readouterr().err == ''
        text = (tmp_path / 'b.x3d').read_text(); assert text.count('<Shape') == 1 and 'ball_cavity' not in text, 'one shell with a void, no second shape'
        import re; index = re.search(r'coordIndex="([^"]*)"', text).group(1).split()
        assert index.count('-1') == 2560, 'an outer shell and an inner void: 2 x 1280 faces'
    _no_manifold(monkeypatch)
    capsys.readouterr(); ex.export_x3d(ball, str(tmp_path / 'c.x3d')); err = capsys.readouterr().err
    assert 'ball_cavity' in err and 'manifold3d' in err and 'second solid' in err, err
    assert (tmp_path / 'c.x3d').read_text().count('<Shape') == 2, 'without the package it is written as before'


# -- The smaller carving limits, resolved -------------------------------------------------------------------

def _prism_ops(sc, verb, **kw):
    from dwarvenmodeller.ops import OPERATIONS, call_op
    return call_op(verb, OPERATIONS[verb], sc, {k: str(v) for k, v in kw.items()})


def test_side_colours_survive_a_carve():
    import pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.primitives import tessellate_scene
    sc = _carve_scene({'type': 'prism', 'id': 'p', 'radius': 3, 'length': 6, 'sides': 6})
    _prism_ops(sc, 'colour', target='p', side=2, fill='#ff0000'); _prism_ops(sc, 'hollow', target='p', wall=0.5, open='end')
    plain, carved = {}, {}
    tessellate_scene(sc, _side_tags_out=plain, carving='off')
    triples = tessellate_scene(sc, _side_tags_out=carved)
    tris = [t for t, _, label in triples if label == 'p'][0]
    assert len(carved['p']) == len(tris), 'the table must line up with the carved triangles'
    walls = {k: carved['p'].count(k) for k in range(6)}
    assert walls == {k: plain['p'].count(k) for k in range(6)} and all(n > 0 for n in walls.values()), (walls, 'every wall keeps its own triangles')
    assert carved['p'].count(None) == len(tris) - sum(walls.values()), 'caps and the new inner surface carry no side'


def test_a_shape_inside_a_welded_group_is_carved_through_the_group_and_its_tables_stay_aligned():
    import pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.primitives import tessellate_scene
    sc = Scene()
    for oid in ('pa', 'pb'): _prism_ops(sc, 'add', type='prism', id=oid, radius=1, length=4, sides=8)
    _prism_ops(sc, 'open', target='pa', which='end'); _prism_ops(sc, 'open', target='pb', which='start'); _prism_ops(sc, 'move', target='pb', place='0,4,0')
    _prism_ops(sc, 'weld', target='pa', to='pb')
    _prism_ops(sc, 'hollow', target='pa', wall=0.3)                       # pa is open on its own, but the welded blob is a closed solid
    assert sorted(l for _, _, l in tessellate_scene(sc, carving='off')) == ['pa+pb', 'pa_cavity']
    mats = {}; triples = tessellate_scene(sc, _origin_mats_out=mats)
    assert [l for _, _, l in triples] == ['pa+pb'], 'the cavity is subtracted from the group and removed'
    assert len(mats['pa+pb']) == len(triples[0][0]), 'per-member materials still line up with the triangles'
    whole = _volume([t for t in tessellate_scene(sc, carving='off') if t[2] == 'pa+pb'])
    assert 4.0 < whole - _volume(triples) < 5.5, 'the bore (about 4.7 for an octagonal prism) is really gone'


def _hollowed_sphere():
    return _carve_scene({'type': 'sphere', 'id': 'ball', 'radius': 5}, hollow={'target': 'ball', 'wall': 1})


def test_a_manifold3d_that_is_installed_but_broken_is_named_in_plain_words_not_as_a_raw_error(monkeypatch):
    import pytest
    pytest.importorskip('manifold3d')
    import dwarvenmodeller.carving as carving
    from dwarvenmodeller.carving import CarvingUnavailable
    from dwarvenmodeller.primitives import tessellate_scene
    sc = _hollowed_sphere()
    def broken(*a, **k): raise RuntimeError('a later manifold3d renamed its mesh again')
    monkeypatch.setattr(carving, '_solid', broken)
    with pytest.raises(CarvingUnavailable) as e: tessellate_scene(sc, carving='strict')
    msg = str(e.value)
    assert e.value.kind == 'broken' and "'ball'" in msg, msg
    assert 'installed but DM could not use it' in msg and 'renamed its mesh again' in msg and 'dm --syscheck' in msg, msg


def test_a_broken_manifold3d_degrades_like_a_missing_one_in_each_mode_that_allows_it(monkeypatch, capsys):
    import pytest
    pytest.importorskip('manifold3d')
    import dwarvenmodeller.carving as carving
    from dwarvenmodeller.primitives import tessellate_scene
    sc = _hollowed_sphere()
    def broken(*a, **k): raise RuntimeError('a later manifold3d renamed its mesh again')
    monkeypatch.setattr(carving, '_solid', broken)
    capsys.readouterr()
    assert tessellate_scene(sc, carving='warn') and 'installed but DM could not use it' in capsys.readouterr().err      # said once, on stderr
    assert tessellate_scene(sc, carving='quiet') and capsys.readouterr().err == ''                                      # pictures stay silent, as they do when it is missing


def test_a_failure_that_is_not_the_librarys_fault_still_shows_as_the_real_error(monkeypatch):
    import pytest
    pytest.importorskip('manifold3d')
    import dwarvenmodeller.carving as carving
    from dwarvenmodeller.primitives import tessellate_scene
    sc = _hollowed_sphere()
    def dm_bug(*a, **k): raise RuntimeError('a mistake in DM itself')
    monkeypatch.setattr(carving, '_solid', dm_bug)
    monkeypatch.setattr(carving, 'manifold_problem', lambda: None)                  # the library answers the unit-cube question fine
    for mode in ('strict', 'warn', 'quiet'):
        with pytest.raises(RuntimeError, match='a mistake in DM itself'): tessellate_scene(sc, carving=mode)


def test_hollow_refuses_a_shape_that_is_not_a_solid_and_old_files_get_a_plain_message():
    import pytest
    from dwarvenmodeller.carving import CarvingUnavailable
    from dwarvenmodeller.primitives import tessellate_scene
    sc = _carve_scene({'type': 'prism', 'id': 'p', 'radius': 3, 'length': 6, 'sides': 8}); _prism_ops(sc, 'open', target='p', which='end')
    try: _prism_ops(sc, 'hollow', target='p', wall=0.5); assert False, 'an open skin has nothing to hollow'
    except ValueError as e: assert 'not a closed solid' in str(e) and 'open' in str(e) and "'p'" in str(e), str(e)
    old = _carve_scene({'type': 'prism', 'id': 'p', 'radius': 3, 'length': 6, 'sides': 8}); _prism_ops(old, 'hollow', target='p', wall=0.5)
    _prism_ops(old, 'open', target='p', which='end')                       # a file made before hollow checked: the base is now an open skin
    pytest.importorskip('manifold3d')
    try: tessellate_scene(old, carving='strict'); assert False
    except CarvingUnavailable as e: msg = str(e)
    assert 'not a closed solid' in msg and 'NotManifold' not in msg and '.;' not in msg and not msg.endswith('.'), msg


def test_weld_of_identical_prisms_butted_end_to_end_adds_no_geometry_and_is_watertight(tmp_path):
    # The documented "true seamless merge, zero new geometry" case: the two rings coincide exactly, so the zipper's whole band
    # is degenerate triangles lying on the ring edges, and every seam edge ended up in 4 triangles instead of 2. The pair was
    # never exportable to STL ("13 edges are shared by more than two triangles").
    from collections import Counter
    for sides in (6, 8, 12):
        scene = dm.Scene.new()
        for oid, which in (('a', 'end'), ('b', 'start')):
            dm.op_add(scene, {'type': 'prism', 'id': oid, 'sides': str(sides), 'radius': '1', 'length': '4', 'segments': '10'})
            dm.op_open(scene, {'target': oid, 'which': which})
        dm.op_move(scene, {'target': 'b', 'to': '0,4,0'})
        dm.op_weld(scene, {'target': 'b', 'to': 'a'})
        edges = Counter(_mesh_edge_distribution(_all_scene_tris(scene)).values())
        assert set(edges) == {2}, f'{sides} sides: seam not watertight: {dict(edges)}'
        own = len(dm.tessellate_object(scene.find_object('a'))) + len(dm.tessellate_object(scene.find_object('b')))
        assert len(_all_scene_tris(scene)) == own, 'zero new geometry: the weld adds no triangles when the rings already meet'
        from dwarvenmodeller import exporters as ex
        ex.export_stl(scene, str(tmp_path / f'w{sides}.stl'))              # used to refuse


def test_stl_judges_each_part_on_its_own_so_an_eye_in_its_socket_exports_but_a_faulty_part_is_still_refused(tmp_path):
    # The carved socket and the pressed eye share exactly the same surface, so edges there belong to four triangles when ALL the
    # scene's triangles are pooled. Parts that merely touch are an assembly (a multi-colour print), not a fault; a fault INSIDE one
    # part (the old weld seam, an open end) must still be refused.
    import struct, pytest
    pytest.importorskip('manifold3d')
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller import exporters as ex
    sc = Scene()
    for oid, r in (('head', 5), ('eye', 1)): _prism_ops(sc, 'add', type='sphere', id=oid, radius=r)
    _prism_ops(sc, 'move', target='eye', place='0,0,7'); _prism_ops(sc, 'press', target='eye', into='head', depth=0.5)
    out = tmp_path / 'eye.stl'; ex.export_stl(sc, str(out))
    n = struct.unpack('<I', out.read_bytes()[80:84])[0]
    from dwarvenmodeller.primitives import tessellate_scene
    assert n == sum(len(t) for t, _, _ in tessellate_scene(sc)) and n > 2560, 'the carved head and the whole eye are both in the file'
    bad = Scene(); _prism_ops(bad, 'add', type='prism', id='p', radius=2, length=4, sides=8); _prism_ops(bad, 'open', target='p', which='end')
    try: ex.export_stl(bad, str(tmp_path / 'bad.stl')); assert False, 'a part with an open end is still refused'
    except ValueError as e: assert 'not watertight' in str(e) and "'p'" in str(e), str(e)


def _up_in_world(sc, oid):
    """Where a shape's own up axis (+Y, a prism's length) points in the world, as a unit vector."""
    import math
    m = sc.world_matrix_of(oid); o = m * dm.Vec3(0, 0, 0); p = m * dm.Vec3(0, 1, 0)
    v = (p.x - o.x, p.y - o.y, p.z - o.z); l = math.sqrt(sum(c * c for c in v)); return tuple(c / l for c in v)


def test_attach_turns_the_child_so_its_up_axis_follows_the_normal():
    # attach surface=true promised "outward along normal", but the normal was only recorded: nothing ever used it, so a hair
    # stuck to the side of a head still pointed straight up.
    sc, op = _pull_scene()
    op('add', type='sphere', id='head', radius=5)
    for oid, spot, want in (('a', '6,0,0', (1, 0, 0)), ('b', '0,0,-7', (0, 0, -1)), ('c', '0,-6,0', (0, -1, 0))):
        op('add', type='prism', id=oid, radius=0.1, length=1); op('move', target=oid, place=spot); op('attach', child=oid, to='head', surface='true')
        got = _up_in_world(sc, oid); assert all(abs(g - w) < 1e-6 for g, w in zip(got, want)), (oid, got, want)
    op('add', type='prism', id='d', radius=0.1, length=1); op('attach', child='d', to='head', at='0,5,0', normal='1,1,0')       # an explicit normal turns it too
    got = _up_in_world(sc, 'd'); assert all(abs(g - w) < 1e-6 for g, w in zip(got, (0.70710678, 0.70710678, 0))), got
    op('add', type='cube', id='slab', width=4, height=4, depth=4); op('rotate', target='slab', z=90)
    op('add', type='prism', id='e', radius=0.1, length=1); op('move', target='e', place='0,3,0')
    op('attach', child='e', to='slab', surface='true', normal='0,1,0')                 # the parent is turned: the NORMAL is a world direction
    got = _up_in_world(sc, 'e'); assert all(abs(g - w) < 1e-6 for g, w in zip(got, (0, 1, 0))), got


def test_philosophy_text_is_the_readme_guiding_light_and_philosophy_word_for_word():
    # `dm --philosophy` had drifted into a hand-written text. What it prints is exactly what the README says, in the README's
    # order: the guiding light ("Accessibility is not a feature -- it is the architecture."), the four points that build out
    # from it, and then (below, separately) the usage pointers. Nothing is invented in code.
    import os, re, subprocess, sys
    readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'README.md'), encoding='utf-8').read()
    intro = [l for l in readme.split('## Philosophy', 1)[0].splitlines()[1:] if l.strip() and not l.startswith('**')]
    assert intro[-1] == 'Accessibility is not a feature -- it is the architecture.' and len(intro) == 3, intro
    section = readme.split('## Philosophy', 1)[1].split('\n## ', 1)[0]
    points = [re.sub(r'\*\*', '', line[2:].strip()) for line in section.splitlines() if line.startswith('- ')]
    assert [p.split(' -- ')[0] for p in points] == ['Digital clay, not CAD', 'Stateless', 'Text-first', 'Headless'], points
    out = subprocess.run([sys.executable, '-m', 'dwarvenmodeller', '--philosophy'], capture_output=True, text=True).stdout
    positions = [out.index(t) for t in intro + points]                # the guiding light, then every point, word for word, in order
    assert positions == sorted(positions), 'the README order must be kept'
    assert 'Claude' not in out and 'sculptor' not in out and 'FEEL' not in out, 'nothing but the README is passed off as the philosophy'
    assert '--help-ops' in out and out.index('--help-ops') > positions[-1], 'the usage pointers stay, as a separate block below'


def test_manifold3d_is_a_plain_dependency_like_the_others():
    # pip building a package from source where no wheel exists is normal (it happens on Slackware and Alpine too), so there
    # is no platform marker: it is a dependency everywhere, as Pillow, vtracer and numpy are.
    import os, tomllib
    from packaging.requirements import Requirement
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    deps = [Requirement(d) for d in tomllib.load(open(os.path.join(root, 'pyproject.toml'), 'rb'))['project']['dependencies']]
    assert sorted(d.name for d in deps) == ['Pillow', 'manifold3d', 'numpy', 'vtracer'], deps
    assert all(d.marker is None for d in deps), 'no platform markers'


# -- The camera file beside STL and OBJ. The user is the fixed point and the scene turns, so an export that cannot hold a
#    camera (STL, OBJ) must still carry the VIEW, in the same axes as its own geometry. It used to be in mirrored axes (the STL put a
#    cube at y=3 and the file said the camera looked at y=-3: 6 units off), was undocumented and was never written for OBJ. -----------

def _mesh_centre_and_extent(path):
    import struct
    if path.endswith('.stl'):
        b = open(path, 'rb').read(); n = struct.unpack('<I', b[80:84])[0]; pts = []
        for i in range(n):
            f = struct.unpack('<12fH', b[84 + 50 * i:84 + 50 * (i + 1)]); pts += [f[3:6], f[6:9], f[9:12]]
    else:
        pts = [tuple(float(c) for c in l.split()[1:4]) for l in open(path).read().splitlines() if l.startswith('v ')]
    return [(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)]


def test_the_camera_file_uses_the_axes_of_the_mesh_beside_it_and_says_so(tmp_path):
    import json, math
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.view import View
    sc, op = _pull_scene()
    op('add', type='cube', id='c', width=1, height=1, depth=1); op('move', target='c', place='1,2,3')
    op('viewpoint', yaw=330, pitch=25, roll=10, focus='1,2,3')
    vp = sc.active_viewpoint(); fwd, right, up = View(vp).axes()
    axes_of = {'stl': lambda v: (v[0], v[2], v[1]), 'obj': lambda v: (v[0], v[1], -v[2])}       # how each format's geometry is axed, measured
    for kind, export in (('stl', ex.export_stl), ('obj', ex.export_obj)):
        to_file = axes_of[kind]; mesh = tmp_path / f'm.{kind}'; msg = export(sc, str(mesh)); side = tmp_path / 'm.camera.json'
        assert side.exists() and 'camera.json' in msg, (kind, msg)
        cam = json.loads(side.read_text()); centre = _mesh_centre_and_extent(str(mesh))
        assert all(abs(a - b) < 1e-5 for a, b in zip(cam['look_at'], centre)), (kind, cam['look_at'], centre)    # it looks AT the model
        assert abs(math.dist(cam['cam'], cam['look_at']) - ex._camera_dist(sc, vp)) < 1e-5, kind
        back = [c - l for c, l in zip(cam['cam'], cam['look_at'])]; want = [-c for c in to_file(fwd)]            # the camera sits behind the model
        norm = math.sqrt(sum(c * c for c in back)); assert all(abs(b / norm - w) < 1e-5 for b, w in zip(back, want)), (kind, back, want)
        assert all(abs(a - b) < 1e-5 for a, b in zip(cam['up'], to_file(up))), (kind, cam['up'], to_file(up))      # roll is carried
        assert 'axes' in cam and 'about' in cam, 'the file says what it is'
        side.unlink()


# -- Text-first: all feedback readable by screen readers and Braille displays --------------------------------------------
#    Researched: speech reads typographic symbols inconsistently (the middle dot is spoken as a word), a Braille display shows ONE
#    short line (usually 40 cells) and reads decorative characters and ASCII art literally, cell by cell. So default output says
#    layout in words; a character grid exists only when asked for (--feedback mode=map).

def test_default_output_is_plain_words_apart_from_the_degree_sign():
    import subprocess, sys, os, tempfile, dwarvenmodeller
    aldric = os.path.join(os.path.dirname(dwarvenmodeller.__file__), 'assets', 'aldric.dms')
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback
    sc = Scene.load(aldric)
    for text in (generate_feedback(sc, tty=False), generate_feedback(sc, tty=False, mode='skeleton'), generate_feedback(sc, tty=False, target_id=sc.all_objects()[0].id)):
        odd = sorted({c for c in text if ord(c) > 127} - {'\u00b0'})
        assert not odd, f'symbols a screen reader or Braille display reads badly: {odd}'
        assert 'Spatial layout' not in text and '  Key: object IDs' not in text, 'the character grid is not part of the default report'
    out = subprocess.run([sys.executable, '-m', 'dwarvenmodeller', '-f', aldric, '--list'], capture_output=True, text=True).stdout
    assert not sorted({c for c in out if ord(c) > 127}), 'the object listing is plain ASCII'
    assert 'child of ' in out and '(root)' in out, 'a parent is said in words'
    overlaps = [l for l in generate_feedback(sc, tty=False).splitlines() if ' units deep ' in l]
    assert not overlaps or all(' and ' in l for l in overlaps), overlaps


def test_the_character_grid_is_available_when_asked_for():
    import os, dwarvenmodeller
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback
    sc = Scene.load(os.path.join(os.path.dirname(dwarvenmodeller.__file__), 'assets', 'aldric.dms'))
    mapped = generate_feedback(sc, tty=False, mode='map')
    assert 'Map' in mapped and '\u00b7' in mapped and 'Key: object IDs' in mapped, 'mode=map still gives the grid, labelled'
    assert mapped.startswith(generate_feedback(sc, tty=False)[:200]), 'and is the same report plus the map'


# -- pluck: one strand drawn out of a surface; flock: a group of many ---------------------------------------------

def _strand_facts(sc, oid, length):
    """(base point, tip point, up axis) of a strand of known length, in the world."""
    m = sc.world_matrix_of(oid); o = m * dm.Vec3(0, 0, 0); p = m * dm.Vec3(0, 1, 0)
    u = (p.x - o.x, p.y - o.y, p.z - o.z); l = sum(c * c for c in u) ** 0.5; u = tuple(c / l for c in u)
    c = (o.x, o.y, o.z)
    return tuple(c[i] - u[i] * length / 2 for i in range(3)), tuple(c[i] + u[i] * length / 2 for i in range(3)), u


def _dist(p, q=(0, 0, 0)): return sum((a - b) ** 2 for a, b in zip(p, q)) ** 0.5


def test_pluck_draws_one_strand_out_of_the_surface_where_you_point():
    from dwarvenmodeller.ops import _view_delta, _obb_from_object
    sc, op = _pull_scene(); op('add', type='sphere', id='head', radius=5, fill='#d9b38c')
    msg = op('pluck', target='head', length=2)                                   # from defaults to up
    s = sc.find_object('head_strand'); assert s is not None and sc.find_parent('head_strand').id == 'head', msg
    base, tip, up = _strand_facts(sc, 'head_strand', 2)
    assert all(abs(a - b) < 0.06 for a, b in zip(up, (0, 1, 0))), up
    assert 4.7 < _dist(base) < 5.0 and abs(_dist(tip) - _dist(base) - 2) < 0.15, (_dist(base), _dist(tip))     # rooted just inside the surface
    assert s.material.fill == '#d9b38c' and s.type == 'prism', 'the clay pulled out is the same clay'
    box = _obb_from_object(s, sc.world_matrix_of('head_strand')); assert abs(2 * box[1][1] * box[2][1].length() - 2) < 0.02      # a curved strand's chord is a hair shorter than its arc
    assert op('pluck', target='head', length=2).count("'head_strand_2'") == 1 and sc.find_object('head_strand_2'), 'ids stay unique'
    op('pluck', target='head', length=2, **{'from': 'right', 'as': 'ear_hair'})
    want = _view_delta(sc.active_viewpoint(), {'right': '1'}); w = sum(c * c for c in want) ** 0.5
    got = _strand_facts(sc, 'ear_hair', 2)[2]; assert all(abs(g - c / w) < 0.12 for g, c in zip(got, want)), (got, want)
    for kw, word in (({'from': 'sideways'}, 'up'), ({'length': 0}, 'length')):
        try: op('pluck', target='head', **kw); assert False, kw
        except ValueError as e: assert word in str(e), (kw, str(e))
    op('add', type='null', id='g')
    try: op('pluck', target='g'); assert False
    except ValueError as e: assert 'surface' in str(e), str(e)


def test_pluck_works_on_a_flat_face_and_the_strand_can_then_be_pulled_longer():
    from dwarvenmodeller.ops import _obb_from_object
    sc, op = _pull_scene(); op('add', type='cube', id='block', width=4, height=4, depth=4)
    op('pluck', target='block', length=1, **{'as': 'hair'})
    base, tip, up = _strand_facts(sc, 'hair', 1)
    assert all(abs(a - b) < 1e-6 for a, b in zip(up, (0, 1, 0))), up
    assert abs(base[0]) < 1e-6 and abs(base[2]) < 1e-6 and 1.85 < base[1] < 2.0, base          # the middle of the top face
    op('pull', target='hair', out=1)
    box = _obb_from_object(sc.find_object('hair'), sc.world_matrix_of('hair')); assert abs(2 * box[1][1] * box[2][1].length() - 2) < 0.03     # was 1 long, now about 2


def test_flock_makes_a_group_of_strands_over_any_shape_and_repeats_exactly():
    import math
    sc, op = _pull_scene(); op('add', type='sphere', id='head', radius=5)
    msg = op('flock', target='head', count=60, **{'from': 'up', 'spread': 60, 'length': 1.5})
    grp = sc.find_object('head_flock'); assert grp.type == 'null' and sc.find_parent('head_flock').id == 'head' and len(grp.children) == 60, msg
    assert [c.id for c in grp.children] == [f'head_flock_{i}' for i in range(1, 61)] and sc.find_object('_flock_template') is None
    for c in grp.children:
        base, tip, up = _strand_facts(sc, c.id, 1.5)
        assert up[1] >= math.cos(math.radians(60)) - 0.03, ('strand outside the 60 degree cap', up)
        assert 4.7 < _dist(base) < 5.05, _dist(base)
    sc2, op2 = _pull_scene(); op2('add', type='sphere', id='head', radius=5); op2('flock', target='head', count=60, **{'from': 'up', 'spread': 60, 'length': 1.5})
    pos = lambda s: [(c.id, tuple(round(v, 9) for v in (c.transform.translate.x, c.transform.translate.y, c.transform.translate.z))) for c in s.find_object('head_flock').children]
    assert pos(sc) == pos(sc2), 'same command, same flock'
    sc3, op3 = _pull_scene(); op3('add', type='sphere', id='head', radius=5); op3('flock', target='head', count=60, seed=7, **{'from': 'up', 'spread': 60, 'length': 1.5})
    assert pos(sc3) != pos(sc), 'a different seed gives a different flock'
    sc4, op4 = _pull_scene(); op4('add', type='sphere', id='head', radius=5); op4('flock', target='head', count=100)             # no direction: the whole surface
    assert any(_strand_facts(sc4, c.id, 1)[2][1] < -0.5 for c in sc4.find_object('head_flock').children), 'some strands hang below'


def test_flock_covers_every_face_of_a_cube_and_can_flock_with_your_own_item():
    sc, op = _pull_scene(); op('add', type='cube', id='box', width=4, height=4, depth=4); op('flock', target='box', count=240, length=0.5)
    faces = {}
    for c in sc.find_object('box_flock').children:
        u = _strand_facts(sc, c.id, 0.5)[2]; k = max(range(3), key=lambda i: abs(u[i])); face = ('xyz'[k], 1 if u[k] > 0 else -1); faces[face] = faces.get(face, 0) + 1
    assert len(faces) == 6 and all(n >= 20 for n in faces.values()), faces              # 240 over 6 equal faces: about 40 each
    op('add', type='cube', id='pebble', width=0.3, height=0.3, depth=0.3, fill='#808080')
    op('flock', target='box', count=25, item='pebble', **{'from': 'up', 'as': 'gravel'})
    kids = sc.find_object('gravel').children; assert len(kids) == 25 and all(c.type == 'cube' and c.material.fill == '#808080' for c in kids)
    assert sc.find_object('pebble') is not None and sc.find_parent('pebble') is None, 'the item you flock with is left as it was'
    for kw, word in (({'count': 0}, 'count'), ({'count': 5000}, 'count'), ({'count': 5, 'spread': 30}, 'from'), ({'count': 5, 'item': 'nope'}, 'nope')):
        try: op('flock', target='box', **kw); assert False, kw
        except ValueError as e: assert word in str(e), (kw, str(e))


def test_a_flock_replays_exactly_on_undo():
    import tempfile, os
    from dwarvenmodeller.scene import Scene
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's'); f = p + '.dms'; _run_cli(['--new', p]); _run_cli(['-f', f, '-o', 'add', 'type=sphere', 'id=head', 'radius=5'])
        assert _run_cli(['-f', f, '-o', 'flock', 'target=head', 'count=30', 'from=up', 'length=1'])[0] == 0
        spots = lambda: [(c.id, str(c.transform.translate), str(c.transform.rotate)) for c in Scene.load(f).find_object('head_flock').children]
        before = spots(); assert len(before) == 30
        assert _run_cli(['-f', f, '-o', 'comment', 'text=later'])[0] == 0 and _run_cli(['-f', f, '--undo'])[0] == 0
        assert spots() == before, 'replaying the history rebuilds the same flock'


# -- Report line length: a Braille display shows one line of usually 40 cells, so a 493 character line is a dozen
#    screens of panning. Long lines wrap at word boundaries, the overlap sentences are short and front-loaded, and the pairs that need
#    attention come first. The grid, the ANSI render and the skeleton TABLE are left alone. ------------------------------------------

def _overlap_scene():
    sc, op = _pull_scene()
    op('add', type='sphere', id='a', radius=2); op('add', type='sphere', id='b', radius=2); op('move', target='b', place='1.5,0,0', force='true')
    op('add', type='sphere', id='mother', radius=3); op('move', target='mother', place='0,10,0')
    op('add', type='sphere', id='child', radius=2); op('move', target='child', place='1,10,0', force='true'); op('attach', child='child', to='mother', world_at='1,10,0')
    return sc, op


def test_the_default_report_fits_78_columns_and_wrapping_loses_nothing():
    import os, dwarvenmodeller
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback, _generate_feedback
    sc = Scene.load(os.path.join(os.path.dirname(dwarvenmodeller.__file__), 'assets', 'aldric.dms'))
    for kw in ({}, {'target_id': sc.all_objects()[0].id}):
        text = generate_feedback(sc, tty=False, **kw)
        long = [l for l in text.splitlines() if len(l) > 78]
        assert not long, [(len(l), l[:60]) for l in long[:4]]
        assert ''.join(text.split()) == ''.join(_generate_feedback(sc, tty=False, **kw).split()), 'wrapping may only move line breaks'
    mapped = generate_feedback(sc, tty=False, mode='map')
    assert 'Key: object IDs' in mapped and max(len(l) for l in mapped.splitlines() if '\u00b7' in l) > 50, 'the grid is left as it is'
    assert max(len(l) for l in generate_feedback(sc, tty=False, mode='skeleton').splitlines()) > 78, 'the skeleton is a table: not wrapped'


def test_overlap_lines_are_short_and_the_pairs_that_need_attention_come_first():
    from dwarvenmodeller.feedback import generate_feedback
    sc, op = _overlap_scene()
    text = generate_feedback(sc, tty=False); lines = text.splitlines()
    head = [l for l in lines if l.startswith('Overlapping pairs (')]; assert head == ['Overlapping pairs (2): 1 normal, 1 clay contact.'], head
    contact_at = [i for i, l in enumerate(lines) if l.startswith('Clay contact')][0]; normal_at = [i for i, l in enumerate(lines) if l.startswith('Normal overlaps')][0]
    assert contact_at < normal_at, 'the pair you may need to act on is listed first'
    pairs = [l for l in lines if ' units deep ' in l]
    assert len(pairs) == 2 and all(len(l) <= 78 and l.startswith("  '") and ' and ' in l.split(':')[0] for l in pairs), pairs
    assert any("'a' and 'b':" in l for l in lines[contact_at:normal_at]) and any(l.strip().endswith('same subtree.') for l in lines[normal_at:])
    assert sum('press' in l for l in lines if 'merge_group' in l) == 1, 'the hint is said once, not on every pair'
    sc2, op2 = _pull_scene(); op2('add', type='sphere', id='p', radius=2)
    assert 'No overlaps detected.' in generate_feedback(sc2, tty=False)


def test_repeated_tags_are_grouped_so_a_tag_list_stays_short():
    from dwarvenmodeller.feedback import generate_feedback
    sc, op = _pull_scene(); op('add', type='sphere', id='s', radius=3)
    sc.find_object('s').tags = ['deformed_by=eye_left', 'deformed_by=eye_right', 'deformed_by=nose', 'carve=true']
    line = [l for l in generate_feedback(sc, tty=False).splitlines() if 'deformed_by' in l][0]
    assert line.count('deformed_by') == 1 and 'deformed_by=eye_left, eye_right, nose' in line and 'carve=true' in line, line


# ---- press must stop at the REAL surface, not at the bounding sphere ----------------------------------------------

def _press_pair(into, target, start, **press_kw):
    """A shape 'b' at the origin and a shape 't' placed at `start`, then press t into b. Returns (scene, op's message)."""
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for spec in ({'id': 'b', 'at': '0,0,0', **into}, {'id': 't', 'at': start, **target}):
        call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in spec.items()})
    msg = call_op('press', OPERATIONS['press'], sc, {'target': 't', 'into': 'b', **{k: str(v) for k, v in press_kw.items()}})
    return sc, msg


_BALL = {'type': 'sphere', 'radius': 2}
_CUBE10 = {'type': 'cube', 'width': 10, 'height': 10, 'depth': 10}
_CYL = {'type': 'cylinder', 'radius': 5, 'height': 10}


def _tris(sc, oid):
    from dwarvenmodeller.ops import _world_triangles
    return _world_triangles(sc.find_object(oid), sc.world_matrix_of(oid))


def test_reach_along_finds_where_a_line_from_the_centre_leaves_the_surface():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    from dwarvenmodeller.surface import reach_along
    import math
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in {'id': 'b', **_CUBE10}.items()})
    tris = _tris(sc, 'b')
    assert abs(reach_along(tris, (0, 0, 0), (0, 1, 0)) - 5.0) < 1e-6                    # straight through a face
    assert abs(reach_along(tris, (0, 0, 0), (1 / math.sqrt(2), 1 / math.sqrt(2), 0)) - 5 * math.sqrt(2)) < 1e-6   # through an edge
    assert reach_along(tris, (0, 0, 0), (0, 1, 0), ) is not None and reach_along([], (0, 0, 0), (0, 1, 0)) is None


def test_extent_toward_is_how_far_a_shape_reaches_that_way():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    from dwarvenmodeller.surface import extent_toward
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in {'id': 'b', 'type': 'cube', 'width': 5, 'height': 5, 'depth': 5}.items()})
    assert abs(extent_toward(_tris(sc, 'b'), (0, 0, 0), (0, -1, 0)) - 2.5) < 1e-6
    assert extent_toward([], (0, 0, 0), (0, -1, 0)) is None


def test_press_depth_zero_is_the_same_as_snap_on_every_shape():
    # the help says so in as many words: "depth=0 means surfaces just touching (same as snap)". It was 3.66 off on a cube.
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    for name, into in {'sphere': {'type': 'sphere', 'radius': 5}, 'cube': _CUBE10, 'cylinder': _CYL}.items():
        sc, _ = _press_pair(into, _BALL, '0,30,0', depth=0, axis='y')
        pressed = sc.world_pos(sc.find_object('t')).y
        sn = Scene()
        for spec in ({'id': 'b', 'at': '0,0,0', **into}, {'id': 't', 'at': '0,30,0', **_BALL}): call_op('add', OPERATIONS['add'], sn, {k: str(v) for k, v in spec.items()})
        call_op('snap', OPERATIONS['snap'], sn, {'target': 't', 'to': 'b'})
        assert abs(pressed - sn.world_pos(sn.find_object('t')).y) < 0.05, f'{name}: press depth=0 put the ball at y={pressed}, snap at {sn.world_pos(sn.find_object("t")).y}'


def test_press_depth_is_real_overlap_on_a_cube_and_a_cylinder():
    # the ball's lowest point must end up `depth` BELOW the real surface (top at y=5): centre at 5 + 2 - depth
    for into in (_CUBE10, _CYL):
        sc, _ = _press_pair(into, _BALL, '0,30,0', depth=1, axis='y')
        assert abs(sc.world_pos(sc.find_object('t')).y - 6.0) < 0.05, (into['type'], sc.world_pos(sc.find_object('t')).y)


def test_press_a_diagonal_line_stops_at_the_real_surface():
    # no axis: the line from the cube's centre to the ball. At 45 degrees it leaves through an EDGE, 5*sqrt(2) = 7.071 out.
    import math
    sc, _ = _press_pair(_CUBE10, _BALL, '20,20,0', depth=1)
    p = sc.world_pos(sc.find_object('t'))
    assert abs(math.sqrt(p.x ** 2 + p.y ** 2 + p.z ** 2) - (5 * math.sqrt(2) + 2 - 1)) < 0.05, p


def test_press_uses_the_pressing_shapes_own_reach_too():
    # a 5 unit cube pressed onto a ball of radius 5 along y: its face reaches 2.5 from its centre, not its bounding radius 4.33
    sc, _ = _press_pair({'type': 'sphere', 'radius': 5}, {'type': 'cube', 'width': 5, 'height': 5, 'depth': 5}, '0,30,0', depth=1, axis='y')
    assert abs(sc.world_pos(sc.find_object('t')).y - (5 + 2.5 - 1)) < 0.05, sc.world_pos(sc.find_object('t')).y


def test_press_on_a_sphere_is_exactly_as_before():
    # eyes in a skull: sphere on sphere was always exact and must not move
    sc, _ = _press_pair({'type': 'sphere', 'radius': 5}, _BALL, '0,30,0', depth=1)
    assert abs(sc.world_pos(sc.find_object('t')).y - 6.0) < 1e-6


def test_press_reports_the_real_penetration_not_the_asked_one():
    # the message used to recompute the same bounding-sphere sum, so it agreed with itself while the ball floated. Measure the
    # overlap independently: the ball's lowest point is its centre minus its radius, the cube's top is at y=5.
    import re
    sc, msg = _press_pair(_CUBE10, _BALL, '0,30,0', depth=1.5, axis='y')
    real = 5.0 - (sc.world_pos(sc.find_object('t')).y - 2.0)
    said = float(re.search(r'Penetration: (-?[0-9.]+)', msg).group(1))
    assert abs(said - real) < 0.05 and abs(real - 1.5) < 0.05, f'message says {said}, the ball is really {real} deep: {msg}'


def test_dent_has_the_same_real_surface_as_press():
    # dent was a copy of press's bounding-sphere arithmetic and floated off a cube the same way
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    import re
    for into in (_CUBE10, _CYL):
        sc = Scene()
        for spec in ({'id': 'b', 'at': '0,0,0', **into}, {'id': 't', 'at': '0,30,0', **_BALL}): call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in spec.items()})
        msg = call_op('dent', OPERATIONS['dent'], sc, {'target': 't', 'into': 'b', 'depth': '1'})
        y = sc.world_pos(sc.find_object('t')).y
        assert abs(y - 6.0) < 0.05, (into['type'], y)                              # lowest point 1 below the top at y=5
        assert abs(float(re.search(r'Penetration: (-?[0-9.]+)', msg).group(1)) - 1.0) < 0.05, msg


# ---- measure must say what the SHAPES do, not what their bounding spheres do --------------------------------------

def _cube_tris(width, at=(0, 0, 0), turn_y=0.0):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'c', 'width': str(width), 'height': str(width), 'depth': str(width),
                                           'at': ','.join(str(v) for v in at)})
    if turn_y: call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'c', 'y': str(turn_y)})
    return _tris(sc, 'c')


def test_nearest_approach_between_two_cubes_is_the_real_gap():
    from dwarvenmodeller.surface import nearest_approach
    import math
    a = _cube_tris(10)
    assert abs(nearest_approach(a, _cube_tris(10, (12, 0, 0))) - 2.0) < 1e-9                    # face to face
    assert abs(nearest_approach(a, _cube_tris(10, (12, 12, 0))) - 2 * math.sqrt(2)) < 1e-9      # edge to edge
    assert abs(nearest_approach(a, _cube_tris(10, (12, 12, 12))) - 2 * math.sqrt(3)) < 1e-9     # corner to corner
    assert nearest_approach([], a) is None and nearest_approach(a, []) is None


def test_nearest_approach_finds_a_crossing_edge_pair_that_no_corner_gives():
    # two turned cubes whose closest points are on edges, not corners: must agree with a dense brute-force sampling of both surfaces
    from dwarvenmodeller.surface import nearest_approach
    import math, random
    from dwarvenmodeller.collision import meshes_overlap
    a, b = _cube_tris(10, (0, 0, 0), 25), _cube_tris(10, (13.5, 1.0, 3.0), 62)
    assert not meshes_overlap(a, b), 'a nearest distance only means something for shapes that do not overlap'
    got = nearest_approach(a, b)
    rnd = random.Random(7)
    def pts(tris, n):
        out = []
        for _ in range(n):
            p, q, r = rnd.choice(tris); u, v = rnd.random(), rnd.random()
            if u + v > 1: u, v = 1 - u, 1 - v
            out.append(tuple(p[i] + u * (q[i] - p[i]) + v * (r[i] - p[i]) for i in range(3)))
        return out
    sample = min(math.dist(x, y) for x in pts(a, 700) for y in pts(b, 700))
    assert got <= sample + 1e-9, (got, sample)                 # exact can never be worse than any sampled pair
    assert sample - got < 0.35, (got, sample)                  # and the sampling gets close to it, so it is the right region


def test_measure_two_cubes_really_two_apart_says_two_apart_not_overlapping():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for i, at in (('a', '0,0,0'), ('b', '12,0,0')):
        call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': i, 'width': '10', 'height': '10', 'depth': '10', 'at': at})
    msg = call_op('measure', OPERATIONS['measure'], sc, {'from': 'a', 'to': 'b'})
    assert 'overlapping' not in msg and '2.000 units' in msg and 'not touching' in msg, msg


def test_measure_says_overlapping_only_when_the_solids_really_share_space():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for i, at in (('a', '0,0,0'), ('b', '8,0,0')):                 # 10-cubes 8 apart: 2 units of overlap along x
        call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': i, 'width': '10', 'height': '10', 'depth': '10', 'at': at})
    msg = call_op('measure', OPERATIONS['measure'], sc, {'from': 'a', 'to': 'b'})
    assert 'overlapping' in msg and '2.000' in msg, msg


def test_measure_agrees_with_press_the_ball_pressed_one_deep_is_one_deep():
    # the two operations check each other: press depth=1 on a cube, then measure must say 1.000 of overlap along the line
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc, _ = _press_pair(_CUBE10, _BALL, '0,30,0', depth=1, axis='y')
    msg = call_op('measure', OPERATIONS['measure'], sc, {'from': 'b', 'to': 't'})
    assert 'overlapping' in msg and '1.000' in msg, msg


def test_measure_two_balls_is_unchanged_in_substance():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for i, at in (('a', '0,0,0'), ('b', '9,0,0')):                 # radii 3 and 4: 2 apart
        call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': i, 'radius': '3' if i == 'a' else '4', 'at': at})
    msg = call_op('measure', OPERATIONS['measure'], sc, {'from': 'a', 'to': 'b'})
    assert '9.0000 units' in msg and '2.0' in msg and 'overlapping' not in msg, msg


# ---- snap must leave the REAL surfaces touching, not their bounding spheres --------------------------------------

_SNAP_INTO = {'sphere': {'type': 'sphere', 'radius': 5}, 'cube': _CUBE10, 'cylinder': _CYL, 'octahedron': {'type': 'octahedron', 'radius': 5},
              'tetrahedron': {'type': 'tetrahedron', 'radius': 5}, 'dodecahedron': {'type': 'dodecahedron', 'radius': 5},
              'capsule': {'type': 'capsule', 'radius': 3, 'height': 10}, 'torus': {'type': 'torus'}}


def _snap_pair(into, target, start, **kw):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for spec in ({'id': 'b', 'at': '0,0,0', **into}, {'id': 't', 'at': start, **target}):
        call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in spec.items()})
    call_op('snap', OPERATIONS['snap'], sc, {'target': 't', 'to': 'b', **{k: str(v) for k, v in kw.items()}})
    return sc


def test_snap_a_ball_leaves_the_real_surfaces_touching_on_every_shape_and_direction():
    # snap's own promise: "just touches the surface". Checked on the real triangles: not overlapping, and under 0.05 apart
    # (a tessellated ball sits a hair inside its radius). It was 2.12 off on an octahedron face.
    from dwarvenmodeller.collision import meshes_overlap
    from dwarvenmodeller.surface import nearest_approach
    for name, into in _SNAP_INTO.items():
        for start in ('0,30,0', '20,20,0', '20,20,20'):
            sc = _snap_pair(into, _BALL, start)
            a, b = _tris(sc, 'b'), _tris(sc, 't')
            assert not meshes_overlap(a, b), f'{name} from {start}: the ball sank into it'
            gap = nearest_approach(a, b)
            assert gap < 0.05, f'{name} from {start}: snap left the ball {gap:.3f} off the surface'


def test_snap_a_cube_onto_a_sphere_uses_the_cubes_own_reach():
    # a 5-unit cube above a ball of radius 5: its face reaches 2.5 from its centre, not its bounding radius 4.33
    sc = _snap_pair({'type': 'sphere', 'radius': 5}, {'type': 'cube', 'width': 5, 'height': 5, 'depth': 5}, '0,30,0')
    assert abs(sc.world_pos(sc.find_object('t')).y - 7.5) < 0.05, sc.world_pos(sc.find_object('t')).y


def test_snap_a_cube_onto_every_shape_leaves_no_gap():
    from dwarvenmodeller.collision import meshes_overlap
    from dwarvenmodeller.surface import nearest_approach
    cube = {'type': 'cube', 'width': 5, 'height': 5, 'depth': 5}
    for name, into in _SNAP_INTO.items():
        # above the ring itself for the torus: straight over its hole every point of the ring is equally near, so the contact line
        # tilts and a flat cube cannot rest on it (snap works along ONE contact line, as it always has)
        sc = _snap_pair(into, cube, '2.5,30,0' if name == 'torus' else '0,30,0')
        a, b = _tris(sc, 'b'), _tris(sc, 't')
        assert not meshes_overlap(a, b), name
        assert nearest_approach(a, b) < 0.05, f'{name}: {nearest_approach(a, b):.3f} off'


def test_snap_gap_is_still_honoured():
    sc = _snap_pair(_CUBE10, _BALL, '0,30,0', gap=1)
    assert abs(sc.world_pos(sc.find_object('t')).y - 8.0) < 0.05, sc.world_pos(sc.find_object('t')).y


def test_snap_a_ball_onto_a_cube_or_cylinder_is_exactly_as_before():
    # these two were already exact (analytic closest point): they must not move
    for into in (_CUBE10, _CYL):
        sc = _snap_pair(into, _BALL, '0,30,0')
        assert abs(sc.world_pos(sc.find_object('t')).y - 7.0) < 1e-9, into['type']


# ---- a hidden cutter must travel with the shape it cuts -----------------------------------------------------------

def _carved_volume(sc):
    from dwarvenmodeller.primitives import tessellate_scene
    return _volume(tessellate_scene(sc, carving='strict'))


def _hollow_ball(*steps):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'b', 'radius': '5'})
    for verb, kw in steps[:1] if steps and steps[0][0] == 'scale' else ():            # a scale done BEFORE hollowing
        call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
    call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1'})
    for verb, kw in steps[1:] if steps and steps[0][0] == 'scale' else steps:
        call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
    return sc


def test_a_hollowed_shape_keeps_its_hollow_when_moved():
    # it went from 253.317 to 519.093: the cavity stayed behind at the origin, and being empty space nobody could see it was gone
    hollow = _carved_volume(_hollow_ball())
    assert abs(hollow - 253.317) < 0.01, hollow
    assert abs(_carved_volume(_hollow_ball(('move', {'to': '20,0,0'}))) - hollow) < 0.01


def test_a_hollowed_shape_keeps_its_hollow_when_scaled():
    # scaled x2 after hollowing: a ball of radius 10 with a cavity of radius 8, so 8 x the volume (it was 3886.965)
    assert abs(_carved_volume(_hollow_ball(('move', {'to': '3,0,0'}), ('scale', {'uniform': '2'}))) - 8 * 253.317) < 0.1


def test_hollowing_an_already_scaled_shape_scales_the_wall_with_it():
    # scaled x2 BEFORE hollowing, wall=1 in the shape's own units: the same ball and cavity doubled, so again 8 x 253.317 (it was 3887.0)
    assert abs(_carved_volume(_hollow_ball(('scale', {'uniform': '2'}))) - 8 * 253.317) < 0.1


def test_a_hollowed_cube_keeps_its_hollow_when_turned():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'b', 'width': '10', 'height': '10', 'depth': '10'})
    call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1'})
    call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'b', 'y': '45'}); call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'b', 'x': '30'})
    assert abs(_carved_volume(sc) - 488.0) < 0.01, _carved_volume(sc)                 # 1000 - 8x8x8 whatever way it is turned (it was 501.807)


def test_an_open_vessel_keeps_its_opening_when_moved_and_turned():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    def vase(*steps):
        sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cylinder', 'id': 'b', 'radius': '5', 'height': '12'})
        call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1', 'open': 'top'})
        for verb, kw in steps: call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
        return _carved_volume(sc)
    plain = vase()
    assert abs(vase(('move', {'to': '7,-3,2'})) - plain) < 0.01
    assert abs(vase(('rotate', {'z': '90'}), ('move', {'to': '-4,9,1'})) - plain) < 0.05


def test_the_cavity_is_a_child_of_its_shape_and_goes_when_the_shape_goes():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _hollow_ball()
    assert sc.find_parent('b_cavity') is not None and sc.find_parent('b_cavity').id == 'b'
    call_op('delete', OPERATIONS['delete'], sc, {'target': 'b'})
    assert [o.id for o in sc.all_objects()] == [], 'a deleted shape left its invisible cavity behind'


def test_a_hollowed_shape_inside_a_moving_group_keeps_its_hollow():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'null', 'id': 'g'})
    call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'b', 'radius': '5'}); call_op('attach', OPERATIONS['attach'], sc, {'child': 'b', 'to': 'g', 'at': '0,0,0'})
    call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1'})
    before = _carved_volume(sc)
    call_op('move', OPERATIONS['move'], sc, {'target': 'g', 'to': '10,10,10'}); call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'g', 'y': '70'})
    assert abs(before - 253.317) < 0.01 and abs(_carved_volume(sc) - before) < 0.01


def test_a_clone_of_a_hollowed_shape_is_hollow_and_leaves_the_original_alone():
    # the clone copied its cavity but still pointed at the ORIGINAL's, so (with the cavity a child) both lost their hollow: 1038.185.
    # (before the cavity became a child the clone was simply solid: 772.410.) Both must be hollow: 2 x 253.317.
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _hollow_ball()
    call_op('clone', OPERATIONS['clone'], sc, {'target': 'b', 'as': 'c'}); call_op('move', OPERATIONS['move'], sc, {'target': 'c', 'to': '20,0,0'})
    assert abs(_carved_volume(sc) - 2 * 253.317) < 0.02, _carved_volume(sc)
    tags = {o.id: o.tags for o in sc.all_objects()}
    cavity_of_clone = [i for i in tags if i not in ('b', 'c', 'b_cavity')][0]
    assert f'deformed_by={cavity_of_clone}' in tags['c'] and f'pressed_into=c' in tags[cavity_of_clone], tags
    assert 'deformed_by=b_cavity' in tags['b'] and 'pressed_into=b' in tags['b_cavity'], 'the original must not change'


def test_a_mirror_of_a_hollowed_shape_is_hollow_and_leaves_the_original_alone():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _hollow_ball(('move', {'to': '8,0,0'}))
    call_op('mirror', OPERATIONS['mirror'], sc, {'target': 'b', 'axis': 'x', 'as': 'm'})
    assert abs(_carved_volume(sc) - 2 * 253.317) < 0.02, _carved_volume(sc)
    tags = {o.id: o.tags for o in sc.all_objects()}
    cavity_of_mirror = [i for i in tags if i not in ('b', 'm', 'b_cavity')][0]
    assert f'deformed_by={cavity_of_mirror}' in tags['m'] and 'pressed_into=m' in tags[cavity_of_mirror], tags
    assert 'deformed_by=b_cavity' in tags['b'], 'the original must not change'


# ---- old files keep a hollow's cavity as a top-level object: move it under its shape when the file is loaded ---------

def _old_layout(sc, base_id, cavity_id):
    """Turn a scene made by the current hollow back into the layout older DMs saved: the cavity a SIBLING of its shape carrying the
    shape's own local position and turn (no scale), not a child."""
    base, cav = sc.find_object(base_id), sc.find_object(cavity_id)
    base.children.remove(cav)
    t = cav.transform.translate
    cav.transform.translate = type(t)(base.transform.translate.x + t.x, base.transform.translate.y + t.y, base.transform.translate.z + t.z)
    cav.transform.rotate = type(t)(base.transform.rotate.x, base.transform.rotate.y, base.transform.rotate.z)
    parent = sc.find_parent(base_id)
    (parent.children if parent else sc.objects).append(cav)
    return sc


def _save_and_load(sc, tmp_path, name='old.dms'):
    from dwarvenmodeller.scene import Scene
    p = tmp_path / name; sc.save(str(p)); return Scene.load(str(p))


def test_loading_an_old_file_moves_the_cavity_under_its_shape_and_keeps_the_carve_exactly(tmp_path):
    sc = _old_layout(_hollow_ball(), 'b', 'b_cavity')
    assert sc.find_parent('b_cavity') is None and abs(_carved_volume(sc) - 253.317) < 0.01                  # the old layout, as it was
    loaded = _save_and_load(sc, tmp_path)
    assert loaded.find_parent('b_cavity').id == 'b', 'the cavity should sit inside its shape now'
    assert abs(_carved_volume(loaded) - 253.317) < 0.01, 'the carve must be exactly what it was'
    from dwarvenmodeller.ops import OPERATIONS, call_op
    call_op('move', OPERATIONS['move'], loaded, {'target': 'b', 'to': '20,0,0'})
    assert abs(_carved_volume(loaded) - 253.317) < 0.01, 'moving the shape of an old file still lost the hollow'
    assert any('b_cavity' in n for n in loaded.load_notes), loaded.load_notes


def test_migration_keeps_a_turned_open_vessel_exactly(tmp_path):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cylinder', 'id': 'b', 'radius': '5', 'height': '12'})
    call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1', 'open': 'top'})
    call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'b', 'z': '35'}); call_op('move', OPERATIONS['move'], sc, {'target': 'b', 'to': '4,-2,3'})
    old = _old_layout(sc, 'b', 'b_cavity'); before = _carved_volume(old); wp = old.world_pos(old.find_object('b_cavity'))
    loaded = _save_and_load(old, tmp_path)
    assert loaded.find_parent('b_cavity').id == 'b'
    lp = loaded.world_pos(loaded.find_object('b_cavity'))
    assert abs(lp.x - wp.x) + abs(lp.y - wp.y) + abs(lp.z - wp.z) < 1e-6, (wp, lp)
    assert abs(_carved_volume(loaded) - before) < 1e-6


def test_migration_leaves_a_scaled_shape_alone_and_says_why(tmp_path):
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _hollow_ball(); call_op('scale', OPERATIONS['scale'], sc, {'target': 'b', 'uniform': '2'})
    old = _old_layout(sc, 'b', 'b_cavity'); before = _carved_volume(old)
    loaded = _save_and_load(old, tmp_path)
    assert loaded.find_parent('b_cavity') is None, 'a scaled shape cannot be migrated exactly: it must be left as it was'
    assert abs(_carved_volume(loaded) - before) < 1e-6
    assert any('b_cavity' in n and 'scale' in n for n in loaded.load_notes), loaded.load_notes


def test_migration_is_idempotent_and_a_new_file_has_nothing_to_migrate(tmp_path):
    from dwarvenmodeller.scene import Scene
    new = _save_and_load(_hollow_ball(), tmp_path, 'new.dms')
    assert new.load_notes == [] and new.find_parent('b_cavity').id == 'b'
    again = _save_and_load(_old_layout(_hollow_ball(), 'b', 'b_cavity'), tmp_path, 'old.dms')
    again.save(str(tmp_path / 'resaved.dms')); twice = Scene.load(str(tmp_path / 'resaved.dms'))
    assert twice.load_notes == [] and twice.find_parent('b_cavity').id == 'b'


def test_migration_never_touches_a_pressed_part(tmp_path):
    sc, _ = _press_pair(_CUBE10, _BALL, '0,30,0', depth=1, axis='y')
    from dwarvenmodeller.ops import OPERATIONS, call_op
    call_op('tag', OPERATIONS['tag'], sc, {'target': 't', 'add': 'pressed_into=b,pressed_part=true'})
    loaded = _save_and_load(sc, tmp_path)
    assert loaded.find_parent('t') is None and loaded.load_notes == []


def test_migration_leaves_a_cavity_named_in_a_saved_pose_alone(tmp_path):
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _old_layout(_hollow_ball(), 'b', 'b_cavity')
    call_op('pose', OPERATIONS['pose'], sc, {'name': 'rest'})
    loaded = _save_and_load(sc, tmp_path)
    assert loaded.find_parent('b_cavity') is None and any('pose' in n for n in loaded.load_notes), loaded.load_notes


def test_the_command_line_says_when_it_moved_a_cavity(tmp_path):
    import subprocess, sys, os
    sc = _old_layout(_hollow_ball(), 'b', 'b_cavity'); p = tmp_path / 'old.dms'; sc.save(str(p))
    r = subprocess.run([sys.executable, '-m', 'dwarvenmodeller', '-f', str(p), '--list', '--no-save'], capture_output=True, text=True,
                       env=dict(os.environ, HOME=str(tmp_path)))
    assert 'b_cavity' in r.stderr and 'inside' in r.stderr, r.stderr


# ---- slice. A cut plane lives on the shape, in the shape's OWN frame, and follows it ----------------------------------

def _random_matrix(rnd):
    from dwarvenmodeller.math_utils import Mat4, Vec3
    return Mat4.from_trs(Vec3(rnd.uniform(-9, 9), rnd.uniform(-9, 9), rnd.uniform(-9, 9)),
                         Vec3(rnd.uniform(0, 360), rnd.uniform(0, 360), rnd.uniform(0, 360)),
                         Vec3(rnd.uniform(0.3, 3), rnd.uniform(0.3, 3), rnd.uniform(0.3, 3)))     # turned, moved and scaled differently on each axis


def test_a_plane_means_the_same_side_in_the_shapes_frame_and_in_the_world():
    # world plane (n.p <= off) -> the shape's own frame -> a point is on the kept side in one exactly when it is in the other.
    # Under a scale that differs by axis the normal must use the INVERSE TRANSPOSE, which a plain transform gets wrong.
    from dwarvenmodeller.surface import plane_to_local, plane_to_world
    from dwarvenmodeller.math_utils import Vec3
    import random
    rnd = random.Random(11)
    for _ in range(40):
        M = _random_matrix(rnd)
        n = [rnd.uniform(-1, 1) for _ in range(3)]; l = sum(v * v for v in n) ** 0.5; n = tuple(v / l for v in n); off = rnd.uniform(-5, 5)
        nl, dl = plane_to_local(M.m, n, off)
        for _ in range(30):
            pl = Vec3(rnd.uniform(-6, 6), rnd.uniform(-6, 6), rnd.uniform(-6, 6)); pw = M * pl
            assert (nl[0] * pl.x + nl[1] * pl.y + nl[2] * pl.z <= dl) == (n[0] * pw.x + n[1] * pw.y + n[2] * pw.z <= off)
        n2, off2 = plane_to_world(M.m, nl, dl)                                    # and back again
        assert max(abs(a - b) for a, b in zip(n2, n)) < 1e-9 and abs(off2 - off) < 1e-9, (n, n2, off, off2)
        assert abs(sum(v * v for v in n2) - 1.0) < 1e-9, 'the world normal is a unit vector'


def _clip_ball(*clips, radius=5, steps=()):
    """A ball 'b' with cut planes (nx, ny, nz, d) in its own frame, then ops (verb, kwargs) on it."""
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'b', 'radius': str(radius)})
    for c in clips: call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=' + ':'.join(str(v) for v in c)})
    for verb, kw in steps: call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
    return sc


def test_a_cut_plane_splits_a_ball_into_pieces_that_add_up_to_the_whole():
    whole = _carved_volume(_clip_ball())
    low, high = _carved_volume(_clip_ball((0, 1, 0, 1))), _carved_volume(_clip_ball((0, -1, 0, -1)))        # keep y <= 1, keep y >= 1
    assert abs(whole - 519.093) < 0.01 and abs(low - 336.588) < 0.01 and abs(high - 182.505) < 0.01, (whole, low, high)
    assert abs(low + high - whole) < 1e-6, 'nothing lost, nothing gained'


def test_the_cut_follows_the_shape_when_it_is_moved_and_turned():
    from dwarvenmodeller.primitives import tessellate_scene
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    def xs(*steps):
        sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'b', 'width': '10', 'height': '10', 'depth': '10'})
        call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=0:1:0:2'})                       # keep the shape's own y <= 2
        for verb, kw in steps: call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
        v = [p[0] for tris, _, _ in tessellate_scene(sc, carving='strict') for t in tris for p in t]; return round(min(v), 6), round(max(v), 6)
    assert xs() == (-5.0, 5.0)
    assert xs(('rotate', {'z': '90'})) == (-2.0, 5.0)              # turned a quarter: the cut now limits x, still 7 thick
    assert xs(('rotate', {'z': '90'}), ('move', {'to': '20,0,0'})) == (18.0, 25.0)


def test_the_cut_is_right_on_a_shape_scaled_differently_on_each_axis_and_turned():
    # cube 10 stretched x2, cut at its own y=2, then turned 30 about z: still 20 x 7 x 10 = 1400. A plane transformed like a point
    # (not by the inverse transpose) tilts and gives another volume.
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'b', 'width': '10', 'height': '10', 'depth': '10'})
    call_op('scale', OPERATIONS['scale'], sc, {'target': 'b', 'x': '2'}); call_op('rotate', OPERATIONS['rotate'], sc, {'target': 'b', 'z': '30'})
    call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=0:1:0:2'})
    assert abs(_carved_volume(sc) - 1400.0) < 1e-6, _carved_volume(sc)


def test_a_hollowed_shape_can_be_cut_and_the_pieces_still_add_up():
    def piece(clip):
        sc = _hollow_ball(); from dwarvenmodeller.ops import OPERATIONS, call_op
        call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=' + ':'.join(str(v) for v in clip)}); return _carved_volume(sc)
    a, b = piece((0, 1, 0, 0.7)), piece((0, -1, 0, -0.7))
    assert abs(a + b - _carved_volume(_hollow_ball())) < 1e-6 and 100 < a < 150 and 100 < b < 150, (a, b)       # not the rounded 253.317


def test_two_cuts_keep_only_the_slab_between_them():
    # keep y <= 2 and y >= -1: a slab 3 thick of a 10-cube = 300
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'cube', 'id': 'b', 'width': '10', 'height': '10', 'depth': '10'})
    for clip in ('0:1:0:2', '0:-1:0:1'): call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=' + clip})
    assert abs(_carved_volume(sc) - 300.0) < 1e-6


def test_a_welded_shape_cannot_be_cut_and_the_message_says_so():
    # a welded shape lives in one fused triangle blob ('b+x'); a plane meant for one member must not cut the whole blob
    import pytest
    from dwarvenmodeller.carving import carve_triples, CarvingUnavailable
    sc = _clip_ball((0, 1, 0, 1))
    fused = [([((0, 0, 0), (1, 0, 0), (0, 1, 0))], None, 'b+x')]
    with pytest.raises(CarvingUnavailable) as e: carve_triples(sc, fused, mode='strict')
    assert 'welded' in str(e.value) and "'b'" in str(e.value), str(e.value)


def test_a_cut_that_cannot_be_made_is_named_as_a_cut(monkeypatch):
    import pytest
    from dwarvenmodeller.carving import CarvingUnavailable
    from dwarvenmodeller.primitives import tessellate_scene
    _no_manifold(monkeypatch)
    with pytest.raises(CarvingUnavailable) as e: tessellate_scene(_clip_ball((0, 1, 0, 1)), carving='strict')
    assert "'b' is cut by a plane" in str(e.value) and 'manifold3d' in str(e.value), str(e.value)


def test_clips_reads_the_tags_and_remove_clips_takes_them_off_and_nothing_else():
    from dwarvenmodeller.carving import clips, remove_clips
    sc = _clip_ball((0, 1, 0, 1), (1, 0, 0, 2.5))
    sc.find_object('b').tags.append('clip=not:a:plane')                           # a hand-written tag that does not parse: ignored, kept
    sc.find_object('b').tags.append('carve=true')
    assert clips(sc) == {'b': [((0.0, 1.0, 0.0), 1.0), ((1.0, 0.0, 0.0), 2.5)]}, clips(sc)
    assert remove_clips(sc.find_object('b')) == 2
    assert 'carve=true' in sc.find_object('b').tags and clips(sc) == {}


def test_pov_draws_a_cut_shape_from_its_carved_triangles_whatever_its_type(tmp_path):
    import shutil
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    for kind, dims in (('cube', {'width': 10, 'height': 10, 'depth': 10}), ('sphere', {'radius': 5}), ('cylinder', {'radius': 4, 'height': 10}),
                       ('octahedron', {'radius': 6})):
        sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': kind, 'id': 'b', **{k: str(v) for k, v in dims.items()}})
        call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=0:1:0:0'})
        p = tmp_path / f'{kind}.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
        assert '// b (cut by a plane)' in text and 'difference {' not in text, f'{kind}: {text[:400]}'
        if shutil.which('povray'): assert _pov_silhouette(p) > 0, f'{kind}: the cut shape drew nothing'


def test_pov_a_hollowed_and_cut_shape_names_both_and_is_drawn(tmp_path):
    import shutil
    from dwarvenmodeller import exporters as ex
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _hollow_ball(); call_op('tag', OPERATIONS['tag'], sc, {'target': 'b', 'add': 'clip=0:1:0:0'})
    p = tmp_path / 'both.pov'; ex.export_povray(sc, str(p)); text = p.read_text()
    assert '// b (carved by: b_cavity; cut by a plane)' in text and 'difference {' not in text, text[:500]
    if shutil.which('povray'): assert _pov_silhouette(p) > 0


def test_pov_still_draws_the_whole_shape_when_the_cut_cannot_be_made(tmp_path, monkeypatch):
    # no manifold3d: the picture must not lose the shape; it is drawn uncut and the file says so
    from dwarvenmodeller import exporters as ex
    _no_manifold(monkeypatch)
    p = tmp_path / 'whole.pov'; ex.export_povray(_clip_ball((0, 1, 0, 1)), str(p)); text = p.read_text()
    assert 'sphere {' in text and '// b: cut planes not applied' in text, text[:600]


# ---- the slice operation --------------------------------------------------------------------------------------------

def _scene_with(*specs):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene()
    for spec in specs: call_op('add', OPERATIONS['add'], sc, {k: str(v) for k, v in spec.items()})
    return sc


def _piece_volumes(sc):
    from dwarvenmodeller.primitives import tessellate_scene
    out = {}
    for tris, _, label in tessellate_scene(sc, carving='strict'):
        out[label] = out.get(label, 0.0) + _volume([(tris, None, label)])
    return out


def _span_y(sc, oid):
    from dwarvenmodeller.primitives import tessellate_scene
    ys = [p[1] for tris, _, label in tessellate_scene(sc, carving='strict') if label == oid for t in tris for p in t]
    return round(min(ys), 6), round(max(ys), 6)


def _slice(sc, **kw):
    from dwarvenmodeller.ops import OPERATIONS, call_op
    return call_op('slice', OPERATIONS['slice'], sc, {k: str(v) for k, v in kw.items()})


def test_slice_cuts_a_ball_in_two_and_the_pieces_add_up_to_the_whole():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); whole = _carved_volume(sc)
    msg = _slice(sc, target='b', at=1)                                   # from the top, 1 above the middle
    v = _piece_volumes(sc)
    assert abs(v['b'] - 336.588) < 0.01 and abs(v['b_top'] - 182.505) < 0.01 and abs(v['b'] + v['b_top'] - whole) < 1e-6, v
    assert _span_y(sc, 'b')[1] == 1.0 and _span_y(sc, 'b_top')[0] == 1.0, 'the wire came from above: the original keeps the part below'
    assert "'b_top'" in msg and '336.588' in msg and '182.505' in msg, msg


def test_slice_names_the_cut_off_piece_after_where_it_is_or_as_you_say():
    for word, name in (('up', 'b_top'), ('down', 'b_bottom'), ('left', 'b_left'), ('right', 'b_right'), ('away', 'b_far'), ('towards', 'b_near')):
        sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
        _slice(sc, target='b', **{'from': word})
        assert [o.id for o in sc.all_objects()] == ['b', name], (word, [o.id for o in sc.all_objects()])
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
    _slice(sc, target='b', **{'as': 'lid'}); _slice(sc, target='b', at=-1)                                   # a second piece named the same way
    assert [o.id for o in sc.all_objects()] == ['b', 'lid', 'b_top'], [o.id for o in sc.all_objects()]
    _slice(sc, target='b', at=-2)
    assert 'b_top_2' in [o.id for o in sc.all_objects()], 'a name already taken gets a number'


def test_slice_from_below_keeps_the_part_above_and_a_negative_at_goes_the_other_way():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _slice(sc, target='b', **{'from': 'down'}, at=1)         # wire from below, 1 below the middle
    assert _span_y(sc, 'b')[0] == -1.0 and _span_y(sc, 'b_bottom')[1] == -1.0
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _slice(sc, target='b', at=-1)                              # from the top, 1 BELOW the middle
    assert _span_y(sc, 'b')[1] == -1.0 and abs(_piece_volumes(sc)['b'] - 182.505) < 0.01


def test_slice_through_the_middle_by_default_gives_two_equal_halves():
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10}); _slice(sc, target='b')
    v = _piece_volumes(sc); assert abs(v['b'] - 500) < 1e-6 and abs(v['b_top'] - 500) < 1e-6, v


def test_slice_gap_moves_the_cut_off_piece_away_from_the_cut():
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10}); _slice(sc, target='b', gap=3)
    assert _span_y(sc, 'b') == (-5.0, 0.0) and _span_y(sc, 'b_top') == (3.0, 8.0), (_span_y(sc, 'b'), _span_y(sc, 'b_top'))


def test_slice_measures_at_in_world_units_even_on_a_scaled_shape():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5})
    from dwarvenmodeller.ops import OPERATIONS, call_op
    call_op('scale', OPERATIONS['scale'], sc, {'target': 'b', 'uniform': '2'}); call_op('move', OPERATIONS['move'], sc, {'target': 'b', 'to': '0,10,0'})
    _slice(sc, target='b', at=3)                                          # the ball is now radius 10 centred at y=10: cut at y=13
    assert _span_y(sc, 'b')[1] == 13.0 and _span_y(sc, 'b_top')[0] == 13.0


def test_slice_leaves_attached_parts_with_the_original_and_gives_hollows_to_both_pieces():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}, {'type': 'sphere', 'id': 'eye', 'radius': 1})
    call_op('attach', OPERATIONS['attach'], sc, {'child': 'eye', 'to': 'b', 'at': '0,4,0'})
    call_op('hollow', OPERATIONS['hollow'], sc, {'target': 'b', 'wall': '1'})
    whole = _carved_volume(sc); _slice(sc, target='b', at=0.7)
    assert sc.find_parent('eye').id == 'b', 'attached parts stay with the original'
    kids = lambda i: sorted(c.id for c in sc.find_object(i).children)
    assert kids('b') == ['b_cavity', 'eye'] and kids('b_top') == ['b_top_cavity'], (kids('b'), kids('b_top'))
    tags = {o.id: o.tags for o in sc.all_objects()}
    assert 'deformed_by=b_top_cavity' in tags['b_top'] and 'pressed_into=b_top' in tags['b_top_cavity'], tags
    assert 'deformed_by=b_cavity' in tags['b'], 'the original keeps its own cavity'
    v = _piece_volumes(sc); assert abs(v['b'] + v['b_top'] - (whole - v['eye'])) < 1e-6, (v, whole)


def test_slice_twice_cuts_a_slab_and_three_pieces_add_up():
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
    _slice(sc, target='b', at=2); _slice(sc, target='b', **{'from': 'down'}, at=1)
    v = _piece_volumes(sc)
    assert abs(v['b'] - 300) < 1e-6 and abs(v['b_top'] - 300) < 1e-6 and abs(v['b_bottom'] - 400) < 1e-6 and abs(sum(v.values()) - 1000) < 1e-6, v


def test_slice_refuses_a_cut_that_misses_the_shape_and_changes_nothing():
    import pytest
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
    with pytest.raises(ValueError) as e: _slice(sc, target='b', at=6)
    assert 'misses' in str(e.value) and "'b'" in str(e.value) and 'from -5 to 5' in str(e.value), str(e.value)
    assert [o.id for o in sc.all_objects()] == ['b'] and sc.find_object('b').tags == []


def test_slice_refuses_something_with_no_body_and_a_shape_that_is_not_closed():
    import pytest
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _scene_with({'type': 'null', 'id': 'n'})
    with pytest.raises(ValueError) as e: _slice(sc, target='n')
    assert 'no body' in str(e.value), str(e.value)
    sc = _scene_with({'type': 'prism', 'id': 'p', 'radius': 2, 'length': 10, 'sides': 8}); call_op('open', OPERATIONS['open'], sc, {'target': 'p', 'which': 'start'})
    with pytest.raises(ValueError) as e: _slice(sc, target='p')
    assert 'not a closed solid' in str(e.value), str(e.value)
    assert [o.id for o in sc.all_objects()] == ['p'] and sc.find_object('p').tags == [], 'nothing may be left behind by a refused cut'


def test_slice_needs_from_to_be_a_word_it_knows_and_at_and_gap_to_be_numbers():
    import pytest
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
    for bad in ({'from': 'sideways'}, {'at': 'middle'}, {'gap': 'lots'}, {'gap': -1}):
        with pytest.raises(ValueError): _slice(sc, target='b', **bad)
    assert [o.id for o in sc.all_objects()] == ['b']


def test_slice_gives_the_same_result_when_its_history_is_replayed():
    # --undo replays history: the same text must make the same names and cuts
    from dwarvenmodeller.ops import parse_op, OPERATIONS
    def run():
        sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5})
        for op in ('slice target=b at=1', 'slice target=b from=down at=2 gap=1'):
            verb, kw = parse_op(op); OPERATIONS[verb](sc, kw)
        return sorted((o.id, tuple(o.tags)) for o in sc.all_objects()), _piece_volumes(sc)
    assert run() == run()


def test_remove_clips_is_internal_and_there_is_no_unslice_command():
    from dwarvenmodeller.ops import OPERATIONS
    assert 'unslice' not in OPERATIONS and 'slice' in OPERATIONS


def test_slice_cuts_square_across_an_axis_however_the_view_is_tilted():
    # Under the default view 'up' on the screen is tilted 25 degrees from the world's vertical; a cut that followed it would slant.
    # slice snaps to the nearest axis, so a cut from the top is horizontal at any viewpoint.
    from dwarvenmodeller.ops import OPERATIONS, call_op
    for az, el in ((180, 25), (200, 40), (90, 10), (0, 30)):          # views where the screen's up is mostly vertical (steeper than 45: it is mostly along the table)
        sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
        call_op('viewpoint', OPERATIONS['viewpoint'], sc, {'az': str(az), 'el': str(el)})
        _slice(sc, target='b', at=1)
        assert _span_y(sc, 'b') == (-5.0, 1.0) and _span_y(sc, 'b_top') == (1.0, 5.0), (az, el, _span_y(sc, 'b'), _span_y(sc, 'b_top'))


def test_slice_without_manifold3d_still_cuts_the_tags_and_says_what_it_needs(monkeypatch):
    # the cut itself needs manifold3d; without it the operation must not crash: the pieces exist and the answer says what to install
    _no_manifold(monkeypatch)
    sc = _scene_with({'type': 'cube', 'id': 'b', 'width': 10, 'height': 10, 'depth': 10})
    msg = _slice(sc, target='b', at=1)
    assert [o.id for o in sc.all_objects()] == ['b', 'b_top'] and 'manifold3d' in msg, msg
    assert any(t.startswith('clip=') for t in sc.find_object('b').tags) and any(t.startswith('clip=') for t in sc.find_object('b_top').tags)


def test_the_report_says_in_words_that_a_shape_is_cut_and_where():
    # a blind user cannot see the cut: the report must say it, in the same felt words it uses for everything else
    from dwarvenmodeller.feedback import generate_feedback
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _slice(sc, target='b', at=1)
    text = ' '.join(generate_feedback(sc, tty=False).split())                       # the report wraps long lines
    top, low = text.split('b_top (sphere)')[1], text.split('b_top (sphere)')[0]
    assert 'Cut flat' in low and 'Cut flat' in top, text
    assert 'straight up past a plane 1.00 from its centre that way is gone' in low, low                       # the original lost the part above
    assert 'straight down past a plane 1.00 from its centre the other way is gone (that includes its centre)' in top, top      # it keeps only y >= 1
    assert 'includes its centre' not in low, low


def test_the_report_says_nothing_of_a_cut_for_a_shape_that_is_not_cut_and_follows_a_moved_one():
    from dwarvenmodeller.feedback import generate_feedback
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}, {'type': 'cube', 'id': 'c', 'width': 2, 'height': 2, 'depth': 2, 'at': '9,0,0'})
    assert 'Cut flat' not in generate_feedback(sc, tty=False)
    _slice(sc, target='b', at=1); call_op('move', OPERATIONS['move'], sc, {'target': 'b', 'to': '0,30,0'})
    assert 'up past a plane 1.00 from its centre' in generate_feedback(sc, tty=False)               # still 1 from ITS centre wherever it is


def test_a_cut_centre_is_said_and_no_tag_carries_a_negative_zero():
    from dwarvenmodeller.feedback import generate_feedback
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _slice(sc, target='b', at=-1)         # the original keeps only y <= -1: its centre is cut away
    assert 'includes its centre' in generate_feedback(sc, tty=False).split('b_top  (sphere)')[0]
    for o in sc.all_objects():
        assert all('-0:' not in t and not t.endswith('-0') for t in o.tags), o.tags


# ---- the scoop operation ---------------------------------------------------------------------------------------------

def _scoop(sc, **kw):
    from dwarvenmodeller.ops import OPERATIONS, call_op
    return call_op('scoop', OPERATIONS['scoop'], sc, {k: str(v) for k, v in kw.items()})


def _lens(R, r, d):
    """Volume two balls share: radius R and r, centres d apart (the textbook formula), to check a scoop against."""
    import math
    return math.pi * (R + r - d) ** 2 * (d * d + 2 * d * r - 3 * r * r + 2 * d * R + 6 * r * R - 3 * R * R) / (12 * d)


def test_scoop_takes_a_dent_out_of_a_ball_and_the_volume_matches_the_geometry():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); whole = _carved_volume(sc)
    msg = _scoop(sc, target='b', radius=3)                                  # from the top, half the tool sunk in
    tool = sc.find_object('b_scoop'); y = sc.world_pos(tool).y
    removed = whole - _carved_volume(sc)
    assert abs(removed - _lens(5, 3, y)) < 0.04 * _lens(5, 3, y), (removed, _lens(5, 3, y), y)
    assert 'b_scoop' in msg and f'{removed:.3f}' in msg, msg


def test_a_scoop_tool_is_hidden_empty_space_inside_the_shape_it_cuts():
    from dwarvenmodeller.carving import carvings, empty_space
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _scoop(sc, target='b', radius=3)
    assert sc.find_parent('b_scoop').id == 'b'
    tags = {o.id: o.tags for o in sc.all_objects()}
    assert 'carve=true' in tags['b'] and 'deformed_by=b_scoop' in tags['b'] and 'pressed_into=b' in tags['b_scoop'] and 'pressed_part=true' not in tags['b_scoop']
    assert 'b_scoop' in empty_space(sc, carvings(sc))


def test_a_scoop_moves_turns_and_scales_with_its_shape():
    from dwarvenmodeller.ops import OPERATIONS, call_op
    def volume(*steps):
        sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _scoop(sc, target='b', radius=3)
        for verb, kw in steps: call_op(verb, OPERATIONS[verb], sc, {'target': 'b', **kw})
        return _carved_volume(sc)
    base = volume()
    assert abs(volume(('move', {'to': '12,-4,7'})) - base) < 1e-6
    assert abs(volume(('rotate', {'x': '40', 'z': '25'})) - base) < 1e-6
    assert abs(volume(('scale', {'uniform': '2'})) - 8 * base) < 1e-4 * base                         # sizes are in the shape's own units


def test_scoop_depth_says_how_far_the_tool_sinks_in_and_from_says_where():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); top = max(p[1] for t in _tris(sc, 'b') for p in t)
    _scoop(sc, target='b', radius=3, depth=1)                               # a ball of 3 sunk 1 deep: its centre 2 above the surface
    assert abs(sc.world_pos(sc.find_object('b_scoop')).y - (top + 2)) < 0.02
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _scoop(sc, target='b', radius=2, **{'from': 'down'})
    assert sc.world_pos(sc.find_object('b_scoop')).y < -4, 'from=down scoops the bottom'


def test_scoop_can_use_any_shape_you_made_as_the_tool_and_hides_it():
    from dwarvenmodeller.carving import carvings, empty_space
    sc = _scene_with({'type': 'cube', 'id': 'block', 'width': 10, 'height': 10, 'depth': 10}, {'type': 'cylinder', 'id': 'drill', 'radius': 1, 'height': 6})
    before = _carved_volume(_scene_with({'type': 'cube', 'id': 'block', 'width': 10, 'height': 10, 'depth': 10}))
    msg = _scoop(sc, target='block', **{'with': 'drill'}, depth=3)
    assert sc.find_parent('drill').id == 'block' and 'drill' in empty_space(sc, carvings(sc)), 'the tool is hidden inside the shape'
    from dwarvenmodeller.primitives import tessellate_scene
    got = sum(_volume([(tris, None, lab)]) for tris, _, lab in tessellate_scene(sc, carving='strict') if lab == 'block')
    assert before - got > 8.0, (before, got)                                    # a 3-deep hole of radius 1: about 9.4
    assert "'drill' is now empty space" in msg, msg


def test_scoop_twice_makes_two_hollows_and_names_them_apart():
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); whole = _carved_volume(sc)
    _scoop(sc, target='b', radius=2); one = whole - _carved_volume(sc)
    _scoop(sc, target='b', radius=2, **{'from': 'down'})
    assert sorted(o.id for o in sc.all_objects()) == ['b', 'b_scoop', 'b_scoop_2']
    assert abs((whole - _carved_volume(sc)) - 2 * one) < 0.05 * one


def test_a_scooped_shape_can_be_cut_and_the_cut_off_piece_keeps_its_own_scoop():
    # the hidden tool is part of the shape: a slice gives the cut-off piece its own copy, and the pieces still add up
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _scoop(sc, target='b', radius=2); scooped = _carved_volume(sc)
    _slice(sc, target='b', at=-2)                                            # cut 2 below the middle: the cut-off top piece holds the dent
    v = _piece_volumes(sc)
    assert abs(v['b'] + v['b_top'] - scooped) < 1e-6, (v, scooped)
    tags = {o.id: o.tags for o in sc.all_objects()}
    assert 'deformed_by=b_top_scoop' in tags['b_top'] and 'pressed_into=b_top' in tags['b_top_scoop'], tags
    assert 'deformed_by=b_scoop' in tags['b'], 'the original keeps its own'


def test_scoop_refuses_what_it_cannot_do_and_leaves_nothing_behind():
    import pytest
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}, {'type': 'null', 'id': 'n'}, {'type': 'cube', 'id': 'tool', 'width': 2, 'height': 2, 'depth': 2, 'at': '30,0,0'})
    for kw, word in (({'target': 'n', 'radius': 1}, 'no body'), ({'target': 'b', 'radius': 0}, 'radius'), ({'target': 'b', 'radius': 1, 'with': 'tool'}, 'not both'),
                     ({'target': 'b', 'with': 'b'}, 'itself'), ({'target': 'b'}, 'radius='), ({'target': 'b', 'radius': 1, 'depth': 0}, 'depth'),
                     ({'target': 'b', 'radius': 1, 'as': 'tool'}, 'already'), ({'target': 'b', 'radius': 1, 'from': 'sideways'}, 'from='),
                     ({'target': 'b', 'with': 'nothing'}, 'nothing')):
        with pytest.raises(ValueError) as e: _scoop(sc, **kw)
        assert word in str(e.value), (kw, str(e.value))
    assert sorted(o.id for o in sc.all_objects()) == ['b', 'n', 'tool'] and sc.find_object('b').tags == [], 'a refused scoop changes nothing'
    # a tool that is not closed cannot carve: the existing shape must go back exactly as it was
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}, {'type': 'prism', 'id': 'tube', 'radius': 1, 'length': 6, 'sides': 8, 'at': '0,20,0'})
    call_op('open', OPERATIONS['open'], sc, {'target': 'tube', 'which': 'start'}); before = (sc.world_pos(sc.find_object('tube')).y, list(sc.find_object('tube').tags))
    with pytest.raises(ValueError) as e: _scoop(sc, target='b', **{'with': 'tube'})
    assert 'not a closed solid' in str(e.value) and sc.find_parent('tube') is None and sc.find_object('b').tags == []
    assert (sc.world_pos(sc.find_object('tube')).y, sc.find_object('tube').tags) == before, 'the tool must be back exactly where it was'


def test_scoop_without_manifold3d_still_sets_up_the_tool_and_says_what_it_needs(monkeypatch):
    _no_manifold(monkeypatch)
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); msg = _scoop(sc, target='b', radius=2)
    assert sc.find_object('b_scoop') is not None and 'manifold3d' in msg, msg


def test_the_report_says_a_hidden_tool_is_empty_space_and_that_a_shape_is_carved():
    from dwarvenmodeller.feedback import generate_feedback
    sc = _scene_with({'type': 'sphere', 'id': 'b', 'radius': 5}); _scoop(sc, target='b', radius=2)
    text = ' '.join(generate_feedback(sc, tty=False).split())
    assert "Empty space cut out of 'b'" in text and 'not drawn' in text, text
    assert "Carved by 'b_scoop'" in text, text
    hollow = ' '.join(generate_feedback(_hollow_ball(), tty=False).split())
    assert "Empty space cut out of 'b'" in hollow and "Carved by 'b_cavity'" in hollow, 'a hollow is described the same way'


def test_scoop_digs_into_the_middle_of_the_face_whatever_the_views_tilt():
    # under the default view the screen's up is tilted 25 degrees: following it put the tool on the far EDGE of a cube's top
    # (z = -5) and on a cylinder's rim. Like slice, scoop goes straight out from the centre along the nearest axis.
    from dwarvenmodeller.ops import OPERATIONS, call_op
    for shape, dims in (('cube', {'width': 10, 'height': 10, 'depth': 10}), ('cylinder', {'radius': 4, 'height': 10})):
        for az, el in ((180, 25), (200, 40), (90, 10)):
            sc = _scene_with({'type': shape, 'id': 'b', **dims}); call_op('viewpoint', OPERATIONS['viewpoint'], sc, {'az': str(az), 'el': str(el)})
            _scoop(sc, target='b', radius=2)
            p = sc.world_pos(sc.find_object('b_scoop'))
            assert abs(p.x) < 1e-6 and abs(p.y - 5.0) < 1e-6 and abs(p.z) < 1e-6, (shape, az, el, (p.x, p.y, p.z))


def test_scoop_on_a_shape_whose_centre_is_empty_still_finds_its_surface():
    # a torus: straight up from its centre passes through the hole and touches nothing. It falls back to where the surface faces that way.
    sc = _scene_with({'type': 'torus', 'id': 'b'}); whole = _carved_volume(sc)
    _scoop(sc, target='b', radius=0.3)
    assert whole - _carved_volume(sc) > 0.01


# ---- DM carries ALL of its own instructions; the README may not drift from the program ----------------------------------

def _dm_text(*args, tmp_path=None):
    import subprocess, sys, os, tempfile
    home = str(tmp_path) if tmp_path is not None else tempfile.mkdtemp()
    return subprocess.run([sys.executable, '-m', 'dwarvenmodeller', *args], capture_output=True, text=True, env=dict(os.environ, HOME=home)).stdout


def _readme():
    from dwarvenmodeller.cli import _project_text
    text = _project_text('README.md'); assert text, 'README.md must be found (source checkout or installed package)'; return text


def test_every_switch_the_readme_names_is_a_real_switch():
    # the skill taught --doctor for months after it was renamed: a document that names a switch must name one that exists
    import re
    helptext = _dm_text('--help')
    named = set(re.findall(r'(?<![\w-])--[a-z][a-z-]*', _readme()))
    missing = sorted(f for f in named if f not in helptext)
    assert not missing, f'README names switches --help does not know: {missing}'


def test_every_switch_help_ops_names_is_a_real_switch():
    import re
    helptext = _dm_text('--help')
    named = set(re.findall(r'(?<![\w-])--[a-z][a-z-]*', _dm_text('--help-ops')))
    missing = sorted(f for f in named if f not in helptext)
    assert not missing, f'--help-ops names switches --help does not know: {missing}'


def test_the_readme_names_every_shape_type_the_program_has():
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    import pytest, re
    with pytest.raises(ValueError) as e: call_op('add', OPERATIONS['add'], Scene(), {'type': 'zzz', 'id': 'a'})
    shapes = re.search(r'Valid: (.*)$', str(e.value)).group(1).split(', ')
    readme = _readme()
    assert [s for s in shapes if s not in readme] == [], [s for s in shapes if s not in readme]


def test_the_readme_names_every_bundled_sample_and_the_directory_the_code_uses(tmp_path, monkeypatch):
    import pathlib, dwarvenmodeller, os
    from dwarvenmodeller import cli
    readme = _readme()
    names = sorted(p.name for p in (pathlib.Path(dwarvenmodeller.__file__).parent / 'assets').glob('*.dms'))
    assert len(names) >= 7 and [n for n in names if n not in readme] == [], [n for n in names if n not in readme]
    monkeypatch.delenv('XDG_DATA_HOME', raising=False); monkeypatch.setenv('HOME', str(tmp_path))
    real = str(cli._samples_dir()).replace(str(tmp_path), '~')                       # what the code really uses by default
    assert real in readme and '$XDG_DATA_HOME/dwarvenmodeller/samples' in readme, (real, 'README names a different samples directory')


def test_the_readme_says_where_to_find_everything_and_it_is_all_real():
    readme = _readme(); section = readme.split('## Finding your way around')[1].split('\n## ')[0] if '## Finding your way around' in readme else ''
    for switch in ('--list-ops', '--help-ops', '--help', '--readme', '--philosophy', '--syscheck', '--export'):
        assert switch in section, f'{switch} should be in "Finding your way around"'
    assert 'changes nothing' in section and '--feedback' in section


def test_the_readme_installation_block_is_in_order():
    lines = _readme().splitlines(); i = lines.index('Or from source:')
    following = [l for l in lines[i + 1:] if l.strip()][0]
    assert following.startswith('    git clone'), f'"Or from source:" is followed by: {following!r}'


def test_the_readme_explains_the_scene_file_and_the_undo_that_drops_hand_edits():
    section = _readme().split('## The scene file')[1].split('\n## ')[0] if '## The scene file' in _readme() else ''
    assert 'history' in section and '--undo' in section and 'by hand' in section, section


def test_the_readme_says_every_kind_of_cut_is_carved_open():
    r = _readme()
    for word in ('hollowed', 'scooped', 'pressed', 'sliced'): assert word in r, word


def test_help_ops_says_the_axes_are_left_handed():
    text = _dm_text('--help-ops')
    assert 'left-handed' in text.lower().replace('left handed', 'left-handed') and '+Y up' in text, 'the compass section must state the handedness'


def test_nothing_the_package_ships_carries_internal_references():
    # A changelog, a README and comments describe what DM does for a user, not who or how it was made. No issue ids, no names of
    # people, no narration of how the work was handed on. (The patterns are built from pieces so this file does not match itself.)
    import re, pathlib, dwarvenmodeller
    bad = [r'TOF' + r'IX-\d', r'TO' + r'DO-\d', r'Dav' + r'id\b', r'hand-?' + r'over', r'this ' + r'session', r'(previous|prior|earlier) (instance|session)',
           r'ton' + r'ight', r'CONVER' + r'SATION', r'tra' + r'cker']
    here = pathlib.Path(dwarvenmodeller.__file__).parent
    files = sorted(here.glob('*.py')) + [here.parent / 'tests' / 'test_dwarvenmodeller.py', here.parent / 'README.md', here.parent / 'CHANGES.md']
    found = []
    for f in files:
        if not f.exists(): continue
        for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
            for pat in bad:
                if re.search(pat, line): found.append(f'{f.name}:{n}: {line.strip()[:90]}')
    assert not found, 'internal references crept back in:\n' + '\n'.join(found[:12])


# ---- a title and a description stored in the scene file itself ---------------------------------------------------------------

_AWKWARD_TITLE = 'Vase "No. 5" <draft> & café'
_AWKWARD_DESCRIPTION = "A tall vase with a flared lip. It is the second version,\nmade after the first one cracked & was thrown away."


def _titled(title=_AWKWARD_TITLE, description=_AWKWARD_DESCRIPTION):
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op
    sc = Scene(); call_op('add', OPERATIONS['add'], sc, {'type': 'sphere', 'id': 'b', 'radius': '2'})
    if title is not None: call_op('title', OPERATIONS['title'], sc, {'text': title})
    if description is not None: call_op('description', OPERATIONS['description'], sc, {'text': description})
    return sc


def test_a_scene_keeps_a_title_and_a_description_as_one_paragraph_each():
    from dwarvenmodeller.scene import Scene
    sc = Scene()
    assert sc.title == '' and sc.description == '', 'a scene without them has none'
    sc.title = '  Two\nlines \t here  '; sc.description = 'One\n\nparagraph,   spaced.'
    assert sc.title == 'Two lines here' and sc.description == 'One paragraph, spaced.', (sc.title, sc.description)
    sc.title = ''; assert sc.title == '' and 'title' not in sc.metadata, 'empty clears it, leaving no empty attribute behind'


def test_title_and_description_live_in_the_metadata_element_and_survive_a_save_and_load(tmp_path):
    # In <metadata> (not new elements): an older DM re-saves every metadata attribute, but drops an element it does not know.
    import xml.etree.ElementTree as ET
    from dwarvenmodeller.scene import Scene
    sc = _titled(); p = tmp_path / 'v.dms'; sc.save(str(p))
    attrs = ET.parse(str(p)).getroot().find('metadata').attrib
    assert attrs['title'] == _AWKWARD_TITLE and attrs['description'] == ' '.join(_AWKWARD_DESCRIPTION.split()), attrs
    back = Scene.load(str(p))
    assert back.title == _AWKWARD_TITLE and back.description == ' '.join(_AWKWARD_DESCRIPTION.split())
    back.save(str(tmp_path / 'again.dms')); assert Scene.load(str(tmp_path / 'again.dms')).title == _AWKWARD_TITLE      # and a second round


def test_a_file_with_no_title_or_description_loads_and_reports_exactly_as_before(tmp_path):
    import dwarvenmodeller, pathlib
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.feedback import generate_feedback
    for sample in sorted((pathlib.Path(dwarvenmodeller.__file__).parent / 'assets').glob('*.dms')):
        sc = Scene.load(str(sample))
        assert sc.title == '' and sc.description == '', sample.name
        report = generate_feedback(sc, tty=False)
        assert 'Title:' not in report and 'Description:' not in report, sample.name


def test_the_title_and_description_operations_set_clear_and_replay():
    import pytest
    from dwarvenmodeller.scene import Scene
    from dwarvenmodeller.ops import OPERATIONS, call_op, parse_op
    sc = _titled()
    assert sc.title == _AWKWARD_TITLE
    msg = call_op('title', OPERATIONS['title'], sc, {'text': ''}); assert sc.title == '' and 'cleared' in msg.lower(), msg
    msg = call_op('description', OPERATIONS['description'], sc, {'text': 'A short one.'}); assert 'A short one.' in msg and sc.description == 'A short one.'
    with pytest.raises(ValueError) as e: call_op('title', OPERATIONS['title'], sc, {})
    assert 'text=' in str(e.value), str(e.value)


def test_the_report_and_the_list_say_the_title_and_description_first():
    from dwarvenmodeller.feedback import generate_feedback
    sc = _titled('A little vase', 'Tall and thin.')
    text = generate_feedback(sc, tty=False)
    head = text.split('Scene contains')[0]
    assert 'Title: A little vase' in head and 'Description: Tall and thin.' in head, head
    only = generate_feedback(_titled('Just a title', None), tty=False)
    assert 'Title: Just a title' in only and 'Description:' not in only


def test_the_list_command_shows_them_too(tmp_path):
    sc = _titled('A little vase', 'Tall and thin.'); p = tmp_path / 'v.dms'; sc.save(str(p))
    out = _dm_text('-f', str(p), '--list', '--no-save', tmp_path=tmp_path)
    assert 'Title: A little vase' in out and 'Description: Tall and thin.' in out, out
    sc2 = _titled(None, None); sc2.save(str(p)); out2 = _dm_text('-f', str(p), '--list', '--no-save', tmp_path=tmp_path)
    assert 'Title:' not in out2 and 'Description:' not in out2


def test_the_exports_that_have_a_place_for_a_title_carry_it(tmp_path):
    import json, re
    from dwarvenmodeller import exporters as ex
    sc = _titled('A little vase', 'Tall & thin, with a <lip>.')
    p = tmp_path / 'v.svg'; ex.export_svg(sc, str(p)); svg = p.read_text(encoding='utf-8')
    assert re.search(r'<title>A little vase</title>', svg) and '<desc>Tall &amp; thin, with a &lt;lip&gt;.</desc>' in svg, svg[:500]
    p = tmp_path / 'v.obj'; ex.export_obj(sc, str(p)); obj = p.read_text(encoding='utf-8')
    assert '# Title: A little vase' in obj and '# Description: Tall & thin, with a <lip>.' in obj
    p = tmp_path / 'v.pov'; ex.export_povray(sc, str(p)); pov = p.read_text(encoding='utf-8')
    assert '// Title: A little vase' in pov and '// Description: Tall & thin, with a <lip>.' in pov
    p = tmp_path / 'v.x3d'; ex.export_x3d(sc, str(p)); x3d = p.read_text(encoding='utf-8')
    assert '<meta name="title" content="A little vase"/>' in x3d and 'content="Tall &amp; thin, with a &lt;lip&gt;."' in x3d, x3d[:600]
    p = tmp_path / 'v.gltf'; ex.export_gltf(sc, str(p)); g = json.loads(p.read_text(encoding='utf-8'))
    assert g['scenes'][0]['name'] == 'A little vase' and g['asset']['extras']['description'] == 'Tall & thin, with a <lip>.', g['asset']


def test_exports_of_an_untitled_scene_have_no_title_lines(tmp_path):
    import json
    from dwarvenmodeller import exporters as ex
    sc = _titled(None, None)
    for name, fn in (('v.svg', ex.export_svg), ('v.obj', ex.export_obj), ('v.pov', ex.export_povray), ('v.x3d', ex.export_x3d)):
        p = tmp_path / name; fn(sc, str(p)); text = p.read_text(encoding='utf-8')
        assert 'Title' not in text and '<title>' not in text and 'name="title"' not in text, name
    p = tmp_path / 'v.gltf'; ex.export_gltf(sc, str(p)); g = json.loads(p.read_text(encoding='utf-8'))
    assert 'name' not in g['scenes'][0] and 'extras' not in g['asset']


def test_a_title_and_description_with_awkward_characters_survive_the_undo_replay(tmp_path):
    # --undo rebuilds the scene by replaying the recorded history, so what the command line records for quotes, angle brackets, an
    # ampersand, an accent and a line break must replay to the same words. Driven through the real command line.
    import subprocess, sys, os
    env = dict(os.environ, HOME=str(tmp_path))
    def dm(*args): return subprocess.run([sys.executable, '-m', 'dwarvenmodeller', *args], capture_output=True, text=True, env=env, cwd=str(tmp_path))
    dm('--new', 'r')
    assert 'Title set' in dm('-f', 'r.dms', '--op', 'title', 'text=' + _AWKWARD_TITLE).stdout
    dm('-f', 'r.dms', '--op', 'description', 'text=' + _AWKWARD_DESCRIPTION)
    dm('-f', 'r.dms', '--op', 'add', 'type=sphere', 'id=b', 'radius=2')
    assert 'Undone' in dm('-f', 'r.dms', '--undo').stdout
    report = ' '.join(dm('-f', 'r.dms', '--feedback').stdout.split())                  # the report wraps long lines
    assert f'Title: {_AWKWARD_TITLE}' in report and f"Description: {' '.join(_AWKWARD_DESCRIPTION.split())}" in report, report[:400]


def test_a_picture_is_traced_into_vector_paths_whichever_vtracer_is_installed(tmp_path):
    import pytest
    vtracer = pytest.importorskip('vtracer'); Image = pytest.importorskip('PIL.Image'); draw = pytest.importorskip('PIL.ImageDraw')
    from dwarvenmodeller.exporters import _trace_png
    png, svg = tmp_path / 'square.png', tmp_path / 'square.svg'
    img = Image.new('RGBA', (64, 64), (255, 255, 255, 255)); draw.Draw(img).rectangle([16, 16, 47, 47], fill=(200, 30, 30, 255)); img.save(png)
    _trace_png(vtracer, str(png), str(svg))
    text = svg.read_text(encoding='utf-8')
    assert '<svg' in text and '<path' in text and 'fill="#' in text, text[:300]


def test_the_povray_embedded_svg_and_the_traced_svg_carry_them_too(tmp_path):
    import shutil
    import xml.etree.ElementTree as ET
    from dwarvenmodeller import exporters as ex
    if not shutil.which('povray'): return                                    # these two need POV-Ray; the native SVG is covered above
    sc = _titled('A little vase', 'Tall & thin.')
    for name, fn in (('p.svg', ex.export_svg_povray), ('t.svg', ex.export_svg_trace)):
        p = tmp_path / name; fn(sc, str(p))
        root = ET.parse(str(p)).getroot(); ns = '{http://www.w3.org/2000/svg}'
        assert [c.tag.replace(ns, '') for c in list(root)[:2]] == ['title', 'desc'], (name, [c.tag for c in list(root)[:3]])
        assert root.find(ns + 'title').text == 'A little vase' and root.find(ns + 'desc').text == 'Tall & thin.'


def test_the_readme_tells_you_a_scene_can_carry_its_own_title_and_description():
    section = _readme().split('## The scene file')[1].split('\n## ')[0]
    assert '`title' in section and '`description' in section, section
