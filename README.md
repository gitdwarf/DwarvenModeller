# DwarvenModeller

**Headless, stateless 3D clay modeller. Part of the [DwarvenSuite](https://github.com/gitdwarf).**

Text-first. No GUI. No viewport. No mouse required.
Human artists, including blind artists, and AI instances use the same interface.
Accessibility is not a feature -- it is the architecture.

## Philosophy

- **Digital clay, not CAD** -- think in shapes and relationships, not vertices and edge loops
- **Stateless** -- every operation is a single command; no persistent process, no session state
- **Text-first** -- all feedback is readable by screen readers, AI instances, and humans equally
- **Headless** -- runs anywhere: terminal, cron, AI tool calls, CI pipelines

## What it does

Model in 3D using plain text operations. Each `--op` transforms the scene and saves.
`--feedback` tells you where everything is in human spatial language.
Export to POV-Ray, PNG, SVG, OBJ, STL, glTF, and more.

## Finding your way around

DwarvenModeller explains itself: everything you need is in the program.

    dm --list-ops       every operation, one short line each
    dm --help-ops       the full reference for every operation, with examples
    dm --help           the command-line switches
    dm --readme         this file
    dm --philosophy     why it works the way it does
    dm --syscheck       what works on THIS machine: export formats, what is missing, how to fix it
    dm --export         with nothing after it, lists the export formats

Directions are as YOU see the scene; `dm --help-ops` opens with the compass rule. Check with `--feedback` after every
operation: it is how you know where things are, in words. A command that is refused says what is wrong and how to fix it,
and changes nothing, so it is always safe to correct it and run it again.

## Reading the report

`--feedback` describes every object in words: what it is, `Size` (how far it reaches from its centre), `Dimensions` (its
real radius, or width, height and depth), `World position`, and `Felt position` from YOUR side ("above centre, to your
left, near side"), then how the objects relate. `--feedback target=<id>` gives one object; `mode=skeleton` gives a compact
table and `mode=map` adds a character grid of the layout. A shape that is cut, carved or hollow says so in words, and a
hidden cutter is described as empty space.

## The scene file

A `.dms` file holds both the scene as it is now and the history of the operations that made it. DM reads the scene, not
the history, when it loads. But `--undo` rebuilds the scene by replaying the history without its last operation, so a
position you changed by editing the file by hand is lost at the next `--undo`: make changes through operations. Because
that replay runs through the DM you have installed, a scene made by an older DM can come out differently after an undo
where an operation has since been corrected (CHANGES.md says which).

A scene can carry its own title and description inside the file, so a scene is more than its filename:
`title text="A little vase"` and `description text="Tall and thin, with a flared lip."` (empty text clears it). They are two
optional fields, each one paragraph, and a file without them loads exactly as before. `--feedback` and `--list` say them first,
and the SVG, glTF, X3D, OBJ and POV-Ray exports carry them.

## Installation

    pip install dwarvenmodeller

Or from source:

    git clone https://github.com/gitdwarf/DwarvenModeller.git
    cd DwarvenModeller
    pip install -e .

Requires Python 3.10+. The command is `dwarvenmodeller`, or `dm` for short.

Some export formats need things pip cannot always provide. `png` and `svg` use POV-Ray, a separate program
(`sudo apt install povray` / `brew install povray`); without it `png` falls back to a lower-quality built-in
renderer and tells you so, and `svg` says exactly what is missing. `svg` also needs `vtracer`, which pip
installs for you. `braille_render` needs `braille-art`, which pulls in numpy and OpenCV, so it is optional:
`pip install "dwarvenmodeller[braille]"`. Shapes that are hollowed, scooped, pressed or sliced are cut open in STL, OBJ,
glTF and the built-in pictures by the small package `manifold3d`, which DM installs for you. Run `dm --syscheck` to see
what works on this machine.

## Quick start

    # Create a new scene
    dwarvenmodeller --new mysculpt

    # Add shapes
    dwarvenmodeller --file mysculpt.dms --op "add type=sphere id=head radius=10"
    dwarvenmodeller --file mysculpt.dms --op "add type=cube id=body width=6 height=8 depth=5 fill=coral"

    # Check what you have
    dwarvenmodeller --file mysculpt.dms --feedback

    # Move things
    dwarvenmodeller --file mysculpt.dms --op "move target=body down=5"

    # Export
    dwarvenmodeller --file mysculpt.dms --export png out=mysculpt.png

    # Load a sample scene
    dwarvenmodeller --file aldric --feedback

## Sample scenes

Seven ship with DM. They are copied to `$XDG_DATA_HOME/dwarvenmodeller/samples/` (`~/.local/share/dwarvenmodeller/samples/`
unless that is set) on first run, and again whenever DM's version changes, so keep your own work under another name. Load one
by name: `--file aldric`.

- `aldric.dms` -- 30-object face sculpture, all primitive types demonstrated
- `aldric-test.dms` -- a variant of the same face, with other colours and placements
- `bench.dms` -- calibration scene, all 6 cardinal directions labelled
- `benchmark.dms` -- a centre with a shaft and a tip in each of the six directions (export regression testing)
- `benchmark-text.dms` -- the six directions marked with text labels
- `box3.dms` -- DwarvenArchive icon: open box with documents
- `box3_legacy.dms` -- the box built from separate panels and hinges (the legacy version)

## Operations

    dm --list-ops       every operation, one short line each
    dm --help-ops       the full reference

## Shapes

    sphere  cube  cylinder  cone  capsule  torus  plane  prism
    icosahedron  tetrahedron  octahedron  dodecahedron  text  null

`prism` is the general-purpose swept/twisted/curved tube primitive --
straight rods, tapered vases, twisted-torus closed loops, genuine
Mobius bands, and Klein-bottle-family constructions are all
compositions of `prism` plus a handful of ops (see Operations below):
`twist`, `curve`, `taper`, `open`, `punt`, `pierce`, `bend`, `weld`
(aliases: `fuse`, `merge`). `weld` always produces exactly one seamless
piece, like welding steel -- `weld target=<id>` closes a single prism's
own two ends into a loop (what used to be the separate `merge` op);
`weld target=<id> to=<id2>` joins two different objects into one. No
dedicated "mobius" or "klein_bottle" primitive exists -- these are
emergent, not hardcoded, matching the digital-clay philosophy.

NOTE on orientability, precisely: `prism`'s DEFAULT cross-section is a
closed regular polygon (`sides`/`radius`), and self-weld's gluing on a
closed polygon is rotation-only, which is always orientable (verified)
-- twist+curve+weld on a closed polygon produces twisted TORI, never a
genuine Mobius band, regardless of twist angle or side count. `bend`
(see Operations) builds a genuinely OPEN cross-section instead -- an
arbitrary polyline with two free ends, most simply a flat two-point
ribbon -- and twist+curve+weld on an OPEN cross-section is a real
Mobius construction: verified non-orientable at an odd half-twist
(180, 540, ...), verified orientable again at an even one (360, 720,
...), matching the classical rule, checked against DM's own edge-
adjacency orientability checker (`tools/orientability_check.py`) across
multiple segment counts and ribbon widths, not just one lucky case.

## Exports

    png  png_native  povray  svg  obj  stl  glb  gltf  x3d  braille  spatial  txt

STL and OBJ cannot hold a camera, so the view is written beside them as `NAME.camera.json`: the camera position (`cam`), the
point it looks at (`look_at`) and its `up` direction, in the same axes as the mesh. You are the fixed point and the scene turns,
so the view travels with the model. glTF, GLB, X3D and POV-Ray carry their camera inside the file.

## Python API

```python
import dwarvenmodeller as dm

scene = dm.Scene.load('mysculpt.dms')
dm.op_add(scene, {'type': 'sphere', 'id': 'head', 'radius': '10'})
print(dm.generate_feedback(scene, tty=False))
dm.export_png_native(scene, 'preview.png', size=512)
scene.save('mysculpt.dms')
```

## Part of DwarvenSuite

All tools follow the same philosophy: small, fast, correct, as few dependencies as possible.

## Author

thedwarf -- gitdwarf

## Support / Tip Jar

If you find DwarvenModeller useful, you can support the project:

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue?logo=paypal)](https://www.paypal.com/paypalme/gitdwarf)

## Licence

**Individual use: free.** Use it, sell what you make with it, no payment needed.

**Business/entity use: USD $1,000 one-time fee.**
Any company, LLC, sole trader, or other legal entity must purchase a commercial licence.
Pay via PayPal: https://www.paypal.com/paypalme/gitdwarf

Questions: https://github.com/gitdwarf/DwarvenModeller/issues

Run `dwarvenmodeller --license` for full terms.
