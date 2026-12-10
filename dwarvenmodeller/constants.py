"""DwarvenModeller -- constants, primitive definitions, colour names."""
from __future__ import annotations
import math, datetime, os, re, sys, struct, base64, json as _json
import xml.etree.ElementTree as ET
from xml.dom import minidom

# PITCH_INVERSION: 1 = intuitive (DM default), 0 = standard CAD convention
__all__ = ['PITCH_INVERSION', 'PRIMITIVES', 'PARAM_DEFAULTS', '__version__', 'version_banner',
           'LIGHT_AMBIENT', 'LIGHT_DIFFUSE', 'POV_SPECULAR', 'POV_ROUGHNESS',
           'MIN_IMAGE_SIZE', 'MAX_IMAGE_SIZE']

# Pixels per side for any image export. Below the minimum Pillow's encoder fails ('tile cannot extend outside
# image'); above the maximum an image needs memory and time that grow with the SQUARE of the size (size=100000
# hung POV-Ray and raised MemoryError). 8192 is a 67-megapixel image.
MIN_IMAGE_SIZE = 8
MAX_IMAGE_SIZE = 8192

def _read_version():
    """The ONE version lives in pyproject.toml (`version = "X.Y.Z"`), the standard place every build tool and script reads.
    This reads it from there in a source or editable checkout, and from the copy pip recorded in the package metadata in an
    installed copy. Nothing else in the code states a version, so there is nothing to drift (pyproject.toml once said 0.8.5
    for many releases while the code said 0.9.x, and the wheels were built and named 0.8.5)."""
    pyproject = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pyproject.toml')
    if os.path.exists(pyproject):
        found = re.search(r'^version\s*=\s*"([^"]+)"', open(pyproject, encoding='utf-8').read(), re.M)
        if found: return found.group(1)
    try:
        from importlib import metadata
        return metadata.version('dwarvenmodeller')
    except Exception:
        return 'unknown'


__version__ = _read_version()


def version_banner():
    """The one canonical version string, used everywhere DM reports its own
    version -- the CLI's unconditional startup line, --feedback's report
    header, and anywhere else that ever needs it. One function, one
    format, called from both places, rather than two independent
    f-strings that could each be edited and drift apart (which is
    exactly how the CLI and --feedback ended up saying "DwarvenModeller
    v0.9.4" and "Version 0.9.4" for the same fact)."""
    return f'DwarvenModeller v{__version__}'


PITCH_INVERSION = 1

# Shared lighting look. ONE definition, read by every renderer that does its own
# face shading, so they can't drift apart. The same ambient/diffuse split had been typed in independently at ~10 sites (native PNG,
# POV-Ray cube colour baking, and 7 copies of the POV finish string) -- and the
# POV-Ray copies had drifted to ambient 0.2 (then crushed further to ~0.03 by a
# global ambient_light of 0.15), which rendered skin at ~57% of its own fill
# colour. Change the look HERE, nowhere else.
LIGHT_AMBIENT = 0.6
LIGHT_DIFFUSE = 0.4
POV_SPECULAR = 0.0     # Chosen after a direct side-by-side: 0.3 (the old
POV_ROUGHNESS = 0.05   # value) washed every object with a hot, oily highlight regardless
                        # of mat.shininess (still unused); 0.0 measured closest to both the canonical
                        # dwarvenarchive.svg reference and each object's own true fill
                        # colour. A per-object mat.shininess-scaled specular was floated
                        # as "cleanest" but was never tested -- don't reintroduce it
                        # without measuring first, same as this value was.

# § CONSTANTS & PRIMITIVES
# ═════════════════════════════════════════════════════════════════════════════


PRIMITIVES = {
    'tetrahedron', 'cube', 'octahedron', 'dodecahedron', 'icosahedron',
    'sphere', 'cylinder', 'plane', 'torus', 'null',
    'cone', 'capsule', 'text', 'prism',
}

# Default parameter values per primitive type
PARAM_DEFAULTS = {
    'null':        {},
    'sphere':      {'radius': 1.0, 'subdivisions': 3},
    'icosahedron': {'radius': 1.0, 'subdivisions': 2},
    'tetrahedron': {'radius': 1.0},
    'octahedron':  {'radius': 1.0},
    'dodecahedron':{'radius': 1.0},
    'cube':        {'width': 1.0, 'height': 1.0, 'depth': 1.0},
    'cylinder':    {'radius': 1.0, 'height': 2.0, 'segments': 16},
    'plane':       {'width': 10.0, 'depth': 10.0, 'thickness': 0.1},
    'torus':       {'outer_radius': 2.0, 'inner_radius': 0.5, 'segments': 16},
    'cone':        {'base_radius': 1.0, 'top_radius': 0.0, 'height': 2.0, 'segments': 16},
    'capsule':     {'radius': 1.0, 'height': 2.0, 'segments': 16},
    'text':        {'content': 'text', 'size': 5.0, 'depth': 0.5, 'font': 'timrom.ttf'},
    'prism':       {'sides': 4, 'radius': 0.5, 'length': 6.0, 'segments': 32, 'twist': 0.0, 'curve': 0.0, 'merged': 0.0, 'radius_profile': '', 'holes': '', 'open': '', 'punt_start': '', 'punt_end': '', 'radius_z': -1.0, 'profile': '', 'profile_closed': 0.0},
}


# ═════════════════════════════════════════════════════════════════════════════
