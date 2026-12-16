#include <stdlib.h>
#include <string.h>
#include "generator.h"

#define ASTAR_NODES (MAPSIZE * MAPSIZE * 4)
#define ASTAR_INF   0x3FFFFFFF

typedef struct {
    int state;
    int f;
} HeapItem;

typedef struct {
    int g_cost[ASTAR_NODES];
    int parent[ASTAR_NODES];
    u8  closed[ASTAR_NODES];
    HeapItem heap[ASTAR_NODES];
    int path_xs[MAP_CELLS];
    int path_ys[MAP_CELLS];
    int heap_sz;
} AStarWorkspace;

static AStarWorkspace *g_ws = NULL;

static int state_id(int x, int y, int dir) {
    return ((y * MAPSIZE + x) << 2) | (dir & 3);
}

static void heap_push(AStarWorkspace *ws, int st, int f) {
    int idx = ws->heap_sz++;
    while (idx > 0) {
        int p = (idx - 1) >> 1;
        if (ws->heap[p].f <= f) break;
        ws->heap[idx] = ws->heap[p];
        idx = p;
    }
    ws->heap[idx].state = st;
    ws->heap[idx].f = f;
}

static HeapItem heap_pop(AStarWorkspace *ws) {
    HeapItem top = ws->heap[0];
    HeapItem last = ws->heap[--ws->heap_sz];
    int idx = 0;
    while (1) {
        int l = (idx << 1) + 1;
        int r = l + 1;
        int best = idx;
        if (l < ws->heap_sz && ws->heap[l].f < last.f) best = l;
        if (r < ws->heap_sz && ws->heap[r].f < ((best == idx) ? last.f : ws->heap[l].f)) best = r;
        if (best == idx) break;
        ws->heap[idx] = ws->heap[best];
        idx = best;
    }
    if (ws->heap_sz > 0) ws->heap[idx] = last;
    return top;
}

static int cell_is_walkable_open(const MapCellIR *c) {
    if (c->cell_type == CELL_CORRIDOR || c->cell_type == CELL_ROOM_FLOOR || c->cell_type == CELL_ARCHWAY) {
        return 1;
    }
    if (c->cell_type == CELL_PREFAB) {
        u16 bp = c->p0 & 0xFFu;
        u16 oid = (c->p1 & TAG_HEIGHT_BIT) ? (c->p1 & 0x01FFu) : 0;
        if (bp >= AREATILE && !(oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) return 1;
    }
    return 0;
}

static int creates_2x2_along_path(const DungeonLevelIR *lvl, int x, int y, int prev_st) {
    int ox, oy, sx, sy, i, j, cnt;
    int cur;

    if (cell_is_walkable_open(&lvl->cells[y][x])) return 0;

    for (oy = -1; oy <= 0; oy++) {
        for (ox = -1; ox <= 0; ox++) {
            sx = x + ox;
            sy = y + oy;
            if (sx < 1 || sy < 1 || sx + 1 >= MAPSIZE - 1 || sy + 1 >= MAPSIZE - 1) continue;
            cnt = 1; /* (x, y) becoming open */
            for (j = 0; j < 2; j++) {
                for (i = 0; i < 2; i++) {
                    int cx = sx + i, cy = sy + j;
                    int in_path = 0, steps = 0;
                    if (cx == x && cy == y) continue;
                    cur = prev_st;
                    while (cur >= 0 && steps < 128) {
                        int c = cur >> 2;
                        if ((c % MAPSIZE) == cx && (c / MAPSIZE) == cy) { in_path = 1; break; }
                        cur = g_ws->parent[cur];
                        steps++;
                    }
                    if (in_path || cell_is_walkable_open(&lvl->cells[cy][cx])) cnt++;
                }
            }
            if (cnt == 4) return 1;
        }
    }
    return 0;
}

static int breaks_existing_door_jamb(const DungeonLevelIR *lvl, int x, int y) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    int d;

    for (d = 0; d < 4; d++) {
        int nx = x + dx[d], ny = y + dy[d];
        const MapCellIR *nb;
        int is_vert;
        if (nx < 0 || nx >= MAPSIZE || ny < 0 || ny >= MAPSIZE) continue;
        nb = &lvl->cells[ny][nx];
        if (nb->cell_type != CELL_DOOR && nb->cell_type != CELL_ELEVATOR) continue;
        is_vert = ((nb->p0 & 1) == 0);
        if (is_vert && dx[d] == 0) return 1;
        if (!is_vert && dy[d] == 0) return 1;
    }
    return 0;
}

static int tile_passable_for_astar(const DungeonLevelIR *lvl, int x, int y, int prev_st, int sx, int sy, int gx, int gy, int u_id, int v_id) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    const MapCellIR *c;
    int d;

    if (x < 1 || x >= MAPSIZE - 1 || y < 1 || y >= MAPSIZE - 1) return 0;
    c = &lvl->cells[y][x];
    if (c->lock_mask) return 0;
    if (c->cell_type == CELL_ROOM_FLOOR || c->cell_type == CELL_PREFAB || c->cell_type == CELL_DOOR || c->cell_type == CELL_ELEVATOR) {
        return 0;
    }
    if (c->cell_type == CELL_WALL && breaks_existing_door_jamb(lvl, x, y)) {
        return 0;
    }
    if (c->cell_type == CELL_WALL && creates_2x2_along_path(lvl, x, y, prev_st)) {
        return 0;
    }
    if ((x == sx && y == sy) || (x == gx && y == gy)) return 1;

    /* Never touch non-target rooms or open prefab edges orthogonally so walls stay cleanly separated */
    for (d = 0; d < 4; d++) {
        const MapCellIR *nb = &lvl->cells[y + dy[d]][x + dx[d]];
        if (nb->room_id >= 0 && nb->room_id != u_id && nb->room_id != v_id) {
            if (nb->cell_type == CELL_ROOM_FLOOR) {
                return 0;
            }
            if (nb->cell_type == CELL_PREFAB) {
                u16 bp = nb->p0 & 0xFFu;
                u16 oid = (nb->p1 & TAG_HEIGHT_BIT) ? (u16)(nb->p1 & 0x01FFu) : 0;
                if (oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE) {
                    /* Allow touching ONLY the solid diagonal back, forbid touching the open triangle side */
                    if (d == 0 && (oid == OID_DIAG45_NW || oid == OID_DIAG45_NE)) return 0;
                    if (d == 1 && (oid == OID_DIAG45_NE || oid == OID_DIAG45_SE)) return 0;
                    if (d == 2 && (oid == OID_DIAG45_SW || oid == OID_DIAG45_SE)) return 0;
                    if (d == 3 && (oid == OID_DIAG45_NW || oid == OID_DIAG45_SW)) return 0;
                } else if (bp >= AREATILE) {
                    return 0;
                }
            }
        }
    }
    return 1;
}

int pathfinder_carve_corridor(DungeonLevelIR *lvl, int sx, int sy, int gx, int gy, int u_id, int v_id, int *out_len) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    int i, d;
    int goal_state = -1;
    int best_goal_g = ASTAR_INF;
    int path_len = 0;

    if (!g_ws) {
        g_ws = (AStarWorkspace *)malloc(sizeof(AStarWorkspace));
        if (!g_ws) return 0;
    }
    for (i = 0; i < ASTAR_NODES; i++) {
        g_ws->g_cost[i] = ASTAR_INF;
        g_ws->parent[i] = -1;
        g_ws->closed[i] = 0;
    }
    g_ws->heap_sz = 0;

    if (!tile_passable_for_astar(lvl, sx, sy, -1, sx, sy, gx, gy, u_id, v_id)) return 0;
    if (!tile_passable_for_astar(lvl, gx, gy, -1, sx, sy, gx, gy, u_id, v_id)) return 0;

    for (d = 0; d < 4; d++) {
        int st = state_id(sx, sy, d);
        int h = abs(gx - sx) + abs(gy - sy);
        g_ws->g_cost[st] = 0;
        heap_push(g_ws, st, h);
    }

    while (g_ws->heap_sz > 0) {
        HeapItem cur = heap_pop(g_ws);
        int st = cur.state;
        int cdir = st & 3;
        int cell = st >> 2;
        int cx = cell % MAPSIZE;
        int cy = cell / MAPSIZE;

        if (g_ws->closed[st]) continue;
        g_ws->closed[st] = 1;

        if (cx == gx && cy == gy) {
            if (g_ws->g_cost[st] < best_goal_g) {
                best_goal_g = g_ws->g_cost[st];
                goal_state = st;
            }
            break;
        }

        for (d = 0; d < 4; d++) {
            int nx = cx + dx[d];
            int ny = cy + dy[d];
            int nst, step_cost, ng, h;

            if (!tile_passable_for_astar(lvl, nx, ny, st, sx, sy, gx, gy, u_id, v_id)) continue;
            nst = state_id(nx, ny, d);
            if (g_ws->closed[nst]) continue;

            step_cost = (lvl->cells[ny][nx].cell_type == CELL_CORRIDOR || lvl->cells[ny][nx].cell_type == CELL_ARCHWAY) ? 1 : 2;
            if (d != cdir) step_cost += 3;

            ng = g_ws->g_cost[st] + step_cost;
            if (ng < g_ws->g_cost[nst]) {
                g_ws->g_cost[nst] = ng;
                g_ws->parent[nst] = st;
                h = abs(gx - nx) + abs(gy - ny);
                heap_push(g_ws, nst, ng + h);
            }
        }
    }

    if (goal_state < 0) return 0;

    {
        int cur = goal_state;
        while (cur >= 0 && path_len < MAP_CELLS) {
            int cell = cur >> 2;
            g_ws->path_xs[path_len] = cell % MAPSIZE;
            g_ws->path_ys[path_len] = cell / MAPSIZE;
            path_len++;
            cur = g_ws->parent[cur];
        }
    }

    for (i = path_len - 1; i >= 0; i--) {
        int px = g_ws->path_xs[i];
        int py = g_ws->path_ys[i];
        MapCellIR *c = &lvl->cells[py][px];
        if (c->cell_type == CELL_WALL && !c->lock_mask) {
            c->cell_type = CELL_CORRIDOR;
            c->p0 = AREATILE;
            c->p1 = 0;
        }
    }

    if (out_len) *out_len = path_len;
    return 1;
}
