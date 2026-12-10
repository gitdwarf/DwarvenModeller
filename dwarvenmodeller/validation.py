"""DwarvenModeller -- degenerate geometry validation.

Digital clay, not CAD. You cannot pinch a piece of clay down to zero
thickness and still have a piece of clay: at zero you have nothing, and
DM must say so rather than quietly handing back a shape that renders,
exports and measures as if it were real.

One module, one purpose: decide whether a requested dimension or scale
describes something that can physically exist, and refuse it clearly if
it cannot. Every op that can set an extent calls in here. Nowhere else
duplicates the rule.
"""
from __future__ import annotations

__all__ = [
    'MIN_EXTENT', 'EXTENT_PARAMS', 'ZERO_ALLOWED',
    'check_extent', 'validate_object_params', 'check_scale_component',
    'check_scale_vec', 'DegenerateGeometryError', 'closest', 'did_you_mean',
]


def closest(word, options, n=2, cutoff=None):
    """The options nearest to a mistyped name, best first (empty if none is close).
    The ONE fuzzy-match in DM: object ids, operations, parameters, primitive types and
    export formats all use it (a private copy of this in three modules went missing its
    own `import difflib` and turned every mistyped id into a traceback).
    A short word fuzzy-matches almost anything ('by' looks 'close' to 'y'), so words
    under 5 characters need a much closer match unless a cutoff is given."""
    import difflib
    word = str(word).replace('-', '_')
    if cutoff is None:
        cutoff = 0.6 if len(word) >= 5 else 0.8
    return difflib.get_close_matches(word, [str(o) for o in options], n=n, cutoff=cutoff)


def did_you_mean(word, options, cutoff=None, n=2):
    """' Did you mean 'x' or 'y'?' for a mistyped name, or '' when nothing is close."""
    close = closest(word, options, n=n, cutoff=cutoff)
    return ' Did you mean ' + ' or '.join(repr(c) for c in close) + '?' if close else ''

# Below this, a dimension is not "thin", it is absent. Chosen to sit far
# above float noise from the turtle-walk / profile-inset maths (~1e-9)
# while still permitting genuinely fine detail (1e-6 of a unit).
MIN_EXTENT = 1e-6

# Numeric params that describe a physical extent. Anything not listed
# here (subdivisions, segments, sides, twist, curve, radius_z sentinel,
# profile_closed, deform_*) is a count, an angle or a flag, and is not
# this module's business.
EXTENT_PARAMS = frozenset({
    'radius', 'width', 'height', 'depth', 'size', 'length', 'wall', 'thickness',
    'outer_radius', 'inner_radius', 'base_radius', 'top_radius',
})

# (type, param) pairs where exactly zero is a legitimate, physical shape
# rather than a collapse. A cone with top_radius=0 is a cone: it still
# encloses a volume, it just comes to a point.
ZERO_ALLOWED = frozenset({
    ('cone', 'top_radius'),
})


class DegenerateGeometryError(ValueError):
    """Raised when a requested dimension would produce a non-existent solid.

    Subclasses ValueError so existing op error handling keeps working
    unchanged; catchable separately by callers that want to.
    """


def check_extent(obj_type, param, value):
    """Validate one extent value for one primitive type.

    Returns the value unchanged when acceptable. Raises
    DegenerateGeometryError otherwise. Non-extent params pass straight
    through so callers can hand this every numeric param blindly.
    """
    if param not in EXTENT_PARAMS:
        return value
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    if (obj_type, param) in ZERO_ALLOWED:
        if v < 0.0:
            raise DegenerateGeometryError(
                f"{obj_type} {param}={v:g} is negative. "
                f"{param} may be exactly 0 on a {obj_type} (a point), "
                f"but never less.")
        return value
    if v < 0.0:
        raise DegenerateGeometryError(
            f"{obj_type} {param}={v:g} is negative. A dimension is a "
            f"measured extent, not a direction: there is no such thing as "
            f"{v:g} of {param}. Use a positive size, and 'mirror' or "
            f"'rotate' to change which way the object faces.")
    if v < MIN_EXTENT:
        raise DegenerateGeometryError(
            f"{obj_type} {param}={v:g} is zero. Digital clay cannot be "
            f"zero-thickness: an object with no {param} encloses no volume "
            f"and does not exist in 3D space. "
            f"Give {param} a real size (minimum {MIN_EXTENT:g}).")
    return value


def validate_object_params(obj_type, params):
    """Validate every extent in a mapping of params. Raises on the first bad one."""
    for param, value in params.items():
        check_extent(obj_type, param, value)
    return params


def check_scale_component(obj_id, axis, value):
    """Validate one scale-factor component.

    Scale is a multiplier, so the failure is the same collapse by another
    route: scale 0 flattens a solid to a sheet, negative scale turns it
    inside out.
    """
    v = float(value)
    if v < 0.0:
        raise DegenerateGeometryError(
            f"'{obj_id}' scale {axis}={v:g} is negative. Negative scale turns "
            f"a solid inside out (its surface normals invert). "
            f"Use 'mirror' to flip an object.")
    if v < MIN_EXTENT:
        raise DegenerateGeometryError(
            f"'{obj_id}' scale {axis}={v:g} would flatten it to zero thickness "
            f"on {axis}. A squashed-to-nothing object encloses no volume and "
            f"does not exist in 3D space (minimum {MIN_EXTENT:g}).")
    return v


def check_scale_vec(obj_id, x, y, z):
    """Validate all three scale components. Raises on the first bad one."""
    check_scale_component(obj_id, 'x', x)
    check_scale_component(obj_id, 'y', y)
    check_scale_component(obj_id, 'z', z)
    return (x, y, z)
