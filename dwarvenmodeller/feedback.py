"""DwarvenModeller -- feedback: generate_feedback, ansi_render, text_layout."""
from __future__ import annotations
import math
from .constants import *
from .math_utils import *
from .scene import *
from .primitives import *
from .ops import *
from .view import View
# ═════════════════════════════════════════════════════════════════════════════




__all__ = ['generate_feedback', 'text_layout_summary', 'View']


def _describe_shape(obj):
    """What a blind sculptor's hands would need to hear to reproduce this
    object in clay, without ever seeing it or this file: side count,
    cross-section, spine (straight/curved/closed loop), twist, and how
    twist and side count interact (which facet lines up with which,
    and how many laps it takes for one to return to itself) -- pure
    physical shape grammar, computed from params DM already has.

    Deliberately does NOT report orientability, watertightness, or any
    other topological verdict as a labelled property -- that's not
    what a hand feels, and it isn't this function's job to adjudicate.
    What the hands can feel: facets, folds, twist, closure. That's it.
    """
    t = obj.type
    p = obj.params
    lines = []

    if t == 'prism':
        sides = int(float(p.get('sides', 4)))
        profile = p.get('profile', '')
        length = float(p.get('length', 6.0))
        twist_deg = float(p.get('twist', 0.0))
        curve_deg = float(p.get('curve', 0.0))
        wall = p.get('profile_wall', '')
        closed_profile = bool(float(p.get('profile_closed', 0.0) or 0.0))

        if profile:
            segs = _parse_profile(profile)
            n_corners = len(segs)
            if closed_profile and wall:
                lines.append(
                    f"A folded, closed loop of real material -- {n_corners} "
                    f"folds, like a strip of cardboard bent round into a "
                    f"tube and its own cut edges sealed shut. Solid, "
                    f"hollow inside, wall {float(wall):.2f} thick.")
            elif closed_profile:
                lines.append(
                    f"A folded, closed loop -- {n_corners} folds -- but no "
                    f"material thickness given: a sheet with nothing on "
                    f"either side of it, not something you could actually "
                    f"pick up.")
            else:
                lines.append(
                    f"An open folded strip -- {n_corners} folds, two loose "
                    f"ends, not closed into a loop.")
        else:
            lines.append(
                f"A {sides}-sided rod -- {sides} flat facets meeting at "
                f"{sides} edges, running its whole length, like a thick "
                f"{sides}-sided pencil.")

        is_loop = curve_deg != 0 and abs(curve_deg % 360.0) < 1e-6
        if curve_deg == 0:
            lines.append(f"The spine runs straight, {length:.2f} units long.")
        elif is_loop:
            laps = int(round(curve_deg / 360.0))
            lap_word = "once" if laps == 1 else f"{laps} times over"
            lines.append(
                f"The spine curves all the way round and joins back into "
                f"itself -- a closed loop, like a bracelet -- curling "
                f"{lap_word}, {length:.2f} units of tube going into it.")
        else:
            lines.append(
                f"The spine curves through {curve_deg:.0f}° -- an open "
                f"arc, not closed into a loop -- {length:.2f} units long.")

        if twist_deg != 0:
            step = 360.0 / sides if (not profile and sides > 0) else None
            shift = (twist_deg / step) if step else None
            if step and is_loop and abs(shift - round(shift)) < 1e-6:
                k = int(round(shift)) % sides
                if k == 0:
                    lines.append(
                        f"It also twists {twist_deg:.0f}° along its length "
                        f"-- exactly enough that by the time the loop "
                        f"closes, every facet lines back up with where it "
                        f"itself started.")
                else:
                    g = math.gcd(k, sides)
                    laps_to_return = sides // g
                    lines.append(
                        f"It also twists {twist_deg:.0f}° along its length "
                        f"-- exactly enough that when the loop closes, each "
                        f"facet lines up with its neighbour {k} step"
                        f"{'s' if k != 1 else ''} round, not with itself. "
                        f"Trace one facet with a finger and it takes "
                        f"{laps_to_return} lap{'s' if laps_to_return != 1 else ''} "
                        f"around the whole loop before it meets itself again.")
            else:
                lines.append(f"It also twists {twist_deg:.0f}° along its length.")

    elif t == 'sphere':
        lines.append("A smooth ball, round in every direction.")
    elif t == 'cube':
        w = float(p.get('width', 1.0)); h = float(p.get('height', 1.0)); d = float(p.get('depth', 1.0))
        if abs(w - h) < 1e-6 and abs(h - d) < 1e-6:
            lines.append(f"A cube, {w:.2f} on every side.")
        else:
            lines.append(f"A rectangular block, {w:.2f} wide x {h:.2f} tall x {d:.2f} deep.")
    elif t == 'cylinder':
        lines.append("A smooth round rod -- circular cross-section, flat ends.")
    elif t == 'cone':
        top_r = float(p.get('top_radius', 0.0))
        if top_r <= 1e-9:
            lines.append("A cone -- round at the base, coming to a point at the top.")
        else:
            lines.append("A cone -- round at both ends, narrower at the top than the base.")
    elif t == 'torus':
        lines.append("A ring donut -- a tube bent round into a closed circle.")
    elif t == 'capsule':
        lines.append("A rod with rounded, dome-shaped ends -- like a pill.")
    elif t == 'text':
        content = p.get('content', '')
        lines.append(f'Extruded lettering, real thickness -- reads "{content}".')
    elif t == 'plane':
        lines.append("A thin, flat slab -- like a tile or a sheet of board.")
    elif t == 'dodecahedron':
        lines.append("A twelve-sided solid -- flat pentagonal faces all round.")

    return lines


def _shape_dimensions(obj):
    """The shape's REAL measurements in words, or None if --feedback already states them (a cube) or it has none.
    (--feedback used to print only a bounding 'radius', so a capsule built with radius 1.3 read as 'radius 4.50'.)"""
    t = obj.type
    def g(k): return float(obj.get_param(k, PARAM_DEFAULTS[t][k]))
    if t in ('sphere', 'tetrahedron', 'octahedron', 'dodecahedron', 'icosahedron'):
        return f"radius {g('radius'):.2f}"
    if t == 'cylinder':
        r, h = g('radius'), g('height')
        return f"{h:.2f} tall, radius {r:.2f} ({2*r:.2f} across)"
    if t == 'cone':
        rb, rt, h = g('base_radius'), g('top_radius'), g('height')
        if rt < 1e-6: return f"{h:.2f} tall, ending in a point, base radius {rb:.2f}"
        return f"{h:.2f} tall, base radius {rb:.2f} tapering to top radius {rt:.2f}"
    if t == 'capsule':
        r, h = g('radius'), g('height')
        return f"{h + 2*r:.2f} long overall (a {h:.2f} straight section plus two rounded ends of radius {r:.2f}), {2*r:.2f} across"
    if t == 'torus':
        R, r = g('outer_radius'), g('inner_radius')       # DM's names: the ring's centre-line radius and the tube's radius
        return f"ring radius {R:.2f} (measured to the middle of the tube), tube radius {r:.2f}, so {2*(R + r):.2f} across and {2*r:.2f} thick"
    if t == 'plane':
        return f"{g('width'):.2f} wide, {g('depth'):.2f} deep, {g('thickness'):.2f} thick"
    if t == 'prism':
        return f"{int(g('sides'))} sides, radius {g('radius'):.2f}, {g('length'):.2f} long"
    return None


_DIRECTION_WORDS = {'up': ('up', 'down'), 'right': ('to your right', 'to your left'), 'far': ('away from you', 'toward you')}


def _direction_components(view, d):
    right, up, depth = view.direction(*d)
    return {'up': up, 'right': right, 'far': depth}


def _pointing_words(view, d):
    """Which way a DIRECTION points, in felt words: 'up', 'down and to your left', 'straight toward you'."""
    comps = _direction_components(view, d)
    lead = max(comps, key=lambda k: abs(comps[k]))
    first = _DIRECTION_WORDS[lead][0 if comps[lead] >= 0 else 1]
    others = [_DIRECTION_WORDS[k][0 if v > 0 else 1] for k, v in comps.items() if k != lead and abs(v) >= 0.25]
    if not others and abs(comps[lead]) > 0.97: return f"straight {first}"
    return ' and '.join([first] + others)


def _axis_words(view, d):
    """A two-ended axis, with no preferred end: 'runs up and down; its upper end leans toward you and to your left'."""
    comps = _direction_components(view, d)
    lead = max(comps, key=lambda k: abs(comps[k])); sgn = 1 if comps[lead] >= 0 else -1
    comps = {k: v * sgn for k, v in comps.items()}                # orient so we describe from the end pointing 'lead'
    name, end = {'up': ('up and down', 'upper'), 'right': ('left to right', 'right-hand'),
                 'far': ('toward and away from you', 'far')}[lead]
    leans = [_DIRECTION_WORDS[k][0 if v > 0 else 1] for k, v in comps.items() if k != lead and abs(v) >= 0.25]
    if not leans and abs(comps[lead]) > 0.97: return f"runs straight {name}"
    return f"runs {name}" + (f"; its {end} end leans {' and '.join(leans)}" if leans else "")


# local axis of each shape that is worth describing. Every one of these is local Y, MEASURED from the tessellation
# (a prism's `length` runs along Y, not Z; a torus lies flat with its hole along Y; a plane's faces point along Y).
_AXIS_LABELS = {'capsule': 'Axis', 'cylinder': 'Axis', 'cone': 'Axis', 'prism': 'Axis', 'torus': 'Hole axis', 'plane': 'Face normal'}


def generate_feedback(scene, tty=True, target_id=None, mode='full', view='top'):
    """Generate scene feedback (the modes are described on _generate_feedback). The scene is only read, so its
    positions are remembered while the report is made."""
    with scene.reading():
        text = _generate_feedback(scene, tty, target_id, mode, view)
    return text if mode == 'skeleton' else _wrap_report(text)       # the skeleton is a table: wrapping a row would wreck its columns


REPORT_WIDTH = 78     # a Braille display shows one line of usually 40 cells; long lines are many screens of panning


from .surface import plane_to_world


def _plane_list(obj):
    """The cut planes of one shape, read from its tags by the same parser the carve uses (so the report and the cut cannot disagree)."""
    from .carving import _parse_clip
    return [p for p in (_parse_clip(t) for t in obj.tags) if p]


def _tags_text(tags):
    """Tags as text, with repeated keys grouped: deformed_by=a, b, c rather than the key said three times."""
    order, grouped = [], {}
    for tag in tags:
        key, eq, value = tag.partition('=')
        if not eq: order.append(tag); continue
        if key not in grouped: grouped[key] = []; order.append(key + '=')
        grouped[key].append(value)
    return ', '.join(item if not item.endswith('=') else f"{item}{', '.join(grouped[item[:-1]])}" for item in order)


def _wrap_report(text):
    """Wrap every report line longer than REPORT_WIDTH at word boundaries (continuation lines indented two more), except the
    character grid and the ANSI render, which are drawings. Only line breaks move: every word stays, in order."""
    import textwrap
    out, protected = [], False
    for line in text.split('\n'):
        if line.startswith('-- Map (') or line.startswith('-- ANSI'): protected = True
        elif protected and line.startswith('-- '): protected = False
        if protected or len(line) <= REPORT_WIDTH: out.append(line); continue
        indent = line[:len(line) - len(line.lstrip())]
        out.extend(textwrap.wrap(line.strip(), width=REPORT_WIDTH, initial_indent=indent, subsequent_indent=indent + '  ',
                                 break_long_words=False, break_on_hyphens=False))
    return '\n'.join(out)


def _generate_feedback(scene, tty=True, target_id=None, mode='full', view='top'):
    """
    Generate scene feedback.
    tty=True      - includes ANSI half-block render (for terminal)
    tty=False     - prose spatial layout (for screen readers / piped output)
    target_id     - if set, prints detailed local axis orientation for that object (F7)
    mode='full'   - full verbose output (default)
    mode='skeleton' - compact table: id | parent | world_pos | radius | dist_to_parent
    view='top'    - spatial layout projected top-down (default)
    view='side'   - spatial layout projected from the side (XY plane)
    view='front'  - spatial layout projected from the front (XZ plane)
    """
    from .carving import carvings, empty_space
    carve_jobs = carvings(scene)                         # shape -> what carves it; the SAME rule the exports use
    carve_hidden = empty_space(scene, carve_jobs)        # the cutters nobody can see: they are empty space, not shapes
    lines = []
    lines.append('DwarvenModeller - Scene Report')          # plain words: no rule lines (a screen reader or Braille display reads them literally)
    lines.append(version_banner())
    if scene.title: lines.append(f'Title: {scene.title}')
    if scene.description: lines.append(f'Description: {scene.description}')

    all_objs = scene.all_objects()

    if not all_objs:
        lines += ['', 'The scene is empty.',
                  '', 'To begin:', '  --op "add type=sphere id=myobject radius=10"', '']
        return '\n'.join(lines)

    vp = scene.active_viewpoint()

    # -- Skeleton mode: compact table -----------------------------------------
    if mode == 'skeleton':
        import math as _math
        lines += ['',
                  f'Scene: {len(all_objs)} objects. yaw={vp.az}° pitch={vp.el}° zoom={round(vp.scale,2)}',
                  '']
        col_w = [24, 16, 28, 8, 16]
        header = (f"{'id':<{col_w[0]}} {'parent':<{col_w[1]}} "
                  f"{'world_pos':<{col_w[2]}} {'radius':<{col_w[3]}} dist_to_parent")
        lines.append(header)
        lines.append('-' * (sum(col_w) + 4))
        for obj in all_objs:
            wp     = scene.world_pos(obj)
            wr     = scene.world_radius(obj)
            par    = scene.find_parent(obj.id)
            par_id = par.id if par else '-'
            if par:
                pp  = scene.world_pos(par)
                dx  = wp.x-pp.x; dy = wp.y-pp.y; dz = wp.z-pp.z
                dist = f"{_math.sqrt(dx*dx+dy*dy+dz*dz):.2f}"
            else:
                dist = '-'
            pos_str = f"({wp.x:.1f},{wp.y:.1f},{wp.z:.1f})"
            lines.append(f"{obj.id:<{col_w[0]}} {par_id:<{col_w[1]}} "
                         f"{pos_str:<{col_w[2]}} {wr:<{col_w[3]}.2f} {dist}")
        lines.append('')
        return '\n'.join(lines)

    import math as _math
    _az_r = _math.radians(vp.az)
    # THE COMPASS RULE: +Z is North. YOU are fixed. Sphere rotates.
    _facing  = _math.cos(_az_r)   # >0: faces away, <0: faces you
    _lateral = _math.sin(_az_r)   # >0: rotated right, <0: rotated left

    # Express viewpoint in sculptor/turntable vocabulary, not CAD camera terms.
    # turn = az (spin the sphere), tilt = el (tip the sphere), zoom = scale

    # LINE 1: Facing -- how directly is the scene facing you vs away?
    _face_deg = round(abs(_math.degrees(_math.acos(max(-1.0, min(1.0, _facing))))))
    if _facing > 0.98:
        _line_facing = 'Facing away (0°).'
    elif _facing < -0.98:
        _line_facing = 'Facing toward you (180°).'
    elif _facing > 0:
        _line_facing = f'Facing mostly away ({_face_deg}° from full away).'
    else:
        _line_facing = f'Facing mostly toward you ({180 - _face_deg}° from full toward).'

    # LINE 2: Rotation (yaw/az) -- how far rotated left or right?
    _az_norm = vp.az % 360
    if _az_norm > 180: _az_norm = _az_norm - 360   # signed: negative=left, positive=right
    if abs(_az_norm) < 2:
        _line_az = 'No yaw (not rotated left or right).'
    elif abs(_az_norm) > 178:
        _line_az = 'Turned half way round (180°).'
    elif _az_norm > 0:
        _line_az = f'Yaw right {_az_norm:.0f}°.'
    else:
        _line_az = f'Yaw left {abs(_az_norm):.0f}°.'

    # LINE 3: Tilt (el) -- how far tilted forward (down) or back (up)?
    _el_raw = vp.el % 360
    _el = _el_raw if _el_raw <= 180 else _el_raw - 360   # signed: +ve=tilt down, -ve=tilt up
    if abs(_el) < 2:
        _line_el = 'Not pitched forward or back.'
    elif _el > 0:
        _line_el = f'Pitched forward (down) {_el:.0f}°.'
    else:
        _line_el = f'Pitched back (up) {abs(_el):.0f}°.'

    # LINE 4: Roll -- how far rolled clockwise or anticlockwise?
    _roll_r = vp.roll % 360
    if _roll_r > 180: _roll_r = _roll_r - 360   # signed: +ve=clockwise, -ve=anticlockwise
    if abs(_roll_r) < 2:
        _line_roll = None   # no roll, omit the line entirely
    elif _roll_r > 0:
        _line_roll = f'Rolled clockwise {_roll_r:.0f}°.'
    else:
        _line_roll = f'Rolled anticlockwise {abs(_roll_r):.0f}°.'

    _zoom_str   = f'{round(vp.scale, 4)}'
    _dist_str   = f'Zoom {round(vp.scale, 4)} (a bigger number is closer).'
    _centre_str = (f', centred on ({vp.look_at.x:.1f}, {vp.look_at.y:.1f}, {vp.look_at.z:.1f})'
                   if vp.look_at else '')

    _desc_lines = [f'  {_dist_str}', f'  {_line_facing}', f'  {_line_az}', f'  {_line_el}']
    if _line_roll:
        _desc_lines.append(f'  {_line_roll}')

    lines += ['',
              f'Scene contains {len(all_objs)} object{"s" if len(all_objs)!=1 else ""}.',
              f'Scene: yaw={vp.az}°  pitch={vp.el}°  zoom={_zoom_str}{_centre_str}{"  roll="+str(round(vp.roll,1))+"°" if vp.roll else ""}.',
              'View model: orthographic, so an object does not shrink with distance and zoom only scales the picture. '
              'A png made through POV-Ray uses a 45 degree perspective camera instead.',
              ] + _desc_lines + ['']

    # -- Object tree ----------------------------------------------------------─
    lines.append('-- Objects --')
    lines.append('  (Felt positions use the compass rule: see --help-ops for orientation guide)')
    lines.append('')

    view = View(vp)
    level = view.level()               # directions (which way a rod points) are described against the level view

    def _felt_position(wp):
        """Describe a world position in felt space: where would your hands find it in the clay?

        It asks the shared View, the same maths the renderers use, so the words always agree with the
        picture. It is measured from the CENTRE of the view (the origin unless the viewpoint has a focus
        point) and honours pitch inversion and roll. This used to carry a private rotation with the azimuth
        sign flipped, a left/right fix-up that contradicted its own comment, near and far swapped, and
        positions taken from the origin: 8 of 20 'to your left / near side' descriptions disagreed with
        what the renderers drew, including at yaw 180, DM's default view."""
        right, down, depth = view.project(wp.x, wp.y, wp.z)
        up = -down

        # Threshold scales with scene extent
        positions = [scene.world_pos(o) for o in all_objs]
        if positions:
            xs = [p.x for p in positions]; ys = [p.y for p in positions]; zs = [p.z for p in positions]
            scene_r = max(max(xs)-min(xs), max(ys)-min(ys), max(zs)-min(zs), 1.0) / 2
        else:
            scene_r = 10.0
        thr = scene_r * 0.15

        def _lr(v):
            if abs(v) < thr: return None
            return 'to your right' if v > 0 else 'to your left'
        def _ud(v):
            if abs(v) < thr: return None
            return 'above centre' if v > 0 else 'below centre'
        def _nd(v):
            if abs(v) < thr: return None
            return 'far side' if v > 0 else 'near side'        # depth: LARGER = FURTHER from you

        parts = [p for p in [_ud(up), _lr(right), _nd(depth)] if p]
        if not parts:
            return 'at centre of scene'
        return ', '.join(parts)

    def describe(obj, depth=0, parent_M=None):
        local_M = obj.transform.matrix()
        world_M = (parent_M * local_M) if parent_M else local_M
        wp      = world_M * Vec3(0, 0, 0)
        sc      = obj.transform.scale
        rot     = obj.transform.rotate
        r       = obj.get_param('radius', obj.get_param('width', 1.0))
        eff_r   = scene.world_radius(obj)
        mat     = obj.material
        indent  = '  ' * depth
        tag_str = f" [{_tags_text(obj.tags)}]" if obj.tags else ""

        lines.append(f"{indent}{obj.id}  ({obj.type}){tag_str}")
        for shape_line in _describe_shape(obj):
            lines.append(f"{indent}  {shape_line}")
        # 'reach' is how far the shape extends from its centre. It used to be printed as "radius", so a capsule built
        # with radius 1.3 read as "radius 4.50" and a cylinder of radius 3 as "radius 3.61".
        reach = f"it reaches {eff_r:.2f} from its centre"
        if sc.x == sc.y == sc.z:
            lines.append(f"{indent}  Size: {_size_description(eff_r)}; {reach}.")
        else:
            lines.append(f"{indent}  Size: {_size_description(eff_r)}, stretched (scale x={sc.x:.2f}, y={sc.y:.2f}, "
                         f"z={sc.z:.2f} along its own axes); {reach}.")
        dims = _shape_dimensions(obj)
        if dims:
            lines.append(f"{indent}  Dimensions{'' if sc.x == sc.y == sc.z == 1.0 else ' before scaling'}: {dims}.")
        lines.append(f"{indent}  World position: {_format_pos(wp)}.")
        lines.append(f"{indent}  Felt position: {_felt_position(wp)}.")
        if rot.x or rot.y or rot.z:
            lines.append(f"{indent}  Rotated: x={Transform.display_angle(rot.x):.1f}°, y={Transform.display_angle(rot.y):.1f}°, "
                         f"z={Transform.display_angle(rot.z):.1f}°, about its own axes, applied X then Y then Z.")
        if obj.id in carve_hidden:                  # a hollow's cavity, a scoop's tool: it LOOKS like a shape in the list but is not one
            base = next(b for b, cutters in carve_jobs.items() if obj.id in cutters)
            lines.append(f"{indent}  Empty space cut out of '{base}' (it is not drawn or printed).")
        if obj.id in carve_jobs:
            lines.append(f"{indent}  Carved by {', '.join(repr(c) for c in carve_jobs[obj.id])}.")
        for (nl, dl) in _plane_list(obj):           # a sliced shape: say each cut in felt words, since nobody can see it
            n, off = plane_to_world(world_M.m, nl, dl)
            dist = off - (n[0] * wp.x + n[1] * wp.y + n[2] * wp.z)       # how far the cut is from the shape's centre, toward n
            way = _pointing_words(level, n)
            lines.append(f"{indent}  Cut flat: the part lying {way} past a plane {abs(dist):.2f} from its centre "
                         + ("that way is gone." if dist >= 0 else "the other way is gone (that includes its centre)."))
        axis_label = _AXIS_LABELS.get(obj.type)
        if axis_label:                       # which way it POINTS in the world (parent rotations included), in felt words
            tip = scene._world_matrix(obj) * Vec3(0, 1, 0)
            ax = (tip.x - wp.x, tip.y - wp.y, tip.z - wp.z); n = math.sqrt(ax[0]**2 + ax[1]**2 + ax[2]**2)
            if n > 1e-9:
                ax = (ax[0] / n, ax[1] / n, ax[2] / n)
                lines.append(f"{indent}  {axis_label}: {_axis_words(level, ax)} (world direction {ax[0] + 0.0:.2f}, {ax[1] + 0.0:.2f}, {ax[2] + 0.0:.2f}).")      # + 0.0 turns -0.00 into 0.00
                if obj.type == 'cone':
                    rb, rt = float(obj.get_param('base_radius', 1.0)), float(obj.get_param('top_radius', 0.0))
                    if rt < 1e-6 < rb: lines.append(f"{indent}  Its tip points {_pointing_words(level, ax)}.")
                    elif rb < 1e-6 < rt: lines.append(f"{indent}  Its tip points {_pointing_words(level, (-ax[0], -ax[1], -ax[2]))}.")
        opacity_str = f", {int(mat.opacity*100)}% opaque" if mat.opacity < 1.0 else ""
        lines.append(f"{indent}  Color: fill {mat.fill}{opacity_str}.")
        if obj.attach_point:
            _ap = scene.find_parent(obj.id)
            _apn = f" to '{_ap.id}'" if _ap else ''
            lines.append(f"{indent}  Attached{_apn} at local {_format_pos(obj.attach_point)}.")
        lines.append('')
        for child in obj.children: describe(child, depth+1, world_M)

    for obj in scene.objects: describe(obj)

    # -- Spatial relationships ------------------------------------------------─
    lines.append('-- Spatial relationships --')
    lines.append('')

    positions = [scene.world_pos(o) for o in all_objs]
    radii     = [scene.world_radius(o) for o in all_objs]
    if positions:
        min_x=min(p.x-r for p,r in zip(positions,radii)); max_x=max(p.x+r for p,r in zip(positions,radii))
        min_y=min(p.y-r for p,r in zip(positions,radii)); max_y=max(p.y+r for p,r in zip(positions,radii))
        min_z=min(p.z-r for p,r in zip(positions,radii)); max_z=max(p.z+r for p,r in zip(positions,radii))
        lines.append(f"Scene spans {max_x-min_x:.1f} wide, {max_y-min_y:.1f} high, {max_z-min_z:.1f} deep.")

    top = scene.objects
    if len(top) > 1:
        for i, a in enumerate(top):
            for b in top[i+1:]:
                pa = scene.world_pos(a); pb = scene.world_pos(b)
                d  = _dist(pa, pb)
                off = Vec3(pb.x-pa.x, pb.y-pa.y, pb.z-pa.z)
                lines.append(f"'{b.id}' is {d:.1f} units from '{a.id}' ({_direction_name(off)} '{a.id}').")
    elif top:
        obj = top[0]
        lines.append(f"'{obj.id}' is the root object.")
        if obj.children:
            lines.append(f"It has {len(obj.children)} direct child{'ren' if len(obj.children)!=1 else ''}: "
                         f"{', '.join(c.id for c in obj.children)}.")

    # Overlap analysis
    lines.append('')
    # Build merge_group membership map for overlap note
    from collections import defaultdict as _dd
    _mg_map = _dd(set)  # obj_id -> set of group names
    for _obj in all_objs:
        for _tag in _obj.tags:
            if _tag.startswith('merge_group='):
                _mg_map[_obj.id].add(_tag.split('=',1)[1])

    overlaps = []
    for i, a in enumerate(all_objs):
        for b in all_objs[i+1:]:
            pa = scene.world_pos(a); pb = scene.world_pos(b)
            d  = _dist(pa, pb)
            ra = scene.world_radius(a); rb = scene.world_radius(b)
            if d < ra + rb:
                pct = (ra+rb-d)/(ra+rb)*100
                # Check for any hierarchical relationship (not just direct parent-child)
                def _anc(oid):
                    ids = set(); p = scene.find_parent(oid)
                    while p: ids.add(p.id); p = scene.find_parent(p.id)
                    return ids
                a_anc = _anc(a.id); b_anc = _anc(b.id)
                is_related = a.id in b_anc or b.id in a_anc or bool(a_anc & b_anc)
                shared_mg = _mg_map[a.id] & _mg_map[b.id]
                overlaps.append((a.id, b.id, ra+rb-d, pct, is_related, shared_mg))
    if overlaps:
        sections = {'contact': [], 'explicit': [], 'normal': []}
        for aid, bid, overlap, pct, is_related, shared_mg in overlaps:
            a_obj = scene.find_object(aid); b_obj = scene.find_object(bid)
            shared_bg = {t.split('=', 1)[1] for t in a_obj.tags if t.startswith('blob_group=') and t in b_obj.tags}
            if is_related:   kind, note = 'normal', 'same subtree'
            elif shared_mg:  kind, note = 'normal', f"merge_group {','.join(sorted(shared_mg))} (will union)"
            elif shared_bg:  kind, note = 'normal', f"blob_group {','.join(sorted(shared_bg))} (will blob)"
            elif any(t in ('intersect=true', 'intersect') for t in a_obj.tags + b_obj.tags): kind, note = 'explicit', 'intersect=true'
            else:            kind, note = 'contact', ''
            sections[kind].append(f"  '{aid}' and '{bid}': {overlap:.2f} units deep ({pct:.0f}%)" + (f", {note}." if note else "."))
        words = [(len(sections['normal']), 'normal'), (len(sections['explicit']), 'explicit intersection'), (len(sections['contact']), 'clay contact')]
        lines.append(f"Overlapping pairs ({len(overlaps)}): " + ', '.join(f"{n} {w}" for n, w in words if n) + ".")
        # What may need your attention comes first; the routine overlaps (parts of one subtree) are last. Each heading is one line.
        for kind, heading in (('contact', "Clay contact (no relationship; use press, merge_group or blob_group):"),
                              ('explicit', "Explicit intersections (intersect=true):"),
                              ('normal', "Normal overlaps (same subtree, or one merge_group or blob_group):")):
            if sections[kind]: lines.append(heading); lines.extend(sections[kind])
    else:
        lines.append("No overlaps detected.")
    lines.append('')

    # -- Render ----------------------------------------------------------------
    if tty:
        lines.append('-- ANSI render (truecolour terminal) --')
        lines.append('')
        from .exporters import ansi_render  # lazy import: avoids circular dependency
        lines.append(ansi_render(scene))
        lines.append('')
    elif mode == 'map':
        lines.append('-- Map (character grid; the same layout is in words above) --')
        lines.append('')
        lines.append(text_layout_summary(scene, view=view))
        lines.append('')

    # -- History --------------------------------------------------------------─
    if scene.history:
        n = len(scene.history)
        lines.append(f'-- History ({n} op{"s" if n!=1 else ""}) --')
        lines.append('')
        show = scene.history[-8:]
        if n > 8: lines.append(f'  (last 8 of {n})')
        for entry in show:
            ts = entry.timestamp[:19].replace('T', ' ') if entry.timestamp else ''
            lines.append(f'  [{ts}]  {entry.op}')
        lines.append('')


    # -- F7: Local axis orientation for target object --------------------------
    if target_id:
        obj = scene.find_object(target_id)
        if obj is None:
            lines.append(f"\nTarget '{target_id}' not found.")
        else:
            world_M = scene.world_matrix_of(target_id)
            # Extract world-space local axes by transforming unit vectors
            origin = world_M * Vec3(0, 0, 0)
            ax_x   = world_M * Vec3(1, 0, 0)
            ax_y   = world_M * Vec3(0, 1, 0)
            ax_z   = world_M * Vec3(0, 0, 1)
            def ax_vec(tip, orig):
                v = Vec3(tip.x-orig.x, tip.y-orig.y, tip.z-orig.z)
                mag = math.sqrt(v.x**2+v.y**2+v.z**2)
                if mag > 1e-10: v = Vec3(v.x/mag, v.y/mag, v.z/mag)
                return v
            lx = ax_vec(ax_x, origin)
            ly = ax_vec(ax_y, origin)
            lz = ax_vec(ax_z, origin)
            lines.append(f"\n-- Local axes for '{target_id}' in world space --")
            lines.append(f"  local +X = world ({lx.x:+.3f}, {lx.y:+.3f}, {lx.z:+.3f})")
            lines.append(f"  local +Y = world ({ly.x:+.3f}, {ly.y:+.3f}, {ly.z:+.3f})")
            lines.append(f"  local +Z = world ({lz.x:+.3f}, {lz.y:+.3f}, {lz.z:+.3f})")
            lines.append(f"  world pos: ({origin.x:.2f}, {origin.y:.2f}, {origin.z:.2f})")
            # Human-readable: which world direction does each local axis point closest to?
            def closest_axis(v):
                axes = [(abs(v.x),'+X' if v.x>0 else '-X'),
                        (abs(v.y),'+Y' if v.y>0 else '-Y'),
                        (abs(v.z),'+Z' if v.z>0 else '-Z')]
                mag, name = max(axes, key=lambda a: a[0])
                return f"~{name} ({mag*100:.0f}%)"
            lines.append(f"  local +X points mostly {closest_axis(lx)}")
            lines.append(f"  local +Y points mostly {closest_axis(ly)}")
            lines.append(f"  local +Z points mostly {closest_axis(lz)}")
            lines.append('')

    return '\n'.join(lines)


def text_layout_summary(scene, view='top'):
    """A character grid of the layout seen from your viewpoint, for reading by eye or by a program.

    It is NOT screen-reader or Braille-display friendly (researched: a screen reader speaks the middle dots or nothing, and a
    Braille display shows one 40 cell line of a 60 wide grid), so the report only includes it when asked: --feedback mode=map.

    Uses the scene's active viewpoint (az/el/roll) via the same _view()
    projection as the ANSI and PNG renderers, so the layout matches what
    you actually see on screen.

    The 'view' parameter is kept for API compatibility but ignored -- the
    viewpoint az/el/roll determines the projection.
    """
    all_objs = scene.all_objects()
    if not all_objs: return '  (empty)'
    W, H = 60, 20

    vp   = scene.active_viewpoint()
    _view = View(vp).project

    positions = []
    for o in all_objs:
        p = scene.world_pos(o)
        sx, sy, depth = _view(p.x, p.y, p.z)
        positions.append((o, sx, sy, depth))

    xs = [p[1] for p in positions]; ys = [p[2] for p in positions]
    xr = max(xs)-min(xs) or 1;      yr = max(ys)-min(ys) or 1
    grid = [['·']*W for _ in range(H)]
    # Four letters of an id are NOT unique: idx_prox, idx_mid and idx_tip were all drawn as "IDX_", and palm/thumb
    # collided into "PALMT". A label that would clash is numbered, and the numbering is listed in the key.
    _base = {o.id: o.id[:4].upper() for o, _, _, _ in positions if o.type != 'text'}
    _clash = {}
    for b in _base.values(): _clash[b] = _clash.get(b, 0) + 1
    _seen = {}; _labels = {}; _renamed = []
    for o, _, _, _ in positions:
        if o.type == 'text': continue
        b = _base[o.id]
        if _clash[b] > 1:
            _seen[b] = _seen.get(b, 0) + 1
            _labels[o.id] = f"{b[:3]}{_seen[b]}" if _clash[b] < 10 else f"{b[:2]}{_seen[b]:02d}"
            _renamed.append(f"{_labels[o.id]} = {o.id}")
        else:
            _labels[o.id] = b
    for obj, sx, sy, depth in positions:
        col = int((sx-min(xs))/xr*(W-1)); row = int((sy-min(ys))/yr*(H-1))
        col = max(0, min(W-1, col));      row = max(0, min(H-1, row))
        if obj.type == 'text':
            lbl = str(obj.params.get('content', obj.id))[:W]
        else:
            lbl = _labels[obj.id]
        for i, ch in enumerate(lbl):
            if col+i < W: grid[row][col+i] = ch

    header = f'  Viewpoint az={vp.az:.0f}° el={vp.el:.0f}°' + \
             (f' roll={vp.roll:.0f}°' if vp.roll else '')
    lines = [header]
    lines += ['  '+''.join(row) for row in grid]
    lines += ['', '  Key: object IDs at projected positions. · = empty space.']
    if _renamed:
        lines.append('  Numbered because their first letters clash: ' + ', '.join(_renamed) + '.')
    return '\n'.join(lines)


