"""
Standalone, dependency-free mesh orientability checker.

Algorithm (standard): build face adjacency via shared undirected edges.
For each pair of adjacent faces sharing edge (a,b): if face A stores it
as directed (a,b) and face B stores the SAME edge as directed (a,b) too
(not the reversed (b,a)), then B must be "flipped" relative to A to keep
consistent orientation. BFS/DFS across the face-adjacency graph propagating
a flip-parity bit per face. If we ever reach an already-visited face whose
recorded parity contradicts what the current edge demands, the mesh (or
that connected component) is NON-orientable.

This is checked per connected component (via face adjacency), and the
whole mesh is reported non-orientable if ANY component is.
"""
from collections import defaultdict

def _round_pt(p, ndp=6):
    return tuple(round(c, ndp) for c in p)

def build_indexed_mesh(triangles, ndp=6):
    """triangles: list of (v0,v1,v2), each v a (x,y,z) tuple of floats.
    Returns (verts: list of xyz, faces: list of (i,j,k) index tuples)."""
    vid = {}
    verts = []
    faces = []
    for tri in triangles:
        idx = []
        for v in tri:
            key = _round_pt(v, ndp)
            if key not in vid:
                vid[key] = len(verts)
                verts.append(key)
            idx.append(vid[key])
        # skip degenerate triangles (collapsed to <3 distinct verts)
        if len(set(idx)) == 3:
            faces.append(tuple(idx))
    return verts, faces

def check_orientability(triangles, ndp=6, verbose=False):
    """Returns dict: {orientable: bool, components: int,
    non_orientable_components: int, boundary_edges: int,
    non_manifold_edges: int}"""
    verts, faces = build_indexed_mesh(triangles, ndp)

    # edge -> list of (face_idx, directed_as_stored)
    edge_owners = defaultdict(list)
    for fi, (a, b, c) in enumerate(faces):
        for (u, v) in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            directed = (u, v)
            edge_owners[key].append((fi, directed))

    boundary_edges = 0
    non_manifold_edges = 0
    # face adjacency: face_idx -> list of (other_face_idx, same_direction_bool)
    adj = defaultdict(list)
    for key, owners in edge_owners.items():
        if len(owners) == 1:
            boundary_edges += 1
            continue
        if len(owners) != 2:
            non_manifold_edges += 1
            continue
        (f1, d1), (f2, d2) = owners
        same_direction = (d1 == d2)  # True => faces store the shared edge
                                      # in the SAME direction, which is the
                                      # INCONSISTENT case for a properly-
                                      # wound manifold (adjacent triangles
                                      # should traverse a shared edge in
                                      # OPPOSITE directions when consistently
                                      # oriented) => the pair needs opposite
                                      # flip-parity to stay consistent.
        adj[f1].append((f2, same_direction))
        adj[f2].append((f1, same_direction))

    visited = {}
    n_components = 0
    n_non_orientable_components = 0

    for start in range(len(faces)):
        if start in visited:
            continue
        n_components += 1
        visited[start] = False  # False = "not flipped" relative to start
        stack = [start]
        component_non_orientable = False
        while stack:
            f = stack.pop()
            f_flip = visited[f]
            for (g, same_direction) in adj[f]:
                # same_direction True  => g needs OPPOSITE parity to f
                # same_direction False => g needs SAME parity as f
                required_g_flip = (not f_flip) if same_direction else f_flip
                if g in visited:
                    if visited[g] != required_g_flip:
                        component_non_orientable = True
                else:
                    visited[g] = required_g_flip
                    stack.append(g)
        if component_non_orientable:
            n_non_orientable_components += 1

    result = {
        'orientable': n_non_orientable_components == 0,
        'components': n_components,
        'non_orientable_components': n_non_orientable_components,
        'boundary_edges': boundary_edges,
        'non_manifold_edges': non_manifold_edges,
        'num_faces': len(faces),
        'num_verts': len(verts),
    }
    if verbose:
        print(result)
    return result
