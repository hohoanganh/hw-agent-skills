"""Check the solver against closed-form cases. Run after every change of pdn_sim.py. Exit 1 when one is off."""
import math
import sys

import numpy as np

import pdn_sim as P

STACK = [["L1", .0175, .035], ["L2", .142, .0152], ["L3", 1.422, .0152], ["L4", 1.546, .035]]
bad = 0


def check(what, got, want, tol):
    global bad
    err = abs(got / want - 1)
    bad += err > tol
    print("%-46s %9.3f  expected %9.3f  %+5.1f %%  %s" % (what, got, want, 100 * (got / want - 1), "ok" if err <= tol else "OFF"))


def strip(w, ln, layer):
    box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    a, b, y = 5, 5 + ln, 15
    nets = {"R": dict(poly=[[layer, box(a, y - w / 2, b, y + w / 2)]], trk=[], via=[], pad=[
        ["A.1", layer, box(a, y - w / 2, a + .1, y + w / 2), [a, y], 0], ["B.1", layer, box(b - .1, y - w / 2, b, y + w / 2), [b, y], 0]]),
        "GND": dict(poly=[[1, box(0, 0, 30, 30)]], trk=[], via=[[1, 1, .45, .2]], pad=[])}
    r = P.Rail(dict(size=[30, 30], stack=STACK, nets=nets, parts={}), ["R"])
    ka, kb = r.pad("A.1"), r.pad("B.1")
    r.tie(ka)
    r.tie(kb)
    r.connect([])
    L = r.ac(3e7, [], (kb, lambda w: 1e6), [], [[ka]])[0].imag / 2 / math.pi / 3e7
    V = -r.dc(kb, [], [(ka, 1.0)])[ka].mean()
    hh = abs(STACK[layer][1] - STACK[1][1])
    u = w / hh
    per = math.log(8 / u + u / 4) / 2 / math.pi if u < 1 else 1 / (u + 1.393 + .667 * math.log(u + 1.444))
    check("strip %.1f mm on L%d, R mOhm" % (w, layer + 1), V * 1e3, P.RHO / (STACK[layer][2] * 1e-3) * (ln - .1) / w * 1e3, .06)
    check("strip %.1f mm on L%d, L nH" % (w, layer + 1), L * 1e9, P.MU * per * (ln - .1) * 1e-3 * 1e9, .15)


for w in (.2, .5, 2, 6):
    strip(w, 10, 0)
for w in (.2, 1, 5):
    strip(w, 10, 2)
F = np.logspace(3, 8.5, 120)
Z = 1 / (1 / .1 + 2j * math.pi * F * 10e-6)
for t in (5e-7, 1e-6, 3e-6):
    check("RC step at %.1f us, mV" % (t * 1e6), P.step(F, Z, 1e-9, [t])[0] * 1e3, 100 * (1 - math.exp(-t / 1e-6)), .02)
sys.exit(int(bad > 0))
