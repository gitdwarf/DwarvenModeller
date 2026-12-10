"""DwarvenModeller -- operations: all op_ functions + dispatch table."""
from __future__ import annotations
import math, sys, copy, re, io, contextlib
from .constants import *
from .math_utils import *
from .scene import *
from .primitives import *
from .validation import *
from .view import View
from .collision import meshes_overlap
# ═════════════════════════════════════════════════════════════════════════════



__all__ = ['op_pluck', 'op_flock', 'FLOCK_MAX', 'op_pull', 'current_op_name', 'history_text', 'RETIRED_OPS', 'retired_op_note', 'OP_SUMMARIES', 'op_groups', 'list_ops_text', 'parse_op', 'call_op', 'require', 'opt', 'resolve_target', '_FINISH_PRESETS', '_norm_colour', '_apply_material_kwargs', 'op_add', 'op_color', 'op_material', 'op_move', '_obb_from_object', '_obb_intersects', '_find_intersections', 'op_rotate', 'op_scale', 'op_deform', '_surface_point', 'op_attach', 'op_detach', 'op_delete', 'op_measure', 'op_comment', 'op_rename', 'op_tag', 'op_param', 'op_viewpoint', 'op_turn', 'op_tilt', 'op_zoom', 'op_nudge', 'op_roll', 'op_group', 'op_snap', '_vec3_op', 'dm_Vec3_add', 'dm_Vec3_scale', 'op_align', 'op_mirror', 'op_pose', 'op_clone', 'op_text', 'op_dent', 'op_press', 'op_hollow', 'op_unpress', 'op_twist', 'op_curve', 'op_merge', 'op_open', 'op_punt', 'op_taper', 'op_bend', 'op_pierce', 'op_weld', 'OPERATIONS']

def parse_op(op_str):
    """
    Parse 'verb key=value key=value...' into (verb, {key: value}).
    Quoted values are supported: text="hello world" or text='hello world'.
    Positional args become '_0', '_1', etc.
    """
    import shlex as _shlex
    try:
        parts = _shlex.split(op_str.strip())
    except ValueError:
        parts = op_str.strip().split()  # fallback if shlex fails
    if not parts: return None, {}
    verb = parts[0].lower()
    kwargs = {}; positional = 0
    for part in parts[1:]:
        if '=' in part:
            k, _, v = part.partition('='); kwargs[k.lower()] = v
        else:
            kwargs[f'_{positional}'] = part; positional += 1
    return verb, kwargs


class _TrackedArgs(dict):
    """An operation's parameters, remembering which ones the operation actually looked at.

    Any parameter the user supplied that nothing ever read was IGNORED, and
    ignoring it silently is how `scale target=a factor=2` reported success while
    changing nothing. Every read goes through this dictionary (item access, get,
    `in`, pop, and all the bulk views), so no per-operation list of valid names is
    needed, and none can drift out of date. Bulk access (items/keys/iteration)
    counts as reading everything: those operations take open-ended names and
    check them themselves."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.touched = set()
    def __getitem__(self, key): self.touched.add(key); return super().__getitem__(key)
    def get(self, key, default=None): self.touched.add(key); return super().get(key, default)
    def __contains__(self, key): self.touched.add(key); return super().__contains__(key)
    def pop(self, key, *default): self.touched.add(key); return super().pop(key, *default)
    def setdefault(self, key, default=None): self.touched.add(key); return super().setdefault(key, default)
    def _all(self): self.touched.update(dict.keys(self))
    def items(self):  self._all(); return super().items()
    def keys(self):   self._all(); return super().keys()
    def values(self): self._all(); return super().values()
    def __iter__(self): self._all(); return super().__iter__()
    def copy(self):   self._all(); return dict(super().items())


def _documented_params(handler):
    """The key= names an operation's own help text documents (its docstring), in order, e.g. rotate ->
    target, x, y, z, set, world_set. 'up/down/left=N' style groups are split."""
    names = []
    for m in re.finditer(r"(?<![\w=])((?:[a-z_]+/)*[a-z_]+)=", handler.__doc__ or ''):
        for n in m.group(1).split('/'):
            if n not in names: names.append(n)
    return names


def _ignored_message(verb, handler, kwargs, ignored):
    named = [k for k in ignored if not re.fullmatch(r'_\d+', k)]
    bare  = [kwargs[k] for k in ignored if re.fullmatch(r'_\d+', k)]
    docs  = _documented_params(handler)
    parts = []
    known = [k for k in named if k in docs]          # documented for this verb, but this command never used it
    named = [k for k in named if k not in docs]      # genuinely unknown
    if known:
        parts.append(f"{', '.join(repr(k) for k in known)} {'do' if len(known) > 1 else 'does'} not apply to this command "
                     f"(documented for {verb}, but only for some uses)")
    if named:
        parts.append(f"unknown parameter{'s' if len(named) > 1 else ''} {', '.join(repr(k) for k in named)}")
    if bare:
        parts.append(f"unexpected value{'s' if len(bare) > 1 else ''} {', '.join(repr(v) for v in bare)} "
                     f"(write every parameter as key=value)")
    msg = f"{verb}: {' and '.join(parts)}. Nothing was changed."
    if docs:
        msg += f" Parameters documented for {verb}: {', '.join(docs)}."
    if named:
        msg += did_you_mean(named[0], docs)
    return msg + f" Full usage: dm --help-ops (section {verb.upper()})."


MAX_MAGNITUDE = 1e9      # no length, angle or scale in a scene is meaningfully bigger; beyond ~1e154 squaring overflows


def _unusable_numbers(scene):
    """{where: value} for every number in the scene that is NaN, infinite or beyond +-MAX_MAGNITUDE.

    `viewpoint yaw=nan`, `scale uniform=inf`, `add type=sphere radius=nan` and `width=1e308` were all
    accepted and SAVED (the size checks never trip on NaN, because nan < minimum is False), after which
    every later command on that scene crashed with an OverflowError traceback. One scan over the result
    of a command covers every operation. Text parameters (content=nan) are strings, so they are not scanned."""
    bad = {}
    def check(where, v):
        if isinstance(v, (int, float)) and not isinstance(v, bool) and (not math.isfinite(v) or abs(v) > MAX_MAGNITUDE):
            bad[where] = v
    for o in scene.all_objects():
        for name in ('translate', 'rotate', 'scale'):
            vec = getattr(o.transform, name)
            for axis in 'xyz': check(f"'{o.id}'.{name}.{axis}", getattr(vec, axis))
        numeric = {k for k, d in PARAM_DEFAULTS.get(o.type, {}).items() if isinstance(d, (int, float)) and not isinstance(d, bool)}
        for k, v in o.params.items():
            if k in numeric and isinstance(v, str):         # `param` stores the raw text; it only becomes a float on reload
                try: v = float(v)
                except ValueError: continue                 # not a number at all: that is the parameter's own validation
            check(f"'{o.id}'.{k}", v)
        for k in ('stroke_width', 'opacity', 'shininess'): check(f"'{o.id}'.{k}", getattr(o.material, k))
    vps = scene.viewpoints.values() if isinstance(scene.viewpoints, dict) else scene.viewpoints
    for vp in vps:
        for k in ('az', 'el', 'roll', 'scale'): check(f"viewpoint '{vp.name}'.{k}", getattr(vp, k))
        if vp.look_at is not None:
            for axis in 'xyz': check(f"viewpoint '{vp.name}'.look_at.{axis}", getattr(vp.look_at, axis))
    return bad


def call_op(verb, handler, scene, kwargs):
    """Run an operation, but REFUSE a command that carries parameters the operation never reads.

    The command is first tried on a throw-away copy of the scene (about 3 ms), watching which parameters
    get read. If any were ignored the command is rejected and the real scene is untouched, so a rejected
    command can never half-apply (and then be applied twice when the user retries). If the dry run itself
    fails, the real call runs as normal and raises its normal error."""
    probe, args = copy.deepcopy(scene), _TrackedArgs(kwargs)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            handler(probe, args)
    except Exception:
        # The operation failed early, so which NAMED parameters it would have read is unknown, but a bare
        # value (rotate wide 30) can never be read: say so, or the error is just "Missing required parameter".
        bare = [kwargs[k] for k in kwargs if re.fullmatch(r'_\d+', k) and k not in args.touched]
        try:
            return handler(scene, kwargs)
        except ValueError as e:
            if bare:
                text = str(e)
                raise ValueError(f"{text}{'' if text.endswith(('.', '!', '?')) else '.'} Note: unexpected value{'s' if len(bare) > 1 else ''} "
                                 f"{', '.join(repr(v) for v in bare)}; write every parameter as key=value.") from e
            raise
    ignored = [k for k in kwargs if k not in args.touched]
    if ignored:
        raise ValueError(_ignored_message(verb, handler, kwargs, ignored))
    now_bad = _unusable_numbers(probe)
    if now_bad:                                         # only numbers this command introduced: an already-damaged scene stays repairable
        before = _unusable_numbers(scene)
        new = {w: v for w, v in now_bad.items() if w not in before}
        if new:
            where, value = next(iter(new.items()))
            raise ValueError(f"{verb}: this would store an unusable number ({where} = {value}); numbers must be finite "
                             f"and no larger than {MAX_MAGNITUDE:g} in size. Nothing was changed.")
    return handler(scene, kwargs)


def require(kwargs, *keys):
    """Extract required keys from kwargs dict; raise ValueError if missing."""
    result = []
    for key in keys:
        if key not in kwargs:
            raise ValueError(f"Missing required parameter: {key}")
        result.append(kwargs[key])
    return result if len(result) > 1 else result[0]


def opt(kwargs, key, default=None):
    """Extract optional key from kwargs dict."""
    return kwargs.get(key, default)


def resolve_target(scene, target_id):
    """
    Find object by ID, or raise a helpful error with a close-match suggestion.
    """
    obj = scene.find_object(target_id)
    if obj: return obj
    suggestion = scene.suggest_id(target_id)
    msg = f"No object named '{target_id}'."
    if suggestion: msg += f" Did you mean '{suggestion}'?"
    existing = scene.all_ids()
    if existing: msg += f" Objects in scene: {', '.join(existing)}."
    else: msg += " The scene is empty."
    raise ValueError(msg)


def _FINISH_PRESETS():
    return {
        'matte':   'finish { ambient 0.2 diffuse 0.9 specular 0.0 }',
        'plastic': 'finish { ambient 0.1 diffuse 0.8 specular 0.4 roughness 0.05 }',
        'metal':   'finish { ambient 0.1 diffuse 0.6 specular 0.9 roughness 0.02 metallic }',
        'glass':   'finish { ambient 0.0 diffuse 0.1 specular 0.9 roughness 0.01 reflection 0.2 }',
        'skin':    'finish { ambient 0.3 diffuse 0.85 specular 0.15 roughness 0.15 }',
        'glow':    'finish { ambient 0.8 diffuse 0.4 specular 0.0 }',
    }

def _norm_colour(c):
    """Resolve colour name or hex string to canonical #rrggbb."""
    if not c: return c
    c = c.strip()
    if c[0] != '#': c = _COLOUR_NAMES.get(c.lower(), c)
    if c[0] != '#': return c
    r,g,b = _hex_to_rgb(c)
    return f'#{r:02x}{g:02x}{b:02x}'

def _apply_material_kwargs(obj, kwargs):
    """Apply colour/fill/stroke/opacity/shininess/finish kwargs to an object's material."""
    colour = kwargs.get('colour', kwargs.get('color', kwargs.get('fill')))
    if colour:             obj.material.fill      = _norm_colour(colour)
    if 'stroke'    in kwargs: obj.material.stroke     = kwargs['stroke']
    if 'opacity'   in kwargs: obj.material.opacity    = float(kwargs['opacity'])
    if 'shininess' in kwargs: obj.material.shininess  = float(kwargs['shininess'])
    if 'texture'   in kwargs: obj.material.texture    = kwargs['texture']
    if 'finish'    in kwargs:
        preset = kwargs['finish'].lower()
        presets = _FINISH_PRESETS()
        if preset in presets:
            obj.material.povray_finish = presets[preset]
        else:
            raise ValueError(f"Unknown finish '{preset}'. Use: {', '.join(presets.keys())}")


# ═════════════════════════════════════════════════════════════════════════════
# § OPERATIONS
# ═════════════════════════════════════════════════════════════════════════════

def _parse_angle_spec(raw):
    """Parse a twist=/curve= angle spec into plain degrees.

    - bare number, no suffix -> fraction of a full 360 degree loop
      (0.5 -> 180, 1 -> 360)
    - '%' suffix -> percent of 360 (25% -> 90)
    - 'deg'/'degree'/'degrees' suffix -> literal degrees regardless of
      magnitude (0.5deg -> 0.5, not 180)
    """
    s = str(raw).strip().lower()
    if s.endswith('%'):
        return float(s[:-1]) / 100.0 * 360.0
    for suffix in ('degrees', 'degree', 'deg'):
        if s.endswith(suffix):
            return float(s[:-len(suffix)])
    return float(s) * 360.0


def op_twist(scene, kwargs):
    """
    twist target=<id> angle=<spec>

    Set the twist amount on a prism (or any other primitive that has a
    'twist' param). angle= accepts the same degrees/fraction/percent spec
    as curve= -- see _parse_angle_spec:
      bare number  -> fraction of a full 360 deg loop (0.5 -> 180, 1 -> 360)
      N%           -> percent of 360 deg (25% -> 90)
      Ndeg         -> literal degrees regardless of magnitude

    twist target=rod angle=0.5     # half a full twist -> 180 degrees
    twist target=rod angle=50%     # also 180 degrees
    twist target=rod angle=180deg  # 180 degrees literally
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    deg       = _parse_angle_spec(require(kwargs, 'angle'))
    obj.set_param('twist', deg)
    return f"'{target_id}' twist set to {deg:.2f}°."


def op_curve(scene, kwargs):
    """
    curve target=<id> angle=<spec>

    Bend a straight prism into an arc. angle= accepts the same
    degrees/fraction/percent spec as twist= -- see _parse_angle_spec.
    angle=1 (or angle=360deg) bends the prism into a fully closed loop,
    with its two open ends coinciding exactly -- ready for merge to weld
    them into one continuous surface.

    curve target=rod angle=1     # bend into a fully closed loop
    curve target=rod angle=0.5   # bend into a half circle (180 degrees)
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    deg       = _parse_angle_spec(require(kwargs, 'angle'))
    obj.set_param('curve', deg)
    return f"'{target_id}' curve set to {deg:.2f}°."


def op_weld(scene, kwargs):
    """
    weld target=<id> [to=<id2>]

    Weld target's open boundary onto another boundary, always producing
    exactly one seamless piece -- like welding steel: whether you weld
    a single length back onto its own other end, or weld two separate
    pieces together, the result is never "two pieces that happen to
    touch", it is one continuous object.

    'to' omitted (or equal to target): SELF-weld. Closes a single
    curved prism's own two open ends into one continuous loop (curve=
    must already be a full closed loop -- an exact nonzero multiple of
    360 degrees; weld does not bend anything itself, it only welds
    ends that are already coincident in position). This used to be
    the separate 'merge' op -- 'merge' is now just an alias for this
    same case, kept because it reads more naturally when there's only
    one object involved.

    NOTE on self-weld and orientability, precisely: self-weld always
    glues via pure rotation (coincidence of a twisted cross-section with
    itself), which on prism's DEFAULT closed regular-polygon
    cross-section is ALWAYS orientable -- verified via a validated
    edge-adjacency orientability check across multiple sides/twist
    combinations. A rotation-only gluing of a CLOSED loop can't produce
    a true non-orientable surface regardless of twist angle or side
    count; what it produces there is a twisted torus (single connected
    piece for gcd(shift,sides)=1, split into multiple pieces otherwise)
    -- useful and real, just not a Mobius band.

    That "not a Mobius band" result is specific to a closed
    cross-section, though, not to self-weld's rotation-only gluing in
    general: on an OPEN cross-section (see 'bend'), that same rotation-
    only gluing genuinely is a Mobius construction -- verified
    non-orientable at an odd half-twist (180, 540, ...), orientable
    again at an even one (360, 720, ...), matching the classical rule,
    checked against multiple segment counts and cross-section widths,
    not assumed from the closed-loop case.

    'to' given, a different object: CROSS-object weld. At render/
    export time this finds the closest matching pair of open boundary
    loops between the two objects (by loop-centre distance) and
    connects them with a band of triangles, using a zipper-stitch that
    handles different vertex counts. If the boundaries already
    coincide exactly (e.g. two prisms positioned end-to-end), this is
    a true seamless merge -- zero new geometry. Every exporter that
    goes through tessellate_scene() (SVG, OBJ, STL, glTF, X3D,
    PNG-native, --feedback) renders the welded pair as ONE combined
    piece, not two separate objects plus a bridge -- see
    tessellate_scene()'s weld-group merging. POV-Ray wraps them in a
    single union{} block, so a welded sphere stays an analytical
    sphere rather than being tessellated into a triangle blob just
    because it got welded.

    Requires both objects to actually have an open boundary somewhere
    -- an unpierced, uncurved, capped prism has none.

    Cumulative: an object can weld to more than one target (e.g. a
    tube threaded through a wall, welded to a body at one end AND to
    another piece at the other end, AND welded again to seal a second
    pierced hole where it passes through partway along) -- each 'weld'
    call adds another independent weld relationship rather than
    replacing the last one. Each is resolved independently at render
    time by whichever of the two objects' REMAINING (not yet used by
    an earlier weld in this pass) open loops sit closest together.

    add type=prism id=body ...
    pierce target=body at=0.5 angle=0 radius=0.3
    add type=prism id=neck ...
    weld target=neck to=body

    add type=prism id=band sides=3 radius=0.5 length=6 segments=32
    twist target=band angle=0.333333    # ~120 deg, one corner-shift
    curve target=band angle=1           # bend into a full closed loop
    weld target=band                    # self-weld: TWISTED TORUS
    """
    target_id = require(kwargs, 'target')
    to_id     = opt(kwargs, 'to', target_id)
    obj       = resolve_target(scene, target_id)

    if to_id == target_id:
        # Self-weld -- the old 'merge' behaviour. Already produces one
        # genuinely continuous piece (there was only ever one object),
        # via tessellate_object's coincidence-first, bridge-fallback
        # ring closure -- unchanged, just reached through this one verb.
        if obj.type != 'prism':
            raise ValueError(
                f"self-weld only applies to 'prism' objects (curve+twist "
                f"compositions), '{target_id}' is type '{obj.type}'.")
        curve_deg = float(obj.get_param('curve', 0.0) or 0.0)
        curve_rad = math.radians(curve_deg)
        is_full_loop = abs(curve_rad) > 1e-9 and abs(curve_rad % (2*math.pi)) < 1e-6
        if not is_full_loop:
            raise ValueError(
                f"'{target_id}' curve is {curve_deg:.2f}\u00b0 -- self-weld needs a full "
                f"closed loop first: curve target={target_id} angle=1 (an exact "
                f"nonzero multiple of 360\u00b0).")
        obj.set_param('merged', 1.0)
        return f"'{target_id}' welded to itself, forming one continuous closed loop."

    resolve_target(scene, to_id)  # just validate it exists
    existing = obj.params.get('weld_to', '') or ''
    combined = f'{existing},{to_id}' if existing else to_id
    obj.set_param('weld_to', combined)
    return f"'{target_id}' welded to '{to_id}' -- renders and exports as one seamless piece."


def op_merge(scene, kwargs):
    """
    merge target=<id>

    Alias for `weld target=<id>` (self-weld, no 'to='). Kept because
    "merge" reads more naturally than "weld ... to itself" when
    there's only one object -- closing a single curved prism's own
    two open ends into one continuous loop. Identical behaviour to
    `weld` in every respect; see op_weld's docstring for the full
    explanation of what "seamless" means here.
    """
    kwargs = dict(kwargs)
    kwargs.pop('to', None)
    return op_weld(scene, kwargs)


def op_punt(scene, kwargs):
    """
    punt target=<id> which=start|end height=<h> hole=<radius>

    Fold a prism's own flat end cap inward and up into a small open
    hole, instead of a flat disk -- like the pushed-up, hollow base of a
    real glass bottle or vase. One object, one continuous surface: no
    second piece, no weld. The end's own boundary ring (at whatever
    radius the taper profile gives it there) becomes the wide rim of a
    cone that folds inward by 'height' units and narrows to 'hole'
    radius, left genuinely open at the tip.

    punt target=vase which=start height=2.5 hole=0.15
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if obj.type != 'prism':
        raise ValueError(f"punt only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
    which  = require(kwargs, 'which')
    if which not in ('start', 'end'):
        raise ValueError(f"punt which= must be 'start' or 'end', got {which!r}")
    height = float(require(kwargs, 'height'))
    hole   = float(require(kwargs, 'hole'))
    if height <= 0:
        raise ValueError(f"punt height= must be positive, got {height}")
    if hole < 0:
        raise ValueError(f"punt hole= must be >= 0, got {hole}")
    obj.set_param(f'punt_{which}', f'{height}:{hole}')
    return f"'{target_id}' {which} end punted: folds inward {height} units to a {hole}-radius hole."


def op_open(scene, kwargs):
    """
    open target=<id> which=start|end|both

    Leave one or both flat end caps off a prism instead of capping them.
    An open end is exactly what 'weld' needs to attach onto -- the
    general-purpose counterpart to a curve=360 loop's automatically-open
    ends, but usable on any prism regardless of curve.

    open target=neck which=both
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if obj.type != 'prism':
        raise ValueError(f"open only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
    which = require(kwargs, 'which')
    if which not in ('start', 'end', 'both'):
        raise ValueError(f"open which= must be 'start', 'end', or 'both', got {which!r}")
    obj.set_param('open', which)
    return f"'{target_id}' end(s) left open: {which}."


def op_taper(scene, kwargs):
    """
    taper target=<id> profile=frac:radius,frac:radius,...

    Set a piecewise-linear radius profile along a prism's length,
    replacing its single fixed radius -- the general way to get a
    bulging belly, a tapered leg, a bottle neck, anything that isn't a
    uniform tube. frac runs 0 (start) to 1 (end); radius is clamped
    flat beyond the first/last control point.

    taper target=body profile=0:0.3,0.15:0.3,0.5:1.4,0.85:0.3,1:0.15
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if obj.type != 'prism':
        raise ValueError(f"taper only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
    spec = require(kwargs, 'profile')
    pts  = _parse_radius_profile(spec)  # validates; raises ValueError if malformed
    obj.set_param('radius_profile', spec)
    return f"'{target_id}' radius profile set: {len(pts)} control point(s)."


def op_bend(scene, kwargs):
    """
    bend target=<id> length=<n> [angle=<deg>] [close=true] [wall=<n>]

    Lay down one more straight segment of a custom cross-section
    profile, turning by 'angle' degrees (counterclockwise, matching
    every other angle in this codebase) before laying it -- like a
    sheet-metal brake, folding a strip of paper, or rolling a length of
    plasticine, one fold at a time. The generic primitive underneath an
    arbitrary cross-section shape, as opposed to `sides`/`radius`'s
    regular polygon: same tool whether you're building a C-channel, an
    I-beam, box3's flat net (folded into a box, the way it always
    should have been rather than six separately-hinged cube panels), or
    the open two-rail ribbon a genuine Mobius construction needs.

    wall=<n>: real material thickness (any DM unit), required before a
    CLOSED profile (close=true) can be tessellated, rendered or
    exported at all -- "digital clay, not CAD": a bend profile is a
    single path with nothing either side of it, so without wall= a
    closed profile is a genuine zero-thickness sheet, folded into a
    shape that only LOOKS solid from its overall bounding box (every
    point on it still has zero material front-to-back -- confirmed
    directly, not assumed, while investigating box3). wall= treats the
    authored profile as the material's CENTRELINE, offsetting wall/2 to
    each side (like a technical drawing's fold-line convention for
    sheet metal or cardboard) to build a genuinely thick, watertight
    shell in one piece -- not a solid brick that then gets a cavity cut
    out of it with 'hollow'. Settable on any bend call in the sequence;
    the last value given wins. Straight profiles only for now (no
    twist=/curve= combined with wall= yet -- box3 needs neither; a
    twisted or curved thick shell is a real, known follow-up, not yet attempted).

    The wall loop this produces is a rectangular TUBE, open straight
    through at both ends (like a picture frame, or a length of box
    channel) -- its own top and bottom rims are always sealed shut (the
    material's own real cut edge, not a lid), but that rim is only as
    wide as wall= itself, never the whole footprint.

    flap=true, given on a bend call, marks the segment THAT CALL just
    laid down as one whose material CONTINUES past its own bottom rim,
    folding 90 degrees inward to become a genuine bottom flap -- the
    same real piece of material as its wall, hinged at the material's
    own centreline, carrying the same wall= thickness through the fold.
    Not a separate object, not welded on afterward: one continuous
    mesh, the same way the wall loop's own 90-degree corners already
    are. Reaches exactly to the profile's own centroid, so flapping two
    OPPOSITE segments closes the whole floor with a single seam and no
    overlap (the standard way two rectangles, each reaching from one
    edge to the centre, exactly tile a rectangle). Flapping every
    segment is not yet supported -- interlocking more than two flaps
    needs a stacking order (which flap sits on top of which in the
    overlap zone) this doesn't compute yet; two opposite flaps avoid
    the question entirely by never overlapping.

    add type=prism id=channel
    bend target=channel length=4 angle=0
    bend target=channel length=2 angle=90
    bend target=channel length=4 angle=90
    bend target=channel length=2 angle=90    # open C-channel, 4 corners

    add type=prism id=ribbon
    bend target=ribbon length=3 angle=0
    bend target=ribbon length=0.1 angle=90   # thin edge -- flat ribbon,
                                              # the 2-point-cross-section
                                              # case a genuine Mobius
                                              # strip needs

    add type=prism id=pentagon
    bend target=pentagon length=2 angle=0
    bend target=pentagon length=2 angle=72
    bend target=pentagon length=2 angle=72
    bend target=pentagon length=2 angle=72
    bend target=pentagon length=2 angle=72 close=true wall=0.4  # real, hollow, watertight
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if obj.type != 'prism':
        raise ValueError(f"bend only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
    length = float(require(kwargs, 'length'))
    if length <= 0:
        raise ValueError(f"bend: length={length} must be greater than 0.")
    angle = float(opt(kwargs, 'angle', 0.0))
    existing = obj.params.get('profile', '') or ''
    combined = f'{existing};{length}:{angle}' if existing else f'{length}:{angle}'
    segs = _parse_profile(combined)  # validates; raises ValueError if malformed
    close = str(opt(kwargs, 'close', '')).lower() in ('1', 'true', 'yes')
    if close:
        obj.set_param('profile_closed', 1.0)
    if 'wall' in kwargs:
        wall = check_extent('prism', 'wall', kwargs['wall'])  # refuses zero/negative up front
        obj.set_param('profile_wall', float(wall))
    # true/1/yes/minor/bottom all mean the same thing: the first-folded
    # bottom layer -- kept as several spellings for backward compatibility
    # (every existing script already says flap=true) and readability
    # alongside the newer explicit forms. A real box segment is usually
    # flapped at BOTH its bottom and top rim at once, so flap= accepts a
    # '+'-separated list (e.g. flap=true+top) rather than only one value
    # per bend call.
    #
    # Each entry may carry an optional :ANGLE (and further :LENGTH) --
    # e.g. flap=top:-25 or flap=top:-25:6.7. With no angle given, the
    # flap folds all the way closed (the fully-sealed position, reach
    # computed to just meet the centroid -- the original behaviour).
    # ANGLE is degrees of fold measured from the flap's own unfolded
    # state (standing straight out, still coplanar with the wall): 90
    # folds it flat inward to seal the rim; a NEGATIVE angle folds it
    # the other way -- outward, away from the cavity, the way a real
    # box flap splays open once you've broken the seal and it's hanging
    # loose. Same one fold primitive underneath either way -- this is
    # just no longer hardcoding which angle counts as "done".
    _FLAP_PARAM_BY_VALUE = {
        '1': 'profile_flap_segments', 'true': 'profile_flap_segments',
        'yes': 'profile_flap_segments', 'minor': 'profile_flap_segments',
        'bottom': 'profile_flap_segments',
        'major': 'profile_flap_major_segments',
        'bottom_major': 'profile_flap_major_segments',
        'top': 'profile_top_flap_segments',
        'top_minor': 'profile_top_flap_segments',
        'top_major': 'profile_top_flap_major_segments',
    }
    for flap_tok in str(opt(kwargs, 'flap', '')).lower().split('+'):
        flap_tok = flap_tok.strip()
        if not flap_tok:
            continue
        bits = flap_tok.split(':')
        flap_val = bits[0]
        angle_override = bits[1] if len(bits) > 1 and bits[1] != '' else None
        length_override = bits[2] if len(bits) > 2 and bits[2] != '' else None
        if flap_val not in _FLAP_PARAM_BY_VALUE:
            raise ValueError(
                f"flap='{flap_val}' not recognised -- use true/minor "
                "(bottom, first-folded layer), major (bottom, stacks on "
                "top of minor), top (top minor), or top_major (top, "
                "stacks on top of top minor). Combine with '+', e.g. "
                "flap=true+top. Optionally add :ANGLE (and :LENGTH), e.g. "
                "flap=top:-25:6.7 for an open, splayed flap instead of a "
                "fully-closed one.")
        param_name = _FLAP_PARAM_BY_VALUE[flap_val]
        new_idx = len(segs) - 1  # the segment THIS call just laid down
        existing_flaps = obj.params.get(param_name, '') or ''
        idxs = set(x for x in existing_flaps.split(',') if x)
        idxs.add(str(new_idx))
        obj.set_param(param_name, ','.join(sorted(idxs, key=int)))
        if angle_override is not None:
            angle_param = param_name.replace('_segments', '_angles')
            existing = obj.params.get(angle_param, '') or ''
            overrides = dict(
                p.split('=') for p in existing.split(',') if p)
            spec = angle_override if length_override is None \
                else f"{angle_override}/{length_override}"
            overrides[str(new_idx)] = spec
            obj.set_param(
                angle_param,
                ','.join(f"{k}={v}" for k, v in sorted(overrides.items(), key=lambda kv: int(kv[0]))))
    if len(segs) < 2:
        obj.set_param('profile', combined)
        return f"'{target_id}' profile started: 1 segment (length={length})." + \
               (" Closed into a loop." if close else "")
    obj.set_param('profile', combined)
    return (f"'{target_id}' profile extended: {len(segs)} segments now "
            f"(length={length}, angle={angle}°)." + (" Closed into a loop." if close else ""))


def op_pierce(scene, kwargs):
    """
    pierce target=<id> at=<frac> angle=<deg> radius=<R>

    Cut a hole in a prism's wall at length-fraction 'at' (0=start,
    1=end), positioned 'angle' degrees around the tube, with a hole
    'radius' in the object's own local units. Cumulative: call it again
    to add a second opening, a third, and so on.

    pierce target=body at=0.5 angle=0 radius=0.4
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if obj.type != 'prism':
        raise ValueError(f"pierce only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
    at     = float(require(kwargs, 'at'))
    angle  = float(require(kwargs, 'angle'))
    radius = float(require(kwargs, 'radius'))
    if not (0.0 <= at <= 1.0):
        raise ValueError(f"pierce at= must be between 0 and 1 (fraction along length), got {at}")
    existing = obj.params.get('holes', '') or ''
    combined = f"{existing};{at}:{angle}:{radius}" if existing else f"{at}:{angle}:{radius}"
    _parse_holes(combined)  # validate
    obj.set_param('holes', combined)
    return f"'{target_id}' pierced at frac={at} angle={angle}° radius={radius}."


def op_add(scene, kwargs):
    """
    add type=<primitive> id=<id> [radius=N] [width=N height=N depth=N]
        [subdivisions=N] [at=x,y,z] [scale=x,y,z] [rotate=x,y,z]
        [fill=#hex] [stroke=#hex] [opacity=N] [shininess=N]

    Primitives: tetrahedron cube octahedron dodecahedron icosahedron
                sphere cylinder plane torus null cone capsule
                text (content=<str> size=N font=timrom.ttf|cyrvetic.ttf)
    """
    obj_type = opt(kwargs, 'type', '').lower()
    if not obj_type:
        raise ValueError(f"Specify type=<primitive>. Available: {', '.join(sorted(PRIMITIVES))}")
    if obj_type not in PRIMITIVES:
        raise ValueError(f"Unknown primitive type '{obj_type}'.{did_you_mean(obj_type, PRIMITIVES, n=1)}"
                         f" Valid: {', '.join(sorted(PRIMITIVES))}")

    raw_id = opt(kwargs, 'id', obj_type)
    obj    = SceneObject(scene.unique_id(raw_id), obj_type)

    # Set type defaults then override from kwargs
    for k, v in PARAM_DEFAULTS.get(obj_type, {}).items():
        obj.set_param(k, v)

    # B1: cube radius= treated as uniform width/height/depth
    if obj_type == 'cube' and 'radius' in kwargs and not any(
            k in kwargs for k in ('width', 'height', 'depth')):
        r = float(kwargs['radius'])
        kwargs['width'] = kwargs['height'] = kwargs['depth'] = str(r)
        print(f"Note: 'radius' on cube treated as width=height=depth={r}. "
              f"Use width/height/depth for non-uniform cubes.", file=sys.stderr)

    for param, default in PARAM_DEFAULTS.get(obj_type, {}).items():
        if isinstance(default, (int, float)) and param in kwargs:
            check_extent(obj_type, param, kwargs[param])
            obj.set_param(param, float(kwargs[param]))

    # Text-specific string params
    if obj_type == 'text':
        if 'content' in kwargs: obj.set_param('content', kwargs['content'])
        if 'font'    in kwargs: obj.set_param('font',    kwargs['font'])

    if 'at'     in kwargs: obj.transform.translate = Vec3.parse(kwargs['at'])
    if 'scale'  in kwargs: obj.transform.scale     = Vec3.parse(kwargs['scale'])
    if 'rotate' in kwargs: obj.transform.rotate    = Transform.norm_rot(Vec3.parse(kwargs['rotate']))

    _apply_material_kwargs(obj, kwargs)
    scene.objects.append(obj)

    pos = obj.transform.translate
    r   = obj.get_param('radius', obj.get_param('width', 1.0))
    return f"Added {obj_type} '{obj.id}', radius/size {r}, at ({pos.x}, {pos.y}, {pos.z})."


def op_color(scene, kwargs):
    """
    colour target=<id> fill=#hex [stroke=#hex] [opacity=N] [shininess=N]
                       [finish=matte|plastic|metal|glass|skin|glow]
                       [texture=path] [povray_finish=<string>]

    Sets the surface colour and appearance of an object.
    fill      - main body colour (hex)
    stroke    - outline/edge colour (hex)
    opacity   - 0.0 (invisible) to 1.0 (fully opaque)
    shininess - 0.0 (matte) to 1.0 (mirror)

    finish= named presets (D3) - maps to appropriate POV-Ray finish block:
      matte   - flat, no specular (clay, stone, fabric)
      plastic - medium shine, tight highlight (painted surfaces)
      metal   - high shininess, metallic look
      glass   - transparent, refractive-looking
      skin    - warm subsurface-style, soft highlight (faces, organic)
      glow    - high ambient, emissive-looking (lights, screens)

    Alias: colour (British spelling accepted)
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)

    # Apply named material preset first, then let explicit kwargs override
    if 'use' in kwargs:
        preset_name = kwargs['use']
        if preset_name not in scene.materials:
            known = ', '.join(sorted(scene.materials.keys())) or 'none'
            raise ValueError(f"No material preset '{preset_name}'. Known: {known}. "
                             f"Define with: material name={preset_name} fill=...")
        merged = dict(scene.materials[preset_name])
        merged.update({k: v for k, v in kwargs.items() if k not in ('target', 'use')})
        kwargs = merged

    changes = []
    colour = kwargs.get('colour', kwargs.get('color', kwargs.get('fill')))
    if 'side' in kwargs:
        if obj.type != 'prism':
            raise ValueError(f"colour side= only applies to 'prism' objects, '{target_id}' is type '{obj.type}'.")
        side_idx = int(kwargs['side'])
        sides_n  = int(float(obj.params.get('sides', 4)))
        if not (0 <= side_idx < sides_n):
            raise ValueError(f"side={side_idx} out of range for '{target_id}' (has {sides_n} sides, 0-{sides_n-1}).")
        if not colour:
            raise ValueError("colour side=<k> requires fill=<hex> too.")
        colour = _norm_colour(colour)
        obj.material.side_colours[side_idx] = colour
        return f"'{target_id}' side {side_idx} coloured {colour}."
    if colour:
        colour = _norm_colour(colour)
        obj.material.fill = colour; changes.append(f"fill={colour}")
    if 'stroke'        in kwargs:
        obj.material.stroke = kwargs['stroke']; changes.append(f"stroke={kwargs['stroke']}")
    if 'opacity'       in kwargs:
        obj.material.opacity = float(kwargs['opacity']); changes.append(f"opacity={kwargs['opacity']}")
    if 'shininess'     in kwargs:
        obj.material.shininess = float(kwargs['shininess']); changes.append(f"shininess={kwargs['shininess']}")
    if 'finish'        in kwargs:
        preset = kwargs['finish'].lower()
        presets = _FINISH_PRESETS()
        if preset in presets:
            obj.material.povray_finish = presets[preset]; changes.append(f"finish={preset}")
        else:
            raise ValueError(f"Unknown finish '{preset}'. Use: {', '.join(presets.keys())}")
    if 'texture'       in kwargs:
        obj.material.texture = kwargs['texture']; changes.append(f"texture={kwargs['texture']}")
    if 'povray_finish' in kwargs:
        obj.material.povray_finish = kwargs['povray_finish']; changes.append("povray_finish set")

    if not changes:
        raise ValueError(
            "No colour properties specified. "
            "Use fill=#rrggbb, stroke=#rrggbb, opacity=0..1, shininess=0..1, "
            "finish=matte|plastic|metal|glass|skin|glow")

    return f"'{target_id}' colour updated: {', '.join(changes)}."


def op_material(scene, kwargs):
    """
    material name=<id> [fill=#hex] [stroke=#hex] [opacity=N] [shininess=N]
                        [finish=matte|plastic|metal|glass|skin|glow]

    Defines a named material preset stored in the scene. Use 'use=<name>'
    in any colour op to apply a preset to an object.

    Examples:
      material name=chrome fill=#c0c0c0 finish=metal
      material name=skin fill=#f0c8a0 finish=skin opacity=1.0
      colour target=head use=skin
      colour target=@sphere use=chrome
    """
    name = require(kwargs, 'name')
    mdata = {k: v for k, v in kwargs.items() if k != 'name'}
    if not mdata:
        # Query mode: print existing preset
        if name in scene.materials:
            return f"Material '{name}': {scene.materials[name]}"
        known = ', '.join(sorted(scene.materials.keys())) or 'none'
        raise ValueError(f"No material named '{name}'. Known: {known}.")
    scene.materials[name] = mdata
    return f"Material '{name}' defined: {mdata}."
_VIEW_WORDS = ('up', 'down', 'right', 'left', 'away', 'towards', 'toward')


def _view_delta(vp, kwargs, words=_VIEW_WORDS):
    """The world-space offset the direction words in kwargs ask for, in YOUR view of the scene: right and up are
    your right and up in the picture, away is further from you. One place for move, the pan form of move, and nudge."""
    fwd, rgt, up = View(vp).axes()
    axis = {'up': (up, 1), 'down': (up, -1), 'right': (rgt, 1), 'left': (rgt, -1),
            'away': (fwd, 1), 'towards': (fwd, -1), 'toward': (fwd, -1)}
    dx = dy = dz = 0.0
    for key in words:
        if key in kwargs:
            ax, sign = axis[key]; d = float(kwargs[key]) * sign
            dx += ax[0]*d; dy += ax[1]*d; dz += ax[2]*d
    return dx, dy, dz


def op_move(scene, kwargs):
    """
    target=<id> to=x,y,z           -- absolute position in parent space
    target=<id> by=dx,dy,dz        -- relative move from current position
    target=<id> place=x,y,z        -- place at absolute position in scene space (alias: world_to=)
    target=<id> up/down/left/right=N   -- move relative to your view
    target=<id> away/towards=N         -- move away from or toward you

    Without target=: moves the viewpoint (zoom/pan):
    move up=N / down=N / left=N / right=N   - pan look_at point
    move away=N / towards=N                  - zoom out/in

    All variants check for intersections and refuse if the command would CREATE
    a new overlap, unless force=true is specified. An overlap means two solids
    share volume, judged on their real triangle meshes: surfaces that only touch
    (flush faces, a shared edge or corner) are allowed. Objects that already
    overlap (for example a fingertip you pressed into a ball with force=true) can
    still be moved and rotated; only overlaps with OTHER objects are refused.
    """
    _cam_dirs = ('up','down','left','right','away','towards','toward')
    _is_cam   = any(k in kwargs for k in _cam_dirs)

    # No target = viewpoint pan/zoom
    if 'target' not in kwargs:
        vp = scene.active_viewpoint()
        if not vp.look_at:
            import dwarvenmodeller as _dm; vp.look_at = Vec3(0,0,0)
        pan = ('up', 'down', 'right', 'left')
        dx, dy, dz = _view_delta(vp, kwargs, pan)
        vp.look_at.x += dx; vp.look_at.y += dy; vp.look_at.z += dz
        changes = [f"moved {k} {abs(float(kwargs[k])):.1f}" for k in pan if k in kwargs]
        for key, sign in [('away',-1),('towards',1),('toward',1)]:
            if key in kwargs:
                d = float(kwargs[key]) * 0.1 * sign
                vp.scale = max(0.01, vp.scale + d)
                changes.append(f"{'zoomed out' if sign<0 else 'zoomed in'}, zoom is now {vp.scale:.2f}")
        return f"Viewpoint: {', '.join(changes)}." if changes else "No viewpoint change."

    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    force     = opt(kwargs, 'force', 'false').lower() in ('true', '1', 'yes')

    already = set(_find_intersections(scene, target_id))     # overlaps that exist BEFORE this command
    saved = Vec3(obj.transform.translate.x,
                 obj.transform.translate.y,
                 obj.transform.translate.z)

    if _is_cam:
        # Camera-relative move on object
        dx, dy, dz = _view_delta(scene.active_viewpoint(), kwargs)
        delta = Vec3(dx,dy,dz)
        obj.transform.translate = obj.transform.translate + delta
        pos = obj.transform.translate
        dirs = [f"{k}={kwargs[k]}" for k in _cam_dirs if k in kwargs]
        msg = f"Moved '{target_id}' {', '.join(dirs)} (from your perspective). Now at ({pos.x:.2f},{pos.y:.2f},{pos.z:.2f})."
    elif 'place' in kwargs or 'world_to' in kwargs:
        world_target = Vec3.parse(kwargs.get('place', kwargs.get('world_to')))
        parent = scene.find_parent(target_id)
        if parent:
            try:
                local_pos = scene._world_matrix(parent).inverse() * world_target
            except Exception:
                local_pos = world_target
        else:
            local_pos = world_target
        obj.transform.translate = local_pos
        wp = scene.world_pos(obj)
        msg = (f"Moved '{target_id}' to world ({world_target.x}, {world_target.y}, {world_target.z}). "
               f"Local: ({local_pos.x:.3f}, {local_pos.y:.3f}, {local_pos.z:.3f}). "
               f"Actual world: ({wp.x:.3f}, {wp.y:.3f}, {wp.z:.3f}).")
    elif 'to' in kwargs:
        obj.transform.translate = Vec3.parse(kwargs['to'])
        pos = obj.transform.translate
        msg = f"Moved '{target_id}' to ({pos.x}, {pos.y}, {pos.z}) in parent space."
    elif 'by' in kwargs:
        delta = Vec3.parse(kwargs['by'])
        obj.transform.translate = obj.transform.translate + delta
        pos = obj.transform.translate
        msg = f"Moved '{target_id}' by ({delta.x}, {delta.y}, {delta.z}). Now at ({pos.x}, {pos.y}, {pos.z})."
    else:
        raise ValueError("Specify: up/down/left/right/away/towards=N, to=x,y,z, place=x,y,z, or by=dx,dy,dz.")

    collisions = [c for c in _find_intersections(scene, target_id) if c not in already]   # only NEW overlaps
    if collisions and not force:
        obj.transform.translate = saved
        raise ValueError(_overlap_refusal('Move', target_id, collisions))
    if collisions:
        msg += f" WARNING: intersects {', '.join(collisions)} (forced)."
    return msg


# -- Overlap detection -------------------------------------------------------
# Two phases. A box per shape (separating axis test on oriented boxes taken from each shape's real geometry) is the
# cheap first look; only pairs whose boxes meet go on to collision.meshes_overlap, which compares the actual triangle
# meshes. Overlap means the SOLIDS share volume: surfaces that only touch do not count.

def _measure_geometry(obj):
    """(bounds, triangles) of the object's OWN geometry in its own local space (its children and its own transform
    left out), or None when it has no geometry (null, text). bounds is ((x0,y0,z0), (x1,y1,z1)). Taken from the real
    tessellation, so every shape, including prisms with a length, bends and twists, is the size it really is."""
    alone = copy.copy(obj); alone.children = []; alone.transform = Transform()
    tris = tessellate_object(alone)
    if not tris: return None
    tris = [tuple(tuple(v) for v in tri) for tri in tris]
    pts = [v for tri in tris for v in tri]
    return (tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3))), tris


def _measure_bounds(obj):
    g = _measure_geometry(obj)
    return g[0] if g else None


_GEOMETRY_CACHE = {}


def _overlap_refusal(what, target_id, collisions):
    """The error for a move or rotation that would create a new overlap. One wording for both."""
    return (f"{what} refused: '{target_id}' would intersect {', '.join(collisions)}. Use force=true to override. "
            f"(The check compares the shapes' real triangle meshes; surfaces that only touch are allowed.)")


def _local_geometry(obj):
    """_measure_geometry, remembered. Tessellation reads only an object's type and params once its children and
    transform are set aside (checked), so that pair is a sound key and any parameter change misses the cache.
    Without it the overlap guard cost 130 ms per operation on a 30-object scene instead of a few."""
    key = (obj.type, repr(sorted(obj.params.items(), key=lambda kv: str(kv[0]))))
    if key not in _GEOMETRY_CACHE:
        if len(_GEOMETRY_CACHE) > 500: _GEOMETRY_CACHE.clear()
        _GEOMETRY_CACHE[key] = _measure_geometry(obj)
    return _GEOMETRY_CACHE[key]


def _local_bounds(obj):
    g = _local_geometry(obj)
    return g[0] if g else None


def _world_triangles(obj, world_matrix):
    """The object's own triangles moved into world space by its world matrix (None if it has no geometry)."""
    g = _local_geometry(obj)
    if g is None: return None
    (m0, m1, m2, _) = world_matrix.m
    return [tuple((m0[0]*x + m0[1]*y + m0[2]*z + m0[3], m1[0]*x + m1[1]*y + m1[2]*z + m1[3], m2[0]*x + m2[1]*y + m2[2]*z + m2[3])
                  for x, y, z in tri) for tri in g[1]]


def _obb_from_object(obj, world_matrix):
    """(centre, half_extents, axes) of the object's geometry as a box in world space, or None if it has no volume.
    It used to read width/height/depth or radius (halved) and default everything else to 1.0, so only a cube was
    the right size: a torus was a 1x1x1 cube, a sphere half size, a prism ignored its length."""
    bounds = _local_bounds(obj)
    if bounds is None: return None
    (x0, y0, z0), (x1, y1, z1) = bounds
    centre = world_matrix * Vec3((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    o  = world_matrix * Vec3(0, 0, 0)
    ax = world_matrix * Vec3(1,0,0); ax = Vec3(ax.x-o.x, ax.y-o.y, ax.z-o.z)
    ay = world_matrix * Vec3(0,1,0); ay = Vec3(ay.x-o.x, ay.y-o.y, ay.z-o.z)
    az = world_matrix * Vec3(0,0,1); az = Vec3(az.x-o.x, az.y-o.y, az.z-o.z)
    return centre, ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2), (ax, ay, az)


def _obb_intersects(obb_a, obb_b):
    """SAT test for two OBBs. Returns True if intersecting."""
    ca, (hxa,hya,hza), (aax,aay,aaz) = obb_a
    cb, (hxb,hyb,hzb), (abx,aby,abz) = obb_b

    def dot(a, b): return a.x*b.x + a.y*b.y + a.z*b.z
    def cross(a, b): return Vec3(a.y*b.z-a.z*b.y, a.z*b.x-a.x*b.z, a.x*b.y-a.y*b.x)
    def proj_a(ax): return abs(dot(aax,ax))*hxa + abs(dot(aay,ax))*hya + abs(dot(aaz,ax))*hza
    def proj_b(ax): return abs(dot(abx,ax))*hxb + abs(dot(aby,ax))*hyb + abs(dot(abz,ax))*hzb

    t = Vec3(cb.x-ca.x, cb.y-ca.y, cb.z-ca.z)
    for axis in [aax,aay,aaz, abx,aby,abz]:
        l = axis.length()
        if l < 1e-10: continue
        axis = Vec3(axis.x/l, axis.y/l, axis.z/l)
        if abs(dot(t,axis)) > proj_a(axis) + proj_b(axis): return False
    for a in [aax,aay,aaz]:
        for b in [abx,aby,abz]:
            axis = cross(a, b); l = axis.length()
            if l < 1e-10: continue
            axis = Vec3(axis.x/l, axis.y/l, axis.z/l)
            if abs(dot(t,axis)) > proj_a(axis) + proj_b(axis): return False
    return True


def _find_intersections(scene, moved_id):
    """
    Return list of object IDs whose solids moved_id now overlaps (touching surfaces do not count).
    A box test per pair is the cheap first look; only pairs whose boxes meet get the exact mesh test (collision.py).
    Skips parent/child pairs and null/group objects.
    """
    obj = scene.find_object(moved_id)
    if not obj or _should_skip(obj): return []
    moved_M = scene.world_matrix_of(moved_id)
    obb_a   = _obb_from_object(obj, moved_M)
    if obb_a is None: return []
    parent  = scene.find_parent(moved_id)
    collisions = []; tris_a = None
    for other in scene.all_objects():
        if other.id == moved_id: continue
        if _should_skip(other): continue
        if parent and parent.id == other.id: continue
        other_parent = scene.find_parent(other.id)
        if other_parent and other_parent.id == moved_id: continue
        other_M = scene.world_matrix_of(other.id)
        obb_b = _obb_from_object(other, other_M)
        if obb_b is None or not _obb_intersects(obb_a, obb_b): continue        # boxes apart: cannot overlap
        if tris_a is None: tris_a = _world_triangles(obj, moved_M)
        if meshes_overlap(tris_a, _world_triangles(other, other_M)):           # boxes meet: ask the real shapes
            collisions.append(other.id)
    return collisions


def op_rotate(scene, kwargs):
    """
    rotate target=<id> x=deg              - rotate around object's local X axis
    rotate target=<id> y=deg              - rotate around object's local Y axis
    rotate target=<id> z=deg              - rotate around object's local Z axis
    rotate target=<id> x=deg y=deg z=deg  - compose all three: X first, then Y, then Z
    rotate target=<id> set=x,y,z         - set absolute Euler angles directly
    rotate target=<id> world_set=x,y,z   - set absolute orientation in scene space

    Rotations are always relative to the object's own local axes - parent
    chain rotations are transparent. x=30 always means "30° around this
    object's own X axis", regardless of how the parent is oriented.

    world_set= sets the final world-space orientation regardless of parent chain.
    Use set= only when you need to force specific local Euler values (rare).
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    force     = opt(kwargs, 'force', 'false').lower() in ('true', '1', 'yes')

    # Save rotation so we can restore if intersection check fails
    already = set(_find_intersections(scene, target_id))     # overlaps that exist BEFORE this command
    saved = Vec3(obj.transform.rotate.x, obj.transform.rotate.y, obj.transform.rotate.z)

    if 'world_set' in kwargs:
        # set world-space orientation by computing the local rotation needed
        # to achieve the desired world rotation given the parent chain.
        desired_world = Vec3.parse(kwargs['world_set'])
        desired_M = Mat4.from_trs(Vec3(0,0,0), desired_world, Vec3(1,1,1))
        # Get parent world rotation matrix
        parent = scene.find_parent(target_id)
        if parent:
            parent_M = scene._world_matrix(parent)
            # Extract rotation part of parent matrix (ignore translation/scale)
            parent_rot_M = Mat4.identity()
            m = parent_M.m
            # Normalise columns to get pure rotation
            for ci in range(3):
                col = [m[ri][ci] for ri in range(3)]
                mag = math.sqrt(sum(v*v for v in col))
                if mag > 1e-10:
                    for ri in range(3):
                        parent_rot_M.m[ri][ci] = m[ri][ci] / mag
            # local_rot = inv(parent_rot) * desired_rot
            # For rotation matrices, inverse = transpose
            parent_inv = Mat4.identity()
            for ri in range(3):
                for ci in range(3):
                    parent_inv.m[ri][ci] = parent_rot_M.m[ci][ri]
            local_M = parent_inv * desired_M
        else:
            local_M = desired_M
        m = local_M.m
        sy = math.sqrt(m[0][0]**2 + m[1][0]**2)
        if sy > 1e-6:
            rx = math.degrees(math.atan2( m[2][1], m[2][2]))
            ry = math.degrees(math.atan2(-m[2][0], sy))
            rz = math.degrees(math.atan2( m[1][0], m[0][0]))
        else:
            rx = math.degrees(math.atan2(-m[1][2], m[1][1]))
            ry = math.degrees(math.atan2(-m[2][0], sy))
            rz = 0.0
        obj.transform.rotate = Transform.norm_rot(Vec3(rx, ry, rz))
    elif 'set' in kwargs:
        v = Vec3.parse(kwargs['set'])
        obj.transform.rotate = Transform.norm_rot(v)
    else:
        compose = Mat4.identity()
        if 'x' in kwargs: compose = compose * Mat4.rotate_x(float(kwargs['x']))
        if 'y' in kwargs: compose = compose * Mat4.rotate_y(float(kwargs['y']))
        if 'z' in kwargs: compose = compose * Mat4.rotate_z(float(kwargs['z']))
        rot_only  = Mat4.from_trs(Vec3(0,0,0), obj.transform.rotate, Vec3(1,1,1))
        new_rot_M = rot_only * compose
        m  = new_rot_M.m
        sy = math.sqrt(m[0][0]**2 + m[1][0]**2)
        if sy > 1e-6:
            rx = math.degrees(math.atan2( m[2][1], m[2][2]))
            ry = math.degrees(math.atan2(-m[2][0], sy))
            rz = math.degrees(math.atan2( m[1][0], m[0][0]))
        else:
            rx = math.degrees(math.atan2(-m[1][2], m[1][1]))
            ry = math.degrees(math.atan2(-m[2][0], sy))
            rz = 0.0
        obj.transform.rotate = Transform.norm_rot(Vec3(rx, ry, rz))

    collisions = [c for c in _find_intersections(scene, target_id) if c not in already]   # only NEW overlaps
    if collisions and not force:
        obj.transform.rotate = Transform.norm_rot(saved)
        raise ValueError(_overlap_refusal('Rotation', target_id, collisions))

    r   = obj.transform.rotate
    msg = (f"'{target_id}' rotation: "
           f"({Transform.display_angle(r.x):.1f}\u00b0, "
           f"{Transform.display_angle(r.y):.1f}\u00b0, "
           f"{Transform.display_angle(r.z):.1f}\u00b0).")
    if collisions:
        msg += f" WARNING: intersects {', '.join(collisions)} (forced)."
    return msg



def op_scale(scene, kwargs):
    """
    scale target=<id> x=N y=N z=N   - set scale per axis
    scale target=<id> uniform=N     - uniform scale on all axes
    scale target=<id> by=sx,sy,sz   - multiply current scale

    Scale 2.0 = double. Scale 0.5 = half. Non-uniform scale stretches.
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if 'uniform' in kwargs:
        u = float(kwargs['uniform'])
        check_scale_vec(target_id, u, u, u)
        obj.transform.scale = Vec3(u, u, u)
    elif 'by' in kwargs:
        s = Vec3.parse(kwargs['by']); sc = obj.transform.scale
        check_scale_vec(target_id, sc.x*s.x, sc.y*s.y, sc.z*s.z)
        obj.transform.scale = Vec3(sc.x*s.x, sc.y*s.y, sc.z*s.z)
    else:
        if 'x' in kwargs: obj.transform.scale.x = check_scale_component(target_id, 'x', kwargs['x'])
        if 'y' in kwargs: obj.transform.scale.y = check_scale_component(target_id, 'y', kwargs['y'])
        if 'z' in kwargs: obj.transform.scale.z = check_scale_component(target_id, 'z', kwargs['z'])
    s = obj.transform.scale
    return f"'{target_id}' scale: ({s.x:.3f}, {s.y:.3f}, {s.z:.3f})."


def op_deform(scene, kwargs):
    """
    deform target=<id> axis=x|y|z scale=N   - stretch along axis (immediate)
    deform target=<id> taper=N axis=y       - store taper for renderer
    deform target=<id> twist=N axis=y       - store twist for renderer
    deform target=<id> bend=N  axis=x       - store bend for renderer
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if 'axis' in kwargs and 'scale' in kwargs:
        axis = kwargs['axis'].lower(); s = float(kwargs['scale'])
        if axis not in ('x', 'y', 'z'):
            raise ValueError(f"Unknown axis '{axis}'. Use x, y, or z.")
        current = getattr(obj.transform.scale, axis)
        setattr(obj.transform.scale, axis,
                check_scale_component(target_id, axis, current * s))
        sc = obj.transform.scale
        return f"'{target_id}' stretched along {axis} by {s}. Scale: ({sc.x:.3f}, {sc.y:.3f}, {sc.z:.3f})."
    changes = []
    for dtype in ('taper', 'twist', 'bend', 'shear'):
        if dtype in kwargs:
            obj.set_param(f'deform_{dtype}', float(kwargs[dtype]))
            changes.append(f"{dtype}={kwargs[dtype]}")
    if 'axis' in kwargs:
        obj.set_param('deform_axis', kwargs['axis']); changes.append(f"axis={kwargs['axis']}")
    if not changes:
        raise ValueError("Specify axis=+scale= for stretch, or taper= / twist= / bend=.")
    return f"'{target_id}' deform stored: {', '.join(changes)}."


def _surface_point(scene, parent, query_world):
    """Return (surface_point, outward_normal) in world space on parent's surface
    closest to query_world (a Vec3 in world space).

    Supports: sphere/icosahedron/octahedron, cube, cylinder.
    Falls back to sphere approximation for unknown primitives.
    """
    import math as _math

    def _vec3_sub(a, b): return Vec3(a.x-b.x, a.y-b.y, a.z-b.z)
    def _vec3_len(v):    return _math.sqrt(v.x*v.x + v.y*v.y + v.z*v.z)
    def _vec3_norm(v):
        l = _vec3_len(v)
        return Vec3(v.x/l, v.y/l, v.z/l) if l > 1e-10 else Vec3(0, 1, 0)
    def _vec3_scale(v, s): return Vec3(v.x*s, v.y*s, v.z*s)
    def _vec3_add(a, b):   return Vec3(a.x+b.x, a.y+b.y, a.z+b.z)
    def _clamp(v, lo, hi): return max(lo, min(hi, v))

    t = parent.type
    world_M   = scene._world_matrix(parent)
    centre    = scene.world_pos(parent)
    p         = parent.params

    if t not in ('sphere', 'cube', 'cylinder', 'cone', 'capsule'):
        # Every other shape (the flat-faced polyhedra, torus, prism, ...) used to be treated as a sphere of its bounding radius,
        # which is its surface only at its corners. Use the real surface instead.
        from .surface import closest_surface_point
        tris = _world_triangles(parent, world_M)
        hit = closest_surface_point(tris, (query_world.x, query_world.y, query_world.z), (centre.x, centre.y, centre.z)) if tris else None
        if hit is not None: return Vec3(*hit[0]), Vec3(*hit[1])

    # Transform query into parent LOCAL space for cube/cylinder maths
    try:
        inv_M  = world_M.inverse()
        q_local = inv_M * query_world
    except Exception:
        q_local = query_world

    if t in ('sphere', 'icosahedron', 'octahedron', 'tetrahedron', 'dodecahedron'):
        r = scene.world_radius(parent)
        d = _vec3_sub(query_world, centre)
        n = _vec3_norm(d)
        sp = _vec3_add(centre, _vec3_scale(n, r))
        return sp, n

    elif t == 'cube':
        hx = float(p.get('width',  p.get('radius', 1.0))) * 0.5
        hy = float(p.get('height', p.get('radius', 1.0))) * 0.5
        hz = float(p.get('depth',  p.get('radius', 1.0))) * 0.5
        # Scale by object scale
        sx = parent.transform.scale.x
        sy = parent.transform.scale.y
        sz = parent.transform.scale.z
        hx *= sx; hy *= sy; hz *= sz
        # Closest point on box surface in local space
        cx = _clamp(q_local.x, -hx, hx)
        cy = _clamp(q_local.y, -hy, hy)
        cz = _clamp(q_local.z, -hz, hz)
        # Find which face is closest by checking penetration depths
        dx = hx - abs(q_local.x)
        dy = hy - abs(q_local.y)
        dz = hz - abs(q_local.z)
        if dx <= dy and dx <= dz:
            nx = 1.0 if q_local.x >= 0 else -1.0
            sp_local = Vec3(nx * hx, cy, cz)
            n_local  = Vec3(nx, 0, 0)
        elif dy <= dx and dy <= dz:
            ny = 1.0 if q_local.y >= 0 else -1.0
            sp_local = Vec3(cx, ny * hy, cz)
            n_local  = Vec3(0, ny, 0)
        else:
            nz = 1.0 if q_local.z >= 0 else -1.0
            sp_local = Vec3(cx, cy, nz * hz)
            n_local  = Vec3(0, 0, nz)
        # Transform back to world space
        sp = world_M * sp_local
        # Normal: rotate only (no translation/scale) -- use 3x3 of world_M
        # Approximate: apply world_M to (centre + normal) and subtract centre
        n_world_pt = world_M * Vec3(n_local.x, n_local.y, n_local.z)
        n_world = _vec3_sub(n_world_pt, centre)
        return sp, _vec3_norm(n_world)

    elif t == 'cylinder':
        r  = float(p.get('radius', 1.0)) * max(parent.transform.scale.x,
                                                parent.transform.scale.z)
        h  = float(p.get('height', 2.0)) * parent.transform.scale.y
        half_h = h * 0.5
        # In local space, cylinder axis = Y, caps at y=+/-half_h
        qy = q_local.y
        qr = _math.sqrt(q_local.x**2 + q_local.z**2)
        # Determine closest region: barrel vs top cap vs bottom cap
        on_barrel = abs(qy) <= half_h
        dist_barrel = abs(qr - r) if on_barrel else float('inf')
        dist_top    = abs(qy - half_h)  if qr <= r else float('inf')
        dist_bot    = abs(qy + half_h)  if qr <= r else float('inf')
        min_dist    = min(dist_barrel, dist_top, dist_bot)
        if min_dist == dist_barrel or (not on_barrel and qr > r):
            # Barrel: project to cylinder side
            angle_r = _vec3_norm(Vec3(q_local.x, 0, q_local.z))
            sp_local = Vec3(angle_r.x * r, _clamp(qy, -half_h, half_h), angle_r.z * r)
            n_local  = angle_r
        elif min_dist == dist_top:
            sp_local = Vec3(q_local.x, half_h, q_local.z)
            n_local  = Vec3(0, 1, 0)
        else:
            sp_local = Vec3(q_local.x, -half_h, q_local.z)
            n_local  = Vec3(0, -1, 0)
        sp = world_M * sp_local
        n_world_pt = world_M * Vec3(n_local.x, n_local.y, n_local.z)
        n_world = _vec3_sub(n_world_pt, centre)
        return sp, _vec3_norm(n_world)

    elif t == 'cone':
        # Approximate cone as cylinder with base_radius for surface queries
        rb   = float(p.get('base_radius', 1.0)) * max(parent.transform.scale.x,
                                                       parent.transform.scale.z)
        h    = float(p.get('height', 2.0)) * parent.transform.scale.y
        half_h = h * 0.5
        qy = q_local.y
        qr = _math.sqrt(q_local.x**2 + q_local.z**2)
        # Interpolate radius at query height
        rt  = float(p.get('top_radius', 0.0)) * max(parent.transform.scale.x,
                                                     parent.transform.scale.z)
        t_frac = (qy + half_h) / h if h > 0 else 0.5
        r_at_y = rb + (rt - rb) * _clamp(t_frac, 0, 1)
        angle_r = _vec3_norm(Vec3(q_local.x, 0, q_local.z))
        sp_local = Vec3(angle_r.x * r_at_y, _clamp(qy, -half_h, half_h), angle_r.z * r_at_y)
        n_local  = angle_r
        sp = world_M * sp_local
        n_world_pt = world_M * Vec3(n_local.x, n_local.y, n_local.z)
        return sp, _vec3_norm(_vec3_sub(n_world_pt, centre))

    elif t == 'capsule':
        # Capsule: hemisphere surface at ends, cylinder barrel in middle
        r    = float(p.get('radius', 1.0)) * max(parent.transform.scale.x,
                                                  parent.transform.scale.z)
        h    = float(p.get('height', 2.0)) * parent.transform.scale.y
        half_h = h * 0.5
        qy = q_local.y
        if qy > half_h:
            # Top hemisphere
            cap_centre = Vec3(0, half_h, 0)
            d = _vec3_sub(q_local, cap_centre)
            n_local = _vec3_norm(d)
            sp_local = _vec3_add(cap_centre, _vec3_scale(n_local, r))
        elif qy < -half_h:
            # Bottom hemisphere
            cap_centre = Vec3(0, -half_h, 0)
            d = _vec3_sub(q_local, cap_centre)
            n_local = _vec3_norm(d)
            sp_local = _vec3_add(cap_centre, _vec3_scale(n_local, r))
        else:
            # Barrel
            angle_r = _vec3_norm(Vec3(q_local.x, 0, q_local.z))
            sp_local = Vec3(angle_r.x * r, qy, angle_r.z * r)
            n_local  = angle_r
        sp = world_M * sp_local
        n_world_pt = world_M * Vec3(n_local.x, n_local.y, n_local.z)
        return sp, _vec3_norm(_vec3_sub(n_world_pt, centre))

    else:
        # Fallback: treat as sphere
        r = scene.world_radius(parent)
        d = _vec3_sub(query_world, centre)
        n = _vec3_norm(d)
        return _vec3_add(centre, _vec3_scale(n, r)), n


def op_attach(scene, kwargs):
    """
    attach child=<id> to=<parent_id> [at=x,y,z] [world_at=x,y,z] [surface=true] [normal=x,y,z]

    Makes <child> a child of <parent>.
    at=          - position in parent local space.
    world_at=    - position in world space; DM converts to local.
    surface=true - auto-place child flush on parent surface, outward along normal.
                   The child is turned so its own up axis (+Y; a prism's length)
                   points along that normal, so a prism stands out like a hair.
                   Uses child's current world position to find closest surface point.
    """
    child_id  = require(kwargs, 'child')
    parent_id = require(kwargs, 'to')
    child     = resolve_target(scene, child_id)
    parent    = resolve_target(scene, parent_id)
    if child_id == parent_id:
        raise ValueError("Cannot attach an object to itself.")
    chain = scene._parent_chain(parent_id)
    if any(o.id == child_id for o in chain):
        raise ValueError(
            f"Cannot attach '{child_id}' to '{parent_id}': cycle detected. "
            f"'{parent_id}' is already a descendant of '{child_id}'.")
    child_world = scene.world_pos(child)          # where the child IS, read while it is still in the scene (it is lifted out next)
    current_parent = scene.find_parent(child_id)
    if current_parent:  current_parent.children.remove(child)
    elif child in scene.objects: scene.objects.remove(child)

    surface_mode = str(kwargs.get('surface', 'false')).lower() in ('true', '1', 'yes')

    if surface_mode:
        sp, normal = _surface_point(scene, parent, child_world)
        try:
            local_pos = scene._world_matrix(parent).inverse() * sp
        except Exception:
            local_pos = sp
        child.attach_point  = local_pos
        child.transform.translate = local_pos
        child.attach_normal = normal
    elif 'world_at' in kwargs:
        world_target = Vec3.parse(kwargs['world_at'])
        try:
            local_pos = scene._world_matrix(parent).inverse() * world_target
        except Exception:
            local_pos = world_target
        child.attach_point  = local_pos
        child.transform.translate = local_pos
    elif 'at' in kwargs:
        child.attach_point  = Vec3.parse(kwargs['at'])
        child.transform.translate = Vec3.parse(kwargs['at'])

    if 'normal' in kwargs:
        child.attach_normal = Vec3.parse(kwargs['normal'])

    if child.attach_normal is not None:        # turn the child so its own up axis follows the normal (a world direction)
        child.transform.rotate = Transform.norm_rot(euler_y_to(_local_direction(scene, parent, child.attach_normal)))

    parent.children.append(child)
    wp = scene.world_pos(child)
    lp = child.transform.translate
    extra = f" Placed on {parent_id} surface." if surface_mode else ""
    return (f"'{child_id}' attached to '{parent_id}'.{extra} "
            f"Local: ({lp.x:.2f}, {lp.y:.2f}, {lp.z:.2f}). "
            f"World: ({wp.x:.2f}, {wp.y:.2f}, {wp.z:.2f}).")


def op_detach(scene, kwargs):
    """
    detach target=<id>

    Detaches from parent, becomes top-level. World position is preserved.
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    parent    = scene.find_parent(target_id)
    if parent is None:
        return f"'{target_id}' is already top-level."
    world_p = scene.world_pos(obj)
    parent.children.remove(obj)
    obj.transform.translate = world_p
    obj.attach_point = obj.attach_normal = None
    scene.objects.append(obj)
    return (f"'{target_id}' detached from '{parent.id}'. "
            f"World position preserved: ({world_p.x:.2f}, {world_p.y:.2f}, {world_p.z:.2f}).")


def op_delete(scene, kwargs):
    """
    delete target=<id> [children=keep|delete]

    Removes object. Default: deletes children too.
    children=keep re-homes children to same level as deleted object.
    """
    target_id     = require(kwargs, 'target')
    obj           = resolve_target(scene, target_id)
    keep_children = opt(kwargs, 'children', 'delete').lower() == 'keep'
    parent        = scene.find_parent(target_id)
    container     = parent.children if parent else scene.objects
    if keep_children and obj.children:
        idx = container.index(obj)
        for child in obj.children:
            child.attach_point = None
            container.insert(idx, child); idx += 1
    container.remove(obj)
    msg = f"Deleted '{target_id}'."
    if keep_children and obj.children:
        msg += f" {len(obj.children)} children promoted."
    return msg


def op_measure(scene, kwargs):
    """
    measure from=<id> to=<id>

    Says how far apart two shapes really are. Distance is between their centres. Then the SURFACES: overlapping (their solids share
    space) with how deep along the line between the centres, or the exact nearest distance between the two surfaces when they do not
    touch, or touching. A shape with no surface (a group, a hinge) is measured by its bounding sphere and the answer says so.
    Feeds directly into 'DON'T GUESS, MEASURE'.
    """
    from .collision import meshes_overlap
    from .surface import nearest_approach, reach_along
    import math as _math
    from_id = require(kwargs, 'from')
    to_id   = require(kwargs, 'to')
    a = resolve_target(scene, from_id)
    b = resolve_target(scene, to_id)
    pa = scene.world_pos(a); pb = scene.world_pos(b)
    dx = pb.x-pa.x; dy = pb.y-pa.y; dz = pb.z-pa.z
    dist = _math.sqrt(dx*dx + dy*dy + dz*dz)
    ta, tb = _world_triangles(a, scene.world_matrix_of(a.id)), _world_triangles(b, scene.world_matrix_of(b.id))
    head = f"Distance '{from_id}' to '{to_id}': {dist:.4f} units between the centres. "
    if not ta or not tb:                                   # nothing to measure a surface on: the bounding spheres, labelled as such
        ra, rb = scene.world_radius(a), scene.world_radius(b); gap = dist - ra - rb
        who = ' or '.join(repr(i) for i, t in ((from_id, ta), (to_id, tb)) if not t)
        word = (f"a gap of {gap:.3f} units (not touching)" if gap > 0 else f"overlapping by {abs(gap):.3f} units" if gap < 0
                else "exactly touching")
        return head + f"{who} has no surface to measure, so by bounding spheres ({ra:.3f} + {rb:.3f}) they are {word}."
    if meshes_overlap(ta, tb):
        along = ""
        if dist > 1e-9:
            n = (dx / dist, dy / dist, dz / dist)
            ra, rb = reach_along(ta, (pa.x, pa.y, pa.z), n), reach_along(tb, (pb.x, pb.y, pb.z), (-n[0], -n[1], -n[2]))
            if ra is not None and rb is not None and ra + rb - dist > 0:
                along = f" Along the line between the centres they overlap by {ra + rb - dist:.3f} units."
        return head + f"Surfaces: overlapping (the solids share space).{along}"
    gap = nearest_approach(ta, tb)
    if gap <= 1e-6 * max(1.0, dist):
        return head + "Surfaces: touching."
    return head + f"Surfaces: {gap:.3f} units apart at the nearest point (not touching)."


def op_comment(scene, kwargs):
    """
    comment text=<string>

    Adds a human-readable section marker to history. No geometry is changed.
    Useful for annotating long build scripts: 'comment text=starting the head'.
    """
    text = kwargs.get('text', kwargs.get('msg', kwargs.get('note', '')))
    if not text:
        raise ValueError("Specify text=<string>.")
    return f"# {text}"


def _set_scene_note(scene, field, kwargs):
    """The one rule for title and description: say the words with text="..."; empty words clear it."""
    if 'text' not in kwargs: raise ValueError(f'{field}: say the words with text="...". text="" clears it.')
    setattr(scene, field, kwargs['text'])
    value = getattr(scene, field)
    return f"{field.capitalize()} set: {value}" if value else f"{field.capitalize()} cleared."


def op_title(scene, kwargs):
    """
    title text=<words>

    Give the scene a title, kept inside the scene file itself (not just in its filename). One line: line breaks become spaces.
    It is the first thing --feedback and --list say, and it goes into SVG, glTF, X3D, OBJ and POV-Ray exports. text="" clears it.
    A scene without one is unchanged.
    """
    return _set_scene_note(scene, 'title', kwargs)


def op_description(scene, kwargs):
    """
    description text=<words>

    Give the scene a description, kept inside the scene file itself, separate from its title. One paragraph: line breaks become
    spaces. --feedback and --list say it right after the title, and SVG, glTF, X3D, OBJ and POV-Ray exports carry it.
    text="" clears it. A scene without one is unchanged.
    """
    return _set_scene_note(scene, 'description', kwargs)


def op_rename(scene, kwargs):
    """rename target=<id> id=<new_id>"""
    target_id = require(kwargs, 'target')
    new_id    = require(kwargs, 'id')
    obj = resolve_target(scene, target_id)
    if scene.find_object(new_id):
        raise ValueError(f"ID '{new_id}' is already in use.")
    old_id = obj.id; obj.id = new_id
    return f"'{old_id}' renamed to '{new_id}'."


def op_tag(scene, kwargs):
    """
    tag target=<id> add=tag1,tag2
    tag target=<id> remove=tag1,tag2
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    if 'add' in kwargs:
        for t in [x.strip() for x in kwargs['add'].split(',') if x.strip()]:
            if t not in obj.tags: obj.tags.append(t)
        return f"'{target_id}' tags: {', '.join(obj.tags) or '(none)'}."
    elif 'remove' in kwargs:
        rm = {t.strip() for t in kwargs['remove'].split(',')}
        obj.tags = [t for t in obj.tags if t not in rm]
        return f"'{target_id}' tags: {', '.join(obj.tags) or '(none)'}."
    raise ValueError("Specify add=tag1,tag2 or remove=tag1,tag2.")


def op_param(scene, kwargs):
    """
    param target=<id> key=value [key=value ...]

    Set primitive-specific parameters directly (radius, subdivisions, etc).
    """
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    changes   = [(k, v) for k, v in kwargs.items() if k != 'target']
    if not changes:
        raise ValueError("No parameters given. Example: param target=head subdivisions=4")
    known = sorted(set(PARAM_DEFAULTS.get(obj.type, {})) | set(obj.params))
    unknown = [k for k, _ in changes if k not in known]
    if unknown:                       # a typo like rdius=3 used to be stored on the object as a junk parameter
        raise ValueError(f"'{target_id}' is a {obj.type}; it has no parameter {', '.join(repr(k) for k in unknown)}."
                         f" Its parameters: {', '.join(known)}.{did_you_mean(unknown[0], known)}")
    typed = []
    for k, v in changes:                        # numeric parameters are stored as NUMBERS, never as the text typed
        default = PARAM_DEFAULTS.get(obj.type, {}).get(k)
        if isinstance(default, (int, float)) and not isinstance(default, bool):
            try:
                num = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number, got {v!r}.") from None
            v = int(num) if isinstance(default, int) and num.is_integer() else num
        typed.append((k, v))
    for k, v in typed: check_extent(obj.type, k, v)
    for k, v in typed: obj.set_param(k, v)
    return f"'{target_id}' params: {', '.join(f'{k}={v}' for k, v in typed)}."


def op_viewpoint(scene, kwargs):
    """Set viewpoint directly. For most adjustments use turn/tilt/zoom/move instead.

    viewpoint [yaw=N] [pitch=N] [zoom=N] [roll=N] [focus=x,y,z]
              (az= and el= still accepted as aliases)

    Common starting points (use turn/tilt to adjust from here):
      Scene facing away (back toward you): yaw=0   pitch=0
      Scene facing you:                    yaw=180 pitch=0
      Default for a new scene:             yaw=180 pitch=25
      Classic 3/4 view:                    yaw=330 pitch=25
      Looking straight down:               yaw=0   pitch=89

    Note: there is no "Front view" or "Camera". You hold the clay.
    Turn/tilt the sphere until it feels right, then check --feedback.
    """
    name = opt(kwargs, 'name', 'default')
    vp   = next((v for v in scene.viewpoints if v.name == name), None)
    if vp is None:
        vp = Viewpoint(name=name); scene.viewpoints.append(vp)
    scene.viewpoints.remove(vp); scene.viewpoints.insert(0, vp)
    changes = []
    # Accept both technical (az/el/scale) and human-friendly names
    _az = next((kwargs[k] for k in ('az','yaw','turn','rotate') if k in kwargs), None)
    _el = next((kwargs[k] for k in ('el','pitch','tilt') if k in kwargs), None)
    _sc = next((kwargs[k] for k in ('scale','zoom','distance') if k in kwargs), None)
    _la = next((kwargs[k] for k in ('look_at','focus','centre','center') if k in kwargs), None)
    if _az is not None: vp.az    = float(_az) % 360;            changes.append(f"yaw={vp.az:.1f}°")
    if _el is not None: vp.el    = float(_el) % 360;            changes.append(f"pitch={vp.el:.1f}°")
    if 'roll'  in kwargs: vp.roll  = float(kwargs['roll']) % 360; changes.append(f"roll={vp.roll:.1f}°")
    if _sc is not None: vp.scale = float(_sc);                   changes.append(f"zoom={vp.scale}")
    if _la is not None: vp.look_at = Vec3.parse(_la);             changes.append(f"focus {vp.look_at}")
    return f"Viewpoint '{name}' active. {', '.join(changes) if changes else 'No changes.'}"

def op_turn(scene, kwargs):
    """
    turn left=N              -- spin the scene-sphere left by N degrees
    turn right=N             -- spin the scene-sphere right by N degrees
    turn target=<id> left=N  -- spin an object's local sphere left (rotate around its Y axis)
    turn target=<id> right=N -- spin an object's local sphere right

    Without target: rotates the whole scene in your hands (viewpoint az).
    With target: spins that object on its own vertical axis.
    Relative -- always a delta. Like turning a turntable left or right.
    """
    if 'target' in kwargs:
        obj = resolve_target(scene, kwargs['target'])
        delta = float(kwargs.get('left', 0)) - float(kwargs.get('right', 0))
        obj.transform.rotate.y = (obj.transform.rotate.y + delta) % 360
        return f"Turned '{kwargs['target']}' {'left' if delta>0 else 'right'} {abs(delta):.1f}°. Local Y now {obj.transform.rotate.y:.1f}°."
    vp = scene.active_viewpoint()
    if 'left'  in kwargs: vp.az = (vp.az + float(kwargs['left']))  % 360
    if 'right' in kwargs: vp.az = (vp.az - float(kwargs['right'])) % 360
    return f"Turned sphere. az now {vp.az:.1f}°."


def op_tilt(scene, kwargs):
    """
    tilt toward=N              -- tip the scene-sphere top toward you
    tilt away=N                -- tip the scene-sphere top away from you
    tilt target=<id> toward=N  -- tip an object's local sphere toward you (rotate around its X axis)
    tilt target=<id> away=N    -- tip an object's local sphere away

    Without target: tilts the whole scene in your hands (viewpoint el).
    With target: tips that object on its own left-right axis.
    Relative -- always a delta. Clamped to -89..89 for scene sphere.
    """
    if 'target' in kwargs:
        obj = resolve_target(scene, kwargs['target'])
        delta = float(kwargs.get('toward', kwargs.get('forward', kwargs.get('down', 0)))) - \
                float(kwargs.get('away',   kwargs.get('back',    kwargs.get('up',   0))))
        obj.transform.rotate.x = (obj.transform.rotate.x + delta) % 360
        return f"Tilted '{kwargs['target']}' {'toward' if delta>0 else 'away'} {abs(delta):.1f}°. Local X now {obj.transform.rotate.x:.1f}°."
    vp = scene.active_viewpoint()
    _toward = float(kwargs.get('toward', kwargs.get('forward', kwargs.get('down', 0))))
    _away   = float(kwargs.get('away',   kwargs.get('back',    kwargs.get('up',   0))))
    if _toward: vp.el = max(-89, min(89, vp.el + _toward))
    if _away:   vp.el = max(-89, min(89, vp.el - _away))
    return f"Tilted sphere. el now {vp.el:.1f}°."


ZOOM_STEP = 2.0          # what a bare "zoom in" or "zoom out" does: double or halve


def _zoom_number(text, what):
    try: return float(text)
    except (TypeError, ValueError): raise ValueError(f"zoom: {what} '{text}' is not a number. Try: zoom in, zoom out, zoom 7, zoom -7.")


def _zoom_request(kwargs):
    """What a zoom command asks for, as ('in' or 'out', N). The ONE place every spelling is understood:
    in=3, out=3, 'in 3', 'out 3', 'in', 'out', 7, +7 (in) and -7 (out)."""
    if 'in' in kwargs or 'out' in kwargs:
        way = 'in' if 'in' in kwargs else 'out'
        return way, _zoom_number(kwargs[way], f"{way}=")
    word = kwargs.get('_0')
    if word is None: raise ValueError("zoom: say how. Try: zoom in, zoom out, zoom 7, zoom -7.")
    if word.lower() in ('in', 'out'):
        amount = kwargs.get('_1')
        return word.lower(), ZOOM_STEP if amount is None else _zoom_number(amount, "amount")
    n = _zoom_number(word, "amount")
    return ('in', n) if n >= 0 else ('out', -n)


def history_text(op_str):
    """The text recorded in a scene's history for an operation. Almost always what was typed. The plain-word zoom spellings
    (zoom in 3, zoom -2, zoom 4) are recorded as the keyword form (zoom in=3, zoom out=2, zoom in=4) that every version of
    DM can replay: an older DM replaying the plain words ignored them without a word."""
    verb, kwargs = parse_op(op_str)
    if verb == 'zoom' and '_0' in kwargs:
        way, n = _zoom_request(kwargs)
        return f"zoom {way}={n:g}"
    return op_str


def op_zoom(scene, kwargs):
    """
    zoom in=N   -- bring the scene closer (scale multiplied by N, or +N if small)
    zoom out=N  -- move the scene further away (scale divided by N, or -N if small)

    The same, with no equals sign and no quotes. N is 2 when left out:
        zoom in 3        zoom out 3
        zoom in          zoom out
        zoom 7 (or +7)   zoom -7

    Changes how much of the scene fills your felt space.
    Like bringing clay closer to your hands or moving it further away.
    Relative -- multiplicative delta. zoom in=2 doubles the apparent size.
    """
    vp = scene.active_viewpoint()
    way, n = _zoom_request(kwargs)
    if n <= 0: return "zoom: N must be positive."
    vp.scale = vp.scale * n if way == 'in' else vp.scale / n
    return f"Zoomed sphere. scale now {round(vp.scale, 4)}."


def op_nudge(scene, kwargs):
    """
    Pan the scene centre or move an object -- alias for 'move' with no target.

    nudge left/right/up/down/toward/away=N       -- pan the scene centre
    nudge target=<id> left/right/up/down/away=N  -- move object
        -- move an object in your felt space
           directions are relative to current scene-sphere orientation (viewpoint az/el)
           so 'nudge left' always moves left in YOUR space regardless of how the scene is rotated

    Relative -- always a delta. Units match scene units.
    """
    vp = scene.active_viewpoint()
    dx, dy, dz = _view_delta(vp, kwargs)

    if 'target' in kwargs:
        # Move object in felt space
        obj = resolve_target(scene, kwargs['target'])
        # Convert world-space delta to object's local space
        parent = scene.find_parent(kwargs['target'])
        if parent:
            # This branch used to call scene._felt_desc, a method that does not exist. The AttributeError was
            # swallowed, so EVERY child object silently fell through to the top-level branch below and was moved
            # in its parent's local space instead of the felt (world) space. Errors here must be loud.
            parent_M = scene._world_matrix(parent)
            wp = scene.world_pos(obj)                       # apply the delta in world space,
            new_wp = Vec3(wp.x+dx, wp.y+dy, wp.z+dz)
            obj.transform.translate = parent_M.inverse() * new_wp     # then express it in the parent's local space
            now = scene.world_pos(obj)
            return f"Nudged '{kwargs['target']}'. New position: ({now.x:.2f}, {now.y:.2f}, {now.z:.2f})."
        # Top-level object -- world = local
        t = obj.transform.translate
        obj.transform.translate = Vec3(t.x+dx, t.y+dy, t.z+dz)
        return f"Nudged '{kwargs['target']}'. New position: ({obj.transform.translate.x:.2f}, {obj.transform.translate.y:.2f}, {obj.transform.translate.z:.2f})."
    else:
        la = vp.look_at if vp.look_at else Vec3(0, 0, 0)
        vp.look_at = Vec3(la.x+dx, la.y+dy, la.z+dz)
        return f"Nudged centre to ({vp.look_at.x:.2f}, {vp.look_at.y:.2f}, {vp.look_at.z:.2f})."

def _roll_delta(kwargs):
    """Net roll in degrees. right and clockwise add; left and anticlockwise subtract (+ve is clockwise)."""
    g = lambda k: float(kwargs.get(k, 0))
    return g('right') + g('clockwise') - g('left') - g('anticlockwise')


def op_roll(scene, kwargs):
    """
    roll left=N              -- lean the scene-sphere left (roll the whole scene)
    roll right=N             -- lean the scene-sphere right
    roll target=<id> left=N  -- lean an object left on its own front-back axis (local Z)
    roll target=<id> right=N -- lean an object right
    roll anticlockwise=N     -- same as left=N
    roll clockwise=N         -- same as right=N

    Without target: rolls the whole scene (currently not stored in viewpoint -- future feature).
    With target: rotates the object around its local Z axis (lean left/right).
    Relative -- always a delta.
    """
    delta = _roll_delta(kwargs)
    if 'target' in kwargs:
        obj = resolve_target(scene, kwargs['target'])
        obj.transform.rotate.z = (obj.transform.rotate.z + delta) % 360
        return f"Rolled '{kwargs['target']}' {'right' if delta>0 else 'left'} {abs(delta):.1f}°. Local Z now {obj.transform.rotate.z:.1f}°."
    vp = scene.active_viewpoint()
    vp.roll = (vp.roll + delta) % 360
    return f"Rolled sphere {'right' if delta>0 else 'left'} {abs(delta):.1f}°. Roll now {vp.roll:.1f}°."




def op_group(scene, kwargs):
    """
    group id=<group_id> members=id1,id2,id3

    Creates a null container and attaches named objects to it.
    Move or scale the group to affect all members together.
    """
    group_id = require(kwargs, 'id')
    members  = [m.strip() for m in require(kwargs, 'members').split(',')]
    for mid in members: resolve_target(scene, mid)   # validate all exist first
    group = SceneObject(scene.unique_id(group_id), 'null')
    group.tags.append('group')
    scene.objects.append(group)
    moved = []
    for mid in members:
        obj    = scene.find_object(mid)
        parent = scene.find_parent(mid)
        (parent.children if parent else scene.objects).remove(obj)
        group.children.append(obj)
        moved.append(mid)
    return (f"Group '{group.id}' created containing: {', '.join(moved)}. "
            f"Move or scale '{group.id}' to affect all members.")


def op_snap(scene, kwargs):
    """
    snap target=<id> to=<other_id> [gap=n]

    Moves 'target' so its surface just touches the surface of 'other'.
    Does NOT reparent -- target stays in its current hierarchy.
    gap= adds extra clearance (default 0). Negative gap = slight overlap.

    This is the plasticine press gesture: bring two pieces together until
    they just touch, without merging or overlapping.

    'Touch' is at the REAL surfaces: the nearest point on 'other' (a face of a cube or octahedron, not its bounding sphere), and
    how far 'target' reaches back toward it (half a cube's side when a face leads, the radius of a ball).
    """
    target_id = require(kwargs, 'target')
    other_id  = require(kwargs, 'to')
    gap       = float(kwargs.get('gap', 0.0))

    target = resolve_target(scene, target_id)
    other  = resolve_target(scene, other_id)

    target_world = scene.world_pos(target)

    # Find closest point on other's surface from target's centre
    sp, normal = _surface_point(scene, other, target_world)

    # Place target centre at: surface_point + normal * (how far target reaches back toward that surface + gap). The reach is
    # measured on target's real shape (half a cube's side when a face leads, the radius of a ball), not its bounding sphere,
    # which left a cube floating off the surface.
    from .surface import extent_toward
    target_tris = _world_triangles(target, scene.world_matrix_of(target.id))
    reach = extent_toward(target_tris, (target_world.x, target_world.y, target_world.z), (-normal.x, -normal.y, -normal.z)) if target_tris else None
    guess = "" if reach is not None else f" Note: '{target_id}' has no surface to measure, so its bounding sphere was used."
    if reach is None: reach = scene.world_radius(target)
    new_world = dm_Vec3_add(sp, dm_Vec3_scale(normal, reach + gap))

    # Convert new world position to target's parent local space
    parent = scene.find_parent(target_id)
    if parent:
        try:
            local_pos = scene._world_matrix(parent).inverse() * new_world
        except Exception:
            local_pos = new_world
    else:
        local_pos = new_world

    target.transform.translate = local_pos
    wp = scene.world_pos(target)
    return (f"'{target_id}' snapped to surface of '{other_id}'. "
            f"Gap: {gap}. "
            f"World: ({wp.x:.3f}, {wp.y:.3f}, {wp.z:.3f}).{guess}")


def _vec3_op(a, b, op):
    """Helper for Vec3 arithmetic without importing math."""
    if op == '+': return Vec3(a.x+b.x, a.y+b.y, a.z+b.z)
    if op == '-': return Vec3(a.x-b.x, a.y-b.y, a.z-b.z)

def dm_Vec3_add(a, b):   return Vec3(a.x+b.x, a.y+b.y, a.z+b.z)
def dm_Vec3_scale(v, s): return Vec3(v.x*s, v.y*s, v.z*s)


def op_align(scene, kwargs):
    """target=<id> axis=x|y|z mirror_of=<source_id>

    Adjusts target's position and rotation so it is the mirror image of
    source in world space across the specified axis plane.

    Unlike 'mirror', which creates a new object, 'align' moves an existing
    object. Useful for correcting an object after manual adjustment.

    Example:
      align target=ear_right axis=x mirror_of=ear_left
    """
    target_id = require(kwargs, 'target')
    source_id = require(kwargs, 'mirror_of')
    axis      = require(kwargs, 'axis').lower()
    if axis not in ('x', 'y', 'z'):
        raise ValueError(f"axis must be x, y, or z. Got: '{axis}'")

    target = resolve_target(scene, target_id)
    source = resolve_target(scene, source_id)

    # Get source world position and negate the mirror axis
    src_wp = scene.world_pos(source)
    if axis == 'x':   new_wp = Vec3(-src_wp.x,  src_wp.y,  src_wp.z)
    elif axis == 'y': new_wp = Vec3( src_wp.x, -src_wp.y,  src_wp.z)
    else:             new_wp = Vec3( src_wp.x,  src_wp.y, -src_wp.z)

    # Convert new world position to target's parent local space
    parent = scene.find_parent(target_id)
    if parent:
        try:
            local_pos = scene._world_matrix(parent).inverse() * new_wp
        except Exception:
            local_pos = new_wp
    else:
        local_pos = new_wp
    target.transform.translate = local_pos

    # Mirror rotation: negate the two non-mirror axes (same as op_mirror)
    src_r = source.transform.rotate
    if axis == 'x':
        target.transform.rotate = Transform.norm_rot(Vec3( src_r.x, -src_r.y, -src_r.z))
    elif axis == 'y':
        target.transform.rotate = Transform.norm_rot(Vec3(-src_r.x,  src_r.y, -src_r.z))
    else:
        target.transform.rotate = Transform.norm_rot(Vec3(-src_r.x, -src_r.y,  src_r.z))

    wp = scene.world_pos(target)
    return (f"'{target_id}' aligned as mirror of '{source_id}' across {axis}-axis. "
            f"World: ({wp.x:.3f}, {wp.y:.3f}, {wp.z:.3f}).")


def op_mirror(scene, kwargs):
    """
    mirror target=<id> axis=x|y|z [as=<new_id>]

    Mirrors an object and all its children across the specified axis.
    Creates a new object with negated position on that axis.
    Rotations on the other two axes are also negated (correct chirality).

    Example:
      mirror target=ear_left axis=x as=ear_right
    """
    target_id   = require(kwargs, 'target')
    axis        = require(kwargs, 'axis').lower()
    obj         = resolve_target(scene, target_id)
    if axis not in ('x', 'y', 'z'):
        raise ValueError(f"axis must be x, y, or z. Got: '{axis}'")
    new_id_base = opt(kwargs, 'as', f"{target_id}_mirror")
    new_id      = scene.unique_id(new_id_base)

    new_obj = copy.deepcopy(obj)

    def mirror_obj(o):
        t = o.transform.translate
        if axis == 'x':
            t.x = -t.x
            o.transform.rotate.y = -o.transform.rotate.y
            o.transform.rotate.z = -o.transform.rotate.z
        elif axis == 'y':
            t.y = -t.y
            o.transform.rotate.x = -o.transform.rotate.x
            o.transform.rotate.z = -o.transform.rotate.z
        elif axis == 'z':
            t.z = -t.z
            o.transform.rotate.x = -o.transform.rotate.x
            o.transform.rotate.y = -o.transform.rotate.y
        if o.attach_point:
            ap = o.attach_point
            if axis == 'x': ap.x = -ap.x
            elif axis == 'y': ap.y = -ap.y
            elif axis == 'z': ap.z = -ap.z
        for child in o.children: mirror_obj(child)

    mirror_obj(new_obj)

    def rename_tree(o, old_base, new_base):
        if o.id.startswith(old_base):
            o.id = scene.unique_id(o.id.replace(old_base, new_base, 1))
        else:
            o.id = scene.unique_id(o.id + '_m')
        for child in o.children: rename_tree(child, old_base, new_base)

    new_obj.id = new_id
    for child in new_obj.children: rename_tree(child, target_id, new_id)
    _retarget_copied_tags(obj, new_obj)

    parent = scene.find_parent(target_id)
    if parent: parent.children.append(new_obj)
    else: scene.objects.append(new_obj)

    wp = scene.world_pos(new_obj)
    return (f"Mirrored '{target_id}' across {axis}-axis as '{new_id}'. "
            f"World position: ({wp.x:.2f}, {wp.y:.2f}, {wp.z:.2f}).")


def op_pose(scene, kwargs):
    """
    pose name=<pose_name> [root=<id>]      - save current transform state
    pose restore=<pose_name> [root=<id>]   - restore saved transform state

    Saves or restores the transform state (translate, rotate, scale) of an
    entire object subtree. 'root' defaults to all top-level objects if omitted.

    Lets you build one rig and show it in multiple positions without
    destructively editing the file.

    Examples:
      pose name=standing
      pose name=swimming root=body
      pose restore=standing
    """
    import copy as _copy

    def collect_subtree(obj):
        result = [obj]
        for child in obj.children:
            result.extend(collect_subtree(child))
        return result

    if 'restore' in kwargs:
        pname = kwargs['restore']
        if pname not in scene.poses:
            known = ', '.join(sorted(scene.poses.keys())) or 'none'
            raise ValueError(f"No pose named '{pname}'. Known poses: {known}.")
        pdata = scene.poses[pname]
        restored = []
        for oid, (t, r, s) in pdata.items():
            obj = scene.find_object(oid)
            if obj:
                obj.transform.translate = _copy.copy(t)
                obj.transform.rotate    = Transform.norm_rot(_copy.copy(r))
                obj.transform.scale     = _copy.copy(s)
                restored.append(oid)
        return f"Pose '{pname}' restored. {len(restored)} objects updated."

    elif 'name' in kwargs:
        pname = kwargs['name']
        root_id = kwargs.get('root')
        if root_id:
            root_obj = resolve_target(scene, root_id)
            objs = collect_subtree(root_obj)
        else:
            objs = list(scene.all_objects())
        pdata = {}
        for obj in objs:
            pdata[obj.id] = (
                Vec3(obj.transform.translate.x,
                     obj.transform.translate.y,
                     obj.transform.translate.z),
                Vec3(obj.transform.rotate.x,
                     obj.transform.rotate.y,
                     obj.transform.rotate.z),
                Vec3(obj.transform.scale.x,
                     obj.transform.scale.y,
                     obj.transform.scale.z),
            )
        scene.poses[pname] = pdata
        overwrite = ' (overwrote existing)' if pname in scene.poses else ''
        return f"Pose '{pname}' saved.{overwrite} {len(pdata)} objects stored."

    else:
        raise ValueError("Specify name=<pose_name> to save, or restore=<pose_name> to restore.")


def _walk(o):
    yield o
    for child in o.children: yield from _walk(child)


def _retarget_copied_tags(original, copy_root):
    """After a deep copy has been given new ids: a tag that names another shape of the SAME tree (deformed_by=, pressed_into=) must
    name that shape's COPY. Left alone, a copy of a hollowed shape is still cut by the original's cavity and its own cavity cuts the
    original, so both lost their hollow. A tag naming a shape outside the copied tree is left as it was. Used by clone and mirror."""
    _retarget_tags(copy_root, {a.id: b.id for a, b in zip(_walk(original), _walk(copy_root))})


def _retarget_tags(root, id_map):
    """Rewrite deformed_by= and pressed_into= tags through id_map (old id -> new id) over `root` and everything inside it. One rule for
    every operation that copies a shape: clone, mirror, slice."""
    for o in _walk(root):
        kept = []
        for tag in o.tags:
            key, sep, val = tag.partition('=')
            kept.append(f'{key}={id_map[val]}' if sep and key in ('deformed_by', 'pressed_into') and val in id_map else tag)
        o.tags = kept


def op_clone(scene, kwargs):
    """
    clone target=<id> as=<new_id>

    Deep copy of an object and all its children, with a new ID.
    The clone is placed at the same level as the original.
    All parameters, materials, transforms, and children are preserved.

    Example:
      clone target=pupil_left as=pupil_right
      move target=pupil_right to=3.2,2.8,10.9
    """
    target_id   = require(kwargs, 'target')
    new_id_base = require(kwargs, 'as')
    obj         = resolve_target(scene, target_id)

    new_obj    = copy.deepcopy(obj)
    new_obj.id = scene.unique_id(new_id_base)

    def rename_children(o):
        for child in o.children:
            child.id = scene.unique_id(child.id + '_c')
            rename_children(child)

    rename_children(new_obj)
    _retarget_copied_tags(obj, new_obj)

    parent = scene.find_parent(target_id)
    if parent: parent.children.append(new_obj)
    else: scene.objects.append(new_obj)

    return f"Cloned '{target_id}' as '{new_obj.id}'. Move or modify the clone independently."


def op_text(scene, kwargs):
    """Add a text label. Use 'add type=text' -- it is more flexible.

    add type=text id=<id> content=<string> [size=N] [fill=#hex]

    Text renders as a flat billboard label in all export formats.
    Essential for annotating anatomy and screen-reader accessibility.
    """
    return ("Use 'add type=text' instead: add type=text id=<id> content=<string> size=N. ")


def op_pull(scene, kwargs):
    """
    pull target=<id> out=N
    pull target=<id> up=N
    target=<id> up/down/left/right=N   -- draw the feature out that way, as you see the scene
    target=<id> away/towards=N         -- draw it out away from you or towards you
    target=<id> out=N                  -- draw it out, away from whatever it is attached to

    Like pulling clay out into a nose, an ear, a horn or a spout. The feature gets N longer along its own axis
    that lies closest to the way you asked, and the end away from the pull stays exactly where it was. If that
    axis is more than a few degrees from the way you asked, the message says so; rotate the feature first when
    you want a different line. Like move, it refuses to grow into a neighbour unless force=true.
    To press clay IN instead, see dent and press.
    """
    if 'into' in kwargs:
        raise ValueError("pull: 'into=' belongs to the old press-in, which is now 'dent' (dent target=<id> into=<id>). "
                         "Pull now draws a feature out: pull target=<id> out=1.5.")
    target_id = require(kwargs, 'target')
    obj       = resolve_target(scene, target_id)
    force     = opt(kwargs, 'force', 'false').lower() in ('true', '1', 'yes')
    words     = [w for w in _VIEW_WORDS if w in kwargs]
    if 'out' in kwargs and words:
        raise ValueError("pull: give one way to pull, either out= or up/down/left/right/away/towards.")
    box = _obb_from_object(obj, scene.world_matrix_of(target_id))
    if box is None: raise ValueError(f"pull: '{target_id}' has no body to draw out (it is a group or empty).")
    centre, half, axes = box
    if 'out' in kwargs:
        try: amount = float(kwargs['out'])
        except ValueError: raise ValueError(f"pull: out= needs a number, not '{kwargs['out']}'.")
        if amount <= 0: raise ValueError("pull: out= must be more than 0. To make a feature shorter, scale it; to press clay in, use dent.")
        parent = scene.find_parent(target_id)
        if parent is None:
            raise ValueError(f"pull: '{target_id}' is not attached to anything, so there is nothing to pull away from. "
                             "Say which way: up, down, left, right, away or towards.")
        pw  = scene.world_pos(parent)
        way = [centre.x - pw.x, centre.y - pw.y, centre.z - pw.z]
    else:
        dx, dy, dz = _view_delta(scene.active_viewpoint(), kwargs)
        amount, way = math.sqrt(dx*dx + dy*dy + dz*dz), [dx, dy, dz]
        if amount < 1e-12: raise ValueError("pull: say which way and how far, for example: pull target=nose out=1.5 or pull target=ear right=2.")
    reach = math.sqrt(sum(c*c for c in way))
    if reach < 1e-12: raise ValueError(f"pull: '{target_id}' sits exactly at the middle of what it is attached to, so 'out' has no direction. Say which way: up, down, left, right, away or towards.")
    way = [c / reach for c in way]

    def unit(v): l = v.length(); return [v.x / l, v.y / l, v.z / l]
    units = [unit(a) for a in axes]
    dots  = [sum(u[k] * way[k] for k in range(3)) for u in units]
    j     = max(range(3), key=lambda k: abs(dots[k]))
    sign  = 1.0 if dots[j] >= 0 else -1.0
    off   = math.degrees(math.acos(min(1.0, abs(dots[j]))))
    length = 2 * half[j] * axes[j].length()
    if length < 1e-9: raise ValueError(f"pull: '{target_id}' has no length along that line to draw out.")

    def base_of(c, u, ln): return [c.x - sign * u[0] * ln / 2, c.y - sign * u[1] * ln / 2, c.z - sign * u[2] * ln / 2]
    anchor   = base_of(centre, units[j], length)                     # the end away from the pull: it must not move
    already  = set(_find_intersections(scene, target_id))
    saved_s, saved_t = Vec3(*[getattr(obj.transform.scale, a) for a in 'xyz']), Vec3(*[getattr(obj.transform.translate, a) for a in 'xyz'])
    s = [saved_s.x, saved_s.y, saved_s.z]; s[j] *= (length + amount) / length
    check_scale_vec(target_id, *s)
    obj.transform.scale = Vec3(*s)
    centre2, half2, axes2 = _obb_from_object(obj, scene.world_matrix_of(target_id))
    now   = base_of(centre2, unit(axes2[j]), 2 * half2[j] * axes2[j].length())
    shift = Vec3(anchor[0] - now[0], anchor[1] - now[1], anchor[2] - now[2])
    parent = scene.find_parent(target_id)
    if parent:                                                       # a shift in the world is a different shift in the parent's own space
        inv = scene._world_matrix(parent).inverse(); o = inv * Vec3(0, 0, 0); p = inv * shift
        shift = Vec3(p.x - o.x, p.y - o.y, p.z - o.z)
    obj.transform.translate = obj.transform.translate + shift

    collisions = [c for c in _find_intersections(scene, target_id) if c not in already]      # only NEW overlaps
    if collisions and not force:
        obj.transform.scale, obj.transform.translate = saved_s, saved_t
        raise ValueError(_overlap_refusal('Pull', target_id, collisions))
    msg = (f"Pulled '{target_id}' out by {amount:.2f} along its own {'xyz'[j]} axis"
           + (f" ({off:.0f} degrees from the direction you asked, because pulling follows its own axes; rotate it first for a different line)" if off > 5 else "")
           + f". Length {length:.2f} to {length + amount:.2f}; the end away from the pull stays put.")
    if collisions: msg += f" WARNING: intersects {', '.join(collisions)} (forced)."
    return msg


# -- pluck and flock: pull clay out of a surface as strands (hair, fur, grass) ------------------------------------------------------
FLOCK_MAX = 1000        # every item is a real shape; reports and pictures stay quick at this size (400 objects reported in 1.5 s)


def _local_direction(scene, parent, world_dir):
    """A world direction as it reads inside `parent`'s own frame (a turned parent turns it)."""
    try:
        inv = scene._world_matrix(parent).inverse(); o = inv * Vec3(0, 0, 0); p = inv * world_dir
        return Vec3(p.x - o.x, p.y - o.y, p.z - o.z)
    except Exception:
        return world_dir


def _unique_id(scene, base):
    if scene.find_object(base) is None: return base
    n = 2
    while scene.find_object(f"{base}_{n}") is not None: n += 1
    return f"{base}_{n}"


def _reparent(scene, obj, new_parent):
    old = scene.find_parent(obj.id)
    (old.children if old else scene.objects).remove(obj)
    new_parent.children.append(obj)


def _stand_on_surface(scene, parent, child, point, normal, embed=0.1):
    """Stand `child` (already inside `parent`) on the surface at world `point`, its up axis along the world `normal`, its base sunk
    `embed` of its own length into the surface so it is rooted there, not floating."""
    box = _obb_from_object(child, child.transform.matrix())            # the child's own size, its scale included
    half_up = box[1][1] * box[2][1].length() if box else 0.0
    lift = half_up * (1 - 2 * embed); n = Vec3(*normal)
    centre = Vec3(point[0] + n.x * lift, point[1] + n.y * lift, point[2] + n.z * lift)
    child.transform.translate = scene._world_matrix(parent).inverse() * centre
    child.transform.rotate = Transform.norm_rot(euler_y_to(_local_direction(scene, parent, n)))


def _surface_faces(scene, obj, verb):
    from .surface import outward_faces
    faces = outward_faces(_world_triangles(obj, scene.world_matrix_of(obj.id)) or [])      # a group has no mesh at all
    if not faces: raise ValueError(f"{verb}: '{obj.id}' has no surface to work on (it is a group or empty).")
    return faces


def _facing(scene, kwargs, verb):
    """The `from=` word (default up) and the world direction it means as you see the scene."""
    word = kwargs.get('from', 'up')
    if word not in _VIEW_WORDS: raise ValueError(f"{verb}: from= must be one of {', '.join(_VIEW_WORDS)} (as you see the scene), not '{word}'.")
    dx, dy, dz = _view_delta(scene.active_viewpoint(), {word: '1'}); length = math.sqrt(dx * dx + dy * dy + dz * dz)
    return word, (dx / length, dy / length, dz / length)


def _number(kwargs, key, verb, default):
    if key not in kwargs: return default
    try: value = float(kwargs[key])
    except ValueError: raise ValueError(f"{verb}: {key}= needs a number, not '{kwargs[key]}'.")
    if key != 'curl' and value <= 0: raise ValueError(f"{verb}: {key}= must be more than 0.")
    if key == 'curl' and value < 0: raise ValueError(f"{verb}: curl= must be 0 (straight) or more.")
    return value


def _strand(scene, sid, length, radius, curl, fill):
    """Add one hair-like strand: a prism that tapers to a point and curls a little (curl is a fraction of a full circle)."""
    run = lambda verb, **kw: OPERATIONS[verb](scene, {k: str(v) for k, v in kw.items()})
    run('add', type='prism', id=sid, radius=radius, length=length, sides=6, segments=10, fill=fill)
    run('taper', target=sid, profile=f"0:{radius:.5f},0.7:{radius * 0.6:.5f},1:{radius * 0.1:.5f}")
    if curl: run('curve', target=sid, angle=curl)


def _strand_settings(scene, target, kwargs, verb):
    box = _obb_from_object(target, scene.world_matrix_of(target.id))
    size = 2 * max(box[1][i] * box[2][i].length() for i in range(3)) if box else 1.0
    length = _number(kwargs, 'length', verb, 0.25 * size)
    return length, _number(kwargs, 'radius', verb, length * 0.05), _number(kwargs, 'curl', verb, 0.12), kwargs.get('fill', target.material.fill)


def op_pluck(scene, kwargs):
    """
    pluck target=<id> [from=up|down|left|right|away|towards] [length=N] [radius=R] [curl=N] [as=<id>] [fill=#hex]

    Pinch one strand out of a surface, like a hair, a whisker or a blade of grass. It is rooted where the surface faces the way you
    say (as you see the scene; up if you do not say, the middle of a flat face), stands out along the surface, tapers to a point and
    curls a little, and is made of the same clay (its colour) unless you give fill=. Then pull it longer with pull.
    length= defaults to a quarter of the shape's size, radius= to a twentieth of the length, curl= to 0.12 of a full circle (0 is
    straight). The strand is a child of the shape, so it moves with it. To make many, see flock.
    """
    target_id = require(kwargs, 'target'); target = resolve_target(scene, target_id)
    word, direction = _facing(scene, kwargs, 'pluck')
    length, radius, curl, fill = _strand_settings(scene, target, kwargs, 'pluck')
    from .surface import facing_point
    point, normal = facing_point(_surface_faces(scene, target, 'pluck'), direction)
    sid = kwargs.get('as') or _unique_id(scene, f"{target_id}_strand")
    _strand(scene, sid, length, radius, curl, fill)
    strand = scene.find_object(sid); _reparent(scene, strand, target)
    _stand_on_surface(scene, target, strand, point, normal)
    return (f"Plucked '{sid}' out of '{target_id}' where it faces {word}: {length:.2f} long, rooted at "
            f"({point[0]:.2f}, {point[1]:.2f}, {point[2]:.2f}). Pull it longer with: pull target={sid} out=N.")


def op_flock(scene, kwargs):
    """
    flock target=<id> count=N [from=up|down|left|right|away|towards] [spread=DEGREES] [item=<id>] [seed=N] [as=<group id>]
    flock target=<id> count=N [length=N] [radius=R] [curl=N] [fill=#hex]

    Flock a surface, as you flock a model landscape: scatter N small things over it. The default thing is a strand (see pluck),
    so a flock makes hair, fur or grass; or give item=<id> to flock with copies of a shape you made (the original is left alone).
    They land uniformly over the surface, on any shape, standing out along it. Without from= they cover the whole surface; with
    from= only the cap that faces that way: within spread= degrees of it (60 if you do not say; 90 reaches the edge of the side that
    faces it). seed= (default 1)
    makes the same command give the same flock every time, which undo depends on. All of them are made one group,
    <target>_flock unless you say as=, a child of the shape: move, scale or delete the group to do the same to the whole flock.
    """
    target_id = require(kwargs, 'target'); target = resolve_target(scene, target_id)
    try: count = int(float(require(kwargs, 'count')))
    except ValueError: raise ValueError(f"flock: count= needs a whole number, not '{kwargs['count']}'.")
    if not 1 <= count <= FLOCK_MAX: raise ValueError(f"flock: count= must be from 1 to {FLOCK_MAX} (each one is a real shape).")
    if 'spread' in kwargs and 'from' not in kwargs: raise ValueError("flock: spread= needs from= (the way the flock should face).")
    direction, spread = None, 60.0
    if 'from' in kwargs:
        word, direction = _facing(scene, kwargs, 'flock')
        spread = _number(kwargs, 'spread', 'flock', 60.0)
        if spread > 180: raise ValueError("flock: spread= is an angle from 1 to 180 degrees.")
    try: seed = int(float(kwargs.get('seed', 1)))
    except ValueError: raise ValueError(f"flock: seed= needs a whole number, not '{kwargs['seed']}'.")
    item_id = kwargs.get('item')
    if item_id is not None:
        resolve_target(scene, item_id)
        for key in ('length', 'radius', 'curl', 'fill'):
            if key in kwargs: raise ValueError(f"flock: {key}= describes the default strand and does not apply when you flock with item=.")
    else:
        length, radius, curl, fill = _strand_settings(scene, target, kwargs, 'flock')
    from .surface import scatter_points
    import random
    spots = scatter_points(_surface_faces(scene, target, 'flock'), count, random.Random(seed), direction, spread)
    gid = kwargs.get('as') or _unique_id(scene, f"{target_id}_flock")
    OPERATIONS['add'](scene, {'type': 'null', 'id': gid}); group = scene.find_object(gid); _reparent(scene, group, target)
    template = item_id
    if item_id is None:
        template = _unique_id(scene, '_flock_template'); _strand(scene, template, length, radius, curl, fill)
    for i, (point, normal) in enumerate(spots, 1):
        cid = f"{gid}_{i}"
        OPERATIONS['clone'](scene, {'target': template, 'as': cid})
        item = scene.find_object(cid); _reparent(scene, item, group)
        _stand_on_surface(scene, group, item, point, normal)
    if item_id is None:
        tmpl = scene.find_object(template); (scene.find_parent(template).children if scene.find_parent(template) else scene.objects).remove(tmpl)
    where = f"the cap facing {kwargs['from']} (within {spread:g} degrees of it)" if direction else "the whole surface"
    what = f"copies of '{item_id}'" if item_id else "strands"
    return (f"Flocked '{target_id}' with {count} {what} over {where}. Group '{gid}' (seed {seed}): move, scale or delete the group "
            f"to do the same to all of them.")


# -- Dent deformation (clay press gesture) ---------------------------------
def op_dent(scene, kwargs):
    """
    dent target=<id> into=<id> [depth=<n>]

    Presses 'target' into 'into' by 'depth' units past the point of surface contact.
    This is the plasticine press gesture -- two lumps of clay meeting and merging.

    The visual merge (smooth organic blending at the contact zone) is handled
    automatically by the blob{} renderer when objects overlap.

    depth=0  means surfaces just touching (same as snap)
    depth=2  means 2 units of interpenetration (clay pressed together)
    depth<0  means gap (apart instead of together)

    Depth is measured at the real surfaces along the line between the two centres (same rule as press), on any shape.

    The target stays in its current parent hierarchy. Only its translate is adjusted.
    """
    import math as _math

    target_id = require(kwargs, 'target')
    into_id   = require(kwargs, 'into')
    depth     = float(kwargs.get('depth', 1.0))

    target = resolve_target(scene, target_id)
    into   = resolve_target(scene, into_id)

    target_world = scene.world_pos(target)
    into_world   = scene.world_pos(into)

    # Direction from into-centre to target-centre (approach vector)
    dx = target_world.x - into_world.x
    dy = target_world.y - into_world.y
    dz = target_world.z - into_world.z
    dist = _math.sqrt(dx*dx + dy*dy + dz*dz)

    if dist < 1e-6:
        # Objects at same position -- push target along Y
        dx, dy, dz, dist = 0, 1, 0, 1

    nx, ny, nz = dx/dist, dy/dist, dz/dist

    # Place target so its surface is 'depth' units inside 'into': the line from into's centre meets into's real surface
    # `into_reach` out, and target reaches `target_reach` back toward into, so its centre goes at into_reach + target_reach - depth.
    into_reach, target_reach, unmeasured = _pressing_reach(scene, target, into, (nx, ny, nz))
    new_dist = into_reach + target_reach - depth
    new_world = Vec3(
        into_world.x + nx * new_dist,
        into_world.y + ny * new_dist,
        into_world.z + nz * new_dist,
    )

    # Convert to parent local space
    parent = scene.find_parent(target_id)
    if parent:
        try:
            local_pos = scene._world_matrix(parent).inverse() * new_world
        except Exception:
            local_pos = new_world
    else:
        local_pos = new_world

    target.transform.translate = local_pos
    wp = scene.world_pos(target)

    actual_dist = _math.sqrt((wp.x-into_world.x)**2 +
                             (wp.y-into_world.y)**2 +
                             (wp.z-into_world.z)**2)
    actual_penetration = into_reach + target_reach - actual_dist
    guess = (f" Note: no surface to measure on {' or '.join(repr(o) for o in unmeasured)}, so its bounding sphere was used there."
             if unmeasured else "")

    verb = "dented" if depth > 0 else "pulled away from"
    return (f"'{target_id}' {verb} '{into_id}' by {abs(depth):.2f} units. "
            f"Penetration: {actual_penetration:.3f} units. "
            f"Use 'press target={target_id} into={into_id}' to record deformation in the DMS file. "
            f"World: ({wp.x:.3f}, {wp.y:.3f}, {wp.z:.3f}).{guess}")


def _pressing_reach(scene, target, into, n):
    """(into_reach, target_reach, unmeasured ids) for pressing `target` into `into` along the unit vector `n` (from into's centre
    toward target). into_reach is where that line leaves `into`'s real surface; target_reach is how far `target` reaches back
    toward `into`. The bounding sphere is the surface only for a sphere, so on a cube or a cylinder using it left the pressed shape
    floating while the message said it was pressed in. A shape with no surface to measure (a group, a hinge) falls back
    to its bounding sphere, and is named in `unmeasured` so the message can say so. Used by press AND dent: one rule, one place."""
    from .surface import reach_along, extent_toward
    into_pos, target_pos = scene.world_pos(into), scene.world_pos(target)
    into_tris   = _world_triangles(into, scene.world_matrix_of(into.id))
    target_tris = _world_triangles(target, scene.world_matrix_of(target.id))
    into_reach   = reach_along(into_tris, (into_pos.x, into_pos.y, into_pos.z), n) if into_tris else None
    target_reach = extent_toward(target_tris, (target_pos.x, target_pos.y, target_pos.z), (-n[0], -n[1], -n[2])) if target_tris else None
    unmeasured = [o.id for o, reach in ((into, into_reach), (target, target_reach)) if reach is None]
    if into_reach is None: into_reach = scene.world_radius(into)
    if target_reach is None: target_reach = scene.world_radius(target)
    return into_reach, target_reach, unmeasured


def op_press(scene, kwargs):
    """
    press target=<id> into=<id> [depth=<n>] [axis=x|y|z|-x|-y|-z]

    Presses 'target' into 'into', deforming 'into' to accept 'target'.
    This is the core clay operation -- like pressing your thumb into a ball of clay.
    It is DIRECTIONAL: it pushes target to the surface of into along a single
    normal and carves a one-sided socket there. It cannot produce a concentric
    interior cavity (a hollow mug, bowl, vase). For that, use 'hollow' instead.

    What happens:
      - 'target' is moved so it overlaps 'into' by 'depth' units, along the
        line from into's centre to target's centre (or 'axis' if given)
      - 'into' is tagged deformed_by=<target_id> and carve=true (recorded in DMS file)
      - 'target' is tagged pressed_into=<into_id> and pressed_part=true
      - The target-shaped socket is carved out of into's surface in every
        output (POV-Ray, the built-in pictures, STL, OBJ, glTF); target stays
        as its own shape sitting in the socket, so an eye in a head can be
        coloured and printed as its own part

    depth=0   surfaces just touching (records the relationship, no overlap)
    depth=2   2 units of penetration (deeper socket)
    depth=-1  target pulled back 1 unit from surface (gap, but relationship recorded)

    Depth is measured at the REAL surfaces along the pressing line: where that line leaves 'into' (a cube's face, a cylinder's
    rim, not its bounding sphere) and how far 'target' reaches back toward it. So depth=1 is one unit of overlap on any shape.

    axis=     Required when target and into share the same centre (distance
    ~ 0) -- e.g. target placed at=0,0,0 directly on top of into. There is no
    natural direction to press in when centres coincide, so this must be
    stated explicitly rather than silently guessed. Accepts x, y, z, -x, -y, -z.

    To undo: use 'unpress target=<id>'

    Examples:
      press target=eyeball_left into=skull depth=2
      press target=nose_tip into=skull depth=1.5
      press target=socket into=block axis=z depth=3
    """
    import math as _math

    target_id = require(kwargs, 'target')
    into_id   = require(kwargs, 'into')
    depth     = float(kwargs.get('depth', 1.0))
    axis_arg  = kwargs.get('axis')

    target = resolve_target(scene, target_id)
    into   = resolve_target(scene, into_id)

    # Move target to the press position
    target_world = scene.world_pos(target)
    into_world   = scene.world_pos(into)

    dx = target_world.x - into_world.x
    dy = target_world.y - into_world.y
    dz = target_world.z - into_world.z
    dist = _math.sqrt(dx*dx + dy*dy + dz*dz)

    _AXIS_VECTORS = {
        'x': (1, 0, 0), '-x': (-1, 0, 0),
        'y': (0, 1, 0), '-y': (0, -1, 0),
        'z': (0, 0, 1), '-z': (0, 0, -1),
    }

    if axis_arg is not None:
        axis_key = str(axis_arg).lower()
        if axis_key not in _AXIS_VECTORS:
            raise ValueError(
                f"press: axis='{axis_arg}' is not valid. "
                f"Use one of: x, y, z, -x, -y, -z.")
        dx, dy, dz = _AXIS_VECTORS[axis_key]
        dist = 1.0
    elif dist < 1e-6:
        raise ValueError(
            f"press: '{target_id}' and '{into_id}' share the same centre "
            f"(distance ~ 0), so there is no direction to press in. "
            f"Specify axis=x|y|z|-x|-y|-z to choose one explicitly, or move "
            f"'{target_id}' off-centre first. Note: press cannot produce a "
            f"concentric interior cavity (hollow mug/bowl/vase) -- use 'hollow' "
            f"for that instead.")

    nx, ny, nz = dx/dist, dy/dist, dz/dist
    into_reach, target_reach, unmeasured = _pressing_reach(scene, target, into, (nx, ny, nz))
    new_dist = into_reach + target_reach - depth
    new_world = Vec3(
        into_world.x + nx * new_dist,
        into_world.y + ny * new_dist,
        into_world.z + nz * new_dist,
    )

    parent = scene.find_parent(target_id)
    if parent:
        try:
            local_pos = scene._world_matrix(parent).inverse() * new_world
        except Exception:
            local_pos = new_world
    else:
        local_pos = new_world
    target.transform.translate = local_pos

    # Record deformation in DMS tags -- explicit, never implicit

    # If target was previously pressed into something else, remove that deformed_by tag
    for old_tag in [t for t in target.tags if t.startswith('pressed_into=')]:
        old_base_id = old_tag.split('=', 1)[1]
        if old_base_id != into_id:
            old_base = scene.find_object(old_base_id)
            if old_base:
                old_base.tags = [t for t in old_base.tags
                                 if t != f'deformed_by={target_id}']

    deform_tag = f'deformed_by={target_id}'
    press_tag  = f'pressed_into={into_id}'

    if deform_tag not in into.tags:
        into.tags.append(deform_tag)
    if 'carve=true' not in into.tags: into.tags.append('carve=true')       # opt in: the socket is carved in every output
    target.tags = [t for t in target.tags if not t.startswith('pressed_into=') and t != 'pressed_part=true']
    target.tags.append(press_tag)
    target.tags.append('pressed_part=true')                                  # a real part sitting in the socket, not empty space

    wp = scene.world_pos(target)
    actual_penetration = into_reach + target_reach - _math.sqrt(
        (wp.x-into_world.x)**2 + (wp.y-into_world.y)**2 + (wp.z-into_world.z)**2)
    guess = (f" Note: no surface to measure on {' or '.join(repr(o) for o in unmeasured)}, so its bounding sphere was used there."
             if unmeasured else "")

    return (f"'{target_id}' pressed {depth:.2f} units into '{into_id}'. "
            f"Penetration: {actual_penetration:.3f} units. "
            f"Tags set: '{into_id}' deformed_by={target_id} carve=true, '{target_id}' pressed_into={into_id} pressed_part=true. "
            f"The socket is carved in '{into_id}' (POV-Ray picture, built-in pictures, STL, OBJ, glTF) and '{target_id}' stays as its own shape in it." + guess)


def _hollow_open_extent(total, wall, sign):
    """Compute (cavity_length, centre_offset) for a hollow cavity that
    breaches exactly ONE end of a shell, leaving the other genuinely sealed.

    total = target's own full extent along the hollow axis (height/length).
    wall  = shell thickness.
    sign  = 0 for a fully enclosed cavity (open=none), +1 to breach the
            positive end (top/end), -1 to breach the negative end
            (bottom/start).

    The sealed end must sit inset by EXACTLY wall from target's own edge --
    that inset IS the wall thickness the caller asked for. The open end
    overshoots target's own edge by a generous, tessellation-proof margin
    so the breach reads as unambiguously open regardless of segment count.

    Real bug this replaces: the previous code stretched the cavity by a
    FIXED symmetric amount (wall*4 total) and then nudged its CENTRE by
    wall*1.0 toward the requested end. Measured directly (not assumed):
    that left wall*1.5 of unintended overshoot on the end that was
    supposed to stay sealed -- open=top on a mug also breached the
    bottom, just by a smaller margin than the top. Confirmed identically
    on cylinder/capsule/cone/prism -- one shared bug, fixed once here.
    """
    if sign == 0:
        return (total - 2 * wall, 0.0)
    overshoot = wall * 2.0
    half = total / 2.0
    length = total - wall + overshoot
    offset = sign * (wall + overshoot) / 2.0
    return (length, offset)


def _not_closed_reason(scene, obj_id):
    """Why the mesh an object lives in is not a closed solid (it has an open edge), or None when it is. The mesh is the
    object's own, or the one triangle blob of the welded group it belongs to: a member of a weld is open on its own (that is
    what a weld joins) but the group can be closed, so the group is what must be tested. Only open edges count here: a weld
    seam can leave edges shared by more than two triangles, and whether the boolean library copes with that is for the carve
    step to say."""
    from .primitives import _tessellate_scene_raw, _boundary_loops
    for tris, _, label in _tessellate_scene_raw(scene):
        if obj_id == label or ('+' in label and obj_id in label.split('+')):
            return "it has an open edge (for example a prism with an end left open)" if _boundary_loops(tris) else None
    return None


def op_hollow(scene, kwargs):
    """
    hollow target=<id> wall=<n> [cavity_id=<id>] [open=top|bottom|start|end|none]

    Carves a concentric interior cavity out of 'target', producing a shell
    of uniform thickness 'wall' -- for vessels (mug, bowl, cup, vase, box)
    and hollow tubes/pipes (prism).

    Unlike 'press', which is directional (pushes an object to the target's
    surface from a chosen side, carving a one-sided dent), 'hollow' places
    a smaller copy of the SAME shape at the SAME centre as target, sized
    down on every side by 'wall' units. Both centres coincide by design --
    that is the whole point, and is not treated as an error here the way
    it is in 'press'.

    Supported target types: sphere, cube, cylinder, cone, capsule, prism,
    icosahedron, tetrahedron, octahedron, dodecahedron.

    wall=1.5    shell is 1.5 units thick all the way round
    open=top    (cylinder/cone/capsule only) cavity extends past target's
                top face, so the vessel is open there instead of sealed --
                this is what makes a cylinder into a mug rather than a
                solid block with a sealed pocket. open=bottom mirrors this.
    open=start  (prism only) same idea, using prism's own start/end
                vocabulary (matches op_open/op_punt) rather than
                cylinder's top/bottom. open=end mirrors this.
    open=none   (default, all types) produces a fully enclosed cavity.

    For 'prism', the cavity carries over sides/segments/twist/curve/
    merged/radius_z from target unchanged -- the inner wall follows the
    exact same cross-section shape and twist/curve path as the outer
    shell, just at a smaller radius, rather than cutting a plain circular
    hole through a shape that might be twisted, curved, or non-circular.
    Does NOT currently support hollowing a tapered prism (radius_profile
    set) -- wall-thickness-aware profile scaling isn't implemented, and
    hollow will refuse with a clear error rather than silently produce a
    wall of the wrong, non-uniform thickness.

    The cavity object is created automatically (id defaults to
    '<target>_cavity', or set cavity_id= to choose your own) and tagged
    with the same deformed_by=/carve=true mechanism 'press' uses, so
    POV-Ray renders difference{ target cavity } exactly as it does for
    a pressed dent -- only concentric instead of one-sided.

    Examples:
      hollow target=mug_body wall=1.5 open=top
      hollow target=bowl wall=2
      hollow target=vase wall=1 open=top cavity_id=vase_inside
      hollow target=pipe wall=0.3 open=start          # tube, one open end
      hollow target=twisty_tube wall=0.2 open=start   # inner wall follows
                                                        # the same twist/curve

    The cavity is a CHILD of the shape, so it moves, turns and scales with it (and a clone or mirror gets its own). 'wall' is in the
    shape's own units, like its other sizes: a shape scaled 2 with wall=1 has a wall of 2.

    To undo: delete the cavity object and remove target's deformed_by tag,
    or use 'unpress target=<cavity_id>'.
    """
    target_id = require(kwargs, 'target')
    wall      = float(require(kwargs, 'wall'))
    open_end  = opt(kwargs, 'open', 'none').lower()

    if wall <= 0:
        raise ValueError(f"hollow: wall={wall} must be greater than 0.")

    target = resolve_target(scene, target_id)
    t_type = target.type

    _HOLLOWABLE = {
        'sphere', 'cube', 'cylinder', 'cone', 'capsule', 'prism',
        'icosahedron', 'tetrahedron', 'octahedron', 'dodecahedron',
    }
    if t_type not in _HOLLOWABLE:
        raise ValueError(
            f"hollow: target '{target_id}' is type '{t_type}', which is not "
            f"hollowable. Supported: {', '.join(sorted(_HOLLOWABLE))}.")
    problem = _not_closed_reason(scene, target_id)
    if problem:
        raise ValueError(f"hollow: '{target_id}' is not a closed solid: {problem}. A thin open skin has nothing inside to hollow; "
                         "close it first, or weld it into a closed shape.")

    # 'prism' uses its own start/end vocabulary everywhere else in the
    # codebase (op_open, op_punt) rather than cylinder/cone/capsule's
    # top/bottom -- match whichever a given target actually uses instead
    # of picking one and making the other type's calls read wrong.
    _valid_open = ('start', 'end') if t_type == 'prism' else ('top', 'bottom')
    if open_end not in _valid_open + ('none',):
        raise ValueError(
            f"hollow: open='{open_end}' invalid for a '{t_type}'. Use "
            f"{'/'.join(_valid_open)}, or none.")

    cavity_id = opt(kwargs, 'cavity_id', f'{target_id}_cavity')
    cavity_id = scene.unique_id(cavity_id)

    cavity = SceneObject(cavity_id, t_type)
    for k, v in PARAM_DEFAULTS.get(t_type, {}).items():
        cavity.set_param(k, v)

    _profile_correction = (0.0, 0.0)  # only ever non-zero for a bend-profile prism
    _axis_offset = 0.0  # only ever non-zero when open= breaches a single end (see _hollow_open_extent)

    # Shrink every size-governing param by 2*wall (wall comes off each side)
    # or by wall alone for radii (wall comes off the one side that is the
    # surface). Height/extent params get 2*wall since a vessel wall exists
    # top and bottom too, unless open=, in which case that end extends past
    # target's own extent so the cavity breaches the surface -- that breach
    # is what makes it "open" rather than a sealed internal pocket.
    if t_type in ('sphere', 'icosahedron', 'tetrahedron', 'octahedron', 'dodecahedron'):
        r = target.get_param('radius', 1.0) - wall
        if r <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material -- target radius is "
                f"{target.get_param('radius', 1.0)}. Reduce wall.")
        cavity.set_param('radius', r)

    elif t_type == 'cube':
        w = target.get_param('width', 1.0)  - 2 * wall
        h = target.get_param('height', 1.0) - 2 * wall
        d = target.get_param('depth', 1.0)  - 2 * wall
        for name, val in (('width', w), ('height', h), ('depth', d)):
            if val <= 0:
                raise ValueError(
                    f"hollow: wall={wall} leaves no material on the {name} axis "
                    f"(target {name}={target.get_param(name, 1.0)}). Reduce wall.")
        cavity.set_param('width', w)
        cavity.set_param('height', h)
        cavity.set_param('depth', d)

    elif t_type in ('cylinder', 'capsule'):
        r = target.get_param('radius', 1.0) - wall
        h = target.get_param('height', 2.0)
        if r <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material -- target radius is "
                f"{target.get_param('radius', 1.0)}. Reduce wall.")
        _sign = {'none': 0, 'top': 1, 'bottom': -1}[open_end]
        h, _axis_offset = _hollow_open_extent(h, wall, _sign)
        if h <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material top-to-bottom "
                f"(target height={target.get_param('height', 2.0)}). "
                f"Reduce wall, or use open=top/bottom.")
        cavity.set_param('radius', r)
        cavity.set_param('height', h)

    elif t_type == 'cone':
        br = target.get_param('base_radius', 1.0) - wall
        tr = target.get_param('top_radius', 0.0)
        tr = max(0.0, tr - wall) if tr > 0 else tr
        h  = target.get_param('height', 2.0)
        if br <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material at the base "
                f"(target base_radius={target.get_param('base_radius', 1.0)}). "
                f"Reduce wall.")
        _sign = {'none': 0, 'top': 1, 'bottom': -1}[open_end]
        h, _axis_offset = _hollow_open_extent(h, wall, _sign)
        if h <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material top-to-bottom "
                f"(target height={target.get_param('height', 2.0)}). "
                f"Reduce wall, or use open=top/bottom.")
        cavity.set_param('base_radius', br)
        cavity.set_param('top_radius', tr)
        cavity.set_param('height', h)

    elif t_type == 'prism':
        radius_profile = target.get_param('radius_profile', '') or ''
        if radius_profile:
            raise ValueError(
                f"hollow: '{target_id}' has a taper profile set (radius_profile). "
                f"Wall-thickness-aware profile scaling isn't implemented yet -- "
                f"hollowing a tapered prism would need the cavity's radius to "
                f"track the outer wall's varying radius minus 'wall' at every "
                f"point, not just shrink a single flat radius value like the "
                f"untapered case below does. Remove the taper first, or hollow "
                f"before tapering.")
        length = target.get_param('length', 6.0)
        _sign = {'none': 0, 'end': 1, 'start': -1}[open_end]
        length, _axis_offset = _hollow_open_extent(length, wall, _sign)
        if length <= 0:
            raise ValueError(
                f"hollow: wall={wall} leaves no material end-to-end "
                f"(target length={target.get_param('length', 6.0)}). "
                f"Reduce wall, or use open=start/end.")
        cavity.set_param('length', length)

        bend_profile_raw = target.get_param('profile', '') or ''
        if bend_profile_raw:
            # Custom bend profile: inset the ACTUAL polygon by 'wall',
            # not an unrelated scalar radius. Real bug, found and fixed: a bend-profile prism's 'radius' param is
            # always its stale, never-set default (bend doesn't touch
            # it) -- hollowing a folded box's walls this way silently
            # produced a degenerate near-zero-size cavity instead of a
            # genuine thick wall, caught by comparing against a REGULAR
            # prism/cylinder (where hollow correctly generates a
            # visible cavity) and finding the auto-created cavity's own
            # 'profile' param was empty -- never copied across at all.
            segs = _parse_profile(bend_profile_raw)
            is_closed = bool(float(target.get_param('profile_closed', 0.0)))
            if not is_closed:
                raise ValueError(
                    f"hollow: '{target_id}' has an OPEN custom bend profile "
                    f"-- hollowing an open (never-closed) profile isn't "
                    f"supported yet, since there's no enclosed area to inset "
                    f"inward consistently. Close it first with "
                    f"bend ... close=true, or hollow before using an open "
                    f"profile.")
            outer_pts = _build_profile_points(segs)
            # _build_profile_points returns N+1 points for N segments; for a
            # CLOSED profile the final point coincides with the first, so
            # drop it before insetting (same convention tessellate_object
            # already applies for closed custom profiles) -- otherwise the
            # duplicate shows up as a zero-length edge and the inset fails.
            if len(outer_pts) == len(segs) + 1:
                outer_pts = outer_pts[:len(segs)]
            inset_pts = _inset_polygon(outer_pts, wall, closed=True)
            new_segs = _profile_points_to_segments(inset_pts + [inset_pts[0]])
            cavity.set_param('profile', ';'.join(f'{l}:{a}' for l, a in new_segs))
            cavity.set_param('profile_closed', 1.0)
            for k in ('segments', 'twist', 'curve', 'merged'):
                cavity.set_param(k, target.get_param(k, PARAM_DEFAULTS['prism'][k]))
            # _build_profile_points centres its OWN first segment, which
            # will not generally land on inset_pts[0] -- compute where it
            # WOULD land from new_segs, and correct by the difference so
            # the cavity's rendered geometry lands exactly on our true
            # computed inset, not merely the right shape in the wrong place.
            first_len, first_turn = new_segs[0]
            heading0 = math.radians(first_turn)
            generated_first = (-0.5*first_len*math.cos(heading0), -0.5*first_len*math.sin(heading0))
            _profile_correction = (inset_pts[0][0]-generated_first[0], inset_pts[0][1]-generated_first[1])
        else:
            r = target.get_param('radius', 0.5) - wall
            if r <= 0:
                raise ValueError(
                    f"hollow: wall={wall} leaves no material -- target radius is "
                    f"{target.get_param('radius', 0.5)}. Reduce wall.")
            cavity.set_param('radius', r)
            # Same cross-section shape, same twist/curve/loop-closure path, same
            # aspect ratio -- just smaller. Without carrying these across the
            # cavity would cut a plain circular hole through a twisted/curved/
            # non-circular shell instead of following its actual shape.
            for k in ('sides', 'segments', 'twist', 'curve', 'merged', 'radius_z'):
                cavity.set_param(k, target.get_param(k, PARAM_DEFAULTS['prism'][k]))
            _profile_correction = (0.0, 0.0)

    # The cavity is a CHILD of the shape, concentric with it in the shape's own frame (no offset, no turn of its own). It is empty
    # space nobody can see, so it must travel with the shape it cuts: as a separate root object it was left behind when the shape was
    # moved (the hollow vanished), kept its old size when the shape was scaled and its old turn when the shape was turned.
    # As a child it also takes the shape's scale, so `wall` is in the shape's own units, like every other size. If open=top/bottom,
    # nudge the cavity along its own height axis so the overshoot breaches the correct end rather than both.
    cavity.transform.translate = Vec3(_profile_correction[0], _axis_offset, _profile_correction[1])
    cavity.transform.rotate = Transform.norm_rot(Vec3(0, 0, 0))

    _apply_material_kwargs(cavity, {'fill': target.material.fill or '#888888'})

    target.children.append(cavity)

    deform_tag = f'deformed_by={cavity_id}'
    press_tag  = f'pressed_into={target_id}'
    if deform_tag not in target.tags:
        target.tags.append(deform_tag)
    if 'carve=true' not in target.tags:
        target.tags.append('carve=true')
    cavity.tags = [t for t in cavity.tags if not t.startswith('pressed_into=')]
    cavity.tags.append(press_tag)

    open_note = f", open at {open_end}" if open_end != 'none' else " (fully enclosed)"
    return (f"'{target_id}' hollowed: cavity '{cavity_id}' created, wall={wall}{open_note}. "
            f"Tags set: '{target_id}' deformed_by={cavity_id} carve=true, "
            f"'{cavity_id}' pressed_into={target_id}. "
            f"POV-Ray will render difference{{ {target_id} {cavity_id} }}.")


def _nearest_axis(d):
    """The world axis (a unit vector, with its sign) a direction points along most: a cut square across an axis. Ties go x, y, z."""
    i = max(range(3), key=lambda k: (abs(d[k]), -k))
    return tuple((1.0 if d[i] >= 0 else -1.0) if k == i else 0.0 for k in range(3))


_SIDE_NAMES = {'up': 'top', 'down': 'bottom', 'left': 'left', 'right': 'right', 'away': 'far', 'towards': 'near', 'toward': 'near'}


def _any_number(kwargs, key, verb, default):
    """A number of either sign (_number insists on more than 0)."""
    if key not in kwargs: return default
    try: return float(kwargs[key])
    except ValueError: raise ValueError(f"{verb}: {key}= needs a number, not '{kwargs[key]}'.")


def _carved_volumes(scene, labels):
    """({label: enclosed volume of that shape as the exports carve it}, note). Used by slice and scoop to say what they did, in numbers.
    Without manifold3d: (None, a sentence saying what to install). If the scene cannot be carved: when the trouble is one of `labels`
    the CarvingUnavailable is raised for the caller to turn into a refusal (after putting things back); when it is some OTHER shape's
    trouble, the measuring is skipped, so one broken shape elsewhere never blocks an operation on a healthy one."""
    from .carving import CarvingUnavailable, CARVE_FIX
    from .surface import enclosed_volume
    try: triples = tessellate_scene(scene, carving='strict')
    except CarvingUnavailable as e:
        if e.kind == 'missing': return None, f"The pieces are cut when you export, which needs manifold3d: {CARVE_FIX}."
        if any(l in e.jobs for l in labels): raise
        return None, f"(Volumes were not measured: {e}.)"
    return {l: enclosed_volume([t for tris, _, lab in triples if lab == l for t in tris]) for l in labels}, None


def _copy_shape_with_cutters(scene, target, new_id):
    """A copy of `target` under the name new_id: the shape itself, its tags, and its HIDDEN cutters (a hollow's cavity, a scoop's tool:
    they are part of the shape, so a copy needs its own) with their tags retargeted. Parts merely attached to the shape are not copied.
    The copy is not added to the scene."""
    from .carving import carvings, empty_space
    jobs = carvings(scene); hidden = empty_space(scene, jobs)
    keep = {c.id for c in target.children if c.id in hidden and c.id in jobs.get(target.id, [])}
    piece = copy.deepcopy(target)
    piece.children = [c for c in piece.children if c.id in keep]
    id_map = {target.id: new_id}; piece.id = new_id
    for child in piece.children:
        old = child.id
        child.id = _unique_id(scene, new_id + old[len(target.id):] if old.startswith(target.id + '_') else f"{new_id}_{old}")
        id_map[old] = child.id
    _retarget_tags(piece, id_map)
    return piece


def op_scoop(scene, kwargs):
    """
    scoop target=<id> radius=R [from=up|down|left|right|away|towards] [depth=N] [as=<id>]
    scoop target=<id> with=<id> [from=up|down|left|right|away|towards] [depth=N]

    Scoop a dent out of a shape, as you scoop clay with a ball. Name the tool: radius=R makes a ball of that size, or with=<id> uses
    a shape you made (any shape: a cube makes a notch, a cylinder a hole). The tool goes on the surface straight out from the
    shape's centre the way you say (as you see the scene; up if you do not say; square to the nearest axis like slice, so up digs into
    the middle of the top) and sinks in depth=N, measured at the real surfaces like press (half its own
    reach if you do not say: a ball goes in to its middle). The tool is then EMPTY SPACE: it is not drawn or printed, it is hidden
    inside the shape as hollow does it, and it moves, turns and scales with it. Sizes inside a shape are in the shape's own units.
    A tool you bring with with= is turned to match the shape. Scoop again for more dents; slice a scooped shape and each piece keeps
    its own. The answer says how much was removed.
    """
    from .surface import facing_point, extent_toward, reach_along, closest_surface_point
    from .carving import CarvingUnavailable
    target_id = require(kwargs, 'target'); target = resolve_target(scene, target_id)
    if target.type in ('null', 'plane', 'text'): raise ValueError(f"scoop: '{target_id}' is a {target.type}, which has no body to scoop.")
    tool_id = kwargs.get('with')
    if tool_id and 'radius' in kwargs: raise ValueError("scoop: give radius=R (a ball) or with=<id> (a shape you made), not both.")
    if tool_id and 'as' in kwargs: raise ValueError("scoop: as= names a new ball; a shape you bring with with= keeps its own name.")
    if not tool_id and 'radius' not in kwargs: raise ValueError("scoop: say what to scoop with: radius=R for a ball, or with=<id> for a shape you made.")
    radius = _number(kwargs, 'radius', 'scoop', 1.0) if 'radius' in kwargs else None
    depth = _number(kwargs, 'depth', 'scoop', 0.0) if 'depth' in kwargs else None
    word, direction = _facing(scene, kwargs, 'scoop')
    created = tool_id is None
    if created:
        tool_id = kwargs.get('as') or _unique_id(scene, f"{target_id}_scoop")
        if scene.find_object(tool_id) is not None: raise ValueError(f"scoop: as={tool_id} is already the name of something in the scene.")
    else:
        tool = resolve_target(scene, tool_id)
        if tool is target: raise ValueError(f"scoop: '{target_id}' cannot be scooped with itself.")
        if any(o is tool for o in _walk(target)) or any(o is target for o in _walk(tool)):
            raise ValueError(f"scoop: '{tool_id}' and '{target_id}' are already part of one another; scoop with a separate shape.")
    # Straight out from the shape's centre along the nearest axis (as slice does), so 'up' digs into the MIDDLE of the top whatever the view's
    # tilt; following the tilted screen-up put the tool on a cube's far edge. If that line touches nothing (a torus: it passes through the hole),
    # fall back to where the surface faces the way you say.
    t_tris, c = _world_triangles(target, scene.world_matrix_of(target_id)), scene.world_pos(target)
    axis = _nearest_axis(direction)
    r = reach_along(t_tris, (c.x, c.y, c.z), axis) if t_tris else None
    if r is not None:
        point = (c.x + axis[0] * r, c.y + axis[1] * r, c.z + axis[2] * r)
        normal = closest_surface_point(t_tris, tuple(point[i] + axis[i] * 1e-3 for i in range(3)), (c.x, c.y, c.z))[1]
    else:
        point, normal = facing_point(_surface_faces(scene, target, 'scoop'), direction)
    try: before_volumes, _ = _carved_volumes(scene, [target_id])
    except CarvingUnavailable as e: raise ValueError(f"scoop: {e}.") from None
    before = before_volumes[target_id] if before_volumes else None
    if created:
        OPERATIONS['add'](scene, {'type': 'sphere', 'id': tool_id, 'radius': str(radius)})
    tool = scene.find_object(tool_id)
    old_parent = scene.find_parent(tool_id); old_list = old_parent.children if old_parent else scene.objects
    old_index, old_transform, old_tags, old_target_tags = old_list.index(tool), copy.deepcopy(tool.transform), list(tool.tags), list(target.tags)

    def undo():
        target.children.remove(tool); target.tags = old_target_tags
        if not created: old_list.insert(old_index, tool); tool.transform = old_transform; tool.tags = old_tags
    _reparent(scene, tool, target)
    tool.transform.translate = Vec3(0, 0, 0); tool.transform.rotate = Transform.norm_rot(Vec3(0, 0, 0))      # the tool takes the shape's own turn
    tp = scene.world_pos(tool)
    reach = extent_toward(_world_triangles(tool, scene.world_matrix_of(tool_id)), (tp.x, tp.y, tp.z), (-normal[0], -normal[1], -normal[2]))
    if reach is None: undo(); raise ValueError(f"scoop: '{tool_id}' has no surface (it is a group or empty), so it cannot scoop.")
    sink = reach if depth is None else depth
    centre = Vec3(point[0] + normal[0] * (reach - sink), point[1] + normal[1] * (reach - sink), point[2] + normal[2] * (reach - sink))
    tool.transform.translate = scene.world_matrix_of(target_id).inverse() * centre
    if 'carve=true' not in target.tags: target.tags.append('carve=true')
    target.tags.append(f'deformed_by={tool_id}')
    tool.tags = [t for t in tool.tags if t != 'pressed_part=true' and not t.startswith('pressed_into=')] + [f'pressed_into={target_id}']
    try: volumes, note = _carved_volumes(scene, [target_id])
    except CarvingUnavailable as e: undo(); raise ValueError(f"scoop: {e}.") from None
    what = f"a ball of radius {radius:g}" if radius is not None else f"'{tool_id}'"
    if volumes is None:
        return f"Scooped '{target_id}' where it faces {word} with {what}, sunk in {sink:.3f}. '{tool_id}' is now empty space inside it. {note}"
    removed = (before or 0.0) - volumes[target_id]
    if before is not None and removed < 1e-9:
        undo(); raise ValueError(f"scoop: the tool does not reach into '{target_id}' (it carves nothing).")
    return (f"Scooped '{target_id}' where it faces {word} with {what}, sunk in {sink:.3f}: {removed:.3f} of volume removed. "
            f"'{tool_id}' is now empty space inside '{target_id}': it is not drawn or printed, and it moves, turns and scales with it.")


def op_slice(scene, kwargs):
    """
    slice target=<id> [from=up|down|left|right|away|towards] [at=N] [as=<id>] [gap=N]

    Cut a shape in two with a wire, like cutting clay. The wire comes from the way you say (as you see the scene; up if you do not
    say) and always cuts square across the nearest axis, so a cut from up is level whatever your view's tilt. It cuts at= units from
    the shape's centre toward you (through the middle if you do not say; a negative number goes the other way). The piece on the side the wire came from is cut off and becomes a shape of its own, named
    <target>_top, _bottom, _left, _right, _far or _near after where it is, or as=; the original keeps the other side. gap=N moves the
    cut-off piece away from the cut by N, so you can see and hear both. It works on any closed shape. A hollow or scooped shape is cut
    with its hollow, and both pieces keep one. Parts attached to the shape stay with the original. Slice a piece again to cut it
    into more. The answer says how much each piece holds.
    """
    from .surface import plane_to_local
    from .carving import CarvingUnavailable
    target_id = require(kwargs, 'target'); target = resolve_target(scene, target_id)
    if target.type in ('null', 'plane', 'text'): raise ValueError(f"slice: '{target_id}' is a {target.type}, which has no body to cut.")
    word, d = _facing(scene, kwargs, 'slice'); d = _nearest_axis(d)
    at, gap = _any_number(kwargs, 'at', 'slice', 0.0), _any_number(kwargs, 'gap', 'slice', 0.0)
    if gap < 0: raise ValueError("slice: gap= must be 0 or more (it moves the cut-off piece away from the cut).")
    M = scene.world_matrix_of(target_id); centre = scene.world_pos(target)
    tris = _world_triangles(target, M)
    along = [(p[0] - centre.x) * d[0] + (p[1] - centre.y) * d[1] + (p[2] - centre.z) * d[2] for t in tris for p in t]
    if along and not (min(along) + 1e-9 < at < max(along) - 1e-9):
        raise ValueError(f"slice: a cut at {at:g} misses '{target_id}': measured from its centre toward {word} it reaches from "
                         f"{min(along):g} to {max(along):g}.")
    name = kwargs.get('as') or _unique_id(scene, f"{target_id}_{_SIDE_NAMES[word]}")
    if kwargs.get('as') and scene.find_object(name) is not None: raise ValueError(f"slice: as={name} is already the name of something in the scene.")
    off = d[0] * centre.x + d[1] * centre.y + d[2] * centre.z + at                    # the wire's plane: d . p = off; the original keeps d . p <= off
    nl, dl = plane_to_local(M.m, d, off)
    tag = lambda a, b: 'clip=' + ':'.join(f'{v + 0.0:.10g}' for v in (*a, b))              # + 0.0 turns -0 into 0
    piece = _copy_shape_with_cutters(scene, target, name)
    mine, theirs = tag(nl, dl), tag(tuple(-v for v in nl), -dl)
    target.tags.append(mine); piece.tags.append(theirs)
    parent = scene.find_parent(target_id)
    (parent.children if parent else scene.objects).append(piece)
    if gap:                                                                           # slide the cut-off piece away, in its parent's frame
        move = Vec3(d[0] * gap, d[1] * gap, d[2] * gap)
        if parent: inv = scene.world_matrix_of(parent.id).inverse(); o = inv * Vec3(0, 0, 0); move = inv * move; move = Vec3(move.x - o.x, move.y - o.y, move.z - o.z)
        t = piece.transform.translate; piece.transform.translate = Vec3(t.x + move.x, t.y + move.y, t.z + move.z)

    def undo():
        target.tags.remove(mine); (parent.children if parent else scene.objects).remove(piece)
    try: volumes, note = _carved_volumes(scene, [target_id, name])
    except CarvingUnavailable as e: undo(); raise ValueError(f"slice: {e}.") from None
    if volumes is None: return f"Sliced '{target_id}' {at:g} from its centre, with the wire coming from {word}: '{name}' is the cut-off piece. {note}"
    kept, cut = volumes[target_id], volumes[name]
    if kept < 1e-9 or cut < 1e-9:
        undo(); raise ValueError(f"slice: a cut at {at:g} from {word} leaves nothing on one side of '{target_id}' (it is already cut away there).")
    return (f"Sliced '{target_id}' {at:g} from its centre, with the wire coming from {word}. '{target_id}' keeps the other side "
            f"(volume {kept:.3f}); the cut-off piece is '{name}' at the {_SIDE_NAMES[word]} (volume {cut:.3f})."
            + (f" '{name}' is moved {gap:g} away from the cut." if gap else ""))


def op_unpress(scene, kwargs):
    """
    unpress target=<id>

    Removes the deformation relationship between 'target' and whatever it
    was pressed into. Clears the pressed_into tag on target and the
    corresponding deformed_by tag on the receiving object.

    Does NOT move target back to its original position -- use 'move' if needed.

    Example:
      unpress target=eyeball_left
    """
    target_id = require(kwargs, 'target')
    target    = resolve_target(scene, target_id)

    # Find what this target was pressed into
    press_tags = [t for t in target.tags if t.startswith('pressed_into=')]
    if not press_tags:
        return f"'{target_id}' has no pressed_into relationship to remove."

    removed = []
    for pt in press_tags:
        into_id = pt.split('=', 1)[1]
        into_obj = scene.find_object(into_id)
        if into_obj:
            deform_tag = f'deformed_by={target_id}'
            if deform_tag in into_obj.tags:
                into_obj.tags.remove(deform_tag)
                removed.append(f"removed deformed_by={target_id} from '{into_id}'")
            if not any(t.startswith('deformed_by=') for t in into_obj.tags) and 'carve=true' in into_obj.tags:
                into_obj.tags.remove('carve=true')                           # nothing carves it any more
                if not into_obj.tags: into_obj.tags = []
        if 'pressed_part=true' in target.tags: target.tags.remove('pressed_part=true')
        target.tags.remove(pt)
        removed.append(f"removed pressed_into={into_id} from '{target_id}'")

    if not target.tags:
        target.tags = []  # ensure never truly empty -- serialiser writes 'null'

    return f"Unpress complete: {'; '.join(removed)}."


# ═════════════════════════════════════════════════════════════════════════════
# § OPERATIONS REGISTRY
# ═════════════════════════════════════════════════════════════════════════════

OPERATIONS = {
    'add':       op_add,
    'color':     op_color,
    'colour':    op_color,     # British spelling alias
    'material':  op_material,  # named material presets
    'move':      op_move,
    'rotate':    op_rotate,
    'scale':     op_scale,
    'deform':    op_deform,
    'attach':    op_attach,
    'detach':    op_detach,
    'delete':    op_delete,
    'remove':    op_delete,    # alias
    'rename':    op_rename,
    'tag':       op_tag,
    'param':     op_param,
    'turn':      op_turn,       # spin sphere left/right (yaw delta)
    'yaw':       op_turn,       # alias: turn
    'tilt':      op_tilt,       # tip sphere toward/away (pitch delta)
    'pitch':     op_tilt,       # alias: tilt
    'zoom':      op_zoom,       # bring scene closer/further (scale delta)
    'nudge':     op_nudge,      # shift scene centre or object in felt space
    'roll':      op_roll,       # lean sphere or object left/right (local Z)
    'viewpoint': op_viewpoint,
    'group':     op_group,
    'mirror':    op_mirror,
    'clone':     op_clone,
    'snap':      op_snap,
    'align':     op_align,
    'pose':      op_pose,       # move target to touch surface of another object
    'twist':     op_twist,      # set twist amount (prism etc); angle= deg/fraction/percent
    'curve':     op_curve,      # bend a straight prism into an arc; angle= deg/fraction/percent
    'merge':     op_merge,      # alias for weld (self-weld, no 'to=')
    'open':      op_open,       # leave one or both flat end caps off a prism
    'punt':      op_punt,       # fold a prism's own end cap inward and up into an open hole
    'taper':     op_taper,      # set a radius profile along a prism's length
    'bend':      op_bend,       # lay down one custom cross-section segment, turtle-style
    'fold':      op_bend,       # alias for bend -- same op, same generic hinge underneath;
                                 # 'fold' is the more natural name once flap= is in play
    'pierce':    op_pierce,     # cut a hole in a prism's wall
    'weld':      op_weld,       # weld self (own ends) or two objects -- always one seamless piece
    'fuse':      op_weld,       # alias for weld
    # -- PENDING IMPLEMENTATION --
    'comment':   op_comment,    # history section marker
    'measure':   op_measure,    # world-space distance between two objects
    'text':      op_text,       # text primitive (billboard label)
    'dent':      op_dent,       # plasticine press gesture at intersection
    'pull':      op_pull,       # draw a feature out, like a nose or an ear
    'pluck':     op_pluck,      # pinch one strand out of a surface
    'flock':     op_flock,      # scatter many strands or items over a surface, as a group
    'press':     op_press,      # directional clay deformation: records deformed_by in DMS
    'unpress':   op_unpress,    # remove press or hollow relationship
    'hollow':    op_hollow,     # concentric interior cavity for vessels (mug/bowl/vase)
    'slice':     op_slice,      # cut a shape in two with a wire: a plane stored on each piece
    'scoop':     op_scoop,      # scoop a dent out of a shape: a hidden tool inside it, as hollow does
    'title':       op_title,        # the scene's title, kept inside its file
    'description': op_description,  # the scene's description, kept inside its file
}


# One short line per operation, for `dm --list-ops`. Keyed by each operation's main name (see op_groups). A test
# holds this equal to the real operations, so a new operation cannot ship without its line.
OP_SUMMARIES = {
    'add':       "Add a new shape to the scene",
    'align':     "Make an object the mirror image of another",
    'attach':    "Make one object a child of another",
    'bend':      "Add a bent segment to a folded strip or wall",
    'clone':     "Copy an object and its children under a new id",
    'colour':    "Set colour, opacity and shininess",
    'comment':   "Leave a note in the scene's history",
    'curve':     "Bend a straight prism into an arc or loop",
    'deform':    "Stretch, taper, twist or bend along an axis",
    'delete':    "Remove an object, with or without its children",
    'detach':    "Take an object out of its parent",
    'group':     "Gather objects under one container",
    'hollow':    "Carve out the inside of a shape, leaving a wall",
    'slice':     "Cut a shape in two with a wire",
    'scoop':     "Scoop a dent out of a shape",
    'title':       "Give the scene a title, kept in its file",
    'description': "Give the scene a description, in its file",
    'material':  "Define a named material to reuse",
    'measure':   "Distance and gap between two objects",
    'merge':     "Close a prism's own ends into one loop",
    'mirror':    "Make a mirrored copy across an axis",
    'move':      "Move an object, or the view centre",
    'nudge':     "Pan the view centre, or move an object",
    'open':      "Leave the end caps off a prism",
    'param':     "Set a shape's own parameters directly",
    'pierce':    "Cut a hole in a tube's wall",
    'pluck':     "Pluck one strand out of a surface, like a hair",
    'flock':     "Flock a surface with many strands or items",
    'pose':      "Save or restore a set of positions",
    'dent':      "Press two lumps of clay together by a depth",
    'pull':      "Draw a feature out, like a nose or an ear",
    'press':     "Press one object into another, carving a socket",
    'punt':      "Fold a prism's end cap in, like a bottle base",
    'rename':    "Give an object a new id",
    'roll':      "Lean the clay, or an object, left or right",
    'rotate':    "Rotate an object around its own axis",
    'scale':     "Scale an object along each axis",
    'snap':      "Move an object until it just touches another",
    'tag':       "Add or remove tags on an object",
    'taper':     "Vary a prism's radius along its length",
    'text':      "Add a text label (add type=text does more)",
    'tilt':      "Tip the clay toward or away from you",
    'turn':      "Spin the clay left or right",
    'twist':     "Twist a prism along its length",
    'unpress':   "Undo a press (it does not move back)",
    'viewpoint': "Set how the clay is turned, zoomed and centred",
    'weld':      "Join open ends into one seamless piece",
    'zoom':      "Bring the clay closer or move it further away",
}


# Names that used to exist and no longer do, each with what to use now and why it went. A person or an old script that
# types one is told what to use instead; `--undo` translates them so a scene whose history used them still replays.
RETIRED_OPS = {
    'push': ('zoom', "it zoomed the view, which is easy to mistake for pushing clay"),
}


def current_op_name(verb, kwargs):
    """The name an operation has TODAY, for a history written under an older name: push became zoom, and the old
    pull (which always carried into=) became dent. A pull without into= is the new pull and stays one."""
    if verb in RETIRED_OPS: return RETIRED_OPS[verb][0]
    if verb == 'pull' and 'into' in kwargs: return 'dent'
    return verb


def retired_op_note(verb):
    """The sentence telling someone a retired operation name is gone and what to use, or '' for any other name."""
    if verb not in RETIRED_OPS: return ''
    use, why = RETIRED_OPS[verb]
    return f" '{verb}' was retired: {why}. Use '{use}' instead."


def op_groups():
    """Every operation once, with its other names: [(main name, [other names], handler)], sorted by main name.
    Names that share a handler are one operation. The main name is the one the handler's own usage line starts with."""
    by_handler = {}
    for name, handler in OPERATIONS.items(): by_handler.setdefault(handler, []).append(name)
    groups = []
    for handler, names in by_handler.items():
        first = ((handler.__doc__ or '').split() or [''])[0].lower()
        main = first if first in names else sorted(names)[0]
        groups.append((main, sorted(n for n in names if n != main), handler))
    return sorted(groups, key=lambda g: g[0])


def list_ops_text():
    """The very short list: one line per operation, plain ASCII, no padding tricks, nothing to scroll."""
    return '\n'.join(f"{main:<10} {OP_SUMMARIES[main]}" + (f"  (also: {', '.join(others)})" if others else '')
                     for main, others, _ in op_groups())


# ═════════════════════════════════════════════════════════════════════════════
