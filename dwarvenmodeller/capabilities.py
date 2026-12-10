"""What DwarvenModeller needs from OUTSIDE its own Python code, why, and how to get it.

ONE place. Every "cannot export" message, the heads-up when a format quietly
falls back to something weaker, the format list in the unknown-format error and
`dm --syscheck` are all built from the two tables below. A missing dependency is
therefore explained the same way everywhere: what it is, what DM uses it for,
and exactly what to do about it. Nothing here imports the rest of DM except carving (the
manifold3d check is carving's own, `manifold_problem`), so it can be used (and tested) on its own.

A need is only "available" when it WORKS the way DM uses it, not merely when it is installed:
a library that has changed under DM is reported as BROKEN, with the reason, never as OK. The
questions are asked of the library itself (does it offer this call, can it build this solid),
never read off a version number.
"""
from .carving import CARVE_FIX, manifold_problem
import importlib.util
import shutil

__all__ = ['NEEDS', 'FORMAT_NEEDS', 'available', 'problem', 'vtracer_api', 'missing_message', 'unavailable_message',
           'degraded_note', 'annotate_formats', 'syscheck_report']

_POVRAY_FIX = ('install POV-Ray. It is a separate program, not a Python package, so pip cannot provide it. '
               'Debian/Ubuntu: sudo apt install povray. macOS: brew install povray. '
               'Windows: https://www.povray.org/download/')

_BROKEN_FIX = 'update DM (pip install -U dwarvenmodeller), which may already know this version of it'

def vtracer_api(vtracer):
    """Which call the installed vtracer offers: 'config' (1.x: Config and convert_file), 'keywords' (0.6.x: convert_image_to_svg_py),
    or None when it offers neither (a later vtracer that has renamed it again)."""
    if hasattr(vtracer, 'Config') and hasattr(vtracer, 'convert_file'): return 'config'
    if hasattr(vtracer, 'convert_image_to_svg_py'): return 'keywords'
    return None


def _vtracer_problem():
    try: import vtracer
    except Exception as e: return f"it would not load ({type(e).__name__}: {e})"
    return None if vtracer_api(vtracer) else "it offers neither of the two calls DM knows how to make"


# Everything DM can use that is not part of DM itself. 'program' is looked up on
# PATH; 'python' is looked up as an importable module. 'works' (optional) is asked once the need is
# present: it returns None when the need works the way DM uses it, else a short reason.
NEEDS = {
    'povray': {
        'label': 'POV-Ray', 'kind': 'program', 'probe': 'povray',
        'purpose': 'renders the scene as a ray-traced image',
        'fix': _POVRAY_FIX},
    'vtracer': {
        'label': 'the Python package vtracer', 'kind': 'python', 'probe': 'vtracer',
        'purpose': 'traces the rendered image into vector paths', 'works': _vtracer_problem,
        'fix': 'pip install vtracer (DM lists it as a dependency, so reinstalling DM with pip installs it too)'},
    'brailleart': {
        'label': 'the Python package braille-art', 'kind': 'python', 'probe': 'brailleart',
        'purpose': 'turns the render into Braille cells',
        'fix': 'pip install braille-art, or pip install "dwarvenmodeller[braille]". '
               'It pulls in numpy and OpenCV (about 130 MB), which is why DM does not install it by default'},
    'numpy': {
        'label': 'the Python package numpy', 'kind': 'python', 'probe': 'numpy',
        'purpose': "does the pixel maths of DM's built-in renderer",
        'fix': 'pip install numpy (DM lists it as a dependency, so reinstalling DM with pip installs it too)'},
    'manifold3d': {
        'label': 'the Python package manifold3d', 'kind': 'python', 'probe': 'manifold3d',
        'purpose': 'cuts hollows and cavities out of shapes, so a hollowed object is hollow in the files and pictures',
        'works': manifold_problem,
        'used_when': 'a scene has hollowed or carved shapes: stl, obj, gltf, glb and the built-in pictures',
        'fix': CARVE_FIX},
    'pillow': {
        'label': 'the Python package Pillow', 'kind': 'python', 'probe': 'PIL',
        'purpose': "draws DM's built-in renderer",
        'fix': 'pip install Pillow (DM lists it as a dependency, so reinstalling DM with pip installs it too)'},
}

# Per export format: a tuple of requirement GROUPS. Every group must be met;
# inside a group ANY one alternative is enough, and the first is the preferred
# one (the rest are fallbacks). Formats not listed here need nothing extra.
FORMAT_NEEDS = {
    'svg':            (('povray',), ('vtracer',)),
    'svg_trace':      (('povray',), ('vtracer',)),
    # png = POV-Ray OR the built-in renderer (Pillow AND numpy), written as (POV or Pillow) AND (POV or numpy).
    'png':            (('povray', 'pillow'), ('povray', 'numpy')),
    'png_native':     (('pillow',), ('numpy',)),
    'braille_render': (('pillow',), ('numpy',), ('brailleart',)),
}

# Formats that still work when their preferred tool is missing, but worse.
_DEGRADES = {
    'png': ('povray', "this PNG was made by DM's built-in renderer, which is lower quality than the ray-traced one"),
}


def _present(key):
    need = NEEDS[key]
    if need['kind'] == 'program':
        return shutil.which(need['probe']) is not None
    return importlib.util.find_spec(need['probe']) is not None


def problem(key):
    """Why the need named `key` is installed but does not work the way DM uses it, or None (it works, or it is not installed at all)."""
    need = NEEDS[key]
    return need['works']() if _present(key) and 'works' in need else None


def available(key):
    """True if the need named `key` can be used on this machine right now: present AND working."""
    return _present(key) and problem(key) is None


def missing_message(key):
    """One plain-English paragraph: what is missing (or installed but unusable), why DM wants it, how to fix it."""
    need = NEEDS[key]
    label = need['label'][0].upper() + need['label'][1:]
    why = problem(key)
    if why: return f"{label} is installed but DM could not use it: {why}. DM needs it because it {need['purpose']}. Fix: {_BROKEN_FIX}."
    head = f"{need['label']} was not found on your PATH." if need['kind'] == 'program' else f"{label} is not installed."
    return f"{head} DM needs it because it {need['purpose']}. Fix: {need['fix']}."


def _unmet_groups(fmt):
    return [g for g in FORMAT_NEEDS.get(fmt, ()) if not any(available(k) for k in g)]


def unavailable_message(fmt):
    """Why `fmt` cannot be exported here, or None if nothing it needs is missing."""
    groups = _unmet_groups(fmt)
    if not groups:
        return None
    parts = []
    for g in groups:
        if len(g) == 1:
            parts.append(missing_message(g[0]))
        else:
            names = ' nor '.join(NEEDS[k]['label'] for k in g)
            parts.append(f"Neither {names} is available. " + ' '.join(missing_message(k) for k in g))
    return (f"Cannot export '{fmt}'. " + ' '.join(parts) +
            " Run 'dm --syscheck' to see everything DM can and cannot do on this machine.")


def degraded_note(fmt):
    """A heads-up when `fmt` succeeded but only through its weaker fallback, else None."""
    if fmt not in _DEGRADES:
        return None
    key, what = _DEGRADES[fmt]
    if available(key):
        return None
    return (f"Note: {NEEDS[key]['label']} was not found, so {what}. "
            f"To get the full render: {NEEDS[key]['fix']}.")


def annotate_formats(names):
    """The given format names, each followed by what it is missing if it cannot be used here."""
    out = []
    for name in names:
        groups = _unmet_groups(name)
        if groups:
            needs = ', '.join('/'.join(NEEDS[k]['label'] for k in g) for g in groups)
            out.append(f"{name} (unavailable here: needs {needs})")
        else:
            out.append(name)
    return out


def syscheck_report(all_formats, version):
    """A plain-text check of this machine: every need, its status, what it is for, how to fix it."""
    used_by = {key: [] for key in NEEDS}
    for fmt, groups in FORMAT_NEEDS.items():
        for g in groups:
            for i, key in enumerate(g):
                tag = '' if len(g) == 1 else (' (best quality)' if i == 0 else ' (fallback)')
                if fmt + tag not in used_by[key]: used_by[key].append(fmt + tag)   # png needs POV-Ray in two groups: list it once
    lines = [f"DwarvenModeller {version} environment check", '']
    for key, need in NEEDS.items():
        label = need['label'][0].upper() + need['label'][1:]
        ok = available(key); why = None if ok else problem(key)          # available() is the question; problem() only explains a no
        status = 'OK     ' if ok else 'BROKEN ' if why else 'MISSING'
        lines.append(f"{status} {label} ({need['purpose']}). Used by: {', '.join(used_by[key]) or need['used_when']}.")
        if why: lines += [f"        Problem: installed, but {why}.", f"        Fix: {_BROKEN_FIX}."]
        elif status == 'MISSING': lines.append(f"        Fix: {need['fix']}.")
    always = sorted(f for f in all_formats if f not in FORMAT_NEEDS)
    lines += ['', 'Always available, nothing extra needed: ' + ', '.join(always) + '.']
    return '\n'.join(lines)
