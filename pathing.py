"""
pathing.py – Walking around obstacles (boxes in world coordinates: x1, x2, z1, z2).

route() plans straight legs that go around the boxes via their corners (used by mine.py in Lâm Sơn and
handover.py in the Bình Minh harbor). walk() follows such a route and copes with things that are not on the
map (lamp posts, parked vehicles, new props): when the server keeps resetting the position on a leg, it treats
the spot just ahead as blocked, plans a new way around it and tries again.
"""
import math

from tt_client import ANIM_WALK

BODY = 0.4      # keep this far from every box
TURN = 1.0      # detour waypoints sit this far outside a box corner
WALK_SPEED = 4.0
BLOCK = 0.8     # half size of the box put in front of the bot when it got stuck
RETRIES = 4     # new plans after getting stuck, per walk()


def grow(r, d):
    return r[0] - d, r[1] + d, r[2] - d, r[3] + d


def inside(p, r):
    return r[0] < p[0] < r[1] and r[2] < p[1] < r[3]


def hit(a, b, r):
    """Where (0–1) the segment a->b enters box r, or None (Liang–Barsky)."""
    t0, t1 = 0.0, 1.0
    dx, dz = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - r[0]), (dx, r[1] - a[0]), (-dz, a[1] - r[2]), (dz, r[3] - a[1])):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return t0


def route(a, b, obstacles, body=BODY, turn=TURN, depth=0):
    """Waypoints from a to b (b included) that go around the obstacles via box corners."""
    hits = []
    for r in obstacles:
        g = grow(r, body)
        if inside(a, g) or inside(b, g):
            continue   # already touching it (or the target is next to it): nothing to avoid
        t = hit(a, b, g)
        if t is not None:
            hits.append((t, r))
    if not hits or depth >= 6:
        return [b]
    _, r = min(hits)
    g, c = grow(r, body), grow(r, body + turn)
    corners = [w for w in ((c[0], c[2]), (c[0], c[3]), (c[1], c[2]), (c[1], c[3])) if math.dist(a, w) > 0.05]
    # a detour corner right next to another box would skip that box (see the inside check above): avoid those
    corners = [w for w in corners if not any(inside(w, grow(o, body)) for o in obstacles)] or corners
    free = [w for w in corners if hit(a, w, g) is None] or corners      # reachable without crossing the box
    clear = [w for w in free if hit(w, b, g) is None]                    # ... and from there on to b
    w = min(clear or free, key=lambda w: math.dist(a, w) + math.dist(w, b))
    return route(a, w, obstacles, body, turn, depth + 1) + route(w, b, obstacles, body, turn, depth + 1)


def free_spot(p, obstacles, body=BODY):
    return not any(inside(p, grow(r, body)) for r in obstacles)


def walk(c, spot, obstacles, what, tol=0.6, speed=WALK_SPEED):
    """Walk to spot around the obstacles. If the server keeps resetting the position on a leg (something not on
    the map is in the way), block the spot just ahead, plan a new way and try again (up to RETRIES times).
    True once within tol (+0.4) of spot."""
    extra = []
    for _ in range(RETRIES + 1):
        if not c.alive:
            return False
        if math.dist((c.x, c.z), spot) <= tol:
            return True
        stuck = False
        for wx, wz in route((c.x, c.z), spot, obstacles + extra):
            before, start = c.corrections, (c.x, c.z)
            c.travel(wx, wz, speed, ANIM_WALK, max_corrections=3)
            if not c.alive:
                return False
            if c.corrections - before >= 3:
                dx, dz = wx - start[0], wz - start[1]
                k = math.hypot(dx, dz) or 1.0
                ax, az = c.x + dx / k * (BLOCK + 0.5), c.z + dz / k * (BLOCK + 0.5)
                extra.append((ax - BLOCK, ax + BLOCK, az - BLOCK, az + BLOCK))
                c.log(f"Blocked on the way to {what} at ({c.x:.1f}, {c.z:.1f}) – trying a way around.")
                stuck = True
                break
        if not stuck:
            return math.dist((c.x, c.z), spot) <= tol + 0.4
    c.log(f"Could not get through to {what} (now at {c.x:.1f}, {c.z:.1f}).")
    return False
