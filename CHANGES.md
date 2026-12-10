# DwarvenModeller Changelog

## 0.9.45 (2026-12)

**A carved scene now explains itself when manifold3d is installed but no longer works with DM.**

- **What was wrong:** if manifold3d changed under DM, exporting anything hollowed or cut ended in a raw Python error such as
  `Export error (RuntimeError): ...`, with nothing to say what to do. (`dm --syscheck` already named the problem since 0.9.44.)
- **What it does now:** DM asks manifold3d the same cube question `--syscheck` asks. If the library fails it, the export says so in plain
  words, names the reason, and points to `dm --syscheck`. It then does what it already does when manifold3d is missing: an STL is
  refused (a printer would print the hollow solid), other formats say so once on stderr and export the cavity as a second solid, and
  the built-in pictures stay quiet as before.
- **DM's own mistakes stay visible:** the explanation only appears when the library really fails that question. If the library is fine
  and something else goes wrong, you still get the real error.
- **One home:** the manifold3d check now lives next to the code that carves, and `--syscheck` uses it from there.
- *Upgrading:* nothing to do. With a working manifold3d nothing changes (all seven bundled samples load, replay and export with no
  differences).

## 0.9.44 (2026-12)

**`dm --syscheck` now tells the truth about a library that is installed but no longer works with DM.**

- **What was wrong:** `--syscheck` only asked whether vtracer and manifold3d could be imported. On 0.9.42 with the newest libraries it
  printed `OK` for both while `--export svg` crashed and everything that carves failed. The "Cannot export" messages send you to
  `--syscheck`, which then said all was well.
- **What it does now:** it asks each library the real question. For vtracer: which call does it offer (DM knows two). For manifold3d: can
  DM's own carving code build a solid from a cube. A library that fails is shown as `BROKEN`, with the reason and a fix, and is no longer
  listed as `OK`. A library that is simply missing is still `MISSING`, as before.
- **`--export svg`** with a vtracer that offers neither call now stops before the slow render and says so in plain words, instead of
  failing with a Python error afterwards.
- **One home for the question:** which call vtracer offers is decided once, in `capabilities.py`, and the SVG exporter and `--syscheck`
  both use it. Nothing here reads a version number: the library is asked what it can do.
- *Not covered yet:* a hollowed or cut scene exported with a manifold3d that is installed but broken still reports the raw library
  error rather than plain words. `--syscheck` does name the problem.
- *Upgrading:* nothing to do. With working libraries `--syscheck` looks exactly as before (all seven bundled samples load, replay and
  export with no differences).

## 0.9.43 (2026-12)

**DM works again on a fresh install. Two of the libraries it uses released new major versions, and DM did not understand them.**

- **Carving:** with manifold3d 4 (the current release), carving stopped with `Not manifold`: `hollow`, `press`, `slice` and `scoop`
  failed, and so did the STL, OBJ, X3D and POV-Ray output of a carved shape. A hollowed cube could not be exported to STL at all. DM now
  reads manifold3d 4 and still reads 3.x. A shape that really is open (a prism with an end left off, say) is still refused in plain words, with
  either version.
- **`--export svg`:** with vtracer 1.0 it failed with `module 'vtracer' has no attribute 'convert_image_to_svg_py'`. DM now makes the call
  vtracer 1.0 expects and still makes the old call for vtracer 0.6. The traced picture is the same: rendered both ways, 0 of 262,144
  pixels differ. vtracer 1.0 writes the file's markup a little differently (the same curves, with each path's offset folded into the path
  instead of a `transform` attribute), so a program that reads the SVG text rather than drawing it may notice.
- **Checked:** the whole suite (346 checks) passes on manifold3d 4.0.0 with vtracer 1.0.0 and on manifold3d 3.5.5 with vtracer 0.6.15.
  Three new checks cover the two library changes. A hollowed cube exports 24 triangles on both.
- *Upgrading:* nothing to do. All seven bundled samples load, replay and export exactly as before (no differences).

## 0.9.42 (2026-12)

**A scene can carry its own title and description inside its file.** Until now a scene was only its filename.

- **Two new operations:** `title text="A little vase"` and `description text="Tall and thin, with a flared lip."`. Each is optional and
  separate; `text=""` clears it. Each is one paragraph: line breaks become spaces (an XML attribute cannot hold a line break through a
  save and load, so this is a stated rule and not an accident). Quotes, angle brackets, ampersands and accents all survive a save, a
  load and `--undo` (checked through the real command line).
- **Where they live:** as two attributes of the file's existing `<metadata>` element, so the file format is unchanged. Measured on the
  shipped 0.9.34: it loads such a file and keeps both through its next save, whereas new `<title>` and `<description>` elements would
  have been silently dropped by it.
- **Where they show:** first in `--feedback` and `--list` (`Title: ...`, `Description: ...`), and in the exports that have a place for them:
  SVG (as `<title>` and `<desc>`, the first children of the picture, which is where a screen reader looks; all three SVG writers),
  glTF and GLB (the scene name, and the description in the asset), X3D (`<meta name="title">` and `description`), and OBJ and POV-Ray
  (header comments). All the XML outputs were parsed strictly with the awkward characters in them.
- *Upgrading:* nothing to do. A scene without a title or description loads, reports and exports exactly as before (checked on all seven
  bundled samples: no differences). An older DM that opens a titled file keeps the title and description through its next save, but may
  turn a line break in a description into a space.

## 0.9.41 (2026-11)

**DM now carries all of its own instructions, and a test stops its README drifting from the program.**

- **What was missing is now in DM, each fact in one place.**
  - `--help-ops` now says the axes are LEFT-handed (at yaw 0, +X right, +Y up, +Z away from you), in its compass section.
  - The README gains **Finding your way around** (`--list-ops`, `--help-ops`, `--help`, `--readme`, `--philosophy`, `--syscheck`,
    `--export`), **Reading the report**, and **The scene file**: a `.dms` holds the scene and its history, load reads the scene, and
    `--undo` replays the history, so a hand edit is lost at the next undo (measured: a position hand-edited to 9.0 came back as 5.0).
- **The README was stale, and is fixed.** It said the samples live in `~/.dwarvenmodeller/samples/` (the program uses
  `$XDG_DATA_HOME/dwarvenmodeller/samples/`), listed 4 of the 7 samples, left scoop and slice out of the sentence about shapes being
  cut open, and had its Installation block out of order (`Or from source:` was followed by an unrelated paragraph).
- **Drift is now a failing test.** Every `--switch` the README or `--help-ops` names must exist in `--help`; every shape type and every
  bundled sample file must appear in the README; and the README's samples directory must be the one the code really uses.
- *Upgrading:* documentation only; nothing about a scene or an operation changes. No bundled sample changes (fingerprinted: none).

## 0.9.40 (2026-11)

**Two new operations, `scoop` and `slice`, and the report now says in words what is cut and what is empty space.**

- **`slice target=<id> [from=up|down|left|right|away|towards] [at=N] [as=<id>] [gap=N]`** cuts a shape in two with a wire, like clay.
  The piece on the side the wire came from becomes a shape of its own, named `<id>_top`, `_bottom`, `_left`, `_right`, `_far` or `_near`
  (or `as=`); the original keeps the other side; `gap=` slides the cut-off piece away so you can see both. Any closed shape. Each cut is
  a plane stored on the shape as a tag, `clip=nx:ny:nz:d`, in the shape's OWN frame, so it follows the shape when it moves, turns or is
  scaled (checked on a shape stretched differently on each axis and turned: 1400, as it must be). Measured on a radius-5 ball cut 1
  above the middle: 336.588 + 182.505 = the whole ball, to 1e-6; a cut face of a 10-cube is exactly 100.0000. A hollowed or scooped
  shape is cut with its hollow and both pieces keep one. Parts attached to the shape stay with the original. Slice a piece again for more.
  The answer says how much each piece holds. There is deliberately no `unslice` command.
- **`scoop target=<id> radius=R [from=...] [depth=N] [as=<id>]`**, or **`scoop target=<id> with=<id> ...`** to use any shape you made
  (a cube makes a notch, a cylinder a hole). The tool is placed on the real surface straight out from the shape's centre and sunk in
  `depth=N` (a ball goes in to its middle by default); it then becomes EMPTY SPACE, hidden inside the shape as `hollow` does it, so it
  moves, turns and scales with it. The carved volume matches the textbook two-balls formula to 4%; a 1.5-radius drill 7 deep removed
  48.2 (the exact cylinder is 49.5, the polygon sits just inside).
- **`from=` for these two means the nearest axis.** Under the default view, "up" on the screen is tilted 25 degrees from vertical, so
  following it slanted every cut and put a scoop on the far EDGE of a cube's top. Both now go square across the nearest axis, out from
  the shape's centre: `from=up` cuts level and digs into the middle of the top, at any viewpoint where the screen's up is mostly
  vertical. (When you look steeply down, the screen's up is mostly along the table, and that is what it follows.)
- **The report says it in words.** A cut shape: `Cut flat: the part lying straight up past a plane 1.00 from its centre that way is
  gone.` A hollow's cavity or a scoop's tool: `Empty space cut out of 'b' (it is not drawn or printed).` A carved shape: `Carved by 'b_scoop'.`
  (Before, a hollow's cavity was listed as an ordinary ball.)
- **The pictures and exports.** Every mesh export and both picture routes show the cuts. A cut shape is drawn from its carved triangles,
  whatever its type. A cut that cannot be made (no `manifold3d`) leaves the whole shape drawn and says so; the operations still work and
  say what to install. A welded shape cannot be cut (the plane would cut the whole welded group) and the message says so.
- **Smaller:** the "is not a closed solid" message now ends "so it cannot be carved or cut" (it said "a cavity cannot be subtracted").
  `clone`, `mirror` and `slice` share one tag-retargeting rule. Tags carry no negative zero.
- *Upgrading:* an older DM loads a file with `clip=` tags, keeps them through a re-save, and shows the whole shapes (nothing is lost).
  `scoop` and `slice` sizes inside a shape are in the shape's own units, like `hollow`'s wall. A tool you bring with `with=` is
  turned to match the shape. No bundled sample changes (fingerprinted: no differences).

## 0.9.39 (2026-11)

**Scene files made by an older DM are brought up to date as they load: a hollowed shape in them now keeps its hollow when moved.**

- **What was wrong:** a file saved before 0.9.38 keeps the hollow's cavity as a top-level object. It loaded and carved as before
  (hollow ball, volume 253.317) but moving the ball gave 519.093: the hollow silently vanished.
- **What happens now:** on load, every hidden cutter that is not already inside its shape is moved under it, keeping its exact world
  position and turn. It uses the carve code's own rule for a hidden cutter, so a pressed part (a visible shape) is never touched. Checked
  on the real file saved by the shipped 0.9.34: the load says `Note: 'b_cavity' now sits inside 'b' ...`, moving the ball keeps
  253.317, and the file saved afterwards has the cavity nested inside the ball. A turned and moved open vessel keeps its world
  position to 1e-6 and its carved volume exactly.
- **Only when it can be kept exact.** If the shape or the cavity is scaled, they are turned differently, they are not beside each other, or
  a saved pose names the cavity, it is left as it was and the load says why (and to hollow it again).
- **In memory until saved:** the migration happens as the file loads; the file on disk keeps its old layout until it is next saved
  (so `--no-save` and read-only commands never rewrite it). Running it twice changes nothing.
- *Upgrading:* nothing to do. A file with no hollow, and every file made by 0.9.38 or later, loads without a note. No bundled sample
  changes (fingerprinted: no differences).

## 0.9.38 (2026-11)

**A hollowed shape keeps its hollow when you move, scale, turn, clone or mirror it.**

- **What was wrong:** `hollow` made its cavity a separate top-level object, and the cavity is empty space, so nobody could see it
  was left behind. Hollow ball (radius 5, wall 1), STL volume: as made 253.317; moved to x=20 **519.093** (solid: the hollow silently
  vanished); scaled x2 afterwards 3886.965 (the right answer is 8 x 253.317 = 2026.5, the old small cavity stayed); hollowed AFTER being
  scaled x2 also 3887.0. A hollow cube turned 45 degrees: 501.807 instead of 488, the cavity unturned and breaking the wall.
- **What happens now:** the cavity is a child of its shape, concentric in the shape's own frame, so move, scale and turn all carry it.
  All of those now give the right volume (253.317 stays 253.317; scaled x2 gives 2026.5; the turned cube stays 488.0), including an open
  vessel moved and turned, and a hollowed shape inside a moving group. Deleting the shape deletes its cavity (it used to leave an orphan).
- **`clone` and `mirror` of a hollowed shape.** Fixing the above exposed that a copy kept pointing at the ORIGINAL's cavity, and with the
  cavity now copied too, both balls lost their hollow (1038.185, two solid balls). Caught by measuring the clone before release.
  Under 0.9.34 the clone was simply solid (original hollow, clone solid: 772.410). Both now copy their cavity and retarget `deformed_by=`
  and `pressed_into=` to it (one shared helper): hollow ball plus its clone = 2 x 253.317 = 506.634, original untouched.
- *Upgrading:* `wall` is now in the shape's own units (a shape scaled 2 with `wall=1` has a wall of 2); it was unscaled before, which is
  why a scaled shape got a wrong wall. A scene file made by an older DM keeps its top-level cavity: it loads and carves exactly as before
  (measured: 253.317), and moving its shape still loses the hollow until the shape is hollowed again or the file's history is replayed
  (`--undo` re-runs `hollow`, so it rebuilds with the child cavity). Nothing is migrated silently. No bundled sample is affected
  (fingerprinted: no differences).

## 0.9.37 (2026-11)

**`snap` and `measure` now work on the real shapes, not their bounding spheres.** (Found while fixing `press`.)

- **`measure` told the truth about nothing but spheres.** Two 10-unit cubes whose faces are really 2.0 apart were reported as
  "overlapping by 5.321 units". It now says what the shapes do: `Surfaces: 2.000 units apart at the nearest point (not touching)`,
  or `overlapping (the solids share space)` with how deep along the line between the centres, or `touching`. The nearest distance
  is exact (a corner against a face, or an edge against an edge); the overlap test is the same exact one DM already used. On 20,480-triangle
  spheres it takes 0.3 s. A shape with no surface (a group, a hinge) is measured by its bounding sphere and the answer says so.
  `measure` and `press` now check each other: a ball pressed `depth=1` into a cube measures as overlapping by 1.000.
- **`snap` left non-spherical shapes floating.** It used the pressed shape's bounding radius, and treated every flat-faced polyhedron,
  torus and prism as a sphere. A 5-unit cube snapped onto a ball ended 1.83 off it; a ball snapped onto an octahedron face 2.12 off.
  It now uses the nearest point on the real surface and the snapped shape's real reach back toward it. Measured on sphere, cube,
  cylinder, octahedron, tetrahedron, dodecahedron, capsule and torus, from straight above and diagonally: the real surfaces touch
  (under 0.05, the hair a tessellated ball sits inside its radius). `gap=` still adds clearance.
- **`--undo` on the bundled sample `benchmark-text.dms`** rebuilt six labels 4 to 10 units from where the file shows them, because its
  history did not match its saved positions The history now matches the file; the model you see is unchanged.
- **No bundled sample changes.** All seven were fingerprinted (report, STL, OBJ, POV; as loaded and after a full history replay) before
  and after: identical, apart from that one undo fix. None of their histories uses `snap`, `press`, `dent` or `measure`.
- *Upgrading:* a scene file keeps its saved positions. But `--undo` REPLAYS a scene's whole history through the current code, so a
  scene whose history contains `snap`, `press`, `dent` or `attach surface=true` on anything but a sphere, a cube or a cylinder will
  rebuild with the shapes at the real surface (the old gap closes). `attach surface=true` onto a flat-faced polyhedron, a torus or a
  prism now lands on its real surface too. `measure` wording changed: it no longer prints `Radii:` or `Surface contact:`.
- *Known limit:* `snap` works along one contact line. A flat-faced shape snapped onto a curved one from a spot where the nearest
  point is not unique (a cube straight above the hole of a torus) can still not rest flat.

## 0.9.36 (2026-11)

**`press` and `dent` now stop at the real surface, so `depth=1` is one unit of overlap on a cube, a cylinder or any other shape.**
(Found by pressing a ball into a cube and measuring; the help text promised `depth=0` was "the same as snap".)

- **What was wrong:** both worked out the stopping distance from the two shapes' BOUNDING spheres, which is the surface only for a
  sphere. A ball pressed `depth=1` onto the top of a cube hung 2.66 units clear of it (a cylinder 1.07), `depth=0` left it
  3.66 above where `snap` puts it, and the answer still said `Penetration: 1.000`. A ball that floats off the face carves no
  socket, so the clay was silently wrong. Sphere on sphere (an eye in a skull) was always exact, which hid it.
- **What happens now:** the line from the centre of `into` to the pressing shape is followed to where it really leaves `into`, and
  the pressing shape's own reach back along that line is used (half a cube's side when a face leads, the radius of a ball).
  Measured on sphere, cube, cylinder, cone, octahedron, icosahedron and capsule, straight and diagonal: real overlap 1.00 for
  `depth=1` every time. The `Penetration:` figure is now the real one. A shape with no surface to measure (a group, a hinge)
  keeps the old bounding-sphere distance and the answer says so.
- **One rule in one place:** `press` and `dent` had two copies of the same arithmetic; both now call one function.
- **New in the surface code (no new operation):** `reach_along` (where a line from a centre leaves a shape) and `extent_toward`
  (how far a shape reaches a direction), pure geometry on triangles.
- *Upgrading:* a scene file keeps the positions it was saved with, so nothing moves on its own. Running `press` or `dent` again on a
  shape that is not a sphere now puts the pressing shape at the real surface: a script that used a large `depth` to make up for
  the old gap will now go that much too deep. Sphere on sphere gives the same result as before.
- *Still open, found the same way:* `snap` (a 5-cube snapped onto a sphere floats 1.83 off; a ball onto an octahedron face 2.12) and
  `measure` (two cubes really 2.0 apart are reported as overlapping by 5.321).

## 0.9.35 (2026-11)

**A carved cube, tetrahedron, octahedron, dodecahedron, icosahedron or prism is no longer missing from the POV-Ray picture.**
(Found by looking at a rendered scoop: it was blank.)

- **What was wrong:** the POV-Ray picture (`--export png`, `pov`, `povray`) of a shape carved by `hollow`, `press` or a
  carve tag drew NOTHING for those six shapes (a hollowed cube painted 0 of 16,796 pixels); a cube with a ball pressed into it
  showed only the ball. POV-Ray can only subtract solids, and these shapes are written as `mesh2`, which is a set of patches
  (the cube is even three of them). Sphere, cylinder, cone, torus and capsule are native solids and always worked.
- **What happens now:** a carved shape that is written as `mesh2`, or that is carved by one, is carved on triangles (the same
  carve the STL, OBJ and glTF exports already did) and written as ONE closed mesh. A hollowed shape now paints exactly what the
  plain one paints (measured for all six); a scooped cube shows its pit; a pressed ball sits in its socket. Native shapes keep
  POV-Ray's own `difference{}`, unchanged.
- **Nothing in a scene file changes**, and the STL, OBJ, glTF, X3D and built-in pictures are untouched.
- *Upgrading:* the picture text for those six shapes no longer has a `difference {` block; it has a comment
  `// <id> (carved by: <cavities>)` and one `mesh2`. Without `manifold3d` (a DM dependency) or with a carved shape that is not a
  closed solid, DM falls back to the old `difference{}` for it, so the picture is no worse than before.
- *Not tested:* a scene that carves both a cube and a shape that is not a closed solid (the fallback is for the whole scene).

## 0.9.34 (2026-11)

**The default report fits a line a Braille display can pan: no line over 78 characters (it was 493), and the overlaps are short.**
(A Braille display shows one line of usually 40 cells; the report had 133 lines over 78 characters.)

- **Overlap pairs, 117 of the 133 long lines, are short and front-loaded:** `  'skull' and 'neck': 4.62 units deep (25%), same subtree.`
  (about 55 characters instead of 126), with the two names and the depth first. A count line leads:
  `Overlapping pairs (117): 116 normal, 1 clay contact.`
- **What may need your attention comes first.** Clay contact (two shapes pressing into each other with no relationship) and explicit
  intersections are listed under their own one-line headings BEFORE the routine overlaps (parts of one subtree, or one merge_group
  or blob_group). The hint about `press`, `merge_group` and `blob_group` is said once, not on every pair.
- **Repeated tags are grouped:** `deformed_by=a, b, c` instead of the key said 29 times (this made a 493 character line).
- **Every other long line wraps at word boundaries** (children list of 360 characters, the view-model paragraph, size and history lines),
  continuation lines indented two more. One shared step does it. **The character grid (`mode=map`), the ANSI render and the skeleton
  TABLE are not wrapped**, because wrapping a drawing or a table row would wreck it.
- **Wrapping loses nothing: a test requires that only line breaks move** (the wrapped report has exactly the same words, in the same
  order, as the unwrapped one).
- *Upgrading:* the overlap lines have a new wording (`units deep` instead of `penetration ... units`; `same subtree` instead of
  `normal -- objects share a common ancestor (same subtree)`), so anything that parsed those lines must change. A phrase that used to be on
  one line may now span two.
- *Still open:* the skeleton is a fixed 96 column table (32 rows over 78); a table is poor on a Braille display too. Left as a table on purpose
  for now.

## 0.9.33 (2026-11)

**New: `pluck` and `flock`, pulling clay out of a surface as strands (hair, fur, grass), on any shape.** Both are composed from
parts DM already had (a prism that tapers and curls, `clone`, `attach`'s surface placement), so no new kind of object and no change to
the file format: an older DM opens the files and shows the strands as ordinary prisms.

    pluck target=head from=up length=2          one strand, rooted where the surface faces up, same colour as the clay
    pluck target=head from=right fill=#aa2222   a whisker from the right, in red
    flock target=lawn count=400 from=up fill=#3f8f3a      400 blades of grass, a group
    flock target=head count=150 from=up spread=70 length=2     hair over the top of a head
    flock target=box count=25 item=pebble       scatter copies of a shape you made

- **`pluck`** pinches one strand out at the point of the surface that faces `from=` (up, down, left, right, away, towards, as you see
  the scene; up if you do not say; the middle of a flat face). It stands out along the surface, tapers to a point, curls a little
  (`curl=`, a fraction of a full circle, 0 is straight) and takes the clay's own colour unless you give `fill=`. `length=` defaults to
  a quarter of the shape's size. Then `pull` it longer. The strand is a child of the shape, so it moves with it.
- **`flock`** scatters `count=` (1 to 1000) strands, or copies of `item=<id>`, uniformly by area over the surface, so a cube gets
  strands on all six faces in proportion to their area, not only the round parts. Without `from=` they cover the whole surface; with
  it, only the cap within `spread=` degrees (60 if you do not say) of that direction. They are one group, `<target>_flock` or
  `as=`, a child of the shape: move, scale or delete the group to do the same to all of them. `seed=` (default 1) makes the same
  command give the same flock every time, which is what lets `--undo` replay it exactly (tested). 1,000 strands take about 2 seconds
  to make; the report after takes about 6 seconds at that size, 0.5 s at 250.
- Items are rooted: their base is sunk a tenth of their length into the surface, and their up axis follows the surface normal
  (this relies on the 0.9.30 fix to `attach`). A shape you flock with is left where and as it was.
- New module `surface.py`: pure geometry on triangles (uniform sampling, "what faces that way"), with DM's triangle winding noted:
  cross(b - a, c - a) points INWARD for every shape tested, so the outward normal is its negative.
- Still to come from the same set of ideas: carve/scoop and slice.

## 0.9.32 (2026-11)

- **`dm --philosophy` now opens with the guiding light.** It prints the README's intro (Text-first. No GUI. No viewport. No mouse
  required. / Human artists, including blind artists, and AI instances use the same interface. / Accessibility is not a feature
  -- it is the architecture.) and then the four points, word for word. 0.9.31 had left the guiding light out. A test reads the
  README and requires all of it, in order (and fails if the guiding light is removed).
- **Defect fixed, and now documented: the camera file beside an STL was wrong.** STL and OBJ cannot hold a camera, so the view is
  written beside them as `NAME.camera.json` (you are the fixed point and the scene turns, so the view must travel with the model).
  For an STL the file was in mirrored axes: a cube the STL placed at y=3 had a camera file that looked at y=-3, 6 units away. It was
  undocumented, written "for testbench", and never written for OBJ at all. Now STL and OBJ both write it, in the SAME axes as the
  mesh they sit beside (each format's own mapping, through the same functions as its geometry), with `cam`, `look_at`, `up` (so a
  rolled view is carried), and a note saying so. The export message names the file, and the README's Exports section explains it.
  *Upgrading:* a script that read the old STL camera numbers (and compensated for the mirroring) will now be off.
- **Plain words for screen readers and Braille displays** (researched: speech reads typographic symbols inconsistently, the middle
  dot is spoken as a word; a Braille display shows one line of usually 40 cells and reads decorative characters and ASCII art
  literally). The default report and `--list` are now plain ASCII apart from the degree sign: no rule lines of double bars; "A and
  B overlap" instead of an arrow; "child of X" instead of an arrow; "wide, high, deep" instead of multiplication signs; the zoom message
  and help use words, not arrows. **The character grid (about 1,000 middle dots) is no longer in the default report.** It was
  described as "screen-reader and Braille-display friendly" and is not. Ask for it with `--feedback mode=map`; the "Felt position"
  lines say the same layout in words. *Upgrading:* anything that read the grid from a plain `--feedback` must now ask for `mode=map`.
- **`manifold3d` is a plain dependency again, with no platform marker.** This replaces the marker added in 0.9.31.

## 0.9.31 (2026-11)

- **`dm --philosophy` now prints the real philosophy, the four points in the README, word for word:** Digital clay, not CAD;
  Stateless; Text-first; Headless. The text it printed before had drifted from them: it left out Stateless and Headless, and
  it carried other statements that were never part of the philosophy (a sentence naming one AI system, a line about
  accessibility being the architecture, the camera and sculptor lines, "operate by feel, not coordinates", and some usage
  hints). A test now reads the README's Philosophy section and requires `--philosophy` to contain each point unchanged, in order,
  so the two cannot drift apart again. The usage pointers (`--help`, `--help-ops`, `--license`, `--support`) stay as a separate
  block below. The sculptor idea (the clay turns, you do not move) is still how the view works and is still explained in
  `dm --help-ops` (ORIENTATION) and the `viewpoint` help; it is just no longer presented as the philosophy.
  (The 0.9.20 entry below quotes the old wording because that is what the program said then.)
- **`manifold3d` is a dependency only where a prebuilt package exists.** DM's philosophy says Headless: runs anywhere. Measured: `manifold3d`
  ships wheels for x86_64, AMD64, arm64 and aarch64 (Linux glibc, macOS, Windows; Python 3.10 to 3.14) but not for 32-bit ARM,
  ppc64le or s390x, where requiring it would have stopped DM installing at all. On those machines DM now installs without it and works:
  `dm --syscheck` says what is missing, STL refuses a hollowed object and says why, other formats note it. **Known limit:** Alpine
  (musl) Linux has no `manifold3d` wheel either, but a package marker cannot detect musl, so there pip tries to build it
  (CMake and a C++ compiler are needed; `vtracer`, `numpy` and `Pillow` all do have musl wheels).

## 0.9.30 (2026-11)

- **README wording:** "Human artists, including blind artists, and AI instances use the same interface." DM is not tied to
  one AI system.
- **Defect fixed: `attach` never turned the child to follow the normal.** The help promised that `surface=true` places the
  child "flush on the parent surface, outward along normal", but only the position was set; the normal was stored in the file and
  then never used by anything, so a hair stuck to the side of a head still pointed straight up. Now the child's own up axis
  (+Y, which is a prism's length) is turned to point along the normal, for `surface=true` and for an explicit `normal=x,y,z`
  (a world direction, so it also works when the parent itself is turned). 60 strands attached around a sphere now stand out
  like a hedgehog in both renderers. (Seen when building hair: the earlier picture of strands "standing outward" was
  a mis-reading; they all pointed up.)
  *Upgrading:* a scene whose history holds `attach ... surface=true` or `normal=` and is replayed by `--undo` now comes out
  with those children turned to the normal, as the help always said they would be. A saved scene that is only opened is unchanged.

## 0.9.29 (2026-11)

Carving is finished: it is a real dependency, `press` carves, X3D and SVG are correct, and the smaller limits are resolved.

- **`manifold3d` is now a normal dependency** (installed with DM, nothing to opt into). The `dwarvenmodeller[carve]` extra from
  0.9.28 no longer exists (pip only warns if you still name it). `--syscheck` still reports it, and STL still refuses a hollowed
  object, with the fix, if the package is somehow missing.
- **`press` now carves its socket.** Its help always said it did, and it did before carving became opt-in. The shape pressed
  into gets `carve=true`; the pressed part (an eye in a head) is tagged `pressed_part=true` and stays as its own shape sitting
  in the socket, so it can be coloured and printed as a separate part. `unpress` clears both tags. *Upgrading:* a scene whose
  press was made before this version has no `carve=true`, so it reads exactly as it did until you press again.
- **X3D carves.** It was already written from meshes (only its docstring still said "primitives"), so a hollowed shape is now one
  shell with a void and the cavity is gone. **SVG** traces the POV-Ray picture, so that earlier correction already fixed it: an open
  mug is an open mug in the SVG.
- **A shape inside a welded group is carved through the group.** Welded shapes are one triangle mesh with a joined label
  (`pa+pb`); the cavity is subtracted from that mesh.
- **Per-triangle tables survive a carve.** Side colours (prism walls) and per-member materials of a welded group are carried
  through the subtraction by the library's face ids instead of being dropped: each wall keeps exactly its own triangles, and the
  new inner surface carries none.
- **`hollow` refuses a shape that is not a closed solid** (for example a prism whose end was left open with `open`), saying why.
  There is nothing to hollow in a thin skin. A member of a welded group is judged by the whole welded mesh, not on its own.
  *Upgrading:* a script that opens a prism's end and then hollows it now stops with that message; hollow first, then open the
  *cavity* (`hollow ... open=end`), which is what that was always meant to do. An old file that already has such a hollow
  still opens and exports, with a plain note instead of the old jargon.
- **STL judges each part on its own, and tells touching parts from overlapping ones.** A pressed eye shares its whole
  rim with the socket carved for it (4 triangles on every rim edge), and STL used to refuse that as "overlapping geometry",
  so a head with a pressed eye could not be exported at all (found by the release proof, not by the unit tests). Now a fault
  inside one part (an open end, a bad seam) is still refused, and parts that merely touch export as the multi-part assembly
  they are. Parts that really share volume (two cubes accidentally stacked in the same place) are still refused, naming
  both, now decided by the actual shared volume.
- **Defect fixed: welding two identical prisms end to end left junk in the seam.** The documentation promises "zero new geometry"
  when the two boundary rings already coincide, but the stitch built a band of degenerate triangles on top of them: 4
  triangles on every seam edge instead of 2 (9 over-shared edges at 6 sides, 13 at 8, 21 at 12). Such a pair never exported to
  STL ("13 edges are shared by more than two triangles"), in any earlier release. When the rings coincide there is now no band at
  all. Welds between different shapes were already correct and are untouched.

## 0.9.28 (2026-11)

**Hollowed shapes are now really hollow in STL, OBJ, glTF and the built-in pictures, and the POV-Ray picture no longer fills
them in.** (This is the foundation for printing: a hollow object must print hollow.)

- **Cause.** `hollow` makes a second shape, the cavity, tied to its target by tags. Only the POV-Ray picture subtracted it.
  Every mesh export wrote the cavity as another solid facing outward, so a printer saw two overlapping solids and printed a
  hollow ball as a solid one (measured volume 519 against the correct 253). The built-in pictures never showed a hollow at all.
- **Now.** The cavity is subtracted from the shape it carves, exactly, using the package `manifold3d`
  (`pip install "dwarvenmodeller[carve]"`, optional, `dm --syscheck` reports it). Checked against hand-worked volumes:
  a radius 5 ball with a 1 thick wall is 253.3 (the facets of DM's sphere explain the small difference from 255.5), and an open
  mug (radius 3, height 6, wall 0.5) is about 60 against roughly 61.6 worked by hand. One module, `carving.py`, does it once for
  every format, in 1 to 13 ms. It uses the same tags as POV-Ray (`carve=true` and `deformed_by=`), so one switch controls both.
- **Never silent.** Without `manifold3d`: STL refuses a hollowed object and says why and how to fix it (a printer would print it
  solid); OBJ and glTF export as before but say so on stderr; the pictures stay as they were; X3D, which writes every shape as a
  primitive and cannot subtract, says so too. A scene with nothing carved never asks for the package.
- **Defect fixed: the POV-Ray picture drew the cavity as a solid** (after correctly building `difference {}`), so every hollow
  object looked filled in and an open mug grew a lid (seen in the rendered image; the POV file was byte-identical in the previous
  release, so it is old). Cavities are no longer drawn as parts. POV-Ray now takes its carve rule from the same function as the
  meshes instead of keeping a private copy.
- **Limits.** A carved shape inside a welded group, or one whose mesh is not a closed solid (an end left open), is exported
  as before with a note. Per-side colour overrides on a carved shape are dropped (they no longer line up with its triangles).

## 0.9.27 (2026-11)

- **Defect fixed: `attach ... surface=true` ignored where the child was.** The help says it "uses the child's current world
  position to find the closest surface point", but the child was lifted out of the scene before its position was read, so it
  always counted as sitting at the origin and every child landed on the same spot, the top `(0, 5, 0)` of a radius 5 sphere,
  whatever its real position. (Found while placing 60 hair strands on a head: all 60 stacked on one point. Measured the same
  in 0.9.18, so it is old.) A child at `(6, 0, 0)` beside a sphere of radius 5 now lands at `(5, 0, 0)`. A child that is
  already attached to something else counts from its real world position too. To place many children around a round parent,
  move each one near where it should go first, then attach it with `surface=true`.

## 0.9.26 (2026-11)

- **Defect fixed: `--feedback` became very slow as a scene grew** (the report that blind users and AI read after every
  step). It took 0.65 s at 50 objects, 2.9 s at 100, 12.5 s at 200 and 60.7 s at 400. Cause: every question the report asked
  about an object's position or size searched the whole object tree again (and copied lists while it did), and describing
  N objects asked about N x 600 such questions: 150,349 tree searches to describe 41 objects. While a report is made the scene
  is only read, so DM now indexes every object's parent once and remembers each world matrix. The report text is identical
  (tested against the old path on the Aldric sample, in three report modes); a normal save-mode move was never slow. Now
  0.08 s at 50 objects, 0.34 s at 200 and 1.45 s at 400. `--no-save` (which also prints the report) benefits too.
  The index is used only while a report is read and is gone afterwards, so later changes are always seen.

## 0.9.25 (2026-11)

**New: `pull` draws a feature out, like pulling clay into a nose, an ear, a horn or a spout.** (The name is back, with its real meaning.)

    pull target=nose out=1.5          draw it out, away from whatever it is attached to
    pull target=ear right=2           draw it out that way, as you see the scene (up, down, left, right, away, towards)

- The feature gets N longer along its own axis that lies closest to the way you asked, and the end away from the pull stays
  exactly where it was, whatever the feature's shape or turn (measured on the real mesh in the tests: a sphere, a turned
  cylinder, a child of a parent).
- If that axis is more than 5 degrees from the way you asked, the message says how far off it is and why; rotate the feature
  first for a different line.
- Like `move`, it refuses to grow into a neighbour unless `force=true`, and a refusal changes nothing.
- Clear refusals: nothing to pull away from (`out` on an unattached object), no direction given, `out` of 0 or less, both
  `out` and a view direction, a group with no body.
- Works on any shape, not only characters.

**Upgrading: `pull` used to mean press-in, and `--undo` still understands that.** Version 0.9.23 retired the old `pull`
(which always carried `into=`) in favour of `dent`. The name now means the new gesture, so:
- A script, batch file or command that still says `pull target=a into=b` is refused with a message that says to use
  `dent target=a into=b`. Nothing is changed. (This is the "scream test": it fails loudly, never silently.)
- A scene whose history holds the old `pull ... into=...` still undoes correctly: `--undo` recognises the old form by its
  `into=` and replays it as `dent`, so no step is lost. A history line `pull target=a up=1` is the new pull and stays one.

## 0.9.24 (2026-11)

- **Defect fixed: a scene built with the plain-word zoom could not be undone correctly by an older DM.** `zoom in 3`,
  `zoom -2` and `zoom 4` were recorded in a scene's history exactly as typed, and an older DM replaying that history on
  `--undo` ignored them without a word: a scene that should have ended at zoom 6.0 ended at 1.0. History now records zoom as
  `zoom in=3`, `zoom out=2`, `zoom in=4`, which every version of DM replays the same way. (Measured with 0.9.18 undoing a
  scene made by 0.9.22.)

### Upgrading from an older version: what the retired `push` and `pull` can break

Anyone who used `push` (it zoomed the view) or `pull` (it pressed clay in, and was the documented name for what is now
`dent`) is affected as follows. Measured against the code, not assumed.

- **Saved scenes are safe.** History is never replayed when a scene is opened, so a scene whose history contains `push` or
  `pull` opens normally. `--undo` translates `push` to `zoom` and `pull` to `dent` as it replays, so no step is lost, and it
  rewrites those history lines to the new names. `--merge` copies another scene's history lines as they are, so the same
  holds for a merged scene.
- **Scripts and batch files are not safe.** Any `--op`, `--batch` file or command sequence (including ones an AI wrote from
  an older help text) that contains `push` or `pull` now stops with a message saying what it was and what to use:
  `push` -> `zoom`, `pull` -> `dent`. Nothing is changed when that happens.
- **A scene made by a newer DM and opened by an older one:** the new `dent`-only help is irrelevant there (older DM still has
  `dent`), and as of this version zoom is recorded in the form older versions understand (above). Scenes recorded by 0.9.22
  and 0.9.23 with the plain-word zoom, undone by an older DM, still lose those zoom steps silently.

## 0.9.23 (2026-11)

- **`--doctor` still works, hidden.** The real name is `--syscheck`; `--doctor` does the same thing but is not shown in
  `--help`. (0.9.22 made it an error that said it was renamed.)
- **`push` and `pull` are retired, because each was confusing.** `push` was an alias of `zoom`, so pushing clay zoomed the
  view. `pull` was an alias of `dent` and pressed clay IN, the opposite of what pulling means. Typing either now says what
  it was and what to use (`zoom`, `dent`); `dent` is now the documented name (`pull` used to be listed first). A scene whose
  history was written with the old names still replays: `--undo` turns `push` into `zoom` and `pull` into `dent` as it
  replays, so no step is lost. No shipped scene used either name.
- **Defect fixed: a reader that stops early was reported as an error.** `dm -f scene --feedback | head -1` (or `--list`)
  printed "Error: cannot access: Broken pipe." and exited 1, because a closed pipe is an OSError and was reported as
  file-system trouble. A reader closing the pipe is its own choice, so DM now stops quietly and exits 0.

## 0.9.22 (2026-11)

Five command-line changes.

- **`dm --list-ops`** prints every operation with a very short description, one line each (41 lines, none over 79
  characters, plain ASCII), for when `--help-ops` is far more than you want. Other names are shown beside each operation
  (`weld (also: fuse)`). It needs no scene file. A test keeps the list equal to the real operations.
- **`--op` and `--export` need no quotes.** `--op zoom in 3`, `--op add type=sphere id=head radius=5` and
  `--op add type=text id=t "content=hello world"` all work. A fully quoted command still works as before.
- **`zoom` takes plain words and signed numbers:** `zoom in 3`, `zoom out 3`, `zoom 7` or `zoom +7` (in 7x) and `zoom -7`
  (out 7x), and a bare `zoom in` or `zoom out` doubles or halves. `zoom in=3` still works. A bare `zoom` with nothing after
  it used to do nothing and say it had zoomed; it now says how to ask. A word that is neither in, out nor a number is refused
  with a clear message.
- **`--export` no longer needs `format=`:** `--export png out=pic.png size=512` (and `-e png ...`). `format=png` still works.
  `--export` on its own, or `--export format=`, prints the formats DM can make, one per line, each marked if this machine
  cannot make it, and exits 0 (a bare `dm --export` needs no scene file).
- **`--doctor` is now `--syscheck`.** Typing `--doctor` says it was renamed and exits 1.
- **Defect fixed: with the short `-e`, the feedback always ran before the export**, whatever order you typed them, because
  only the long `--export` was recognised when ordering. Both spellings (and abbreviations) now keep the order you typed.

## 0.9.21 (2026-11)

- **The `viewpoint` help gave two wrong defaults and listed the starting points twice.** It said a new scene starts at
  yaw=180 pitch=0 in one list and yaw=330 pitch=25 in the other. A new scene really starts at yaw=180 pitch=25. The help now
  lists the starting points once and states the true default. A test compares the help's stated defaults with the real ones.

## 0.9.20 (2026-11)

**`viewpoint pos=` is removed: a camera position has no place in a tool where you are a sculptor and the clay turns.**
DM's own philosophy says "You are not a camera. You are a sculptor. You hold the clay. The clay turns. You never move."
and the `viewpoint` help itself says there is no "Camera". Yet `viewpoint` carried a camera position, and it did harm:
- DM's native picture ignored it but POV-Ray (png, svg) honoured it, giving a smaller, face-on, distorted view that matches
  no yaw/pitch, so the two renderers disagreed about the same file.
- The exported cameras (X3D, glTF, GLB, STL/OBJ sidecar) moved to it but kept the old orientation, so they pointed away from
  the model (measured 54.6 degrees off the focus point, completely out of frame in Blender).
- No shipped scene, test or documented workflow needed it. Turn, tilt, roll, zoom and focus cover every way of looking.

What changed: the field, its save and load, the `viewpoint` parameter and its help text, and the three places the exporters
read it (camera distance, camera position, the POV-Ray camera) are gone. Nothing can move the camera now except the view.
An older `.dms` file that carries `pos="x,y,z"` still loads, ignores it, looks exactly like the same file without it, and
drops it the next time it is saved. `viewpoint pos=...` now fails like any unknown parameter and changes nothing.

## 0.9.19 (2026-11)

Two wording defects found while measuring, both fixed, no behaviour changed.

- **A documented parameter that does not apply was called "unknown", and the hint offered it back.** `add type=cube size=2` said
  "unknown parameter 'size' ... Did you mean 'size'?" although `size` is documented for `add` (for `type=text`). It now says
  that `size` does not apply to this command, and keeps "unknown parameter" and "Did you mean" for names that really are unknown.
- **`dm --doctor` listed POV-Ray's use for `png` twice** ("png (best quality), png (best quality)"), because `png` is described
  as two requirement groups that both start with POV-Ray. Each use is now listed once.

## 0.9.18 (2026-10)

**The version lives in `pyproject.toml`, where build tools and scripts look for it, and the code reads it from there.** Releases
0.9.15 to 0.9.17 had moved the version into the code and left `pyproject.toml` with no version line, so any build script that
reads that line got the text `dwarvenmodeller.constants.__version__` instead of a number and could not find its wheel. (Before
that, `pyproject.toml` had said 0.8.5 for many releases while the code said 0.9.x, so wheels of 0.9.x code were built and named
0.8.5, and a script reading that line happened to agree with them.) Now `pyproject.toml` holds the only version line, a plain
`version = "X.Y.Z"`; the code states no version of its own and reads that line in a source or editable checkout, or the copy pip
recorded in the package metadata in an installed one. To bump: edit that one line. This supersedes the note under 0.9.17 about
reading the version from the code.

## 0.9.17 (2026-10)

**Stray rendered images removed from the source package.** `aldric.png`, `box3.png` and `box3_legacy.png` (about 90 KB) had been
sitting in the package root since at least the 0.9.13 fixes. Nothing used them, and they were never inside the wheel or the
source distribution that pip builds, only in the source zip. The release packager (a tool outside the package) now refuses to
package any file type it does not expect and names the files, instead of silently shipping them.

**README and LICENSE now have one source.** Both were copied into the package folder as well as living at the project root. The
README copy had gone stale (it lacked the paragraph on export requirements and `dm --doctor`) and `dm --readme` preferred the
stale copy. The copies are gone. `dm --readme` and `dm --license` read the root files in a source or editable checkout, and the
copy pip recorded in the package metadata in an installed one (checked in clean environments built from both the wheel and the
source distribution). The embedded licence fallback is unchanged and a test holds it equal to `LICENSE`.

**For anyone building from source:** `pyproject.toml` has no literal `version = "..."` line (the version is defined once, in
`constants.py`), so a script that scrapes that line gets the attribute reference instead of a number. Read the version from the
code: `python -c "import dwarvenmodeller as d; print(d.__version__)"`.

## 0.9.16 (2026-10)

**The ray-tracing timeout message gives useful advice.** When a `png` render hit the 60 second limit, DM suggested "size=256",
which is needlessly tiny. The time grows with the square of the image size, so the message now says to try half the size
(about a quarter of the time) or a scene with fewer objects. Found while measuring export sizes: at `size=8192` the ray-traced
png is stopped at 60 seconds (peak memory only about 660 MB), while `size=4096` takes about 20 seconds.

## 0.9.15 (2026-10)

**The built-in PNG renderer needed numpy and nothing said so.** `export_png_native` imports numpy, but DM declared only Pillow
and vtracer, and `--doctor` said Pillow was enough. On a clean install without POV-Ray, `png_native` and `png` (which falls
back to it) both failed with "No module named 'numpy'", after the work had started: DM could not make a single PNG. numpy is
now a declared dependency (`numpy>=1.21`); `--doctor` and the refusal made before any work know about it (png is POV-Ray, or
Pillow and numpy); and a test now reads every third-party import in the package and fails unless it is declared in
`pyproject.toml` or guarded by a try/except ImportError. The old dependency test only checked what the capability table
listed, which is why numpy was invisible to it. Reproduced in a brand-new virtual environment, found by testing what happens
when memory runs out.

**Running out of memory is reported in plain words.** A `MemoryError` during an export used to print "Export error
(MemoryError):" with nothing after the colon, or a numpy array message. It now says there is not enough memory, that an image
needs memory growing with the square of its size (the built-in renderer needs roughly 25 bytes per pixel: about 0.4 GB at
`size=4096`, 1.6 GB at `size=8192`), and what to do: a smaller size, or a ray-traced png, which uses far less memory but is slower.

## 0.9.14 (2026-10)

Everything since 0.9.13 shipped, in two stretches of work. The version string was not moved while the work was in
progress, so this release collects both.

**First run after upgrading:** the bundled sample scenes (aldric, box3 and the others) replace the copies in
`~/.local/share/dwarvenmodeller/samples/` once, and a note on stderr says which files were replaced. Keep your own work under
another filename.

### 2026-10-19 to 2026-10-22

**Direction maths: `move` and `nudge` now agree with the view.** `move up/down/left/right/away/towards` built its own
camera basis, wrong in two ways: the yaw sign was flipped (at yaw 90 and 270 `move right` went LEFT in the picture,
confirmed with rendered PNGs) and the pitch sign was wrong in the forward vector (at the default pitch 25, `away` also
drifted up the screen). `nudge away` and `nudge toward` were swapped at every yaw, and nudge ignored pitch. 72 of 108
yaw/pitch/direction combinations disagreed with the view; now 0. One helper (`_view_delta`, built on the new
`View.axes()`) serves `move`, the pan form of `move`, and `nudge`. Scenes built with relative moves at other yaws, or at
any pitch other than 0, will place objects differently now; the old results were wrong.

**The overlap guard (`move`, `rotate`) is now exact.** It had two faults. It sized shapes wrongly (it read only width,
height, depth or radius, halved, and defaulted everything else to 1.0: a torus was a 1x1x1 cube, a sphere half size, a
prism ignored its length, and two spheres overlapping by half a unit went unnoticed). Fixing the sizes exposed the
second: it compared boxes, so a bead in the empty hole of a ring was refused and anything near a sphere's corner was
too (Aldric: 41 overlapping pairs by boxes). It now takes the box test as a cheap first look and then compares the real
triangle meshes (new module `collision.py`, pure Python): surfaces that cross, or one solid inside the other, are an
overlap; surfaces that only touch (flush faces, a shared edge or corner, a tangent point) are allowed. Aldric: 34
overlapping pairs, box3: 35 (45 by boxes), bench: 6 (18 by boxes). Checked against closed-form overlap for 1474 random
sphere/box pairs: 0 mismatches. Cost: about 60 ms per object on the 30-object Aldric sample; a real `move` takes 0.4 s
including start-up. Limits: judged on DM's own tessellation (a sphere is an inscribed polyhedron), and a pathological,
extremely thin overlap of very complex shapes could in principle be missed; refusals can still be overridden with
`force=true`.

**`roll clockwise=N / anticlockwise=N`** are now aliases of `right` / `left` (clockwise = right). The help had always
advertised them; the operation had never read them.

**STL refusals name the objects responsible**, with a count each (non-manifold edges and open boundary loops), instead
of "inspect the object that produced this mesh".

**Help text corrected and guarded:** `zoom` takes no `target` (the help said every turntable control did); `prism` is in
the SHAPES list. Two new tests read the printed `--help-ops` and check every documented turntable parameter and every
shape against the operations themselves and `constants.PRIMITIVES`.

**One definition of the view maths.** `View` moved to its own module `view.py` (`feedback.View` still works) and gained
`camera_position()`, `axes()`, `el_deg` and `roll_deg`. The STL and glTF/OBJ camera sidecars, the text and POV pitch and
roll rule, and the four copies of the "same point" rounding now use them. 74 lines of unused code (`_proj_for_export`)
were deleted. Verified byte-identical output across 240 golden hashes (4 scenes x 6 viewpoints x 10 formats).

**Tests:** two tests no longer fail on machines without POV-Ray. Suite: 169 -> 188.

**Exported cameras (X3D, glTF, GLB and the STL/OBJ camera sidecar) now show the scene the way DM's own picture does.**
Three faults, found by rendering the exports in Blender and comparing with DM's native PNG (27 of 30 X3D views and 29 of
30 glTF views disagreed; now 0 of 30 for both, 58 marker positions compared each):
- The X3D `Viewpoint` was written from pitch alone at a fixed distance of 50, so every yaw, roll and look-at gave the
  identical view. It is now DM's own view put through the same z mirror as the geometry, at the real camera distance,
  with `centerOfRotation` set to the look-at point.
- The glTF camera used the negative of the right-handed "right" axis, so its rotation was a mirror and the quaternion had
  length 0.707 (not a rotation at all); it also ignored roll. Both formats now build the camera from one shared frame.
- `View.camera_position` had the pitch sign flipped: at the default pitch the camera sat BELOW a scene the picture looks
  down on. This also moves the camera recorded in the STL camera sidecar and in glTF/GLB for every non-zero pitch.
An explicit `viewpoint pos=` still sets the camera position in these files, but DM's own picture ignores it, so the
orientation follows yaw, pitch and roll.

**Known, not fixed:** nothing outstanding in this section.

### 2026-09-29 to 2026-10-16

Tests went from 105 to 169 over this stretch.

**Exports were wrong, found with an asymmetric, off-centre shape and Blender as the referee.** glTF, OBJ and X3D mirrored Z
without reversing the winding; glTF bounds ignored the flip; OBJ put every face after the last object; STL was the MIRROR
IMAGE of glTF and OBJ (signed determinant +6 where the truth is -6); X3D dropped rotations and double-translated mesh
shapes. One helper, `_dm_to_rh_tris` (mirror, winding, and a measured `_outward`), now serves all of them.

**Winding convention.** DM's world is left-handed, so "outward" is a NEGATIVE right-handed signed volume. Measured by
instrumenting the native renderer's real back-face cull: cube, sphere, icosahedron and dodecahedron were drawn inside-out
there and were reversed at the source. A test pins it for every closed primitive.

**Shapes.** The dodecahedron was never a dodecahedron (wrong face directions); the capsule's bottom hemisphere folded
inward; cone apexes had slivers; the icosahedron was exported as a native sphere; `subdivisions` was a dead parameter in
every export (forced to 3); POV meshes shaded every polyhedron as a blob (now a 30 degree crease angle).

**Every PNG DM had ever made was squeezed by 25%** (a square image with no camera aspect, and POV assuming 4:3). Fixed; `svg`,
a trace of the POV render, inherits the fix.

**Ring-sweep refactor.** Cylinder, cone and capsule share one set of helpers (`_ring`, `_quad_tris`, `_strip_tris`,
`_frustum_tris`, `_capsule_tris`), proven inert by an exact golden comparison (46 cases, 8,228 triangles).

**Dependencies and messages.** New `capabilities.py` (what DM needs outside Python, why, and how to get it) and `dm --doctor`;
"Cannot export 'svg'. POV-Ray was not found..." is raised BEFORE any work; a heads-up when `png` degrades to the built-in
renderer; one POV-Ray runner instead of three copies. vtracer is a core dependency and braille-art an extra; the version is
single-sourced from `constants.py` (`pyproject.toml` had said 0.8.5); `setuptools>=77` (the wheel build had been failing).
Proven by building the wheel and installing it into a clean virtual environment.

**Unknown parameters are refused.** `call_op` with `_TrackedArgs` records which parameters an operation READ and rejects any
the user supplied that nothing read, after a dry run on a copy, so a rejected command never half-applies. There are no
per-operation lists to drift. Proven by replaying 213 recorded operations (0 flagged) and 42 of 48 documented examples
(0 flagged). `param` validates names per type and stores numbers.

**Latent crashes.** 8,962 hostile commands against every operation: 0 crashes. pyflakes found three NameErrors: `difflib`
(every mistyped object id, and every unknown primitive, was a traceback) and `copy` (`--merge` had never worked), both likely
regressions from adding `__all__` lists. Also fixed: `undo` silently dropped history it could not replay; `op_nudge` called a
method that never existed, so every CHILD was moved in the wrong space; NaN, infinity and 1e308 could be SAVED into a scene
(now refused); image size is bounded to 8..8192; OSError and ValueError never escape the CLI as tracebacks.

**Overlap guard** now refuses only the overlaps a command CREATES (a sphere already overlapping a cube could not even be
rotated in place).

**Native `export_svg`** (the dependency-free vector exporter, not wired to any format) said "Nothing visible" for small scenes
(an absolute tiny-face cull) and kept the far side (a cull sign). Repaired.

**One view maths.** `feedback.View` (rotate, project, direction, level) is the single view maths for the ANSI render, native PNG,
POV cube, `export_svg` and `--feedback`. Proven byte-identical with 360 golden hashes over 180 viewpoints and 3 scenes.

**`--feedback` felt positions were wrong in 8 of 20 cases, including DM's default yaw 180.** They carried a private copy of the
rotation with the azimuth sign flipped, an extra left/right flip, near and far swapped, and positions measured from the origin
instead of the view centre. Rebuilt on `View`; the tests use the rendered PICTURE as the oracle.

**`--feedback` content.** `Size:` no longer calls a bounding reach a "radius" (a capsule of radius 1.3 read "radius 4.50"); a new
`Dimensions:` line per shape type; `Axis:` (felt words against a level view, plus the exact world direction); cone tip
direction; unique, keyed map labels; honest camera wording (zoom, not distance; "View model: orthographic"; a POV-Ray png is a
45 degree PERSPECTIVE camera).

## 0.9.13 (2026-09)

**POV-Ray highlights switched off.** `POV_SPECULAR` is now 0.0 (it was 0.3). Three candidate values were rendered through real
POV-Ray and measured against the canonical reference (`dwarvenarchive.svg`) and each object's true fill colour. The old value
gave every object a hot, oily highlight (aldric's forehead showed it most); the flat, matte one was chosen.

**One definition of the lighting numbers.** `constants.py` now owns `LIGHT_AMBIENT` (0.6), `LIGHT_DIFFUSE` (0.4), `POV_SPECULAR`
and `POV_ROUGHNESS`, and `exporters.py` builds every POV finish through one `_pov_finish()` instead of seven identical literals.
Checked as a pure refactor by byte-comparing output before and after on aldric, box3 and box3_legacy (POV identical apart from
its timestamp line, native PNG and SVG byte-identical, 105 tests) before any value was changed. The SVG exporter's own 0.55 /
0.45 was deliberately left alone: unifying it would change SVG output, which is a look decision.

## 0.9.12 (2026-09)

**POV-Ray renders were far too dark, from one root cause.** The global ambient light was 0.15 (crushing every finish's own
ambient to about 3%) and the finishes used ambient 0.2 / diffuse 0.7, while DM's native renderer documents 0.6 / 0.4 as the
intended look. Global ambient is now `rgb<1,1,1>` (POV-Ray's own default) and the finishes use 0.6 / 0.4. Measured, not
eyeballed: a sampled pixel went to about 91% of its intended colour. The same change removed the black interior of box3 and
box3_legacy, which had never been a normals problem.

**Also kept: `double_illuminate` on POV meshes**, a real but separate correctness fix.

## 0.9.11 (2026-09)

**aldric's eyes were invisible in real renders.** The iris and pupil sat entirely inside the white sclera sphere (confirmed by
containment arithmetic), so POV-Ray's true occlusion hid them while the native renderer's approximate depth masked the fault.
Both are moved forward by 0.2 in each eye's attach point (iris z 10.3 to 10.5, pupil 10.9 to 11.1), calibrated by measuring the
resulting protrusion and confirmed in a real POV-Ray render.

**A trap worth knowing.** A `.dms` file holds both its operation history and a separate scene snapshot, and loading reads the
SNAPSHOT. Editing only the history log (the first attempt here) changes nothing, silently.

## 0.9.10 (2026-09)

**box3 is a real, reversible net.** Separate flat panels joined by rotatable `null` hinges (a hinge chain that starts flat and
exports as separate objects) instead of one fused mesh, which can never be un-folded because tessellation destroys the fold
information. It took four attempts across 0.9.8 to 0.9.10: the first sealed the box shut (not the intent); the second bolted
open flaps onto the fused mesh; the third invented structure box3_legacy never had without reading its file; the fourth read
the legacy file and MEASURED its real flap angles (back 110, front 70, left 110, right 110 degrees, all folding outward), then
recentred the assembly on legacy's origin. Every flap's bounding box is within 0.05 units of legacy's. A sealed, taped bottom
and a tucked glue flap are additions beyond legacy. 105 tests.

**0.9.9 shipped with every flap folding the wrong way** (the fold system's positive angle was outward for that axis, the opposite
of the assumption made); corrected in 0.9.10 after trying both signs for each hinge.

**Why four versions in a row.** Each of 0.9.7 to 0.9.10 was a real shipped change, and each also had to move the version string,
because the installed sample copies are only refreshed when it changes: an edit to `assets/box3.dms` is invisible to
`--file box3` until it does.

## 0.9.7 (2026-09)

**One generic fold.** `_rotate_point_about_line` (a proper axis-angle rotation) is used everywhere a hinge is needed, replacing
hand-derived reach and centroid flap maths, and `fold` is an alias of `bend`. Checked by numeric comparison against the old flap coordinates before the old code was deleted.

## 0.8.6 to 0.9.6

No changelog entries were kept for these versions.

## 0.8.5 (2026-09)

**`hollow` fixed for custom bend profiles -- real polygon inset instead of
a meaningless scalar radius.** Found while rebuilding box3: hollowing a
bend-built prism silently produced a degenerate, near-zero-size cavity
instead of a genuine thick wall. Root cause was feature ordering --
`hollow`+`prism` support (0.7.3) predates `bend` (0.8.0), so the cavity-creation code only ever knew how to shrink the
scalar `radius` param. A bend-profile prism never sets `radius` (bend
doesn't use it), so it sat at its stale default of 0.5, shrunk to 0.1 --
a tiny sliver near the origin, completely unrelated to the box's actual
shape. The auto-created cavity's own `profile` param was empty: never
copied across at all.

Diagnosed by comparison, not guesswork: a regular cylinder hollowed
correctly (visible wall thickness in PNG-native), proving `hollow`
generates genuine mesh geometry and isn't POV-Ray-only, which narrowed
it to the bend-profile path specifically. Inspecting the cavity's params
directly then showed the empty profile and stale radius.

- New `_inset_polygon(points, wall, closed)` in primitives.py: standard
  polygon-offset construction -- each edge moved inward perpendicular to
  its own direction (toward the centroid side) by `wall`, new corners
  taken as intersections of consecutive offset edges. Guards against
  over-erosion by comparing the inset polygon's signed-area winding
  against the original's; a flipped winding is the standard signature of
  a wall too thick for the profile's feature size, and raises a clear
  error rather than silently returning self-intersecting geometry.
- New `_profile_points_to_segments(points)`: the inverse of
  `_build_profile_points`, converting an explicit point list back into
  bend's stored (length, turn_deg) turtle-walk format.
- `op_hollow` now uses these for any prism with a `profile` set, and
  corrects for `_build_profile_points`'s own first-segment-centring
  convention so the cavity lands exactly on the computed inset rather
  than merely being the right shape in the wrong place.
- Open (never-closed) custom profiles are refused with a clear error --
  there's no enclosed area to inset inward consistently.
- Verified numerically: on the folded box, outer shell spans
  x -13.35..13.35, y -4.35..4.35, z 0.0..26.7 and the cavity spans
  x -12.95..12.95, y -3.95..3.95, z 0.4..26.3 -- inset by exactly 0.4 on
  every axis, perfectly concentric.

79/79 tests passing. No regression test was added for this fix in this release.

## 0.8.4 (2026-08)

**`box3.dms` rebuilt from scratch as a genuinely folded box.** The original construction (6 separate
`cube` panels wired together with `null` "hinge" rotation-transform
objects) is preserved as the new `box3_legacy.dms` sample, not
discarded -- automatically picked up by `_install_samples()`'s
directory glob, no code change needed there.

New `box3.dms` construction:
- **4 walls**: one continuous `bend` strip (4 segments of 26.7 units,
  90 degree turns, `close=true`), closed into a genuine watertight
  loop -- verified via the orientability checker before this ever
  touched a bundled asset (single component, zero non-manifold edges).
- **Glue flap**: a real box-net detail, not decoration -- exploits
  `bend`'s own turtle-walk math (4 x 90 degrees = 360 degrees, back to
  the starting heading) so a short 5th segment naturally lands
  overlapping wall 1's own plane, the same way a real box's glue tab
  does. Built as its own small object rather than a 5th segment in the
  same profile as the walls: two independent, physically-overlapping
  surface patches (the flap and the start of wall 1) inside one
  zero-thickness mesh is genuinely non-manifold (confirmed via the
  checker: 3 non-manifold edges) -- real paper has thickness and two
  glued sheets aren't one continuous surface either, so this is a
  closer model of reality, not just a workaround.
- **Bottom**: a separate flat panel, not an auto-generated end cap.
  The auto-cap's outward-normal convention (correct for a solid capped
  rod) points a floor's visible surface away from the camera for an
  open-top container, where you need the inward/upward-facing side
  visible instead -- not a bug, a mismatch between two legitimate
  conventions. A separate panel also matches how real box floors often
  work (a dropped-in, taped piece, not a continuation of the walls).
- **Tape**: `attach child=tape to=box_body at=<local-coords>` --
  confirmed this existing op already does exactly what was asked
  (pure positional/parent-child placement, stays fully separate and
  independently deletable, none of `weld`'s "always exactly one piece"
  semantics) rather than building a new op for it.

Two real, separate bugs found and fixed along the way, both already shipped in earlier point releases (0.8.3's `world_radius` fix; a mispositioned glue flap caught directly by `generate_feedback()`'s text report, not by any amount of visual rendering). A third, pre-existing gap was found but is NOT fixed in this release: `_surface_point()`
(what `attach ... surface=true` relies on) has never supported
`prism` at all; worked around here via explicit `at=` coordinates.

`test_op_colour` updated (the only existing test tightly coupled to
box3's old internal object names, `panel_front` etc.) to target
`box_body` instead, and strengthened with an explicit "was the target
actually found" assertion -- the old version would have silently
passed vacuously (no crash, assert simply never reached) against a
renamed/missing target, exactly what would have happened here
unnoticed if not checked directly rather than assumed. Every other
box3-dependent test (STL/OBJ/glTF export, ANSI render, feedback
report, sample-installer) was already generic enough to need no
changes. 79/79 tests passing, verified from the actual 0.8.4 zip including a render of the saved asset using its own default
viewpoint (no extra camera setup needed to get a decent composition).

## 0.8.3 (2026-08)

**`scene.world_radius()` fixed to account for a custom bend profile.**
Found while rebuilding `box3` as a properly folded box  a bent object's camera framing was
badly wrong (rendered as a tiny sliver in the corner of the frame,
mistaken at first for a display/zoom bug), traced back to
`world_radius()`'s prism branch only ever reading `radius` (and
`radius_profile` for taper) -- a custom bend profile leaves `radius`
at its unrelated stale default (0.5), so a bent object's computed
"how big is this thing" answer bore no relation to its real size (a
~27-unit-wide folded box measured at ~4.4, the same value as a plain
default-radius prism of the same length). `_camera_dist` (used by
PNG-native, and by extension anything that shares its camera-fit
logic) uses this value directly, so every bend-based object's framing
was affected, not just this one box. Fixed by measuring the actual
profile's farthest-corner distance from local origin when a custom
profile is set, falling back to the existing radius-based logic
otherwise (fully backward compatible -- every non-bend prism is
unaffected). 1 new regression test, proven via revert-and-restore
(reverting reproduces the exact 4.38-vs-expected-15+ mismatch measured
while diagnosing this live). 79/79 tests passing.

Also worth recording, not fixed in this release: while chasing
this, `_surface_point()` (used by `attach ... surface=true` for
flush-against-surface placement) turned out to have never supported
`prism` at all, bend-based or not -- its own docstring lists only
sphere/icosahedron/octahedron/cube/cylinder, falling back to a sphere
approximation for anything else. Not a regression, a pre-existing gap;
worked around for the immediate task (manual positioning) rather than
fixed, since it's a separate, larger piece of work (teaching that
function to project onto an arbitrary swept/bent surface) than this release had room for.

## 0.8.2 (2026-08)

**Real, long-standing PNG-native shading bug found and fixed -- flat,
washed-out renders on every object, every camera angle, present since 0.7.0.** Reported by comparing a fresh render of the bundled `box3` sample against a known-good
reference image; investigated by first checking whether this was a
regression from the PNG-native rewrite in 0.8.1 (its per-member colour work) before assuming anything -- it wasn't. Traced back through 0.8.0, 0.7.1, and finally the original 0.7.0 package: identical washed-out result at every point, confirming it predates all of them.

Root cause, found by direct measurement rather than guessing from the
image alone: sampled actual rendered pixel colours and found every
single one matched its object's base material hex shaded at EXACTLY
the minimum possible brightness (`ambient=0.6`, zero diffuse
contribution) -- e.g. `#c1a377` (193,163,119) always rendering as
(115,97,71), `#2050d0` always as (19,48,124), and so on for every
material in the scene, with no variation at all between differently-
oriented faces. Instrumented the actual lighting term feeding the
shade function and confirmed it directly: `rnz2` (the face's normal-Z
in camera space) was positive for every single visible triangle in a
real multi-faced scene, but the code called `_shade(rgb, -rnz2)` --
negating it -- so `t = max(0, normal_z)` clamped to exactly 0 for
every triangle, universally, regardless of actual face orientation.
Cross-checked against the sphere-rendering pass in the same file
(`_shade(rgb, nz)`, unnegated, `nz` always >= 0 by construction as a
square root), confirming the positive-for-lit convention is what
`_shade` actually expects everywhere else -- the tessellated-triangle
pass's negation was the anomaly, not the norm. Fixed by removing it:
`_shade(rgb, rnz2)`.

Effect: every PNG-native render of every object with more than one
distinctly-oriented face now shows real, varied shading instead of
flat minimum-brightness colour everywhere -- confirmed on `box3`
directly (before: a nearly featureless brown blob and pale, washed-out
cards; after: distinct box faces at different brightness levels, and
rich, saturated card colours) and via direct pixel sampling (brightness
spread on a real render went from a single repeated value to a
genuine multi-level range).

1 new regression test, proven via revert-and-restore -- with a real
correction needed along the way: the test's first version passed even
with the bug reintroduced, because it converted the image to RGB
before sampling, which silently drops alpha and turns a transparent
background into opaque black, inflating the apparent brightness spread
with background pixels that were never real geometry. Fixed by
filtering on alpha instead of dropping it, at which point the test
correctly failed against the reintroduced bug (exactly one distinct
colour across the whole rendered object) before being restored.
78/78 tests passing, verified from the actual 0.8.2 zip.

## 0.8.1 (2026-08)

**Three flagged follow-ups from 0.8.0 addressed in one pass: closing a
custom bent profile into its own loop, self-weld colour propagation for
open profiles, and per-member colour across a cross-object weld
(flagged back in 0.7.2) -- plus two bugs found along the way, one of
them unrelated to any of the three but real.**

**1. Closing a custom bend profile into its own loop.** `bend` gained
`close=true` (on any call, though it only makes sense on the last one),
letting an arbitrary custom cross-section built segment-by-segment
become a genuinely closed polygon -- an irregular pentagon `sides`/
`radius` can't represent, say -- not just the open ribbon shape `bend`
already supported.
- N bend segments closed gives N corners, matching `sides=N`'s own
  convention directly, not N+1 -- the walk's own final endpoint is
  redundant once closed (it plays the same role the start point
  already does), dropped rather than treated as a genuine extra corner.
- Real bug caught before shipping: `_prism_ring` (which actually
  generates the cross-section points) was gated on `is_open_profile`,
  which is `False` for a *closed* custom profile -- meaning it silently
  fell through to the regular-polygon/elliptical fallback instead of
  using the custom points at all, producing a corner-count mismatch and
  an immediate `IndexError` the first time a closed profile was
  tessellated. Fixed by gating on the correct, broader condition
  (`is_custom_profile`, true for open OR closed) instead.
- `is_aligned`'s rotational-symmetry fast path (skip explicit seam
  bridging, assume coincidence) was already correctly restricted away
  from open custom profiles, but a CLOSED custom profile hit the same
  problem -- it has no general rotational symmetry either, so the
  regular-polygon period formula would be wrong for it too. Fixed the
  same way: any custom profile, open or closed, only trusts the trivial
  360-degree-multiple case, never sides-based periods.
- 5 new regression tests, 2 proven via revert-and-restore (the
  `_prism_ring` gate and the `is_aligned` fix -- the latter needed a
  specifically-chosen twist angle, 90 degrees against a stale default
  `sides=4`, to actually discriminate the bug; an arbitrary "misaligned"
  angle like 37 degrees turned out not to, caught by testing the test
  itself before trusting it).

**2. Self-weld colour propagation (`_seam_map_out`) now works for open
profiles too**, not just closed ones. Previously skipped entirely for
`is_open_profile` -- turned out unnecessary: the underlying nearest-
position matching is purely geometric and doesn't care whether the ring
is open or closed. The one real fix needed: an open profile only has
`n_corners-1` real WALLS (one corner is a dangling rail end that starts
nothing), even though it has `n_corners` CORNERS -- the naive "just
remove the gate" version populated a seam-map entry pointing at a wall
index with zero triangles in the actual mesh, caught by testing a real
multi-segment open profile directly, not anticipated in advance. Fixed
by restricting which entries get written (not the correspondence
computation itself, which already generalised correctly) to indices
that are real walls. Verified spatially, not just numerically: the two
walls any populated entry connects must have zero distance somewhere
between their actual geometry, confirming the mapping means what it
claims.

**3. Per-member colour preserved across a cross-object weld.** Since
0.7.2, a fused group's combined mesh entry used one representative
material for the whole blob in every flat-triangle exporter -- flagged
as a known simplification at the time, not silently dropped. Fixed for
the two exporters that already do per-triangle colour resolution
(`export_svg`, `export_png_native`) via a new `tessellate_scene`
parameter, `_origin_mats_out`, mirroring the existing `_side_tags_out`
pattern: a parallel per-triangle list of which original member's
Material governs each triangle in a fused blob. OBJ/STL/glTF/X3D still
use the single representative material (STL has no colour concept at
all, so this is moot there; OBJ/glTF/X3D could support per-face
materials with more work -- flagged as a further follow-up, not
attempted this pass). POV-Ray was never affected either way -- each
member already keeps its own analytical declaration and colour inside
a shared `union{}` block.
- A second, real bug found in the SAME code path this was investigating
  through, not one of the three flagged items itself: a fused group's
  combined label (e.g. `'body+neck'`) never matched any key
  `_side_tags_out` actually populated -- only per-member keys like
  `'body'`/`'neck'` were ever set -- silently losing even a member's OWN
  per-side colour overrides the moment it became part of a weld group,
  not just cross-member colour. Fixed by building and exposing a
  correspondingly combined `_side_tags_out[label]` entry alongside
  `_origin_mats_out`.
- A THIRD, more fundamental bug found investigating why the colour fix
  "wasn't showing up" in PNG-native: `export_png_native` never called
  `tessellate_scene` at all -- it iterated scene objects individually
  via `tessellate_object`, completely bypassing weld-bridge generation
  and fused-group combining. A welded pair's connecting geometry was
  silently missing from every PNG-native render (confirmed directly:
  1020 triangles gathered the old way vs. the correct 1046 on a real
  welded test scene, exactly the 26-triangle bridge gap) -- the same
  class of bug the POV-Ray exporter had and was fixed for when weld/fuse
  were unified in 0.7.2, except this exporter never got that fix at the
  time. Restructured to use `tessellate_scene` directly, gaining correct
  weld-bridge geometry AND per-member colour together.
- Verified visually, not just numerically: rendered a real welded,
  two-member, differently-coloured scene through both fixed exporters
  and confirmed by eye that the blue body and red neck are genuinely
  two distinct colours in the actual output image, not just a passing
  assertion.
- 4 new regression tests, 1 proven via revert-and-restore (removing the
  combined `_side_tags_out`/`_origin_mats_out` population produces the
  exact expected failure -- and strikingly, every single SVG fill
  collapsing to one uniform shaded colour, `#1c2e8c`, instead of a mix
  of red- and blue-dominant fills). One test needed a real fix after
  first writing it: an exact-hex-string match against the SVG output
  failed even with the correct code, because the exporter shades every
  fill by face normal before writing it -- rewritten to check actual
  RGB channel dominance (red-dominant vs blue-dominant fills both
  present) instead, which is what the claim actually needs to mean.

77 tests passing (up from 66 at the end of 0.8.0), verified from a
clean reinstall of the actual 0.8.1 zip.

## 0.8.0 (2026-08)

**`bend` added: a genuinely open, custom prism cross-section, and DM's
first real Mobius construction.** A prism's cross-section was, until now, always an auto-generated
regular polygon (`sides`/`radius`) -- there was no way to hand it an
arbitrary custom shape, closed or open, and every existing "open" op
(`open`, `punt`, now `hollow`) only ever affected the two termini of
the sweep, never the cross-section itself. That's a categorically
different kind of openness from what a genuine Mobius band needs (a
cross-section that's an open arc with two free rails, at every point
along the length, not just the ends) -- confirmed by working through
both structurally and by checking that neither of two proposed
workarounds (bending a sheet via existing ops; hollowing then slicing
a prism) is actually buildable with the ops that existed before this
entry.

- `bend target=<id> length=<n> [angle=<deg>]` -- lays down one straight
  segment of a custom cross-section, turtle-style (like a sheet-metal
  brake, folding paper, or rolling plasticine), turning by `angle`
  before laying it. Cumulative, same pattern as `pierce`. A deliberately
  GENERIC primitive, not a single-use "make an open tube" op: the same
  tool builds a C-channel, an I-beam, box3's flat net (which turned out
  to have been built as six separately-hinged cube panels wired
  together with `null` "hinge" transforms rather than one continuous
  folded sheet -- confirmed by reading the actual asset file, a real,
  concrete example of exactly the brittle single-use pattern `bend` replaces), or the open two-rail ribbon a
  Mobius construction needs.
- The profile this builds is OPEN by construction -- two free ends,
  never auto-closed. Every op that already treated "however many wall
  panels this prism has" generically (`twist`, `curve`, `weld`) keeps
  working on a bent profile completely unchanged, with zero new
  closing logic needed: self-weld's existing coincidence-gluing
  mechanism, built for closing a closed polygon's ring-to-ring seam,
  turned out to already be exactly the right mechanism for closing an
  open profile's much smaller end-loop too, once verified. `taper`,
  `pierce`, and `punt` do NOT yet compose with a bend profile (they're
  all defined in terms of a single scalar radius, which a custom
  cross-section doesn't have) -- combining them raises a clear error
  rather than silently producing wrong geometry.
- The first segment is centred on local (0,0) rather than starting
  there -- caught as a real, necessary fix, not a stylistic choice: an
  uncentred first segment put one corner exactly on the spine axis for
  every frac (rotating a point at the origin never moves it), which
  collapsed a single bend call's ribbon into a degenerate fan from the
  axis to one real edge rather than a proper two-sided strip. Found by
  testing the minimal one-segment ribbon case directly and noticing
  the boundary-edge count didn't match expectations, not anticipated
  in advance.
- `_bridge_rings` (the shared routine underneath every prism wall
  segment, self-weld's closing band, and cross-object weld bridges)
  gained an `open_ring=` parameter to skip the final wraparound
  connection for an open profile, and a general degenerate-triangle
  guard: a bent open profile's own two corners can land within
  floating-point noise of each other after a symmetry-inducing twist
  (an exact 180 degree twist on a centred 2-point ribbon, say) even
  though the two coordinates were computed via genuinely different
  paths -- caught by testing a real welded Mobius construction
  directly and finding zero-area triangles in the output, not
  anticipated in advance. Fixed generally (skip any triangle with two
  near-coincident vertices, regardless of cause) rather than special-
  cased to this one trigger.
- **The actual result, checked, not assumed:** a ribbon built purely
  from `bend` + `curve` + `twist` + `weld` -- no special-casing
  anywhere in the exporter or orientability checker -- comes back
  genuinely non-orientable at an odd half-twist (180, 540 degrees),
  and orientable again at an even one (360, 720 degrees), matching the classical rule. Verified two
  independent ways: the validated edge-adjacency BFS-parity checker
  (`tools/orientability_check.py`, itself re-validated against its own
  control cases fresh before trusting it here), AND, independently,
  `_boundary_loops`'s directed boundary-walk failing to complete a
  cycle on this specific construction -- traced down rather than
  dismissed as a bug: a directed boundary walk implicitly assumes a
  globally consistent triangle winding to build its "next" pointers,
  which a non-orientable surface's triangulation cannot have by
  definition, so the walk's failure here is a second, structurally
  independent confirmation of the same result via a completely
  different code path, not a coincidence. Also confirmed robust across
  segment counts (16/32/64) and ribbon widths (0.3/1.0/2.5) -- an
  orientability result that changed with mesh resolution or physical
  width would mean the test was measuring something other than actual
  topology.
- Both README copies and `op_weld`'s docstring updated with the
  precise, now-two-part orientability claim (closed cross-section:
  always orientable, twisted tori only; open cross-section via `bend`:
  genuine Mobius bands, verified) -- not a blanket rewrite of the
  earlier, still-correct-for-its-scope "always orientable" note.
- 10 new regression tests: profile construction and validation, the
  centring fix, rejection of bend combined with taper/pierce/punt,
  backward-compatibility of an unset profile (byte-identical to every
  prior prism), zero degenerate triangles at the weld seam, the core
  non-orientability result, the odd/even twist rule across four twist
  values, and robustness across segment counts and widths. Proved
  three of them actually catch what they claim to via revert-and-
  restore: reverting the degenerate-triangle guard, and separately the
  first-segment centring, both produce the exact expected failures
  before being restored. 66/66 tests passing.

## 0.7.3 (2026-08)

**`hollow` extended to support `prism`.** Previously `hollow`'s
supported-type list was sphere/cube/cylinder/cone/capsule/icosahedron/
tetrahedron/octahedron/dodecahedron -- `prism` was missing, which was a
real gap: a prism is structurally a generalized cylinder (N flat sides
instead of one smooth curved one), and the exact same "smaller
concentric copy, shrunk by wall, subtracted" mechanism already used for
cylinder applies to it directly.

- `prism` added to `_HOLLOWABLE`. Shrinks `radius`/`length` the same way
  cylinder shrinks `radius`/`height`; carries `sides`, `segments`,
  `twist`, `curve`, `merged`, and `radius_z` across to the cavity
  unchanged, so a hollowed twisted or curved tube's inner wall follows
  the exact same cross-section shape and twist/curve path as the outer
  shell at a smaller radius -- not a plain circular hole cut through a
  shape that isn't straight or circular.
- `open=` accepts prism's own `start`/`end` vocabulary (matching
  `op_open`/`op_punt` elsewhere in the codebase) rather than cylinder's
  `top`/`bottom` -- and rejects the wrong vocabulary for a given target
  type with a clear, type-specific error instead of silently producing
  a wrong result.
- Explicitly refuses to hollow a tapered prism (`radius_profile` set):
  wall-thickness-aware profile scaling -- where the cavity's radius
  would need to track the outer wall's varying radius minus `wall` at
  every point along the taper, not just shrink one flat radius value --
  isn't implemented. Raises a clear error rather than silently
  producing a wall of inconsistent thickness. Flagged as a real
  follow-up, not silently dropped.
- 5 new regression tests (radius/length shrink correctness, prism
  open-vocabulary acceptance and rejection in both directions, twist/
  curve/segments inheritance onto the cavity, tapered-target rejection,
  POV-Ray export still produces a `difference{}` block). Verified they
  actually catch the gap they test: reverted the `_HOLLOWABLE` addition
  and confirmed all 5 fail with the exact original "not hollowable"
  error, then restored.

**Clarified, not changed:** hollowing a prism (even with the fix above)
does NOT produce an "open cross-section" in the topological sense
needed for a genuine single-surface Möbius construction -- it produces
a picture-frame-shaped tube (two nested closed-loop cross-sections,
outer wall and inner wall), not a ribbon with two free long edges. That
gap -- a prism cross-section defined as an open arc/polyline rather
than always a closed polygon -- is still an open item from 0.7.0; see the note further down this file.

## 0.7.2 (2026-08)

**`weld`/`fuse`/`merge` unified into one operation, always producing
one seamless piece.** Previously these were two separate mechanisms:
`merge` (a single prism's own two ends, genuinely seamless already)
and `weld` (two different objects, which left TWO top-level scene
objects plus a floating bridge with its own synthetic label -- "two
pieces that happen to touch", not a real weld). Welding a piece to itself or to another piece should never leave you with more than one piece (as with steel), so these are now one operation end to end:

- `op_weld` handles both cases. `to=` omitted (or equal to target) is
  a self-weld (the old `merge` case); `to=<id2>` is a cross-object
  weld. `op_merge` and the `fuse` alias both route to the same
  function -- one implementation, not three.
- `tessellate_scene()` now unions connected objects via Union-Find
  over weld directives and emits a fused group as ONE combined
  (triangles, material, label) entry -- e.g. `body+neck`, not `body`,
  `neck`, and a separately-labelled `neck_weld_body` bridge as three
  fragments. Verified structurally, not just by triangle count: the
  combined mesh passes the validated orientability checker as a
  single connected component with zero boundary edges and zero
  non-manifold edges -- genuinely watertight, not merely
  triangle-count-matching. Objects with no weld relationship pass
  through completely unchanged.
  - Known simplification: the combined entry currently uses one
    representative material (the alphabetically-first member's) for
    the whole flat-triangle blob in SVG/OBJ/STL/glTF/X3D/PNG-native --
    per-sub-part colour is not yet preserved across a cross-object
    weld in those exporters. Flagged as a follow-up, not silently
    dropped.
- `export_povray` updated to match: each welded member still keeps
  its own separately-declared analytical geometry (a welded sphere
  stays a native `sphere{}`, not a triangle blob, exactly as before),
  and now pulls ONLY the connecting bridge patch via a new
  `_bridges_out` tessellate_scene parameter instead of diffing the
  combined blob against real object ids -- the latter would have
  silently re-emitted each member's full geometry a second time as an
  unwanted mesh2 duplicate on top of the analytical declaration
  already emitted. Caught and fixed before shipping, verified by
  counting POV-Ray declaration comments and mesh2 blocks on a real
  welded scene (exactly one declaration each for both members and the
  bridge, no duplication).
- One pre-existing test (`test_gltf_export_includes_weld_bridge`)
  broke as a direct, correct consequence of the semantic change --
  it asserted the presence of the old fragmented `neck_weld_body`
  node. Updated to assert the new correct structure instead (one
  `body+neck` node, and confirms `neck`/`body` do NOT also appear as
  separate top-level nodes) -- not papered over.
- Both README copies and every op docstring updated to describe the
  unified verb; `--help-ops` (CLI reference, dynamically generated
  from `OPERATIONS` and each function's docstring) reflects this
  automatically with no separate doc-string list to maintain.

## 0.7.1 (2026-08)

**Bug fixes (found via direct testing against the shipped 0.7.0 package):**
- `exporters.py`'s `img.getdata()` call (Pillow 14 removal path,
  scheduled 2027-10-15) was still present and firing a live
  `DeprecationWarning` on every `ansi_render()` call, despite having been believed fixed. Fixed for real with a
  new `_get_pixel_data()` helper: uses `get_flattened_data()` on
  Pillow >= 12, falls back to `getdata()` on older Pillow. Verified
  byte-identical output between both methods before switching, and
  confirmed clean under `-W error::DeprecationWarning`.
- `export_gltf` had THREE real, live bugs -- also believed fixed earlier but reproduced directly on the shipped 0.7.0 package before
  touching anything:
  1. Missing `base64` import -- `NameError` on every glTF/GLB export.
  2. Missing `json` import -- `export_stl` had a *local* `import json
     as _json` scoped only to itself; `export_gltf` used that same
     `_json` name but never imported it, so it was unbound in that
     function's scope. Fixed by moving `base64` and `json` to proper
     module-level imports and removing the local alias entirely.
  3. `export_gltf`'s final triangle-count line unpacked
     `tessellate_scene()`'s return value as `(tris, mat)` 2-tuples;
     the actual return format (established when `export_obj` was fixed earlier) is `(tris, mat, label)` 3-tuples.
     Fixed the unpack; this bug was silent because it only fires on
     the final summary line, after the export itself had already
     written to disk.
- All three were confirmed to actually reproduce the exact reported
  failure by temporarily reverting each fix and re-running the new
  regression tests below -- all four glTF-affecting tests failed on
  the reverted code with the expected `NameError`s, then passed again
  once restored.

**New test coverage (STL and glTF/GLB had zero prior coverage -- how
the above bugs shipped unnoticed in the first place):**
- `test_stl_export_basic` -- binary STL header/triangle-count/file-size
  consistency, plus camera sidecar JSON structure.
- `test_stl_export_triangle_geometry_is_finite` -- catches NaN,
  absurd-magnitude, or degenerate zero-length normal data that a bare
  "file exists" check would never notice.
- `test_stl_export_includes_weld_bridge` -- proves weld-bridge geometry
  (a body prism + a pierced hole + a welded open-ended neck) actually
  reaches STL output, not just `tessellate_scene()` in isolation.
- `test_gltf_export_basic` -- glTF JSON structure, mesh/node/camera
  counts, `DwarvenCamera` node presence.
- `test_glb_export_binary_structure` -- GLB magic number, declared vs
  actual file length, JSON chunk type and parseability.
- `test_gltf_export_includes_weld_bridge` -- same weld-bridge proof as
  the STL test, for glTF's `neck_weld_body` node.
- `test_stl_gltf_triangle_counts_agree` -- cross-format consistency
  check; a mismatch means one exporter's tessellate_scene()
  unpacking/filtering has drifted from the other's.

## 0.7.0 (2026-08)

**Bug fixes:**
- `export_stl` was silently broken -- `struct` was used but never
  imported in `exporters.py`. No existing test covered STL export, so
  this shipped unnoticed. Fixed; a regression test should still be
  added.
- `export_png_native`'s auto-fit framing used a bounding-sphere
  approximation (`world_pos()` + `world_radius()`) that assumed the
  object's centre matches its nominal position -- wrong for a CURVED
  prism, where `world_pos()` returns the pre-curve local origin, not
  the loop's true geometric centre. Curved objects could render
  cropped, off-centre, or missing entirely. Fixed by additionally
  checking real tessellated vertex extents for curved prisms and
  widening the frame to cover them; never shrinks the frame, only
  grows it when needed.
- `export_povray` never called `tessellate_scene()` -- only the
  per-object `tessellate_object()` -- so weld-bridge geometry between
  two objects joined via `weld` was silently missing from POV-Ray
  renders, even though it exported correctly to OBJ/STL/glTF (which do
  go through `tessellate_scene()`). Confirmed by direct measurement
  (12 missing triangles on a minimal two-prism weld test) before
  fixing. Now emits an extra labelled `mesh2` block per weld bridge.
- Corrected false documentation claims (`op_merge`'s docstring, a
  `primitives.py` comment, both README copies) asserting that
  `prism`+`twist`+`curve`+`merge` produces "a genuine single-surface
  Mobius band". Verified false via a validated, control-tested
  edge-adjacency orientability checker across many side-counts and
  twist angles: this construction is always orientable (a twisted
  torus), because `merge` glues via pure rotation, which cannot
  produce non-orientability regardless of angle or side count. Docs
  now say "twisted torus", not "Mobius band".

**New:**
- `colour target=<id> side=<k> fill=<hex>` -- per-side colour override
  for prism side-walls, in addition to the existing whole-object
  `colour`. Automatically expands through a merged prism's *measured*
  seam correspondence (which raw side a merge's far end actually lands
  on -- not assumed from the twist formula, computed by nearest-position
  matching every time), so colouring one side also colours whichever
  other raw side it's physically continuous with after the weld.
- `tessellate_object()` gained optional `_side_tags_out` (per-triangle
  side index) and `_seam_map_out` (measured seam correspondence for a
  merged prism) parameters. Purely additive -- default behaviour and
  every existing caller are unchanged.
- `tessellate_scene()` gained the same two optional parameters,
  collected scene-wide, so every exporter that already goes through it
  (SVG, OBJ, STL, glTF, X3D, PNG-native, `--feedback`) gets correct
  per-side colour support from one shared implementation, rather than
  needing separate per-exporter wiring.
- `clay` added as a named colour alias (`colour ... fill=clay`),
  defined as the inverse of the default render background (both
  `export_povray` and `export_png_native` use black `(0,0,0)` as
  background RGB; inverse is white, `#ffffff`).

**Known still-open items:**
- No genuine open-cross-section `prism` mode yet -- every `prism`
  cross-section is a closed loop (N walls, fully sealed), so `merge`
  can only ever produce orientable twisted-torus results, never a true
  Mobius band (which needs a cross-section with a free edge). Spec is
  well-understood at this point (2 free rails instead of N sealed
  walls, glued by measured coincidence same as `merge` already does);
  not yet implemented.
- `export_stl` has no test coverage at all -- how the `struct` bug
  shipped unnoticed. Should get at least one regression test.

## 0.6.0 (2026-08)

**New primitive: `prism`** -- replaces the old dedicated `mobius` primitive
entirely. `prism` is a general N-sided swept tube (straight, twisted,
curved, tapered, pierced, punted) that composes with a handful of new ops
into Mobius strips, Klein-bottle-family constructions, vases, and
arbitrary vessel assemblies -- no dedicated "famous shape" primitives,
matching the digital-clay/Lego philosophy: a few basic primitives and
ops should be able to make anything, rather than hardcoding each shape.

New ops on `prism`:
- `twist target=<id> angle=<spec>` -- rotate the cross-section along the
  tube's length. `angle=` accepts a bare number (fraction of 360),
  `N%` (percent of 360), or `Ndeg` (literal degrees).
- `curve target=<id> angle=<spec>` -- bend a straight tube into an arc;
  `angle=1` (or `360deg`) closes it into a full loop.
- `merge target=<id>` -- weld a closed-loop prism's own two open ends to
  itself, producing a genuine single-surface Mobius-family result for

  any twist not aligned to a multiple of 360/sides (self-closes via
  position coincidence with no extra geometry needed when it IS aligned).
- `taper target=<id> profile=frac:radius,...` -- piecewise-linear radius
  profile along the tube's length (vases, bottle necks, tapered legs).
- `open target=<id> which=start|end|both` -- leave one or both flat end
  caps off instead of capping them.
- `punt target=<id> which=start|end height=<h> hole=<radius>` -- fold a
  prism's own end cap inward and up into a small open hole (a pushed-up,
  hollow vessel base), as a single continuous surface -- no second piece,
  no weld needed.
- `pierce target=<id> at=<frac> angle=<deg> radius=<R>` -- cut a hole in
  a prism's wall; cumulative, multiple holes via repeated calls.
- `weld target=<idA> to=<idB>` -- the cross-object counterpart to
  `merge`: welds two DIFFERENT objects' open boundaries together via
  a zipper-stitch loop-bridge (handles mismatched vertex counts and
  loop sizes). Cumulative: an object can weld to more than one target
  (repeated `weld` calls add independent relationships), each resolved
  at render/export time by whichever of the two objects' REMAINING
  (not yet claimed by an earlier weld) open loops sit closest together.
- `radius_z=` (set via `param`) -- elliptical cross-section instead of
  circular, for flat-ribbon (traditional ribbon-Mobius) shapes. Uses a
  genuinely different code path from the circular case: the ellipse
  point is computed at its untwisted base angle and then rigidly
  rotated by the twist, NOT folded into a combined angle before
  cos/sin (which is mathematically correct for a circle but visibly
  wrong for an ellipse -- confirmed directly on a test prism that the
  naive approach makes the cross-section wobble and shrink at
  intermediate twist angles instead of rotating rigidly).

**Real bugs found and fixed along the way** (each confirmed by direct
measurement, not assumed):
- Capping both ends of a `curve=360` loop creates overlapping
  non-manifold disks -- caps now skipped when curve is an exact
  multiple of 360.
- `merge`'s closing wrap-band duplicated the seam on an ALIGNED twist
  (already self-closed via position coincidence) -- wrap band now only
  fires when twist is genuinely misaligned to 360/sides.
- `weld`'s loop-bridge algorithm went through two real bugs before
  landing on a correct "zipper" stitch: (1) resampling both loops to a
  common vertex count inserts new points along one loop's own original
  edges that exist nowhere else in the mesh (a T-junction); (2) a
  naive nearest-diagonal greedy heuristic degenerates into two disjoint
  fans when the two loops differ a lot in size (proportional
  interleaving fixed this, provably can't degenerate that way).
- `_boundary_loops` returned pre-rounded coordinates; a downstream
  consumer rounding again at a different precision could round a
  twice-rounded value differently than the original float, silently
  splitting an edge. Now rounds only for internal matching, always
  returns full-precision originals.
- Welding two boundary loops that are exactly coincident (same radius,
  same position -- e.g. a prism's punted end butted flush against
  another prism's matching rim) is a degenerate input; the fix in that
  specific case is to not weld at all and rely on natural position
  coincidence, same mechanism that closes aligned-twist loops.
- `export_obj` had its own separate per-object tessellation walker that
  completely bypassed `tessellate_scene`'s cross-object weld pass,
  silently exporting unwelded geometry even though the identical
  construction tessellated correctly in-process. Fixed by routing
  through `tessellate_scene`; its return tuples extended to
  `(tris, material, label)` (weld bridges get a synthetic
  `id_weld_targetid` label) and propagated to the other 2 call sites
  (STL, glTF) with no behaviour change there.
- `world_radius()` had no case at all for `prism` -- fell through to a
  generic branch returning just the flat `radius` param, ignoring
  `length` and the taper profile entirely. This fed directly into
  camera framing and `--feedback` size labels, making any prism-based
  scene report and render wildly undersized.
- `_camera_dist()`'s margin factor was mathematically insufficient to
  fit a bounding sphere inside the renderer's 45-degree camera FOV
  (needed >= 1/sin(22.5deg) ~= 2.61x, had 1.8x, and before that a flat
  floor of 50.0 that swallowed the correctly-computed distance for any
  scene under ~28 units of reach). Confirmed general, not prism-specific,
  by testing a plain default sphere at the origin, which was also
  clipped top and bottom under the old factor.
- POV-Ray export (`export_povray`) had regressed to a flat,
  unshaded silhouette style: every one of 6 duplicated texture-writing
  call sites used `finish { emission 1.0 diffuse 0.0 specular 0.0 }`
  (self-illuminating, ignores scene lighting entirely), with zero
  light_source blocks and zero ambient anywhere in the file --
  contradicts "per-face POV-Ray shading" documented as a feature since
  0.2.0. Fixed with real light sources positioned relative to the
  (always-fixed) camera and a proper lit finish.
- The generic mesh2 tessellation path (used by `prism`, `torus`,
  subdivided Platonic solids -- anything without a native POV
  primitive) never had smooth per-vertex normals, only flat
  per-triangle faces, so curved shapes rendered visibly faceted
  regardless of tessellation density. Fixed by computing averaged
  face normals per shared vertex position and emitting
  normal_vectors/normal_indices so POV-Ray Phong-interpolates shading
  across each face.
- `export_povray` turned out to have TWO entirely separate, duplicated
  rendering pipelines (`emit_pov_object`, used only for merge_group/
  blob_group members, and a second `emit()` function that's the actual
  default path for ordinary scenes) that had quietly drifted apart:
  `emit()` had native `torus{}`/`plane{}` support `emit_pov_object`
  lacked (a torus inside a merge_group fell through to flat unshaded
  mesh2), while `emit_pov_object` had per-face baked cube shading
  `emit()` lacked (an ordinary non-grouped cube got flatter treatment
  than a grouped one). Fixed properly rather than patching both copies
  in parallel: extracted one shared `_emit_pov_geometry()` helper with
  the union of both feature sets; both callers are now thin wrappers.
  Net -115 lines in exporters.py despite the new function being added.
- Neither of `export_povray`'s two pipelines called `tessellate_scene`
  -- both walked objects directly, so weld bridges were silently
  missing from every POV-Ray render even after the OBJ-export version
  of this same bug was fixed. Fixed alongside the pipeline unification.

## 0.5.0 (2026-07)
- New primitive: `mobius` (radius, width, thickness, segments, half_twists).
  A genuine continuous swept solid with a real geometric half-twist, not
  a segmented/faceted approximation. Verified watertight (every mesh edge
  shared by exactly 2 triangles, confirmed across 6 different parameter
  combinations including even and odd half_twists values) and confirmed
  topologically correct (Euler characteristic 0, matching a genus-1
  closed twisted tube). 3 new permanent regression tests added.
  Root cause of an earlier broken attempt: the geometry sweep incorrectly
  ran through a full double loop (4*pi) for odd half_twists, based on a
  true fact about the strip's idealised 1D boundary *curve* (which does
  need 4*pi to trace its own length) wrongly generalised to the 2D solid
  *surface* (which is fully covered by a single 2*pi sweep) -- the extra
  loop silently regenerated the whole surface a second time with permuted
  corner labels, producing genuine duplicate, non-manifold geometry.
- Fixed: __init__.py's __version__ string was still "0.4.0" while
  pyproject.toml had already been bumped to "0.4.1" in the previous
  release -- the two had drifted out of sync. Both now read the same
  value; worth checking both files together on every future version bump.

## 0.4.1 (2026-07)
- Fixed: _install_samples() looked for bundled .dms files in the wrong
  directory (the package code directory itself, plus a samples/ subfolder
  that never existed), instead of assets/ where they actually live. On a
  fresh install this meant most or all sample scenes silently failed to
  appear under the samples directory -- reported as only one file out of
  six showing up. _install_samples() runs on every invocation (the tool
  is stateless and has no concept of "first run"), and now correctly
  finds every bundled sample each time; the existing per-file
  no-overwrite check was already correct and is unchanged.
- Fixed: pyproject.toml's package-data entry used a "../assets/*.dms"
  glob, which setuptools cannot resolve outside the package directory --
  this meant even a proper pip install would never have bundled the
  sample files at all. assets/ has been moved inside the package
  (dwarvenmodeller/dwarvenmodeller/assets/) and the manifest fixed to
  match, verified by building an actual wheel and confirming the .dms
  files are present inside it.
- Fixed: two leftover local "import pathlib" statements inside main()
  were shadowing the module-level import for the entire function scope,
  which broke file resolution (--file <name> with no path) with a
  NameError whenever it ran after those statements were defined.
  Removed as redundant duplication.
- Sample and config storage location changed from ~/.dwarvenmodeller/ to
  the XDG-compliant $XDG_DATA_HOME/dwarvenmodeller/ (default
  ~/.local/share/dwarvenmodeller/), per the XDG Base Directory
  Specification. The old ~/.dwarvenmodeller/samples/ location is still
  checked as a read fallback so existing installs don't lose files
  already there, but all new installs write to the XDG path.
- Removed a duplicate, dead top-level assets/ directory left over from
  the relocation; the package-internal copy is now the single source of
  truth for bundled samples.
- Added regression tests for the sample-install path bug and the
  never-overwrite guarantee, using an isolated fake $HOME so they don't
  touch the real environment.

## 0.4.0 (2026-07)
- Fixed: press() silently discarded a user-specified at= coordinate and
  relocated the target to an arbitrary +Z-offset position whenever target
  and into shared the same centre (e.g. a cavity placed at=0,0,0 directly
  on top of the object it was pressed into). This produced a one-sided
  socket instead of the intended result, with no warning that the
  specified position had been overridden.
- press() now raises a clear error on coincident centres instead of
  guessing a direction, and accepts an explicit axis=x|y|z|-x|-y|-z to
  make the press direction a deliberate choice when centres do coincide.
- New op: hollow target=ID wall=N [open=top|bottom|none]. Carves a
  concentric interior cavity for vessels -- mug, bowl, cup, vase, hollow
  box -- which press was never designed to do (press is a one-sided
  directional dent, not a concentric shell). Supports sphere, cube,
  cylinder, cone, capsule, and the four platonic solids. Reuses the same
  deformed_by=/carve=true POV-Ray difference{} mechanism press already
  established, so no render-side duplication was introduced.

## 0.3.5 (2026-06)
- --export and --feedback now execute in the order they appear on the
  command line, not a fixed internal order. A failed --export after
  --feedback no longer prints before the feedback it was supposed to follow.

## 0.3.4 (2026-06)
- --export failure (e.g. missing format=) no longer aborts the whole run
- --feedback now always runs even if --export in the same invocation fails
- Exit code correctly reflects export failure (1) while still printing feedback

## 0.3.3 (2026-06)
- --export with empty or missing format= no longer silently defaults to svg
- Now shows an error with the full list of available export formats

## 0.3.2 (2026-06)
- Fixed crash: ansi_render circular import broke --feedback after package split
- Fixed crash: empty format= in --export caused FileNotFoundError on os.getcwd()
- --export now defaults cleanly to svg when format= is given with no value
- Graceful fallback if current working directory no longer exists

## 0.3.1 (2026-06)
- --support now mentions --license
- Philosophy footer now lists --license and --support clearly

## 0.3.0 (2026-06)
- Modular package split from monolithic script
- Tessellation-based native PNG renderer (cubes, spheres, all shapes)
- Per-face POV-Ray shading via native rotation convention
- Human-friendly op vocabulary: yaw/pitch/zoom/turn/tilt/place
- Colour name aliases (red, navy, coral...)
- --no-save is now a proper dry-run (auto-triggers feedback)
- --repl removed (anti-philosophy)
- New scene default yaw=180 (faces you)
- Sample scenes auto-installed to ~/.dwarvenmodeller/samples/
- File search path: current dir then ~/.dwarvenmodeller/samples/
- .dms extension auto-added if missing

## 0.2.0
- POV-Ray export with per-face shading
- SVG export via vtracer
- look_at centred in all renderers
- Compass rule established

## 0.1.0
- Initial release
