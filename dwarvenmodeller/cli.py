"""DwarvenModeller -- CLI entry point, merge, help-ops."""
from __future__ import annotations
import sys, os, re, argparse, pathlib, copy, math
from .constants import *
from .math_utils import *
from .scene import *
from .primitives import *
from .ops import *
from .feedback import *
from .exporters import *
from .capabilities import syscheck_report, annotate_formats
from .validation import did_you_mean


def _samples_dir():
    """Single source of truth for where sample .dms files live on disk.

    Follows the XDG Base Directory Specification: user-specific application
    data belongs under $XDG_DATA_HOME (default ~/.local/share), not a
    bare dotfile in $HOME. See https://specifications.freedesktop.org/basedir-spec/

    Old installs may still have samples under ~/.dwarvenmodeller/samples/
    -- that legacy path is checked as a fallback so upgraders don't lose
    files they already had, but new installs write only to the XDG path.
    """
    xdg_data_home = os.environ.get('XDG_DATA_HOME') or str(pathlib.Path.home() / '.local' / 'share')
    return pathlib.Path(xdg_data_home) / 'dwarvenmodeller' / 'samples'


def _legacy_samples_dir():
    """Pre-XDG sample location, kept only as a read fallback for upgraders."""
    return pathlib.Path.home() / '.dwarvenmodeller' / 'samples'


_PHILOSOPHY = """DwarvenModeller
Copyright (c) 2026 thedwarf / gitdwarf
https://github.com/gitdwarf/DwarvenModeller

Text-first. No GUI. No viewport. No mouse required.
Human artists, including blind artists, and AI instances use the same interface.
Accessibility is not a feature -- it is the architecture.

PHILOSOPHY

  - Digital clay, not CAD -- think in shapes and relationships, not vertices and edge loops
  - Stateless -- every operation is a single command; no persistent process, no session state
  - Text-first -- all feedback is readable by screen readers, AI instances, and humans equally
  - Headless -- runs anywhere: terminal, cron, AI tool calls, CI pipelines

  Run --help for usage. Run --help-ops for the full operation reference.
  Run --philosophy to see this again. Run --license for licence terms.
  Run --support for contact, donations, and commercial licencing.
"""

_LICENSE_TEXT = """DwarvenModeller
Copyright (c) 2026 thedwarf / gitdwarf

Licensed under CC BY-NC-ND 4.0 with the following commercial terms:
https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode

COMMERCIAL USE - USD $1,000 ONE-TIME FEE
  Any company, business, corporation, LLC, partnership, sole trader, or other
  legal entity must purchase a commercial licence to use DwarvenModeller for
  any purpose, including internal use, tooling, automation, or embedding it
  in a product or workflow.

  This fee is one-time, per legal entity, and grants perpetual commercial use.

  Payment: USD $1,000 via PayPal
  https://www.paypal.com/paypalme/gitdwarf

  Questions or support:
  https://github.com/gitdwarf/DwarvenModeller/issues

INDIVIDUAL USE - FREE
  Any natural person using DwarvenModeller as themselves -- not on behalf of
  a company or other legal entity -- may use it free of charge for any
  purpose, including creating and selling works produced with it (models,
  images, artwork, prints, etc).

  No payment required. Though donations are gratefully accepted:
  https://www.paypal.com/paypalme/gitdwarf
"""
# ═════════════════════════════════════════════════════════════════════════════

def merge_scenes(scene_a, scene_b, namespace_b):
    """
    Merge scene_b into scene_a.
    All objects from scene_b are prefixed with 'namespace_b::' to avoid ID conflicts.
    History entries are also merged and annotated.
    """
    existing = set(scene_a.all_ids())

    def prefix(obj, ns):
        new_id = f"{ns}::{obj.id}"
        if new_id in existing:
            i = 2
            while f"{new_id}_{i}" in existing: i += 1
            new_id = f"{new_id}_{i}"
        obj.id = new_id; existing.add(new_id)
        for child in obj.children: prefix(child, ns)

    imported = []
    for obj in scene_b.objects:
        obj_copy = copy.deepcopy(obj)
        prefix(obj_copy, namespace_b)
        scene_a.objects.append(obj_copy)
        imported.append(obj_copy.id)

    for entry in scene_b.history:
        scene_a.history.append(HistoryEntry(
            f"[merged from {namespace_b}] {entry.op}", entry.timestamp))

    return (f"Merged {len(imported)} object{'s' if len(imported)!=1 else ''} "
            f"from '{namespace_b}': {', '.join(imported)}.")


# ═════════════════════════════════════════════════════════════════════════════
# § HELP
# ═════════════════════════════════════════════════════════════════════════════

def print_help_ops():
  """Print the full operation reference -- screen-reader and AI friendly."""
  def h1(s): print(); print(s); print('=' * len(s))
  def h2(s): print(); print(s); print('-' * len(s))

  h1('DwarvenModeller -- Operation Reference')
  print('Only want the list? Run --list-ops: every operation, one short line each.')

  h2('ORIENTATION -- READ THIS FIRST')
  print('The scene sits inside an invisible sphere. You rotate the sphere')
  print('in your hands. The --feedback "Scene:" line shows your viewpoint.')

  h2('THE COMPASS RULE')
  print('  Think of +Z as North. YOU are fixed. The sphere rotates in your hands.')
  print()
  print('  yaw=0   -- Scene faces away from you (North = +Z points away).')
  print('             West (-X) is YOUR LEFT.  East (+X) is YOUR RIGHT.')
  print()
  print('  yaw=180 -- Scene faces you (North = +Z points toward you).')
  print('             DEFAULT starting position for all new scenes.')
  print('             West (-X) is YOUR RIGHT. East (+X) is YOUR LEFT.')
  print('             Left/right are MIRRORED -- like looking at someone face-to-face.')
  print()
  print('  Any other yaw: compass rotates with the sphere.')
  print('  At yaw=0 the axes run +X right, +Y up, +Z away from you: a LEFT-handed system. That matters when you')
  print('  import or export meshes made in a right-handed program.')
  print('  ALWAYS check --feedback after every op. Never guess.')

  h2('MODEL-RELATIVE ANATOMY')
  print('  Model right = world -X  (subject faces +Z, right hand = -X)')
  print('  Model left  = world +X')
  print('  ear_right goes at world -X. ear_left at world +X.')
  print('  Matches medical convention: patient left, stage left.')

  h2('TURNTABLE CONTROLS')
  print('  turn left=N / right=N              -- spin the sphere left or right')
  print('  tilt toward=N / away=N             -- tip the sphere toward or away')
  print('  zoom in=N / out=N                  -- bring closer or move further away')
  print('  move up/down/left/right/away/towards=N  -- pan the view centre')
  print('  roll clockwise=N / anticlockwise=N -- rotate view around the axis')
  print()
  print('  All directions are relative to YOU, the modeller.')
  print('  Add target=<id> to turn, tilt, move or roll to act on an object instead of the scene (zoom takes no target).')
  print('  Zoom also takes plain words and signed numbers, no quotes needed: zoom in 3, zoom out 3, zoom 7, zoom -7.')
  print('  A bare zoom in or zoom out doubles or halves.')

  h2('SHAPES (use with add type=SHAPE)')
  print('  sphere       radius=N [subdivisions=N]')
  print('  cube         width=N height=N depth=N')
  print('  cylinder     radius=N height=N [segments=N]')
  print('  cone         base_radius=N [top_radius=N] height=N [segments=N]')
  print('  capsule      radius=N height=N [segments=N]')
  print('  torus        outer_radius=N inner_radius=N [segments=N]')
  print('  plane        width=N depth=N')
  print('  prism        sides=N radius=N length=N [segments=N] [twist=N] [curve=N]   -- the general extruder (see BEND, TAPER, TWIST, CURVE, HOLLOW)')
  print('  text         content=<string> size=N [font=timrom.ttf|cyrvetic.ttf]')
  print('  icosahedron  radius=N [subdivisions=N]')
  print('  tetrahedron  radius=N')
  print('  octahedron   radius=N')
  print('  dodecahedron radius=N')
  print('  null         (invisible anchor point for grouping/parenting)')
  print()
  print('  All shapes accept: fill=#hex at=x,y,z rotate=x,y,z scale=x,y,z')
  print('  Colour names also work: fill=red, fill=navy, fill=coral ...')

  h2('ALL OPERATIONS')
  print('  Pattern:  --op verb key=value key=value ...      (quotes are optional)')
  seen = set()
  for name in sorted(OPERATIONS.keys()):
    fn = OPERATIONS[name]
    if fn in seen: continue
    seen.add(fn)
    aliases = sorted(k for k,v in OPERATIONS.items() if v==fn and k!=name)
    print()
    print(f'  {name.upper()}')
    if aliases: print(f'    aliases: {", ".join(aliases)}')
    doc = fn.__doc__ or '  (no documentation)'
    doc_lines = doc.strip().splitlines()
    # Find minimum indent of non-empty continuation lines
    body = [l for l in doc_lines[1:] if l.strip()]
    min_ind = min((len(l)-len(l.lstrip()) for l in body), default=0) if body else 0
    for i, line in enumerate(doc_lines):
      if i == 0:
        stripped = line.strip()  # first line: just strip surrounding whitespace
      else:
        stripped = line[min_ind:] if len(line) > min_ind else line.lstrip()
      if stripped:
        print(f'  {stripped}')
      else:
        print()


# ═════════════════════════════════════════════════════════════════════════════
# § CLI
# ═════════════════════════════════════════════════════════════════════════════

def _install_samples():
    """Copy bundled .dms samples to the XDG data dir, creating it if needed.

    Refreshes on version upgrade, not blindly on every run. Previously
    "never overwrite, ever" -- meant a fixed/improved bundled sample
    (box3.dms, across several fixes) could sit invisibly
    stale in a user's XDG dir forever, through every reinstall, with
    nothing telling them why what they were running didn't match what
    was shipped. But blindly overwriting on every run is also wrong: a
    user may be genuinely editing their own copy of a sample in place
    between upgrades, and that must survive.

    The balance: a small marker file (.samples_version) records which
    DM version last wrote the samples. Only when that stamp is behind
    the CURRENT __version__ does a sample get refreshed -- once per
    upgrade, never silently on every ordinary run in between.
    """
    import shutil
    samples_dir = _samples_dir()
    samples_dir.mkdir(parents=True, exist_ok=True)
    marker = samples_dir / '.samples_version'
    installed_version = marker.read_text().strip() if marker.exists() else None
    refresh = installed_version != __version__
    refreshed = []

    # Bundled sample .dms files live in assets/, inside this package
    # directory (dwarvenmodeller/dwarvenmodeller/assets/). Also check a
    # samples/ subfolder in case a future packaging layout uses that name.
    package_dir = pathlib.Path(__file__).parent
    candidates = list((package_dir / 'assets').glob('*.dms')) + \
                 list((package_dir / 'samples').glob('*.dms'))

    for src in candidates:
        dst = samples_dir / src.name
        if not dst.exists():
            shutil.copy2(src, dst)
        elif refresh:
            shutil.copy2(src, dst)
            refreshed.append(src.name)

    if refresh:
        marker.write_text(__version__)
    if refreshed:
        print(f"Note: refreshed {len(refreshed)} bundled sample(s) for v{__version__}: "
              f"{', '.join(sorted(refreshed))}. If you'd edited any of these in place, "
              f"that copy is now replaced by the updated bundled version -- keep your "
              f"own work under a different filename to avoid this on future upgrades.",
              file=sys.stderr)


def _finite_number(text, name):
    """A user-typed number that is really a number: not 'abc', not nan, not infinity."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number, got {text!r}.") from None
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {text!r}.")
    return value


def _oserror_text(e):
    """One plain line for file-system trouble: cannot access '<path>': <reason>."""
    target = f" '{e.filename}'" if getattr(e, 'filename', None) else ''
    return f"cannot access{target}: {e.strerror or e}."


def _project_text(filename):
    """README.md or LICENSE from their ONE source. In a source or editable checkout that is the file at the project root;
    in an installed copy it is the copy pip recorded in the package metadata when it built the package. Nothing is copied
    into the package folder, so there is nothing to drift (the README copy there had gone stale). None if neither is found."""
    root = pathlib.Path(__file__).resolve().parent.parent
    if (root / 'pyproject.toml').exists() and (root / filename).exists():
        return (root / filename).read_text(encoding='utf-8')
    try:
        from importlib import metadata
        dist = metadata.distribution('dwarvenmodeller')
        return (dist.metadata.get_payload() if filename == 'README.md' else dist.read_text('licenses/' + filename)) or None
    except Exception:
        return None


def _command_text(tokens):
    """The words typed after --op or --export, as the one command string the parser reads. None when the flag was not
    given. One word is used as it is (so a fully quoted command still works); several words are joined, each protected,
    so `--op zoom in 3` and `--op add type=text content="hello world"` need no outer quotes."""
    import shlex
    if tokens is None: return None
    return tokens[0] if len(tokens) == 1 else ' '.join(shlex.quote(t) for t in tokens)


def _is_flag(word, long_name, short_name=''):
    """True when a command-line word is this flag: its short name, its long name, or an abbreviation argparse accepts."""
    name = word.split('=', 1)[0]
    return word == short_name or (name.startswith('--') and len(name) > 2 and long_name.startswith(name))


def _export_list_text():
    """Every export format, one per line, each marked if this machine cannot make it. One place, used wherever formats are listed."""
    return '\n'.join(annotate_formats(sorted(set(EXPORT_FORMATS.keys()))))


def main():
    """The command-line entry point. File-system trouble (a missing folder, no permission, a full disk) is
    reported as one clear line instead of a Python traceback; everything else is handled inside _main."""
    try:
        return _main()
    except BrokenPipeError:                  # the reader (head, a pager) stopped reading: its choice, not a failure
        try: os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())    # so flushing at exit stays quiet too
        except (OSError, ValueError, AttributeError): pass
        return 0
    except OSError as e:
        print(f"Error: {_oserror_text(e)}", file=sys.stderr)
        return 1
    except ValueError as e:                  # DM's "clear message for the user" contract: never a traceback
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _main():
    parser = argparse.ArgumentParser(
        description='DwarvenModeller - headless stateless 3D modeller',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    parser.add_argument('--file',     '-f',
                        metavar='SCENE.dms',
                        help='Scene file to work with (.dms format)')
    parser.add_argument('--new',
                        metavar='NEWFILE',
                        help='Create a new empty scene file. The .dms extension is added automatically if not given.')
    parser.add_argument('--op',       '-o',
                        nargs='+', metavar='OPERATION',
                        help='Operation to apply. No quotes needed, for example: --op add type=sphere id=head radius=5, '
                             '--op move target=head up=2, --op zoom in 3, --op zoom -7. --list-ops lists them all.')
    parser.add_argument('--feedback',       nargs='?', const='', metavar='target=ID',
                        help='Print a spatial description of the scene in words. Optionally: target=<id> for detail on one object, '
                             'mode=skeleton for a compact table, mode=map to add a character grid of the layout')
    parser.add_argument('--list',           action='store_true',
                        help='List every object in the scene with its position and parent')
    parser.add_argument('--export',   '-e',
                        nargs='*', metavar='FORMAT',
                        help='Export the scene: --export png out=pic.png [size=N]. With nothing after it, lists the '
                             f'formats ({", ".join(annotate_formats(sorted(set(EXPORT_FORMATS.keys()))))})')
    parser.add_argument('--merge',    '-m',
                        metavar='FILE.dms',
                        help='Merge another .dms file into this scene (objects namespaced by filename)')
    parser.add_argument('--batch',    '-b',
                        metavar='OPS.txt',
                        help='Run a file of operations, one per line. Use a hyphen (-) to read from standard input')
    parser.add_argument('--strict',   action='store_true',
                        help='Used with --batch: stop on the first error and do not save')
    parser.add_argument('--no-save',        action='store_true',
                        help='Dry run: apply the operation and show feedback, but do not save the result')
    parser.add_argument('--up-axis',        default='Y', metavar='Y|Z',
                        help='Feedback display convention: Y (default, Y is up) or Z (Z is up, '
                             'for scenes modelled in Z-up space). Does not change geometry.')
    parser.add_argument('--undo',           action='store_true',
                        help='Undo the last operation: removes it from history and reverts the file')
    parser.add_argument('--list-ops',       action='store_true',
                        help='List every operation with a very short description (see --help-ops for the full reference)')
    parser.add_argument('--help-ops',       action='store_true',
                        help='Print the full operation reference')
    parser.add_argument('--license', '-l',  action='store_true',
                        help='Print licence terms')
    parser.add_argument('--support', '--issues', '-s', '-i',
                        action='store_true',
                        help='Print support and contact information')
    parser.add_argument('--philosophy', '-p', action='store_true',
                        help='Print the DwarvenModeller philosophy')
    parser.add_argument('--readme', '-r',   action='store_true',
                        help='Print the README')
    parser.add_argument('--version', '-v',  action='store_true',
                        help='Print the installed DwarvenModeller version and exit')
    parser.add_argument('--syscheck',       action='store_true',
                        help='Check this machine: which export formats work, what is missing, and how to fix it')
    parser.add_argument('--doctor',         action='store_true', dest='syscheck', help=argparse.SUPPRESS)   # the old name, kept hidden

    args = parser.parse_args()
    _install_samples()
    args.op = _command_text(args.op)                 # None, or the whole command as one string
    args.export = _command_text(args.export)         # None (not asked), '' (asked for the list), or the request

    print(version_banner())

    if args.version:
        return 0

    if args.syscheck:
        print(syscheck_report(EXPORT_FORMATS.keys(), __version__)); return 0

    if args.list_ops:
        print(list_ops_text()); return 0

    if args.help_ops:
        print_help_ops(); return 0

    if args.export is not None and not args.export.strip() and not (args.file or args.new):
        print(_export_list_text()); return 0         # a bare `dm --export` needs no scene to answer

    if args.philosophy:
        print(_PHILOSOPHY); return 0

    if args.readme:
        text = _project_text('README.md')
        print(text if text is not None else "README not found. See https://github.com/gitdwarf/DwarvenModeller")
        return 0

    if args.license:
        text = _project_text('LICENSE')
        print(text if text is not None else _LICENSE_TEXT)   # fallback: embedded copy (a test holds it equal to LICENSE)
        return 0

    if args.support:
        print('Support & contact:')
        print()
        print('  Bug reports and questions:')
        print('  https://github.com/gitdwarf/DwarvenModeller/issues')
        print()
        print('  Commercial licencing: USD $1,000 one-time fee per legal entity.')
        print('  Run --license for full terms.')
        print('  Payment: https://www.paypal.com/paypalme/gitdwarf')
        print()
        print('  Donations gratefully accepted at the same link.')
        return 0

    # No arguments -- show philosophy
    if not any([args.file, args.new]):
        print(_PHILOSOPHY); return 0

    if args.new:
        newfile = args.new if args.new.endswith('.dms') else args.new + '.dms'
        scene = Scene.new(); scene.save(newfile)
        print(f"Created new scene: {newfile}"); return 0

    if not args.file:
        parser.print_help(); return 1

    # Resolve file: auto-add .dms, search current dir then the samples dir
    def _resolve_scene_file(name):
        p = pathlib.Path(name)
        candidates = [p, p.with_suffix('.dms')] if p.suffix != '.dms' else [p]
        search_dirs = [_samples_dir(), _legacy_samples_dir()]
        for c in candidates:
            if c.exists(): return str(c)
        for search_dir in search_dirs:
            for c in candidates:
                s = search_dir / c.name
                if s.exists(): return str(s)
        return str(candidates[0])   # return best guess for error message

    resolved_file = _resolve_scene_file(args.file)
    if not os.path.exists(resolved_file):
        # Build helpful error with suggestions
        samples = list(_samples_dir().glob('*.dms')) + list(_legacy_samples_dir().glob('*.dms'))
        print(f"Error: '{args.file}' not found.", file=sys.stderr)
        print(f"Create it with: dwarvenmodeller --new {args.file}", file=sys.stderr)
        if samples:
            names = ', '.join(sorted({s.stem for s in samples})[:8])
            print(f"Available samples: {names}", file=sys.stderr)
        return 1
    args.file = resolved_file

    try:
        scene = Scene.load(args.file)
    except ValueError as e:
        print(f"Error loading '{args.file}': {e}", file=sys.stderr); return 1
    for note in scene.load_notes: print(f"Note: {note}", file=sys.stderr)

    # -- undo: replay history minus last entry ---------------------------------
    if args.undo:
        if not scene.history:
            print("Nothing to undo -- history is empty.")
            return 0
        removed = scene.history[-1]
        # Replay from scratch: fresh scene, all history except last.
        # Inject force=true into every op -- replaying known-good history,
        # intersection guards should not block it.
        ops_to_replay = [h.op for h in scene.history[:-1]]
        fresh = Scene.new()
        skipped = []                                    # (operation, why it could not be replayed)
        for op_str in ops_to_replay:
            try:
                verb, kwargs = parse_op(op_str)
                new_verb = current_op_name(verb, kwargs)    # an old scene written with a name that has since changed
                if new_verb != verb:
                    op_str = re.sub(r'^\s*\S+', new_verb, op_str, count=1); verb = new_verb
                kwargs.setdefault('force', 'true')  # bypass intersection guards on replay
                handler = OPERATIONS.get(verb)
                if not handler:
                    skipped.append((op_str, f"unknown operation '{verb}'")); continue
                handler(fresh, kwargs)
                fresh.history.append(HistoryEntry(op_str))
            except Exception as e:
                skipped.append((op_str, str(e)))
        if skipped:                                     # these are dropped from the saved history: say so
            print(f"Warning: {len(skipped)} earlier operation{'s' if len(skipped) != 1 else ''} could not be replayed "
                  f"and {'were' if len(skipped) != 1 else 'was'} dropped from the history, so the undone scene may "
                  f"differ from what you expect:", file=sys.stderr)
            for op_str, why in skipped[:5]:
                print(f"  {op_str}   ({why})", file=sys.stderr)
            if len(skipped) > 5:
                print(f"  ... and {len(skipped) - 5} more", file=sys.stderr)
        if not args.no_save:
            fresh.save(args.file)
            print(f"Undone: '{removed.op}'. Scene reverted and saved.")
        else:
            print(f"Undone: '{removed.op}'. (not saved -- --no-save)")
        return 0

    result = None

    def _expand_targets(kwargs):
        """If target=@tagname, return list of matching object IDs. Else return [target]."""
        t = kwargs.get('target', '')
        if not t.startswith('@'):
            return [t] if t else []
        pattern = t[1:]  # strip @
        matches = []
        for obj in scene.all_objects():
            # Match on tag value, type, or id prefix
            if (pattern in obj.tags or
                any(tag.startswith(pattern + '=') or tag == pattern for tag in obj.tags) or
                obj.type == pattern or
                obj.id.startswith(pattern)):
                matches.append(obj.id)
        if not matches:
            raise ValueError(f"No objects matched '@{pattern}'. "
                             f"Try a tag name, type name, or id prefix.")
        return matches

    def run_op(op_str):
        verb, kwargs = parse_op(op_str)
        handler = OPERATIONS.get(verb)
        if not handler:
            msg = f"Unknown operation '{verb}'." + (retired_op_note(verb) or did_you_mean(verb, OPERATIONS.keys(), n=1))
            msg += f" Valid: {', '.join(sorted(set(OPERATIONS.keys())))}."
            raise ValueError(msg)

        # Multi-target expansion: target=@tagname applies op to all matching objects
        if kwargs.get('target', '').startswith('@'):
            targets = _expand_targets(kwargs)
            results = []
            for tid in targets:
                kw = dict(kwargs); kw['target'] = tid
                results.append(call_op(verb, handler, scene, kw))
            scene.history.append(HistoryEntry(history_text(op_str)))
            return f"Applied to {len(targets)} objects ({', '.join(targets)}): {results[0] if len(results)==1 else str(len(results))+' results'}"

        r = call_op(verb, handler, scene, kwargs)
        scene.history.append(HistoryEntry(history_text(op_str)))
        return r

    if args.op:
        try:
            result = run_op(args.op)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr); return 1

    if args.batch:
        if args.batch == '-':
            lines_in = sys.stdin.read().splitlines()
        elif not os.path.exists(args.batch):
            print(f"Error: batch file '{args.batch}' not found.", file=sys.stderr); return 1
        else:
            try:
                with open(args.batch, encoding='utf-8') as f:
                    lines_in = f.read().splitlines()
            except UnicodeDecodeError:
                print(f"Error: batch file '{args.batch}' is not a text file (it must be UTF-8 text, one operation per line).",
                      file=sys.stderr); return 1
        ops = [l.strip() for l in lines_in if l.strip() and not l.strip().startswith('#')]
        errors = 0
        aborted = False
        for i, op_str in enumerate(ops, 1):
            try:
                r = run_op(op_str); print(f"[{i}/{len(ops)}] {r}")
            except ValueError as e:
                print(f"[{i}/{len(ops)}] Error: {e}", file=sys.stderr)
                errors += 1
                if args.strict:
                    print(f"Batch aborted at op {i} (--strict mode). Scene NOT saved.",
                          file=sys.stderr)
                    aborted = True
                    break
        if errors and not aborted:
            print(f"\n{errors} error{'s' if errors!=1 else ''} in batch.", file=sys.stderr)
        if aborted:
            return 1
        result = f"Batch complete: {len(ops)-errors}/{len(ops)} operations succeeded."


    if args.merge:
        if not os.path.exists(args.merge):
            print(f"Error: merge file '{args.merge}' not found.", file=sys.stderr); return 1
        try:
            other = Scene.load(args.merge)
        except ValueError as e:
            print(f"Error loading merge file: {e}", file=sys.stderr); return 1
        for note in other.load_notes: print(f"Note: {note}", file=sys.stderr)
        ns     = os.path.splitext(os.path.basename(args.merge))[0]
        result = merge_scenes(scene, other, ns)
        scene.history.append(HistoryEntry(f"merge {args.merge}"))

    exit_code = 0

    def _do_export():
        nonlocal exit_code
        _, ekwargs = parse_op('export ' + args.export)
        fmt = ekwargs.get('format') or ekwargs.get('_0', '')       # `--export png` or the older `--export format=png`
        if not fmt:
            if not set(ekwargs) - {'format'}:                      # nothing asked for but the list
                print(_export_list_text()); return
            print(f"Error: --export needs a format, for example: --export png out=pic.png. Available formats:\n{_export_list_text()}",
                  file=sys.stderr)
            exit_code = 1
            return
        fmt = fmt.lower()
        # Map format name to correct file extension
        _fmt_ext = {
            'povray': 'pov', 'pov': 'pov',
            'png': 'png', 'png_native': 'png', 'svg': 'svg', 'svg_trace': 'svg',

            'obj': 'obj', 'stl': 'stl', 'gltf': 'gltf', 'glb': 'glb',
            'x3d': 'x3d', 'css': 'html', 'css3d': 'html', 'html': 'html',
            'txt': 'txt', 'text': 'txt', 'braille': 'txt', 'spatial': 'txt',
        }
        ext = _fmt_ext.get(fmt, fmt)
        # Default output: basename of source file in CWD, not DMS dir
        try:
            cwd = os.getcwd()
        except FileNotFoundError:
            cwd = os.path.dirname(os.path.abspath(args.file)) or '.'
            print(f"Warning: current directory no longer exists, writing output next to "
                  f"'{args.file}' instead.", file=sys.stderr)
        default_out = os.path.join(
            cwd,
            os.path.splitext(os.path.basename(args.file))[0] + f'.{ext}'
        )
        out  = ekwargs.get('out', default_out)
        size = ekwargs.get('size', 512)        # run_export converts it and checks the range, with a clear message
        subs = int(ekwargs['subdivisions']) if 'subdivisions' in ekwargs else None
        try:
            message = run_export(scene, fmt, out, size, subdivisions=subs)
        except ValueError as e:
            print(f"Export error: {e}", file=sys.stderr)
            exit_code = 1
            return
        except OSError as e:
            print(f"Export error: {_oserror_text(e)}", file=sys.stderr)
            exit_code = 1
            return
        except MemoryError:
            print("Export error: not enough memory for this export. An image needs memory that grows with the square of its "
                  "size: the built-in renderer needs roughly 25 bytes per pixel (about 0.4 GB at size=4096, 1.6 GB at size=8192). "
                  "Try a smaller size, or use a ray-traced png (needs POV-Ray), which uses much less memory but is slower.", file=sys.stderr)
            exit_code = 1
            return
        except Exception as e:
            print(f"Export error ({type(e).__name__}): {e}", file=sys.stderr)
            exit_code = 1
            return
        # Every success message starts with 'Exported'; anything else is a refusal
        # or failure (missing vtracer, POV-Ray trouble, nothing visible...). Show
        # it either way: this used to be assigned to a local that nothing printed,
        # so a failed export looked identical to a successful one.
        if message.startswith('Exported'):
            print(message)
        else:
            print(message, file=sys.stderr)
            exit_code = 1

    def _do_feedback():
        tty = sys.stdout.isatty()
        fb_target = None
        fb_az = fb_el = None
        fb_mode = 'full'
        fb_view = 'top'
        if args.feedback:
            _, fkw = parse_op('feedback ' + args.feedback)
            fb_target = fkw.get('target') or fkw.get('id')
            if 'az'   in fkw: fb_az   = _finite_number(fkw['az'], 'az')
            if 'el'   in fkw: fb_el   = _finite_number(fkw['el'], 'el')
            if 'mode' in fkw: fb_mode = fkw['mode']
            if 'view' in fkw: fb_view = fkw['view']
        # --up-axis Z: rotate el by +90 so Z appears as vertical in ANSI render
        up_axis = args.up_axis.upper() if args.up_axis else 'Y'
        if up_axis == 'Z':
            fb_el = (fb_el if fb_el is not None else scene.active_viewpoint().el) + 90.0
        # Temporarily override viewpoint for feedback only (no file write)
        if fb_az is not None or fb_el is not None:
            vp = scene.active_viewpoint()
            orig_az, orig_el = vp.az, vp.el
            if fb_az is not None: vp.az = fb_az
            if fb_el is not None: vp.el = fb_el
            print(generate_feedback(scene, tty=tty, target_id=fb_target,
                                    mode=fb_mode, view=fb_view))
            vp.az, vp.el = orig_az, orig_el
        else:
            print(generate_feedback(scene, tty=tty, target_id=fb_target,
                                    mode=fb_mode, view=fb_view))

    # Dispatch --export and --feedback in the order they appear on the
    # command line, so a failure in one does not skip or precede the other.
    _ordered = []
    for i, tok in enumerate(sys.argv[1:]):
        if _is_flag(tok, '--export', '-e'):
            if args.export is not None and not any(name == '_do_export' for name, _ in _ordered):
                _ordered.append(('_do_export', _do_export))
        elif _is_flag(tok, '--feedback'):
            if args.feedback is not None and not any(name == '_do_feedback' for name, _ in _ordered):
                _ordered.append(('_do_feedback', _do_feedback))
    # Fallback: if either flag was set but not found in argv scan (e.g. combined
    # short forms), run export then feedback in the original default order.
    seen_names = {name for name, _ in _ordered}
    if args.export is not None and '_do_export' not in seen_names:
        _ordered.append(('_do_export', _do_export))
    if args.feedback is not None and '_do_feedback' not in seen_names:
        _ordered.append(('_do_feedback', _do_feedback))

    for _, fn in _ordered:
        fn()

    if args.list:
        if scene.title: print(f"Title: {scene.title}")
        if scene.description: print(f"Description: {scene.description}")
        all_objs = scene.all_objects()
        if not all_objs:
            print("Scene is empty.")
        else:
            print(f"{'ID':<30} {'TYPE':<14} {'WORLD POSITION':<28} PARENT")
            print('-' * 80)
            for obj in all_objs:
                wp     = scene.world_pos(obj)
                parent = scene.find_parent(obj.id)
                ps     = f"child of {parent.id}" if parent else "(root)"
                pos    = f"({wp.x:.1f}, {wp.y:.1f}, {wp.z:.1f})"
                print(f"{obj.id:<30} {obj.type:<14} {pos:<28} {ps}")

    if result:
        print(result)

    should_save = (args.op or args.merge or args.batch) and not args.no_save
    if should_save:
        scene.save(args.file)

    # --no-save = dry-run: automatically show feedback so you can see the result
    # before deciding to re-run without --no-save to commit.
    if args.no_save and (args.op or args.merge or args.batch) and not args.feedback:
        print()
        print(generate_feedback(scene, tty=sys.stdout.isatty()))

    return exit_code


if __name__ == '__main__':
    sys.exit(main())
