"""Assembly check on meshes: does the board slide into the shell, how much play is left, how thin are the walls. Read only.

  blender -b -P fit_check.py -- insert --moving board.glb ssd.glb --fixed base.glb --dir 0,0,-1 --travel 24
  blender -b -P fit_check.py -- play   --moving board.glb --fixed base.glb --dir 0,0,-1 --travel 24
  blender -b -P fit_check.py -- tilt   --moving board.glb --fixed base.glb --dir 0,0,-1 --travel 24
  blender -b -P fit_check.py -- wall   --part base.glb [--below 1.6]

insert  moves the part along --dir into its final position (the position in the files) in steps and lists every step where it cuts
        into the fixed parts, with the places
play    how far the part can sit off centre along the two axes across --dir before it touches, over the whole travel
        (0.05 mm steps, rounded down)
tilt    how many degrees the part may lean about its centre at several distances from the final position (0.25 deg steps, up to 5)
wall    thinnest walls of one part, measured along the inward normal from sampled surface points

Files: .glb / .gltf / .stl / .obj, all in one coordinate system, mm (glTF metres are recognised by size). Board: kicad-cli pcb export glb.
Shell: export STL or GLB from the CAD tool, or cadquery. glTF is Y up in the file; Blender turns it to Z up, STL stays as it is.
Limits: surfaces only. A part completely inside another solid does not touch its surface and is not reported; --seat keeps the final step
a little away so faces that rest on each other do not count. Nominal sizes: no plating, no machining tolerance, no cable stiffness.
Needs Blender (tried on 5.2). Exit code 1 when insert finds a collision or a wall is below --min-wall.
"""
import argparse
import collections
import logging
import math
import os
import random
import sys
import time

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def load(paths):
    logging.disable(logging.INFO)          # the glTF importer prints a line per mesh
    V, F = [], []
    for p in paths:
        if not os.path.exists(p):
            sys.exit('no such file: ' + p)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ext = p.lower().rsplit('.', 1)[-1]
        if ext in ('glb', 'gltf'):
            bpy.ops.import_scene.gltf(filepath=os.path.abspath(p))
        elif ext == 'stl':
            bpy.ops.wm.stl_import(filepath=os.path.abspath(p))
        elif ext == 'obj':
            bpy.ops.wm.obj_import(filepath=os.path.abspath(p), forward_axis='Y', up_axis='Z')
        else:
            sys.exit('format not supported: ' + p)
        bpy.context.view_layer.update()
        v, f = [], []
        for o in bpy.data.objects:
            if o.type == 'MESH':
                n = len(v)
                v += [o.matrix_world @ q.co for q in o.data.vertices]
                f += [[n + i for i in q.vertices] for q in o.data.polygons]
        if not v:
            sys.exit('no mesh in ' + p)
        if ext in ('glb', 'gltf') and max(abs(c) for q in v for c in q) < 2:
            v = [q * 1000 for q in v]
        n = len(V)
        V += v
        F += [[n + i for i in q] for q in f]
    return V, F


class Pair:
    """Moves the mesh with fewer triangles against a tree of the other one: same relative motion, far less work."""

    def __init__(self, moving, fixed):
        self.flip = len(fixed[1]) < len(moving[1])
        self.small, big = (fixed, moving) if self.flip else (moving, fixed)
        self.tree = BVHTree.FromPolygons(*big)
        self.centre = [(min(v[i] for v in moving[0]) + max(v[i] for v in moving[0])) / 2 for i in range(3)]

    def hit(self, M):
        """M moves the moving part. Returns [(place, count)] in the coordinates of the fixed part."""
        T = M.inverted() if self.flip else M
        A = [T @ v for v in self.small[0]]
        ov = BVHTree.FromPolygons(A, self.small[1]).overlap(self.tree)
        c = collections.Counter()
        for i, _ in ov:
            f = self.small[1][i]
            src = self.small[0] if self.flip else A
            p = sum((src[k] for k in f), Vector()) / len(f)
            c[tuple(round(x / 3) * 3 for x in p)] += 1
        return c.most_common(4)


def wall(a):
    V, F = load([a.part])
    t, R = BVHTree.FromPolygons(V, F), []
    random.seed(1)
    for f in F:
        for k in range(1, len(f) - 1):
            p, q, r = V[f[0]], V[f[k]], V[f[k + 1]]
            n = (q - p).cross(r - p)
            ar = n.length / 2
            if ar < 1e-5:
                continue
            n.normalize()
            for _ in range(max(1, min(60, int(ar * 1.2)))):
                u, v = random.random(), random.random()
                if u + v > 1:
                    u, v = 1 - u, 1 - v
                s = p + (q - p) * u + (r - p) * v
                h = t.ray_cast(s - n * 0.002, -n)
                if h[0] is not None and h[1].dot(n) < -0.5:      # facing wall only: a slanted hit near an edge is no wall
                    R.append((h[3], s, n))
    R.sort(key=lambda x: x[0])
    print('wall: %d samples, thinnest %.2f mm' % (len(R), R[0][0]))
    seen = []
    for d, s, n in R:
        if d > a.below or len(seen) >= 15:
            break
        if all((s - q).length > 8 for q in seen):
            seen.append(s)
            print('  %.2f mm at (%.1f, %.1f, %.1f), normal (%.1f, %.1f, %.1f)' % (d, *s, *n))
    return a.min_wall is not None and R[0][0] < a.min_wall


def main():
    ap = argparse.ArgumentParser(prog='fit_check.py', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=('insert', 'play', 'tilt', 'wall'))
    ap.add_argument('--moving', nargs='+')
    ap.add_argument('--fixed', nargs='+')
    ap.add_argument('--part')
    ap.add_argument('--dir', default='0,0,-1', help='direction of insertion, default 0,0,-1 (down)')
    ap.add_argument('--travel', type=float, default=24)
    ap.add_argument('--step', type=float, default=0.5)
    ap.add_argument('--seat', type=float, default=0.1, help='distance kept at the final position, mm')
    ap.add_argument('--max-play', type=float, default=1.0)
    ap.add_argument('--below', type=float, default=1.6)
    ap.add_argument('--min-wall', type=float)
    a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:])
    t0 = time.time()
    if a.mode == 'wall':
        return wall(a)
    P = Pair(load(a.moving), load(a.fixed))
    d = Vector([float(x) for x in a.dir.split(',')]).normalized()
    at = lambda s: Matrix.Translation(-d * s)                    # s = distance still to go
    n = int(a.travel / a.step)
    S = [a.seat] + [a.step * i for i in range(1, n + 1) if a.step * i > a.seat]
    bad = 0
    if a.mode == 'insert':
        for s in S:
            h = P.hit(at(s))
            if h:
                bad += 1
                if bad <= 12:
                    print('  touches with %.2f mm to go, at %s' % (s, ', '.join('(%g, %g, %g)' % q for q, _ in h)))
        print('insert: %d positions, %d with contact' % (len(S), bad))
    axes = [v for v in (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))) if abs(v.dot(d)) < 0.7]
    if a.mode == 'play':
        some = S[::max(1, len(S) // 8)]
        for ax in axes:
            for sg in (1, -1):
                lo, x, where = 0.0, 0.05, None
                while x <= a.max_play + 1e-9 and where is None:
                    for s in some:
                        h = P.hit(at(s) @ Matrix.Translation(ax * sg * x))
                        if h:
                            where = (s, h[0][0])
                            break
                    else:
                        lo, x = x, x + 0.05
                name = '%s%s' % ('+' if sg > 0 else '-', 'xyz'[max(range(3), key=lambda i: abs(ax[i]))])
                print('play %s: %.2f mm%s' % (name, lo, ' free (not searched further)' if where is None else
                      ', then touches at (%g, %g, %g) with %.1f mm to go' % (*where[1], where[0])))
    if a.mode == 'tilt':
        c = P.centre
        C, Ci = Matrix.Translation(c), Matrix.Translation([-x for x in c])
        for ax in axes:
            for s in (0.5, 2, 5, 10, a.travel * 0.8):
                r = []
                for sg in (1, -1):
                    g = 0.0
                    while g < 5 and not P.hit(at(s) @ C @ Matrix.Rotation(math.radians(sg * (g + 0.25)), 4, ax) @ Ci):
                        g += 0.25
                    r.append(g)
                print('tilt about %s with %.1f mm to go: +%.2f / -%.2f deg' % ('xyz'[max(range(3), key=lambda i: abs(ax[i]))], s, *r))
    print('%.1f s; nominal geometry from the files, nothing was measured on real parts' % (time.time() - t0))
    return bad


if __name__ == '__main__':
    r = main()
    sys.stdout.flush()
    os._exit(1 if r else 0)
