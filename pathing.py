"""
pathing.py – Walking around obstacles (boxes in world coordinates: x1, x2, z1, z2).

route() plans straight legs that go around the boxes via their corners (used by mine.py in Lâm Sơn and
handover.py in the Bình Minh harbor). plan() searches a fine grid instead (A*, then straightened) and also finds
the way out of fenced places with narrow gates (bee.py in the Lâm Sơn bee yard). walk() follows either and copes
with things that are not on the map (lamp posts, parked vehicles, new props): when the server keeps resetting
the position on a leg, it treats the spot just ahead as blocked, plans a new way around it and tries again.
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


# ---------- Grid planner (for tight places: fences with gates, many props) ----------
# route() is quick and fine in open ground, but it only knows "go around the corner of the box in the way" and
# gives up after 6 detours: inside a fenced garden whose only ways out are 2 m gates it plans straight through
# the fence. plan() instead searches a fine grid (A*) and then straightens the result (string pulling).
CELL = 0.25          # grid size in m
MARGIN = 12.0        # the grid covers start and goals plus this much on every side (more if nothing is found)
_SQ2 = math.sqrt(2)


def _clear(a, b, boxes):
    """Segment a->b touches none of the (already grown) boxes; a box the segment starts in is ignored."""
    return all(inside(a, g) or hit(a, b, g) is None for g in boxes)


def plan(a, goals, obstacles, body=BODY, cell=CELL, margin=MARGIN):
    """Shortest walk from a to the nearest reachable point of `goals` around the obstacles.
    Returns (goal, waypoints with the goal last) or (None, None) if none of them can be reached."""
    goals = [tuple(g) for g in goals]
    for m in (margin, margin * 3):
        found = _plan(tuple(a), goals, obstacles, body, cell, m)
        if found[0] is not None:
            return found
    return None, None


def _plan(a, goals, obstacles, body, cell, margin):
    import heapq
    xs, zs = [a[0]] + [g[0] for g in goals], [a[1]] + [g[1] for g in goals]
    x0, z0 = min(xs) - margin, min(zs) - margin
    nx, nz = int(math.ceil((max(xs) + margin - x0) / cell)) + 1, int(math.ceil((max(zs) + margin - z0) / cell)) + 1
    grown = [grow(r, body) for r in obstacles]
    blocked = bytearray(nx * nz)
    for g in grown:   # mark every cell whose center lies inside a grown box
        i1, i2 = max(0, math.floor((g[0] - x0) / cell) + 1), min(nx - 1, math.ceil((g[1] - x0) / cell) - 1)
        j1, j2 = max(0, math.floor((g[2] - z0) / cell) + 1), min(nz - 1, math.ceil((g[3] - z0) / cell) - 1)
        if i1 > i2 or j1 > j2:
            continue
        row = b"\x01" * (i2 - i1 + 1)
        for j in range(j1, j2 + 1):
            blocked[j * nx + i1:j * nx + i2 + 1] = row

    def cell_of(p):
        i = min(nx - 1, max(0, round((p[0] - x0) / cell)))
        j = min(nz - 1, max(0, round((p[1] - z0) / cell)))
        return j * nx + i

    def nearest_free(k, reach):
        """The cell itself if free, else the closest free cell within `reach` cells (we stand right next to a box)."""
        if not blocked[k]:
            return k
        i0, j0, best = k % nx, k // nx, None
        for dj in range(-reach, reach + 1):
            for di in range(-reach, reach + 1):
                i, j = i0 + di, j0 + dj
                if 0 <= i < nx and 0 <= j < nz and not blocked[j * nx + i]:
                    d = di * di + dj * dj
                    if best is None or d < best[0]:
                        best = (d, j * nx + i)
        return best[1] if best else None

    start = nearest_free(cell_of(a), 4)
    targets = {}
    for g in goals:
        k = nearest_free(cell_of(g), 2)
        if k is not None:
            targets.setdefault(k, g)
    if start is None or not targets:
        return None, None
    tcells = [(k % nx, k // nx) for k in targets]

    def h(k):   # octile distance to the nearest target, in cells
        i, j = k % nx, k // nx
        return min(max(abs(i - ti), abs(j - tj)) + (_SQ2 - 1) * min(abs(i - ti), abs(j - tj)) for ti, tj in tcells)

    inf = float("inf")
    cost = [inf] * (nx * nz)
    parent = {}
    cost[start] = 0.0
    heap = [(h(start), 0.0, start)]
    steps = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, _SQ2), (1, -1, _SQ2), (-1, 1, _SQ2), (-1, -1, _SQ2))
    end = None
    while heap:
        _, gk, k = heapq.heappop(heap)
        if gk > cost[k]:
            continue
        if k in targets:
            end = k
            break
        i, j = k % nx, k // nx
        for di, dj, w in steps:
            ii, jj = i + di, j + dj
            if not (0 <= ii < nx and 0 <= jj < nz):
                continue
            n = jj * nx + ii
            if blocked[n]:
                continue
            if di and dj and (blocked[j * nx + ii] or blocked[jj * nx + i]):
                continue   # no cutting past a corner
            ng = gk + w
            if ng < cost[n]:
                cost[n] = ng
                parent[n] = k
                heapq.heappush(heap, (ng + h(n), ng, n))
    if end is None:
        return None, None

    cells = [end]
    while cells[-1] != start:
        cells.append(parent[cells[-1]])
    cells.reverse()
    goal = targets[end]
    pts = [(x0 + (k % nx) * cell, z0 + (k // nx) * cell) for k in cells[1:-1]] + [goal]
    # string pulling: from each anchor jump to the furthest point that can be reached in a straight line
    los = [grow(r, body * 0.9) for r in obstacles]
    out, anchor, i = [], a, 0
    while i < len(pts):
        j = i
        while j + 1 < len(pts) and _clear(anchor, pts[j + 1], los):
            j += 1
        out.append(pts[j])
        anchor, i = pts[j], j + 1
    return goal, out


def grid_route(a, b, obstacles):
    """route()-compatible wrapper around plan(); [] if b cannot be reached."""
    return plan(a, [b], obstacles)[1] or []


def walk(c, spot, obstacles, what, tol=0.6, speed=WALK_SPEED, planner=None, memory=None):
    """Walk to spot around the obstacles. If the server keeps resetting the position on a leg (something not on
    the map is in the way), block the spot just ahead, plan a new way and try again (up to RETRIES times).
    planner(a, b, obstacles) -> waypoints (default route(); grid_route for fenced places).
    memory: a list that keeps those blocked spots for later walks (it is used and extended).
    True once within tol (+0.4) of spot."""
    planner = planner or route
    extra = memory if memory is not None else []
    for _ in range(RETRIES + 1):
        if not c.alive:
            return False
        if math.dist((c.x, c.z), spot) <= tol:
            return True
        stuck = False
        legs = planner((c.x, c.z), spot, obstacles + extra)
        if not legs:
            c.log(f"No way found to {what} from ({c.x:.1f}, {c.z:.1f}).")
            return False
        for wx, wz in legs:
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
