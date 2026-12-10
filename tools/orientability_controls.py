import math
from orientability import check_orientability

def make_cube():
    """Simple closed cube, consistent outward winding. Known ORIENTABLE."""
    v = {
        0:(-1,-1,-1),1:(1,-1,-1),2:(1,1,-1),3:(-1,1,-1),
        4:(-1,-1,1),5:(1,-1,1),6:(1,1,1),7:(-1,1,1),
    }
    faces_idx = [
        (0,1,2),(0,2,3),   # bottom  (z=-1) normal -z
        (4,6,5),(4,7,6),   # top     (z=+1) normal +z
        (0,4,5),(0,5,1),   # front   (y=-1)
        (1,5,6),(1,6,2),   # right   (x=+1)
        (2,6,7),(2,7,3),   # back    (y=+1)
        (3,7,4),(3,4,0),   # left    (x=-1)
    ]
    tris = [(v[a],v[b],v[c]) for a,b,c in faces_idx]
    return tris

def make_sphere_like_bad_cube():
    """Cube with ONE face's winding deliberately reversed -- this should
    NOT register as non-orientable (a single bad face just flips locally
    and BFS re-consistent's it), it's a sanity check that flipping one
    face's stored winding doesn't fool the checker."""
    tris = make_cube()
    a,b,c = tris[0]
    tris[0] = (a,c,b)  # reverse one triangle's winding
    return tris

def make_reflected_strip(n_segments=12, width=1.0, length=10.0):
    """Hand-built FLAT RIBBON with a genuine reflected end-to-end gluing:
    (x, y=0) glued to (x, y=1) via a REFLECTION (y -> -y sense), i.e. the
    true paper-Mobius construction. This is ground truth NON-ORIENTABLE.

    Grid of (n_segments+1) x 2 points around a loop of `length`, two rows
    at y=+width/2 and y=-width/2 (cross-ribbon), but the LAST column's
    row assignment is swapped relative to the first column when we close
    the loop -- i.e. row A at the seam connects to row B at the start.
    This literally is the standard strip-with-a-half-twist construction.
    """
    pts_top = []    # y = +width/2 as function of position around loop
    pts_bot = []    # y = -width/2
    for i in range(n_segments):
        t = i / n_segments
        x = t * length
        pts_top.append((x, width/2, 0.0))
        pts_bot.append((x, -width/2, 0.0))

    tris = []
    for i in range(n_segments):
        j = (i + 1) % n_segments
        if j != 0:
            a, b = pts_top[i], pts_top[j]
            c, d = pts_bot[i], pts_bot[j]
        else:
            # closing segment: SWAP top/bot to realize the reflected gluing
            a, b = pts_top[i], pts_bot[j]
            c, d = pts_bot[i], pts_top[j]
        # two triangles per quad, consistent local winding
        tris.append((a, b, c))
        tris.append((b, d, c))
    return tris

if __name__ == '__main__':
    print("=== Cube (expect ORIENTABLE) ===")
    r = check_orientability(make_cube(), verbose=True)
    assert r['orientable'], "FAIL: cube should be orientable"

    print("=== Cube with one face's winding flipped (expect STILL ORIENTABLE -- checker should re-consistent it) ===")
    r = check_orientability(make_sphere_like_bad_cube(), verbose=True)
    assert r['orientable'], "FAIL: single flipped face should not break orientability"

    print("=== Hand-built reflected-gluing strip (expect NON-ORIENTABLE) ===")
    r = check_orientability(make_reflected_strip(), verbose=True)
    assert not r['orientable'], "FAIL: reflected strip should be non-orientable -- checker is broken"

    print("\nAll control cases behaved as expected. Checker validated.")
