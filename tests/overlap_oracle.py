"""Random pairs of spheres and cubes with an ANALYTIC overlap answer, to judge the overlap guard from outside.
One definition, used by the test suite and by dm_probes/fuzz_overlap.py.
Oracle: sphere-sphere (centre distance vs radii), box-box (interval overlap on x, y, z), sphere-box (distance from the
sphere centre to the box). DM tessellates spheres as inscribed polyhedra, so a pair is only judged when the analytic
answer is clear of the borderline: penetration or gap larger than MARGIN of the smaller shape's size."""
import math

MARGIN = 0.08


def random_shape(rnd, ident):
    c = [round(rnd.uniform(-2.5, 2.5), 2) for _ in range(3)]
    if rnd.random() < 0.5:
        r = round(rnd.uniform(0.4, 1.6), 2)
        return {'t': 'sphere', 'c': c, 'r': r, 'spec': f'sphere id={ident} radius={r} at={c[0]},{c[1]},{c[2]}'}
    w = [round(rnd.uniform(0.4, 2.4), 2) for _ in range(3)]
    return {'t': 'cube', 'c': c, 'w': w, 'spec': f'cube id={ident} width={w[0]} height={w[1]} depth={w[2]} at={c[0]},{c[1]},{c[2]}'}


def gap(a, b):
    """> 0: separation distance; < 0: penetration depth (approximate for sphere/box pairs)."""
    if a['t'] == 'sphere' and b['t'] == 'sphere': return math.dist(a['c'], b['c']) - a['r'] - b['r']
    if a['t'] == 'cube' and b['t'] == 'cube':
        return max(abs(a['c'][i] - b['c'][i]) - (a['w'][i] + b['w'][i]) / 2 for i in range(3))
    s, c = (a, b) if a['t'] == 'sphere' else (b, a)
    out = [max(abs(s['c'][i] - c['c'][i]) - c['w'][i] / 2, 0) for i in range(3)]; d = math.sqrt(sum(o * o for o in out))
    return d - s['r'] if d > 0 else -s['r']                                       # centre inside the box: deep overlap


def size(s): return s['r'] if s['t'] == 'sphere' else min(s['w']) / 2


def clearly_decided(a, b):
    """The analytic gap, or None when the pair is too close to the borderline to judge."""
    g = gap(a, b)
    return None if abs(g) < MARGIN * min(size(a), size(b)) else g
