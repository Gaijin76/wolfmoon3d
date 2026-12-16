#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include "generator.h"

typedef struct {
    int w, h;
    u8  is_huge;
} RoomSizeSpec;

/* Exact 17 procedural room sizes from specification */
static const RoomSizeSpec k_room_sizes[17] = {
    {  2,  2, 0 },
    {  4,  4, 0 },
    { 10, 10, 0 },
    { 15, 15, 0 },
    { 21, 21, 1 },
    {  4,  6, 0 }, {  6,  4, 0 },
    {  4,  8, 0 }, {  8,  4, 0 },
    {  6,  8, 0 }, {  8,  6, 0 },
    {  6, 10, 0 }, { 10,  6, 0 },
    {  8, 10, 0 }, { 10,  8, 0 },
    { 10, 15, 0 }, { 15, 10, 0 }
};

typedef struct {
    const PrefabDef *def;
    int bx, by;
    u8  socket_used[MAX_PREFAB_SOCKETS];
} PlacedPrefabInfo;

typedef struct {
    PlacedPrefabInfo pinfo[MAX_ROOMS];
} GenContext;

u16 ir_make_height_tag(u8 fcode, u8 ccode, u16 oid) {
    return (u16)(TAG_HEIGHT_BIT | ((ccode & 7) << 12) | ((fcode & 7) << 9) | (oid & 0x01FFu));
}

u16 ir_make_p2(u16 fl, u16 cl, u8 hcode) {
    u16 fs = (fl <= 63) ? fl : 0;
    u16 cs = (cl <= 63) ? cl : 0;
    return (u16)((fs & 63u) | ((cs & 63u) << 8) | ((hcode & 3u) << 6) | (((hcode >> 2) & 3u) << 14));
}

int ir_is_door_p0(u16 p0) {
    u16 bp = p0 & 0xFFu;
    return (bp >= 90 && bp <= 105);
}

static u32 rng_next(u32 *s) {
    u32 x = *s;
    if (x == 0) x = 0x12345678u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

static int rng_range(u32 *s, int lo, int hi) {
    u32 span;
    if (hi <= lo) return lo;
    span = (u32)(hi - lo + 1);
    return lo + (int)(rng_next(s) % span);
}

static int can_place_prefab(const DungeonLevelIR *lvl, const PrefabDef *pf, int bx, int by,
                            int min_dist_to_start, int start_cx, int start_cy) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    int lx, ly, wx, wy, px, py, i;

    /* Check ONLY cells where MASK == 1 (leaving MASK == 0 corners outside oblique walls free!) */
    for (ly = 0; ly < pf->h; ly++) {
        for (lx = 0; lx < pf->w; lx++) {
            if (!pf->mask[ly * pf->w + lx]) continue;
            wx = bx + lx;
            wy = by + ly;
            if (wx < 1 || wx >= MAPSIZE - 1 || wy < 1 || wy >= MAPSIZE - 1) return 0;

            /* Min 3-tile spacing against already placed prefab MASK == 1 cells */
            for (py = wy - 2; py <= wy + 2; py++) {
                if (py < 0 || py >= MAPSIZE) continue;
                for (px = wx - 2; px <= wx + 2; px++) {
                    if (px < 0 || px >= MAPSIZE) continue;
                    if (lvl->cells[py][px].lock_mask) return 0;
                }
            }
        }
    }

    /* Every required socket must face an external non-masked cell within corridor bounds */
    for (i = 0; i < pf->num_sockets; i++) {
        const PrefabSocket *sk = &pf->sockets[i];
        int ox = bx + sk->lx + dx[sk->dir];
        int oy = by + sk->ly + dy[sk->dir];
        int ox2 = ox + dx[sk->dir];
        int oy2 = oy + dy[sk->dir];
        if (!sk->required) continue;
        if (ox < 1 || ox >= MAPSIZE - 1 || oy < 1 || oy >= MAPSIZE - 1) return 0;
        if (ox2 < 1 || ox2 >= MAPSIZE - 1 || oy2 < 1 || oy2 >= MAPSIZE - 1) return 0;
        if (lvl->cells[oy][ox].lock_mask || lvl->cells[oy2][ox2].lock_mask) return 0;
    }

    if (min_dist_to_start > 0 && start_cx >= 0) {
        int pcx = bx + pf->w / 2;
        int pcy = by + pf->h / 2;
        int md = abs(pcx - start_cx) + abs(pcy - start_cy);
        if (md < min_dist_to_start) return 0;
    }

    return 1;
}

static int stamp_prefab(DungeonLevelIR *lvl, GenContext *ctx, const PrefabDef *pf, int bx, int by) {
    int rid, lx, ly, wx, wy, i;
    int sum_x = 0, sum_y = 0, open_cnt = 0;
    RoomNode *rn;

    if (lvl->num_rooms >= MAX_ROOMS) return -1;
    rid = lvl->num_rooms++;
    rn = &lvl->rooms[rid];
    memset(rn, 0, sizeof(*rn));
    rn->id = (s16)rid;
    rn->role = pf->role;
    rn->is_prefab = 1;
    rn->is_huge = (pf->w >= 21 || pf->h >= 21 || pf->open_cells >= 300) ? 1 : 0;
    rn->x0 = (s16)bx;
    rn->y0 = (s16)by;
    rn->w = pf->w;
    rn->h = pf->h;

    if (rn->is_huge) lvl->num_huge_rooms++;

    ctx->pinfo[rid].def = pf;
    ctx->pinfo[rid].bx = bx;
    ctx->pinfo[rid].by = by;

    for (ly = 0; ly < pf->h; ly++) {
        for (lx = 0; lx < pf->w; lx++) {
            int li = ly * pf->w + lx;
            MapCellIR *c;
            u16 bp, oid;
            if (!pf->mask[li]) continue;

            wx = bx + lx;
            wy = by + ly;
            c = &lvl->cells[wy][wx];
            c->room_id = (s16)rid;
            c->lock_mask = 1;
            c->p0 = pf->p0[li];
            c->p1 = pf->p1[li];
            c->p2 = pf->p2[li];
            c->wall_tex = pf->wtex[li];
            c->floor_tex = pf->ftex[li];
            c->ceil_tex = pf->ctex[li];

            bp = c->p0 & 0xFFu;
            oid = (c->p1 & TAG_HEIGHT_BIT) ? (c->p1 & 0x01FFu) : 0;
            if (ir_is_door_p0(c->p0)) {
                c->cell_type = (bp == DOOR_ELEV_V || bp == DOOR_ELEV_H) ? CELL_ELEVATOR : CELL_DOOR;
            } else if (bp >= AREATILE) {
                c->cell_type = CELL_PREFAB;
                if (!(oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) {
                    sum_x += wx;
                    sum_y += wy;
                    open_cnt++;
                }
            } else {
                c->cell_type = CELL_PREFAB;
            }

            if ((c->p1 & 0x01FFu) >= OID_PLAYER_N && (c->p1 & 0x01FFu) <= OID_PLAYER_W) {
                lvl->spawn_x = wx;
                lvl->spawn_y = wy;
            }
        }
    }

    for (i = 0; i < pf->num_lights && lvl->num_lights < MAX_PREFAB_EXT; i++) {
        const ExtLightRec *lt = &pf->lights[i];
        if (lt->x < pf->w && lt->y < pf->h && pf->mask[lt->y * pf->w + lt->x]) {
            ExtLightRec rec = *lt;
            rec.x = (u8)(bx + lt->x);
            rec.y = (u8)(by + lt->y);
            lvl->lights[lvl->num_lights++] = rec;
        }
    }

    for (i = 0; i < pf->num_sprites && lvl->num_sprites < MAX_PREFAB_EXT; i++) {
        const ExtSpriteRec *sp = &pf->sprites[i];
        if (sp->tx < pf->w && sp->ty < pf->h && pf->mask[sp->ty * pf->w + sp->tx]) {
            ExtSpriteRec rec = *sp;
            rec.tx = (u8)(bx + sp->tx);
            rec.ty = (u8)(by + sp->ty);
            lvl->sprites[lvl->num_sprites++] = rec;
        }
    }

    rn->floor_tiles = (u16)open_cnt;
    lvl->room_floor_tiles += open_cnt;
    if (open_cnt > 0) {
        int avg_x = sum_x / open_cnt;
        int avg_y = sum_y / open_cnt;
        int best_x = avg_x, best_y = avg_y, best_d2 = 0x7FFFFFFF;
        for (ly = 0; ly < pf->h; ly++) {
            for (lx = 0; lx < pf->w; lx++) {
                const MapCellIR *mc;
                u16 bp, oid;
                int d2;
                wx = bx + lx;
                wy = by + ly;
                mc = &lvl->cells[wy][wx];
                if (mc->room_id != rid || mc->cell_type != CELL_PREFAB) continue;
                bp = mc->p0 & 0xFFu;
                oid = (mc->p1 & TAG_HEIGHT_BIT) ? (u16)(mc->p1 & 0x01FFu) : 0;
                if (bp < AREATILE || (oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) continue;
                d2 = (wx - avg_x) * (wx - avg_x) + (wy - avg_y) * (wy - avg_y);
                if (d2 < best_d2) {
                    best_d2 = d2;
                    best_x = wx;
                    best_y = wy;
                }
            }
        }
        rn->cx = (s16)best_x;
        rn->cy = (s16)best_y;
    } else {
        rn->cx = (s16)(bx + pf->w / 2);
        rn->cy = (s16)(by + pf->h / 2);
    }
    return rid;
}

static int try_place_prefab_random(DungeonLevelIR *lvl, GenContext *ctx, const PrefabDef *pf, u32 *rng,
                                   int min_dist_to_start, int start_cx, int start_cy) {
    int attempt, bx, by;
    int max_x = MAPSIZE - 1 - pf->w;
    int max_y = MAPSIZE - 1 - pf->h;
    if (max_x < 1 || max_y < 1) return -1;

    for (attempt = 0; attempt < 250; attempt++) {
        bx = rng_range(rng, 1, max_x);
        by = rng_range(rng, 1, max_y);
        if (can_place_prefab(lvl, pf, bx, by, min_dist_to_start, start_cx, start_cy)) {
            return stamp_prefab(lvl, ctx, pf, bx, by);
        }
    }
    for (by = 1; by <= max_y; by++) {
        for (bx = 1; bx <= max_x; bx++) {
            if (can_place_prefab(lvl, pf, bx, by, min_dist_to_start, start_cx, start_cy)) {
                return stamp_prefab(lvl, ctx, pf, bx, by);
            }
        }
    }
    return -1;
}

static int can_place_rect_room(const DungeonLevelIR *lvl, int rx0, int ry0, int rw, int rh) {
    int x, y;
    /* Require >= 1-tile solid perimeter around interior inside 1..62 (outer border 0/63 always solid) */
    if (rx0 < 2 || ry0 < 2 || rx0 + rw > MAPSIZE - 2 || ry0 + rh > MAPSIZE - 2) return 0;

    for (y = ry0 - 1; y <= ry0 + rh; y++) {
        for (x = rx0 - 1; x <= rx0 + rw; x++) {
            const MapCellIR *c = &lvl->cells[y][x];
            if (c->lock_mask) return 0;
            if (c->cell_type != CELL_WALL || c->room_id >= 0) return 0;
        }
    }
    /* Keep >= 2 wall tiles between distinct rooms so perimeter textures are never shared */
    for (y = ry0 - 2; y <= ry0 + rh + 1; y++) {
        if (y < 1 || y > MAPSIZE - 2) continue;
        for (x = rx0 - 2; x <= rx0 + rw + 1; x++) {
            const MapCellIR *c;
            if (x < 1 || x > MAPSIZE - 2) continue;
            c = &lvl->cells[y][x];
            if (c->cell_type != CELL_WALL || c->room_id >= 0) return 0;
        }
    }
    return 1;
}

static int add_rect_room(DungeonLevelIR *lvl, int rx0, int ry0, int rw, int rh, u8 is_huge) {
    int rid, x, y;
    RoomNode *rn;
    if (lvl->num_rooms >= MAX_ROOMS) return -1;
    rid = lvl->num_rooms++;
    rn = &lvl->rooms[rid];
    memset(rn, 0, sizeof(*rn));
    rn->id = (s16)rid;
    rn->role = ROLE_GENERIC;
    rn->is_prefab = 0;
    rn->is_huge = is_huge;
    rn->part_count = 1;
    rn->x0 = (s16)rx0;
    rn->y0 = (s16)ry0;
    rn->w = (s16)rw;
    rn->h = (s16)rh;
    rn->cx = (s16)(rx0 + rw / 2);
    rn->cy = (s16)(ry0 + rh / 2);
    rn->floor_tiles = (u16)(rw * rh);

    if (is_huge) lvl->num_huge_rooms++;

    for (y = ry0; y < ry0 + rh; y++) {
        for (x = rx0; x < rx0 + rw; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            c->cell_type = CELL_ROOM_FLOOR;
            c->room_id = (s16)rid;
            c->p0 = AREATILE;
        }
    }
    lvl->room_floor_tiles += rn->floor_tiles;
    return rid;
}

static int cell_would_belong_to_room(const DungeonLevelIR *lvl, int rid,
                                     int rx0, int ry0, int rw, int rh, int x, int y) {
    if (x >= rx0 && x < rx0 + rw && y >= ry0 && y < ry0 + rh) return 1;
    if (x >= 0 && x < MAPSIZE && y >= 0 && y < MAPSIZE) {
        if (lvl->cells[y][x].cell_type == CELL_ROOM_FLOOR && lvl->cells[y][x].room_id == rid) return 1;
    }
    return 0;
}

static int can_merge_rect_into_room(const DungeonLevelIR *lvl, int rid, int rx0, int ry0, int rw, int rh) {
    const RoomNode *rn;
    int x, y;
    int new_cells = 0, overlap_cells = 0, has_2x2_overlap = 0;
    int bx0, by0, bx1, by1;

    if (rid < 0 || rid >= lvl->num_rooms) return 0;
    rn = &lvl->rooms[rid];
    if (rn->is_prefab || rn->is_huge || rn->part_count >= 3 || rn->w < 4 || rn->h < 4) return 0;
    if (rn->floor_tiles >= 130) return 0;
    if (rx0 < 2 || ry0 < 2 || rx0 + rw > MAPSIZE - 2 || ry0 + rh > MAPSIZE - 2) return 0;

    /* For 2-part merges, enforce clean flush alignment (0) or >= 2-tile step so L/T/Cross faces stay crisp */
    if (rn->part_count == 1) {
        int dx0 = abs(rx0 - rn->x0);
        int dx1 = abs((rx0 + rw) - (rn->x0 + rn->w));
        int dy0 = abs(ry0 - rn->y0);
        int dy1 = abs((ry0 + rh) - (rn->y0 + rn->h));
        if (dx0 == 1 || dx1 == 1 || dy0 == 1 || dy1 == 1) return 0;
    }

    /* Must stay >= 2 wall tiles clear of all OTHER rooms and prefabs */
    for (y = ry0 - 2; y <= ry0 + rh + 1; y++) {
        if (y < 1 || y > MAPSIZE - 2) continue;
        for (x = rx0 - 2; x <= rx0 + rw + 1; x++) {
            const MapCellIR *c;
            if (x < 1 || x > MAPSIZE - 2) continue;
            c = &lvl->cells[y][x];
            if (c->lock_mask) return 0;
            if ((c->cell_type != CELL_WALL || c->room_id >= 0) && c->room_id != rid) return 0;
        }
    }

    /* Count new floor vs overlap and require >= 2x2 continuous junction */
    for (y = ry0; y < ry0 + rh; y++) {
        for (x = rx0; x < rx0 + rw; x++) {
            const MapCellIR *c = &lvl->cells[y][x];
            if (c->cell_type == CELL_ROOM_FLOOR && c->room_id == rid) overlap_cells++;
            else if (c->cell_type == CELL_WALL) new_cells++;
            else return 0;
        }
    }
    if (new_cells < 6 || overlap_cells < 4) return 0;

    for (y = ry0; y < ry0 + rh - 1 && !has_2x2_overlap; y++) {
        for (x = rx0; x < rx0 + rw - 1; x++) {
            if (lvl->cells[y][x].cell_type == CELL_ROOM_FLOOR && lvl->cells[y][x].room_id == rid &&
                lvl->cells[y][x + 1].cell_type == CELL_ROOM_FLOOR && lvl->cells[y][x + 1].room_id == rid &&
                lvl->cells[y + 1][x].cell_type == CELL_ROOM_FLOOR && lvl->cells[y + 1][x].room_id == rid &&
                lvl->cells[y + 1][x + 1].cell_type == CELL_ROOM_FLOOR && lvl->cells[y + 1][x + 1].room_id == rid) {
                has_2x2_overlap = 1;
                break;
            }
        }
    }
    if (!has_2x2_overlap) return 0;

    /* Forbid 1-tile wall slivers/pockets or 1-tile floor juts inside merged bounding box */
    bx0 = (rx0 < rn->x0) ? rx0 : rn->x0;
    by0 = (ry0 < rn->y0) ? ry0 : rn->y0;
    bx1 = ((rx0 + rw) > (rn->x0 + rn->w)) ? (rx0 + rw) : (rn->x0 + rn->w);
    by1 = ((ry0 + rh) > (rn->y0 + rn->h)) ? (ry0 + rh) : (rn->y0 + rn->h);

    for (y = by0 - 1; y <= by1; y++) {
        for (x = bx0 - 1; x <= bx1; x++) {
            int in_r = cell_would_belong_to_room(lvl, rid, rx0, ry0, rw, rh, x, y);
            int n_in = cell_would_belong_to_room(lvl, rid, rx0, ry0, rw, rh, x, y - 1);
            int s_in = cell_would_belong_to_room(lvl, rid, rx0, ry0, rw, rh, x, y + 1);
            int w_in = cell_would_belong_to_room(lvl, rid, rx0, ry0, rw, rh, x - 1, y);
            int e_in = cell_would_belong_to_room(lvl, rid, rx0, ry0, rw, rh, x + 1, y);
            if (in_r) {
                if ((!w_in && !e_in) || (!n_in && !s_in)) return 0;
            } else {
                if ((w_in && e_in) || (n_in && s_in)) return 0;
            }
        }
    }
    return 1;
}

static void merge_rect_into_room(DungeonLevelIR *lvl, int rid, int rx0, int ry0, int rw, int rh) {
    RoomNode *rn = &lvl->rooms[rid];
    int x, y, added = 0;
    int min_x = MAPSIZE, min_y = MAPSIZE, max_x = -1, max_y = -1;
    int sum_x = 0, sum_y = 0, cnt = 0;
    int bx0, by0, bx1, by1;

    for (y = ry0; y < ry0 + rh; y++) {
        for (x = rx0; x < rx0 + rw; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            if (c->cell_type != CELL_ROOM_FLOOR || c->room_id != rid) {
                c->cell_type = CELL_ROOM_FLOOR;
                c->room_id = (s16)rid;
                c->p0 = AREATILE;
                added++;
            }
        }
    }
    rn->part_count++;
    rn->floor_tiles = (u16)(rn->floor_tiles + added);
    lvl->room_floor_tiles += added;

    bx0 = (rx0 < rn->x0) ? rx0 : rn->x0;
    by0 = (ry0 < rn->y0) ? ry0 : rn->y0;
    bx1 = ((rx0 + rw) > (rn->x0 + rn->w)) ? (rx0 + rw) : (rn->x0 + rn->w);
    by1 = ((ry0 + rh) > (rn->y0 + rn->h)) ? (ry0 + rh) : (rn->y0 + rn->h);

    for (y = by0; y < by1; y++) {
        for (x = bx0; x < bx1; x++) {
            if (lvl->cells[y][x].cell_type == CELL_ROOM_FLOOR && lvl->cells[y][x].room_id == rid) {
                if (x < min_x) min_x = x;
                if (x > max_x) max_x = x;
                if (y < min_y) min_y = y;
                if (y > max_y) max_y = y;
                sum_x += x;
                sum_y += y;
                cnt++;
            }
        }
    }
    if (cnt > 0) {
        int avg_x = sum_x / cnt, avg_y = sum_y / cnt;
        int best_x = avg_x, best_y = avg_y, best_d2 = 0x7FFFFFFF;
        rn->x0 = (s16)min_x;
        rn->y0 = (s16)min_y;
        rn->w = (s16)(max_x - min_x + 1);
        rn->h = (s16)(max_y - min_y + 1);
        for (y = min_y; y <= max_y; y++) {
            for (x = min_x; x <= max_x; x++) {
                if (lvl->cells[y][x].cell_type == CELL_ROOM_FLOOR && lvl->cells[y][x].room_id == rid) {
                    int d2 = (x - avg_x) * (x - avg_x) + (y - avg_y) * (y - avg_y);
                    if (d2 < best_d2) {
                        best_d2 = d2;
                        best_x = x;
                        best_y = y;
                    }
                }
            }
        }
        rn->cx = (s16)best_x;
        rn->cy = (s16)best_y;
    }
}

static void place_procedural_rooms(DungeonLevelIR *lvl, const LevelConfig *cfg, u32 *rng) {
    int target = cfg->target_room_area > 0 ? cfg->target_room_area : 1450;
    int fails = 0;
    int composite_merges = 0;

    while (lvl->room_floor_tiles < target && lvl->num_rooms < MAX_ROOMS - 2 && fails < 450) {
        int idx, rw, rh, rx0, ry0;
        u8 huge;
        int try_composite = 0;

        if (fails <= 220 && composite_merges < 6 && lvl->num_rooms >= 2 && (rng_next(rng) % 100) < 35) {
            try_composite = 1;
        }

        if (try_composite) {
            /* Wing sizes (4x4..10x6) that overlap existing rooms cleanly into L, T, or Cross shapes */
            static const int wing_pool[9] = { 1, 5, 6, 7, 8, 9, 10, 11, 12 };
            int target_rid = rng_range(rng, 0, lvl->num_rooms - 1);
            const RoomNode *trn = &lvl->rooms[target_rid];
            if (!trn->is_prefab && !trn->is_huge && trn->w >= 4 && trn->h >= 4 && trn->part_count < 3) {
                int lo_x, hi_x, lo_y, hi_y;
                idx = wing_pool[rng_range(rng, 0, 8)];
                rw = k_room_sizes[idx].w;
                rh = k_room_sizes[idx].h;
                lo_x = trn->x0 - rw + 2;
                hi_x = trn->x0 + trn->w - 2;
                lo_y = trn->y0 - rh + 2;
                hi_y = trn->y0 + trn->h - 2;
                if (lo_x < 2) lo_x = 2;
                if (lo_y < 2) lo_y = 2;
                if (hi_x > MAPSIZE - 2 - rw) hi_x = MAPSIZE - 2 - rw;
                if (hi_y > MAPSIZE - 2 - rh) hi_y = MAPSIZE - 2 - rh;
                if (lo_x <= hi_x && lo_y <= hi_y) {
                    rx0 = rng_range(rng, lo_x, hi_x);
                    ry0 = rng_range(rng, lo_y, hi_y);
                    if (can_merge_rect_into_room(lvl, target_rid, rx0, ry0, rw, rh)) {
                        merge_rect_into_room(lvl, target_rid, rx0, ry0, rw, rh);
                        composite_merges++;
                        fails = 0;
                        continue;
                    }
                }
            }
        }

        if (fails > 220) {
            /* Late packing phase: bias toward small/medium rooms (2x2, 4x4, 4x6, 6x4, 4x8, 8x4, 6x8, 8x6) */
            static const int small_pool[8] = { 0, 1, 5, 6, 7, 8, 9, 10 };
            idx = small_pool[rng_range(rng, 0, 7)];
        } else {
            idx = rng_range(rng, 0, 16);
        }
        rw = k_room_sizes[idx].w;
        rh = k_room_sizes[idx].h;
        huge = k_room_sizes[idx].is_huge;
        if (huge && lvl->num_huge_rooms >= 2) {
            fails++;
            continue;
        }
        if (2 > MAPSIZE - 2 - rw || 2 > MAPSIZE - 2 - rh) {
            fails++;
            continue;
        }
        rx0 = rng_range(rng, 2, MAPSIZE - 2 - rw);
        ry0 = rng_range(rng, 2, MAPSIZE - 2 - rh);
        if (can_place_rect_room(lvl, rx0, ry0, rw, rh)) {
            add_rect_room(lvl, rx0, ry0, rw, rh, huge);
            fails = 0;
        } else {
            fails++;
        }
    }
}

static int edge_exists(const DungeonLevelIR *lvl, int u, int v) {
    int i;
    for (i = 0; i < lvl->num_edges; i++) {
        if ((lvl->edges[i].u == u && lvl->edges[i].v == v) ||
            (lvl->edges[i].u == v && lvl->edges[i].v == u)) {
            return 1;
        }
    }
    return 0;
}

static void build_room_graph(DungeonLevelIR *lvl) {
    u8 in_tree[MAX_ROOMS];
    int n = lvl->num_rooms;
    int step, i, j, k;

    if (n <= 1) return;
    memset(in_tree, 0, sizeof(in_tree));
    in_tree[0] = 1;

    /* Prim's MST honoring degree <= 3 whenever possible */
    for (step = 1; step < n; step++) {
        int best_u = -1, best_v = -1, best_d = 0x7FFFFFFF;
        for (i = 0; i < n; i++) {
            int max_deg = (lvl->rooms[i].w <= 2 && lvl->rooms[i].h <= 2 && !lvl->rooms[i].is_prefab) ? 2 : 3;
            if (!in_tree[i]) continue;
            if (lvl->rooms[i].degree >= max_deg) continue;
            for (j = 0; j < n; j++) {
                int d;
                if (in_tree[j]) continue;
                d = abs(lvl->rooms[i].cx - lvl->rooms[j].cx) + abs(lvl->rooms[i].cy - lvl->rooms[j].cy);
                if (d < best_d) {
                    best_d = d;
                    best_u = i;
                    best_v = j;
                }
            }
        }
        /* Fallback if all in-tree rooms reached degree 3 */
        if (best_u < 0) {
            for (i = 0; i < n; i++) {
                if (!in_tree[i]) continue;
                for (j = 0; j < n; j++) {
                    int d;
                    if (in_tree[j]) continue;
                    d = abs(lvl->rooms[i].cx - lvl->rooms[j].cx) + abs(lvl->rooms[i].cy - lvl->rooms[j].cy);
                    if (d < best_d) {
                        best_d = d;
                        best_u = i;
                        best_v = j;
                    }
                }
            }
        }
        if (best_u >= 0 && best_v >= 0 && lvl->num_edges < MAX_EDGES) {
            GraphEdge *e = &lvl->edges[lvl->num_edges++];
            e->u = (s16)best_u;
            e->v = (s16)best_v;
            e->is_loop = 0;
            e->connected = 0;
            lvl->rooms[best_u].degree++;
            lvl->rooms[best_v].degree++;
            in_tree[best_v] = 1;
        }
    }

    /* Add up to 10 extra loop edges on nearby unconnected rooms (preferring large rooms & degree-1 leaves) */
    for (k = 0; k < 10; k++) {
        int best_u = -1, best_v = -1, best_score = 0x7FFFFFFF;
        for (i = 0; i < n; i++) {
            if (lvl->rooms[i].degree >= 4) continue;
            if (lvl->rooms[i].w <= 2 && lvl->rooms[i].h <= 2 && !lvl->rooms[i].is_prefab) continue;
            for (j = i + 1; j < n; j++) {
                int d, sc;
                if (lvl->rooms[j].degree >= 4) continue;
                if (lvl->rooms[j].w <= 2 && lvl->rooms[j].h <= 2 && !lvl->rooms[j].is_prefab) continue;
                if (edge_exists(lvl, i, j)) continue;
                d = abs(lvl->rooms[i].cx - lvl->rooms[j].cx) + abs(lvl->rooms[i].cy - lvl->rooms[j].cy);
                sc = d;
                if (lvl->rooms[i].degree == 1) sc -= 12;
                if (lvl->rooms[j].degree == 1) sc -= 12;
                if (lvl->rooms[i].w >= 5 && lvl->rooms[i].h >= 5) sc -= 8;
                if (lvl->rooms[j].w >= 5 && lvl->rooms[j].h >= 5) sc -= 8;
                if (sc < best_score) {
                    best_score = sc;
                    best_u = i;
                    best_v = j;
                }
            }
        }
        if (best_u >= 0 && best_v >= 0 && lvl->num_edges < MAX_EDGES) {
            GraphEdge *e = &lvl->edges[lvl->num_edges++];
            e->u = (s16)best_u;
            e->v = (s16)best_v;
            e->is_loop = 1;
            e->connected = 0;
            lvl->rooms[best_u].degree++;
            lvl->rooms[best_v].degree++;
        } else {
            break;
        }
    }
}

typedef struct {
    int wall_x, wall_y;
    int out_x, out_y;
    u8  dir;
    int sock_idx;
} PortalCandidate;

static int door_too_close_on_wall(const DungeonLevelIR *lvl, int x, int y);

static int would_break_neighbor_door_jamb(const DungeonLevelIR *lvl, int x, int y) {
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

static int cell_is_solid_wall(const MapCellIR *c) {
    if (c->cell_type == CELL_WALL) return 1;
    if (c->cell_type == CELL_PREFAB && (c->p0 & 0xFFu) >= 1 && (c->p0 & 0xFFu) <= 63) return 1;
    return 0;
}

static int door_jambs_intact(const DungeonLevelIR *lvl, int x, int y, u16 door_p0) {
    int is_vert = ((door_p0 & 1) == 0);
    if (x < 1 || x >= MAPSIZE - 1 || y < 1 || y >= MAPSIZE - 1) return 0;
    if (is_vert) {
        return (cell_is_solid_wall(&lvl->cells[y - 1][x]) &&
                cell_is_solid_wall(&lvl->cells[y + 1][x]));
    }
    return (cell_is_solid_wall(&lvl->cells[y][x - 1]) &&
            cell_is_solid_wall(&lvl->cells[y][x + 1]));
}

static int pick_room_portals(const DungeonLevelIR *lvl, const GenContext *ctx, int u, int v,
                             PortalCandidate *out_list, int max_out) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    const RoomNode *ru = &lvl->rooms[u];
    const RoomNode *rv = &lvl->rooms[v];
    int count = 0;

    if (ru->is_prefab && ctx->pinfo[u].def) {
        const PrefabDef *pf = ctx->pinfo[u].def;
        int bx = ctx->pinfo[u].bx, by = ctx->pinfo[u].by;
        typedef struct { PortalCandidate pc; int tier; int dist; } PrefabCand;
        PrefabCand cands[MAX_PREFAB_SOCKETS];
        int nc = 0, i, j;

        for (i = 0; i < pf->num_sockets; i++) {
            const PrefabSocket *sk = &pf->sockets[i];
            int wx = bx + sk->lx;
            int wy = by + sk->ly;
            int ox = wx + dx[sk->dir];
            int oy = wy + dy[sk->dir];
            int tier;
            if (ox < 1 || ox >= MAPSIZE - 1 || oy < 1 || oy >= MAPSIZE - 1) continue;
            if (lvl->cells[oy][ox].lock_mask) continue;
            if (lvl->cells[oy][ox].cell_type == CELL_ROOM_FLOOR && lvl->cells[oy][ox].room_id != v) continue;
            if (lvl->cells[wy][wx].cell_type == CELL_DOOR &&
                !door_jambs_intact(lvl, wx, wy, lvl->cells[wy][wx].p0)) continue;
            if (!ctx->pinfo[u].socket_used[i]) {
                tier = sk->required ? 0 : 1;
            } else {
                tier = 2;
            }
            cands[nc].pc.wall_x = wx;
            cands[nc].pc.wall_y = wy;
            cands[nc].pc.out_x = ox;
            cands[nc].pc.out_y = oy;
            cands[nc].pc.dir = sk->dir;
            cands[nc].pc.sock_idx = i;
            cands[nc].tier = tier;
            cands[nc].dist = abs(ox - rv->cx) + abs(oy - rv->cy);
            nc++;
        }
        for (i = 0; i < nc - 1; i++) {
            for (j = i + 1; j < nc; j++) {
                if (cands[j].tier < cands[i].tier ||
                    (cands[j].tier == cands[i].tier && cands[j].dist < cands[i].dist)) {
                    PrefabCand tmp = cands[i];
                    cands[i] = cands[j];
                    cands[j] = tmp;
                }
            }
        }
        for (i = 0; i < nc && count < max_out; i++) {
            out_list[count++] = cands[i].pc;
        }
        return count;
    }

    /* Procedural room (rectangular or composite L/T/Cross): scan boundary wall segments */
    {
        typedef struct { PortalCandidate pc; int score; } ProcCand;
        static ProcCand cands[512];
        int nc = 0;
        int pass;
        int x0 = (ru->x0 > 1) ? (ru->x0 - 1) : 1;
        int y0 = (ru->y0 > 1) ? (ru->y0 - 1) : 1;
        int x1 = (ru->x0 + ru->w < MAPSIZE - 1) ? (ru->x0 + ru->w) : (MAPSIZE - 2);
        int y1 = (ru->y0 + ru->h < MAPSIZE - 1) ? (ru->y0 + ru->h) : (MAPSIZE - 2);

        for (pass = 0; pass < 2 && count < max_out; pass++) {
            int wx, wy, i, j;
            u8 dir_taken[4];
            memset(dir_taken, 0, sizeof(dir_taken));
            nc = 0;

            for (wy = y0; wy <= y1; wy++) {
                for (wx = x0; wx <= x1; wx++) {
                    int d, ru_adj = 0, out_dir = -1, ox, oy;
                    int same_ru_out_adj = 0, tx, ty, s_pos = 0, s_neg = 0, k;
                    int near_door = 0;
                    u16 dp0;

                    if (lvl->cells[wy][wx].cell_type != CELL_WALL || lvl->cells[wy][wx].lock_mask) continue;

                    for (d = 0; d < 4; d++) {
                        int bx = wx - dx[d], by = wy - dy[d];
                        if (bx >= 0 && bx < MAPSIZE && by >= 0 && by < MAPSIZE &&
                            lvl->cells[by][bx].cell_type == CELL_ROOM_FLOOR &&
                            lvl->cells[by][bx].room_id == u) {
                            ru_adj++;
                            out_dir = d;
                        }
                    }
                    if (ru_adj != 1 || out_dir < 0) continue;

                    ox = wx + dx[out_dir];
                    oy = wy + dy[out_dir];
                    if (ox < 1 || ox >= MAPSIZE - 1 || oy < 1 || oy >= MAPSIZE - 1) continue;
                    if (lvl->cells[oy][ox].lock_mask) continue;
                    if (lvl->cells[oy][ox].cell_type == CELL_ROOM_FLOOR) {
                        if (lvl->cells[oy][ox].room_id != v) continue;
                    }
                    /* Ensure outside cell (ox, oy) does not touch another arm of room u */
                    for (d = 0; d < 4; d++) {
                        int nx = ox + dx[d], ny = oy + dy[d];
                        if (nx == wx && ny == wy) continue;
                        if (nx >= 0 && nx < MAPSIZE && ny >= 0 && ny < MAPSIZE &&
                            lvl->cells[ny][nx].cell_type == CELL_ROOM_FLOOR &&
                            lvl->cells[ny][nx].room_id == u) {
                            same_ru_out_adj = 1;
                            break;
                        }
                    }
                    if (same_ru_out_adj) continue;

                    dp0 = (out_dir == DIR_E || out_dir == DIR_W) ? DOOR_VERT : DOOR_HORIZ;
                    if (!door_jambs_intact(lvl, wx, wy, dp0)) continue;
                    if (lvl->cells[oy][ox].cell_type == CELL_WALL && would_break_neighbor_door_jamb(lvl, ox, oy)) continue;
                    if (door_too_close_on_wall(lvl, wx, wy)) continue;

                    tx = dy[out_dir];
                    ty = -dx[out_dir];
                    for (k = 1; k <= 10; k++) {
                        int cx = wx + tx * k, cy = wy + ty * k;
                        int fx = cx - dx[out_dir], fy = cy - dy[out_dir];
                        if (cx < 1 || cx >= MAPSIZE - 1 || cy < 1 || cy >= MAPSIZE - 1) break;
                        if (lvl->cells[cy][cx].cell_type != CELL_WALL &&
                            lvl->cells[cy][cx].cell_type != CELL_DOOR &&
                            lvl->cells[cy][cx].cell_type != CELL_ARCHWAY) break;
                        if (lvl->cells[fy][fx].cell_type != CELL_ROOM_FLOOR || lvl->cells[fy][fx].room_id != u) break;
                        if (pass == 0 && lvl->cells[cy][cx].cell_type != CELL_WALL && k <= 4) { near_door = 1; break; }
                        s_pos++;
                    }
                    for (k = 1; k <= 10 && !near_door; k++) {
                        int cx = wx - tx * k, cy = wy - ty * k;
                        int fx = cx - dx[out_dir], fy = cy - dy[out_dir];
                        if (cx < 1 || cx >= MAPSIZE - 1 || cy < 1 || cy >= MAPSIZE - 1) break;
                        if (lvl->cells[cy][cx].cell_type != CELL_WALL &&
                            lvl->cells[cy][cx].cell_type != CELL_DOOR &&
                            lvl->cells[cy][cx].cell_type != CELL_ARCHWAY) break;
                        if (lvl->cells[fy][fx].cell_type != CELL_ROOM_FLOOR || lvl->cells[fy][fx].room_id != u) break;
                        if (pass == 0 && lvl->cells[cy][cx].cell_type != CELL_WALL && k <= 4) { near_door = 1; break; }
                        s_neg++;
                    }
                    if (near_door) continue;

                    if (nc < 512) {
                        cands[nc].pc.wall_x = wx;
                        cands[nc].pc.wall_y = wy;
                        cands[nc].pc.out_x = ox;
                        cands[nc].pc.out_y = oy;
                        cands[nc].pc.dir = (u8)out_dir;
                        cands[nc].pc.sock_idx = -1;
                        cands[nc].score = abs(ox - rv->cx) + abs(oy - rv->cy) + abs(s_pos - s_neg) * 2;
                        nc++;
                    }
                }
            }

            for (i = 0; i < nc - 1; i++) {
                for (j = i + 1; j < nc; j++) {
                    if (cands[j].score < cands[i].score) {
                        ProcCand tmp = cands[i];
                        cands[i] = cands[j];
                        cands[j] = tmp;
                    }
                }
            }

            /* Prefer distinct outward directions first, then best remaining spaced portals */
            for (i = 0; i < nc && count < max_out; i++) {
                int dup = 0;
                if (dir_taken[cands[i].pc.dir]) continue;
                for (j = 0; j < count; j++) {
                    if (out_list[j].wall_x == cands[i].pc.wall_x && out_list[j].wall_y == cands[i].pc.wall_y) {
                        dup = 1; break;
                    }
                }
                if (dup) continue;
                dir_taken[cands[i].pc.dir] = 1;
                out_list[count++] = cands[i].pc;
            }
            for (i = 0; i < nc && count < max_out; i++) {
                int too_close = 0;
                for (j = 0; j < count; j++) {
                    if (abs(out_list[j].wall_x - cands[i].pc.wall_x) +
                        abs(out_list[j].wall_y - cands[i].pc.wall_y) <= 3) {
                        too_close = 1; break;
                    }
                }
                if (!too_close) out_list[count++] = cands[i].pc;
            }
        }
    }
    return count;
}

static void apply_portal_door(DungeonLevelIR *lvl, GenContext *ctx, int r_idx, const PortalCandidate *pc) {
    MapCellIR *c = &lvl->cells[pc->wall_y][pc->wall_x];
    u16 door_p0 = (pc->dir == DIR_E || pc->dir == DIR_W) ? DOOR_VERT : DOOR_HORIZ;
    if (pc->sock_idx >= 0) {
        ctx->pinfo[r_idx].socket_used[pc->sock_idx] = 1;
        if (c->cell_type == CELL_DOOR || c->cell_type == CELL_ELEVATOR) return;
        if (c->lock_mask && (c->p0 & 0xFFu) >= AREATILE) return;
    }
    if (!c->lock_mask && c->cell_type == CELL_WALL) {
        if (!door_jambs_intact(lvl, pc->wall_x, pc->wall_y, door_p0)) return;
        c->cell_type = CELL_DOOR;
        c->p0 = door_p0;
        c->p1 = 0;
    }
}

static int route_all_corridors(DungeonLevelIR *lvl, GenContext *ctx) {
    int ei;
    u8 visited[MAX_ROOMS];
    int q[MAX_ROOMS], qh = 0, qt = 0, i;

    for (ei = 0; ei < lvl->num_edges; ei++) {
        GraphEdge *e = &lvl->edges[ei];
        PortalCandidate pu[4], pv[4];
        int nu = pick_room_portals(lvl, ctx, e->u, e->v, pu, 4);
        int nv = pick_room_portals(lvl, ctx, e->v, e->u, pv, 4);
        int a, b, ok = 0;

        for (a = 0; a < nu && !ok; a++) {
            for (b = 0; b < nv && !ok; b++) {
                int len = 0;
                MapCellIR *cu = &lvl->cells[pu[a].wall_y][pu[a].wall_x];
                MapCellIR *cv = &lvl->cells[pv[b].wall_y][pv[b].wall_x];
                MapCellIR saved_u = *cu, saved_v = *cv;
                u16 dp_u = (pu[a].dir == DIR_E || pu[a].dir == DIR_W) ? DOOR_VERT : DOOR_HORIZ;
                u16 dp_v = (pv[b].dir == DIR_E || pv[b].dir == DIR_W) ? DOOR_VERT : DOOR_HORIZ;
                int pre_u = (!cu->lock_mask && cu->cell_type == CELL_WALL);
                int pre_v = (!cv->lock_mask && cv->cell_type == CELL_WALL &&
                             !(pv[b].wall_x == pu[a].wall_x && pv[b].wall_y == pu[a].wall_y));

                if (pu[a].out_x == pv[b].wall_x && pu[a].out_y == pv[b].wall_y) continue;
                if (pv[b].out_x == pu[a].wall_x && pv[b].out_y == pu[a].wall_y) continue;
                if (pre_u && !door_jambs_intact(lvl, pu[a].wall_x, pu[a].wall_y, dp_u)) continue;
                if (pre_v && !door_jambs_intact(lvl, pv[b].wall_x, pv[b].wall_y, dp_v)) continue;

                if (pre_u) { cu->cell_type = CELL_DOOR; cu->p0 = dp_u; cu->p1 = 0; }
                if (pre_v) { cv->cell_type = CELL_DOOR; cv->p0 = dp_v; cv->p1 = 0; }

                if ((!pre_u || !would_break_neighbor_door_jamb(lvl, pu[a].out_x, pu[a].out_y)) &&
                    (!pre_v || !would_break_neighbor_door_jamb(lvl, pv[b].out_x, pv[b].out_y)) &&
                    pathfinder_carve_corridor(lvl, pu[a].out_x, pu[a].out_y, pv[b].out_x, pv[b].out_y, e->u, e->v, &len)) {
                    if (pre_u) *cu = saved_u;
                    if (pre_v) *cv = saved_v;
                    apply_portal_door(lvl, ctx, e->u, &pu[a]);
                    apply_portal_door(lvl, ctx, e->v, &pv[b]);
                    e->connected = 1;
                    ok = 1;
                } else {
                    if (pre_u) *cu = saved_u;
                    if (pre_v) *cv = saved_v;
                }
            }
        }
        if (!ok && !e->is_loop) return 0;
    }

    if (lvl->num_rooms <= 1) return 1;
    memset(visited, 0, sizeof(visited));
    q[qt++] = 0;
    visited[0] = 1;
    while (qh < qt) {
        int u = q[qh++];
        for (i = 0; i < lvl->num_edges; i++) {
            if (!lvl->edges[i].connected) continue;
            if (lvl->edges[i].u == u && !visited[lvl->edges[i].v]) {
                visited[lvl->edges[i].v] = 1;
                q[qt++] = lvl->edges[i].v;
            } else if (lvl->edges[i].v == u && !visited[lvl->edges[i].u]) {
                visited[lvl->edges[i].u] = 1;
                q[qt++] = lvl->edges[i].u;
            }
        }
    }
    if (qt != lvl->num_rooms) return 0;

    /* Verify required prefab sockets connected and seal unused optional door sockets facing solid wall */
    {
        static const int dx[4] = { 0, 1, 0, -1 };
        static const int dy[4] = { -1, 0, 1, 0 };
        int r;
        for (r = 0; r < lvl->num_rooms; r++) {
            const PrefabDef *pf;
            int bx, by, si;
            if (!lvl->rooms[r].is_prefab || !ctx->pinfo[r].def) continue;
            pf = ctx->pinfo[r].def;
            bx = ctx->pinfo[r].bx;
            by = ctx->pinfo[r].by;
            for (si = 0; si < pf->num_sockets; si++) {
                const PrefabSocket *sk = &pf->sockets[si];
                int wx = bx + sk->lx;
                int wy = by + sk->ly;
                int ox = wx + dx[sk->dir];
                int oy = wy + dy[sk->dir];
                int open_out = 0;
                if (ox >= 1 && ox < MAPSIZE - 1 && oy >= 1 && oy < MAPSIZE - 1) {
                    const MapCellIR *oc = &lvl->cells[oy][ox];
                    if (oc->cell_type == CELL_CORRIDOR || oc->cell_type == CELL_ROOM_FLOOR ||
                        oc->cell_type == CELL_ARCHWAY ||
                        (oc->cell_type == CELL_PREFAB && (oc->p0 & 0xFFu) >= AREATILE)) {
                        open_out = 1;
                    }
                }
                if (sk->required && !open_out) return 0;
                if (!open_out && lvl->cells[wy][wx].cell_type == CELL_DOOR) {
                    u16 wt = 1;
                    int d;
                    for (d = 0; d < 4; d++) {
                        int nx = wx + dx[d], ny = wy + dy[d];
                        if (nx >= 0 && nx < MAPSIZE && ny >= 0 && ny < MAPSIZE &&
                            lvl->cells[ny][nx].room_id == r &&
                            lvl->cells[ny][nx].cell_type == CELL_PREFAB &&
                            (lvl->cells[ny][nx].p0 & 0xFFu) >= 1 &&
                            (lvl->cells[ny][nx].p0 & 0xFFu) <= 63) {
                            wt = (u16)(lvl->cells[ny][nx].p0 & 0xFFu);
                            break;
                        }
                    }
                    lvl->cells[wy][wx].cell_type = CELL_PREFAB;
                    lvl->cells[wy][wx].p0 = wt;
                    lvl->cells[wy][wx].p1 = 0;
                    lvl->cells[wy][wx].wall_tex = wt;
                }
            }
        }
    }
    return 1;
}

static int cell_open_for_2x2(const MapCellIR *c) {
    if (c->cell_type == CELL_CORRIDOR || c->cell_type == CELL_ROOM_FLOOR || c->cell_type == CELL_ARCHWAY) return 1;
    if (c->cell_type == CELL_PREFAB) {
        u16 bp = c->p0 & 0xFFu;
        u16 oid = (c->p1 & TAG_HEIGHT_BIT) ? (c->p1 & 0x01FFu) : 0;
        if (bp >= AREATILE && !(oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) return 1;
    }
    return 0;
}

static int deadend_step_ok(const DungeonLevelIR *lvl, int x, int y, int from_x, int from_y) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    int d, ox, oy, sx, sy, i, j, cnt;

    if (x < 2 || x >= MAPSIZE - 2 || y < 2 || y >= MAPSIZE - 2) return 0;
    if (lvl->cells[y][x].lock_mask || lvl->cells[y][x].cell_type != CELL_WALL) return 0;

    /* Avoid touching any room floor or already-existing distinct corridor (except predecessor) */
    for (d = 0; d < 4; d++) {
        int nx = x + dx[d], ny = y + dy[d];
        const MapCellIR *nb = &lvl->cells[ny][nx];
        if (nx == from_x && ny == from_y) continue;
        if (nb->cell_type != CELL_WALL) return 0;
    }

    for (oy = -1; oy <= 0; oy++) {
        for (ox = -1; ox <= 0; ox++) {
            sx = x + ox; sy = y + oy;
            cnt = 1;
            for (j = 0; j < 2; j++) {
                for (i = 0; i < 2; i++) {
                    if (sx + i == x && sy + j == y) continue;
                    if (cell_open_for_2x2(&lvl->cells[sy + j][sx + i])) cnt++;
                }
            }
            if (cnt == 4) return 0;
        }
    }
    return 1;
}

static void expand_corridors_for_ratio(DungeonLevelIR *lvl, u32 *rng) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    static int corr_x[MAP_CELLS], corr_y[MAP_CELLS];
    int x, y, tries;
    int corr_n = 0;

    lvl->corridor_tiles = 0;
    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            if (lvl->cells[y][x].cell_type == CELL_CORRIDOR) {
                corr_x[corr_n] = x;
                corr_y[corr_n] = y;
                corr_n++;
                lvl->corridor_tiles++;
            }
        }
    }

    /* Spec: A_C / (A_C + A_S + archways) >= 0.25  <=>  3 * A_C >= A_S (+ margin for archways) */
    for (tries = 0; tries < 900 && lvl->corridor_tiles * 3 < lvl->room_floor_tiles + 36 && corr_n > 0; tries++) {
        int idx = rng_range(rng, 0, corr_n - 1);
        int cx = corr_x[idx], cy = corr_y[idx];
        int dir = rng_range(rng, 0, 3);
        int seg_len = rng_range(rng, 4, 10);
        int s;

        for (s = 0; s < seg_len && lvl->corridor_tiles * 3 < lvl->room_floor_tiles; s++) {
            int nx = cx + dx[dir], ny = cy + dy[dir];
            if (!deadend_step_ok(lvl, nx, ny, cx, cy)) {
                int alt = (dir + ((rng_next(rng) & 1) ? 1 : 3)) & 3;
                nx = cx + dx[alt];
                ny = cy + dy[alt];
                if (!deadend_step_ok(lvl, nx, ny, cx, cy)) break;
                dir = alt;
            }
            lvl->cells[ny][nx].cell_type = CELL_CORRIDOR;
            lvl->cells[ny][nx].p0 = AREATILE;
            if (corr_n < MAP_CELLS) {
                corr_x[corr_n] = nx;
                corr_y[corr_n] = ny;
                corr_n++;
            }
            lvl->corridor_tiles++;
            cx = nx;
            cy = ny;
            if ((s == 4 || s == 7) && (rng_next(rng) % 3) == 0) {
                dir = (dir + ((rng_next(rng) & 1) ? 1 : 3)) & 3;
            }
        }
    }
}

static int cell_is_area_floor(const MapCellIR *c) {
    if (c->cell_type == CELL_ROOM_FLOOR || c->cell_type == CELL_CORRIDOR || c->cell_type == CELL_ARCHWAY) return 1;
    if (c->cell_type == CELL_PREFAB) {
        u16 bp = c->p0 & 0xFFu;
        u16 oid = (c->p1 & TAG_HEIGHT_BIT) ? (c->p1 & 0x01FFu) : 0;
        if (bp >= AREATILE && !(oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) return 1;
    }
    return 0;
}

static int is_level_walkably_connected(const DungeonLevelIR *lvl) {
    static u8 vis[MAPSIZE][MAPSIZE];
    static int qx[MAP_CELLS], qy[MAP_CELLS];
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    int x, y, sx = -1, sy = -1, qh = 0, qt = 0;

    for (y = 1; y < MAPSIZE - 1 && sx < 0; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            if (cell_is_area_floor(&lvl->cells[y][x])) { sx = x; sy = y; break; }
        }
    }
    if (sx < 0) return 0;

    memset(vis, 0, sizeof(vis));
    vis[sy][sx] = 1;
    qx[qt] = sx; qy[qt] = sy; qt++;

    while (qh < qt) {
        int cx = qx[qh], cy = qy[qh], d;
        qh++;
        for (d = 0; d < 4; d++) {
            int nx = cx + dx[d], ny = cy + dy[d];
            const MapCellIR *c;
            if (nx < 1 || nx >= MAPSIZE - 1 || ny < 1 || ny >= MAPSIZE - 1) continue;
            if (vis[ny][nx]) continue;
            c = &lvl->cells[ny][nx];
            if (cell_is_area_floor(c) || c->cell_type == CELL_DOOR || c->cell_type == CELL_ELEVATOR) {
                vis[ny][nx] = 1;
                qx[qt] = nx; qy[qt] = ny; qt++;
            }
        }
    }

    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            if (cell_is_area_floor(&lvl->cells[y][x]) && !vis[y][x]) return 0;
        }
    }
    return 1;
}

static int compute_unbounded_areas(const DungeonLevelIR *lvl, u16 raw_area[MAPSIZE][MAPSIZE], int area_sizes[1024]) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    static int qx[MAP_CELLS], qy[MAP_CELLS];
    int x, y, area_cnt = 0;

    memset(raw_area, 0, sizeof(u16) * MAPSIZE * MAPSIZE);
    memset(area_sizes, 0, sizeof(int) * 1024);

    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            int qh = 0, qt = 0;
            u16 aid;
            if (raw_area[y][x] || !cell_is_area_floor(&lvl->cells[y][x])) continue;
            if (area_cnt >= 1022) return area_cnt;
            area_cnt++;
            aid = (u16)area_cnt;
            raw_area[y][x] = aid;
            qx[qt] = x; qy[qt] = y; qt++;
            while (qh < qt) {
                int cx = qx[qh], cy = qy[qh], d;
                qh++;
                area_sizes[aid]++;
                for (d = 0; d < 4; d++) {
                    int nx = cx + dx[d], ny = cy + dy[d];
                    if (nx < 1 || nx >= MAPSIZE - 1 || ny < 1 || ny >= MAPSIZE - 1) continue;
                    if (raw_area[ny][nx] || !cell_is_area_floor(&lvl->cells[ny][nx])) continue;
                    raw_area[ny][nx] = aid;
                    qx[qt] = nx; qy[qt] = ny; qt++;
                }
            }
        }
    }
    return area_cnt;
}

static void get_door_side_areas(const DungeonLevelIR *lvl, const u16 raw_area[MAPSIZE][MAPSIZE],
                                int x, int y, u16 *out_a1, u16 *out_a2) {
    u16 a1 = 0, a2 = 0;
    if (cell_is_area_floor(&lvl->cells[y][x - 1]) && cell_is_area_floor(&lvl->cells[y][x + 1])) {
        a1 = raw_area[y][x - 1];
        a2 = raw_area[y][x + 1];
    } else if (cell_is_area_floor(&lvl->cells[y - 1][x]) && cell_is_area_floor(&lvl->cells[y + 1][x])) {
        a1 = raw_area[y - 1][x];
        a2 = raw_area[y + 1][x];
    }
    *out_a1 = a1;
    *out_a2 = a2;
}

static int door_too_close_on_wall(const DungeonLevelIR *lvl, int x, int y) {
    int d;
    for (d = 1; d <= 3 && x - d >= 1; d++) {
        u8 ct = lvl->cells[y][x - d].cell_type;
        if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
        if (ct == CELL_DOOR || ct == CELL_ELEVATOR) return 1;
    }
    for (d = 1; d <= 3 && x + d < MAPSIZE - 1; d++) {
        u8 ct = lvl->cells[y][x + d].cell_type;
        if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
        if (ct == CELL_DOOR || ct == CELL_ELEVATOR) return 1;
    }
    for (d = 1; d <= 3 && y - d >= 1; d++) {
        u8 ct = lvl->cells[y - d][x].cell_type;
        if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
        if (ct == CELL_DOOR || ct == CELL_ELEVATOR) return 1;
    }
    for (d = 1; d <= 3 && y + d < MAPSIZE - 1; d++) {
        u8 ct = lvl->cells[y + d][x].cell_type;
        if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
        if (ct == CELL_DOOR || ct == CELL_ELEVATOR) return 1;
    }
    return 0;
}

static void prune_redundant_doors(DungeonLevelIR *lvl) {
    static u16 raw_area[MAPSIZE][MAPSIZE];
    static int area_sizes[1024];
    int pass;

    for (pass = 0; pass < 64; pass++) {
        int changed = 0, x, y;
        compute_unbounded_areas(lvl, raw_area, area_sizes);

        for (y = 1; y < MAPSIZE - 1 && !changed; y++) {
            for (x = 1; x < MAPSIZE - 1 && !changed; x++) {
                MapCellIR *c = &lvl->cells[y][x];
                u16 a1 = 0, a2 = 0;
                int near_wall_door = 0, d;

                if (c->cell_type != CELL_DOOR || c->lock_mask) continue;
                get_door_side_areas(lvl, raw_area, x, y, &a1, &a2);
                /* Forbid doors missing either wall jamb or mixed door + open archway loop (a1 == a2) */
                if (!door_jambs_intact(lvl, x, y, c->p0) || a1 == 0 || a2 == 0 || a1 == a2) {
                    MapCellIR saved = *c;
                    c->cell_type = CELL_WALL; c->p0 = 1; c->p1 = 0;
                    if (is_level_walkably_connected(lvl)) { changed = 1; break; }
                    if (!door_jambs_intact(lvl, x, y, saved.p0)) {
                        c->cell_type = CELL_ARCHWAY; c->p0 = AREATILE;
                        c->p1 = ir_make_height_tag(0, 0, OID_ARCHWAY);
                        changed = 1; break;
                    }
                    *c = saved;
                }

                /* Also avoid close doors along the same wall line (<= 3 tiles apart) */
                for (d = 1; d <= 3 && x - d >= 1; d++) {
                    u8 ct = lvl->cells[y][x - d].cell_type;
                    if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
                    if (ct == CELL_DOOR || ct == CELL_ELEVATOR) { near_wall_door = 1; break; }
                }
                for (d = 1; d <= 3 && y - d >= 1 && !near_wall_door; d++) {
                    u8 ct = lvl->cells[y - d][x].cell_type;
                    if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
                    if (ct == CELL_DOOR || ct == CELL_ELEVATOR) { near_wall_door = 1; break; }
                }
                if (near_wall_door) {
                    MapCellIR saved = *c;
                    c->cell_type = CELL_WALL; c->p0 = 1; c->p1 = 0;
                    if (is_level_walkably_connected(lvl)) { changed = 1; break; }
                    *c = saved;
                }
            }
        }
        if (!changed) break;
    }
}

static void cleanup_dead_end_corridors(DungeonLevelIR *lvl) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    static u16 raw_area[MAPSIZE][MAPSIZE];
    static int area_sizes[1024];
    int pass;

    for (pass = 0; pass < 32; pass++) {
        int changed = 0, x, y, corr_cnt = 0, walk_cnt = 0, door_cnt = 0;
        compute_unbounded_areas(lvl, raw_area, area_sizes);
        for (y = 1; y < MAPSIZE - 1; y++) {
            for (x = 1; x < MAPSIZE - 1; x++) {
                const MapCellIR *mc = &lvl->cells[y][x];
                if (mc->cell_type == CELL_CORRIDOR) corr_cnt++;
                if (mc->cell_type == CELL_DOOR || mc->cell_type == CELL_ELEVATOR) door_cnt++;
                if (cell_is_area_floor(mc)) walk_cnt++;
            }
        }

        for (y = 2; y < MAPSIZE - 2 && !changed; y++) {
            for (x = 2; x < MAPSIZE - 2 && !changed; x++) {
                MapCellIR *c = &lvl->cells[y][x];
                int d, walls = 0, open_d = -1;
                if (c->cell_type != CELL_CORRIDOR || c->lock_mask) continue;

                for (d = 0; d < 4; d++) {
                    u8 ct = lvl->cells[y + dy[d]][x + dx[d]].cell_type;
                    if (ct == CELL_WALL) walls++;
                    else open_d = d;
                }
                if (walls != 3 || open_d < 0) continue;

                /* 1) Check if dead-end faces a room/corridor across a 1-tile wall -> connect via Door if safe */
                {
                    int fwd = open_d ^ 2;
                    int wx = x + dx[fwd], wy = y + dy[fwd];
                    int rx = wx + dx[fwd], ry = wy + dy[fwd];
                    if (wx >= 1 && wx < MAPSIZE - 1 && wy >= 1 && wy < MAPSIZE - 1 &&
                        rx >= 1 && rx < MAPSIZE - 1 && ry >= 1 && ry < MAPSIZE - 1 &&
                        lvl->cells[wy][wx].cell_type == CELL_WALL && !lvl->cells[wy][wx].lock_mask &&
                        cell_is_area_floor(&lvl->cells[ry][rx]) &&
                        !door_too_close_on_wall(lvl, wx, wy) && door_cnt < MAXDOORS) {
                        u16 new_p0 = (fwd == DIR_E || fwd == DIR_W) ? DOOR_VERT : DOOR_HORIZ;
                        u16 a_here = raw_area[y][x], a_there = raw_area[ry][rx];
                        if (a_here > 0 && a_there > 0 && a_here != a_there &&
                            door_jambs_intact(lvl, wx, wy, new_p0)) {
                            lvl->cells[wy][wx].cell_type = CELL_DOOR;
                            lvl->cells[wy][wx].p0 = new_p0;
                            lvl->cells[wy][wx].p1 = 0;
                            changed = 1;
                            break;
                        }
                    }
                }

                /* 2) Otherwise trim useless dead-end stub as long as corridor >= 25% stays safe */
                if ((corr_cnt - 1) * 4 >= (walk_cnt - 1)) {
                    c->cell_type = CELL_WALL;
                    c->p0 = 1;
                    c->p1 = 0;
                    changed = 1;
                    break;
                }
            }
        }
        if (!changed) break;
    }
}

static void try_expand_colonnade_portico(DungeonLevelIR *lvl, const u16 raw_area[MAPSIZE][MAPSIZE],
                                         int bx, int by, u16 a1, u16 a2) {
    int horiz = (cell_is_area_floor(&lvl->cells[by - 1][bx]) && cell_is_area_floor(&lvl->cells[by + 1][bx]));
    int vert  = (cell_is_area_floor(&lvl->cells[by][bx - 1]) && cell_is_area_floor(&lvl->cells[by][bx + 1]));
    int s;
    if (!horiz && !vert) return;

    for (s = -1; s <= 1; s += 2) {
        int mx = horiz ? (bx + s) : bx;
        int my = horiz ? by : (by + s);
        int tx = horiz ? (bx + 2 * s) : bx;
        int ty = horiz ? by : (by + 2 * s);
        int ex = horiz ? (bx + 3 * s) : bx;
        int ey = horiz ? by : (by + 3 * s);
        const MapCellIR *sa, *sb, *ma, *mb;
        u16 ta1, ta2;

        if (tx < 2 || tx >= MAPSIZE - 2 || ty < 2 || ty >= MAPSIZE - 2) continue;
        if (ex < 1 || ex >= MAPSIZE - 1 || ey < 1 || ey >= MAPSIZE - 1) continue;
        if (lvl->cells[my][mx].cell_type != CELL_WALL || lvl->cells[my][mx].lock_mask) continue;
        if (lvl->cells[ty][tx].cell_type != CELL_WALL || lvl->cells[ty][tx].lock_mask) continue;
        if (would_break_neighbor_door_jamb(lvl, tx, ty)) continue;
        if (lvl->cells[ey][ex].cell_type != CELL_WALL) continue;

        ma = horiz ? &lvl->cells[my - 1][mx] : &lvl->cells[my][mx - 1];
        mb = horiz ? &lvl->cells[my + 1][mx] : &lvl->cells[my][mx + 1];
        sa = horiz ? &lvl->cells[ty - 1][tx] : &lvl->cells[ty][tx - 1];
        sb = horiz ? &lvl->cells[ty + 1][tx] : &lvl->cells[ty][tx + 1];
        if (!cell_is_area_floor(ma) || !cell_is_area_floor(mb)) continue;
        if (!cell_is_area_floor(sa) || !cell_is_area_floor(sb)) continue;

        /* Require at least one room side so we form a hall/room colonnade rather than widening a corridor */
        if (sa->cell_type != CELL_ROOM_FLOOR && sb->cell_type != CELL_ROOM_FLOOR) continue;

        /* Require all 4 diagonals around (mx, my) to be open floor so the column has 8 empty neighbors */
        if (!cell_is_area_floor(horiz ? &lvl->cells[by - 1][bx] : &lvl->cells[by][bx - 1]) ||
            !cell_is_area_floor(horiz ? &lvl->cells[by + 1][bx] : &lvl->cells[by][bx + 1]) ||
            !cell_is_area_floor(sa) || !cell_is_area_floor(sb)) continue;

        ta1 = horiz ? raw_area[ty - 1][tx] : raw_area[ty][tx - 1];
        ta2 = horiz ? raw_area[ty + 1][tx] : raw_area[ty][tx + 1];
        if (!((ta1 == a1 && ta2 == a2) || (ta1 == a2 && ta2 == a1))) continue;

        /* Open twin arch leaving (mx, my) isolated 1x1 -> renders as cylindrical CELL_PILLAR! */
        lvl->cells[ty][tx].cell_type = CELL_ARCHWAY;
        lvl->cells[ty][tx].p0 = AREATILE;
        lvl->cells[ty][tx].p1 = ir_make_height_tag(0, 0, OID_ARCHWAY);
        lvl->cells[my][mx].p1 = ir_make_height_tag(0, 0, OID_PILLAR);
        return;
    }
}

static int flood_assign_areas(DungeonLevelIR *lvl, int area_sizes[256]) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    static u8 vis[MAPSIZE][MAPSIZE];
    static int qx[MAP_CELLS], qy[MAP_CELLS];
    int x, y, area_cnt = 0;

    memset(vis, 0, sizeof(vis));
    memset(area_sizes, 0, sizeof(int) * 256);

    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            lvl->cells[y][x].area_id = 0;
        }
    }

    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            int qh = 0, qt = 0;
            u8 aid;
            if (vis[y][x] || !cell_is_area_floor(&lvl->cells[y][x])) continue;
            area_cnt++;
            aid = (u8)((area_cnt <= MAX_AREAS_USABLE) ? area_cnt : MAX_AREAS_USABLE);
            vis[y][x] = 1;
            qx[qt] = x; qy[qt] = y; qt++;
            while (qh < qt) {
                int cx = qx[qh], cy = qy[qh];
                int d;
                qh++;
                lvl->cells[cy][cx].area_id = aid;
                if (area_cnt < 256) area_sizes[area_cnt]++;
                for (d = 0; d < 4; d++) {
                    int nx = cx + dx[d], ny = cy + dy[d];
                    if (nx < 1 || nx >= MAPSIZE - 1 || ny < 1 || ny >= MAPSIZE - 1) continue;
                    if (vis[ny][nx] || !cell_is_area_floor(&lvl->cells[ny][nx])) continue;
                    vis[ny][nx] = 1;
                    qx[qt] = nx; qy[qt] = ny; qt++;
                }
            }
        }
    }
    lvl->num_areas = area_cnt;
    return area_cnt;
}

static void enforce_doors_and_area_limit(DungeonLevelIR *lvl) {
    static u16 raw_area[MAPSIZE][MAPSIZE];
    static int raw_sizes[1024];
    static int area_sizes[256];
    int x, y, iter;

    /* 1. Prune crowded or open-bypass redundant doors (2+ doors on loops/rooms stay allowed) */
    prune_redundant_doors(lvl);

    /* 2. Merge areas via open Archways (+ colonnaded porticos) while doors > 64 or areas > 36 */
    for (iter = 0; iter < 160; iter++) {
        int n_areas = compute_unbounded_areas(lvl, raw_area, raw_sizes);
        int door_cnt = 0;
        int best_x = -1, best_y = -1, best_score = 0x7FFFFFFF;
        u16 best_a1 = 0, best_a2 = 0;
        u16 door_deg_cnt[1024];

        memset(door_deg_cnt, 0, sizeof(door_deg_cnt));
        for (y = 1; y < MAPSIZE - 1; y++) {
            for (x = 1; x < MAPSIZE - 1; x++) {
                const MapCellIR *c = &lvl->cells[y][x];
                if (c->cell_type == CELL_DOOR || c->cell_type == CELL_ELEVATOR) {
                    u16 a1 = 0, a2 = 0;
                    door_cnt++;
                    get_door_side_areas(lvl, raw_area, x, y, &a1, &a2);
                    if (a1 < 1024) door_deg_cnt[a1]++;
                    if (a2 < 1024) door_deg_cnt[a2]++;
                }
            }
        }
        lvl->num_doors = door_cnt;
        lvl->num_areas = n_areas;
        if (n_areas <= MAX_AREAS_USABLE && door_cnt <= MAXDOORS) break;

        for (y = 1; y < MAPSIZE - 1; y++) {
            for (x = 1; x < MAPSIZE - 1; x++) {
                const MapCellIR *c = &lvl->cells[y][x];
                u16 a1 = 0, a2 = 0;
                int score;
                if (c->cell_type != CELL_DOOR || c->lock_mask) continue;
                get_door_side_areas(lvl, raw_area, x, y, &a1, &a2);
                if (a1 > 0 && a2 > 0 && a1 != a2) {
                    score = raw_sizes[a1] + raw_sizes[a2];
                    /* Strongly prefer leaf areas (degree 1) so no second door exists to conflict */
                    if (door_deg_cnt[a1] <= 1 || door_deg_cnt[a2] <= 1) score -= 500;
                    if (score < best_score) {
                        best_score = score;
                        best_x = x;
                        best_y = y;
                        best_a1 = a1;
                        best_a2 = a2;
                    }
                }
            }
        }
        if (best_x < 0) break;

        lvl->cells[best_y][best_x].cell_type = CELL_ARCHWAY;
        lvl->cells[best_y][best_x].p0 = AREATILE;
        lvl->cells[best_y][best_x].p1 = ir_make_height_tag(0, 0, OID_ARCHWAY);

        /* Try turning a merged hall/room opening into a 2-arch colonnaded portico with 1x1 pillar */
        try_expand_colonnade_portico(lvl, raw_area, best_x, best_y, best_a1, best_a2);

        /* Clean up only open-bypass or crowded doors after merging */
        prune_redundant_doors(lvl);
    }

    cleanup_dead_end_corridors(lvl);
    prune_redundant_doors(lvl);

    flood_assign_areas(lvl, area_sizes);
    {
        int door_cnt = 0;
        for (y = 1; y < MAPSIZE - 1; y++) {
            for (x = 1; x < MAPSIZE - 1; x++) {
                if (lvl->cells[y][x].cell_type == CELL_DOOR || lvl->cells[y][x].cell_type == CELL_ELEVATOR) door_cnt++;
            }
        }
        lvl->num_doors = door_cnt;
    }
    /* Write final AREATILE + area_id into p0 for all walkable cells (and diag45 interior boundary) */
    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            if (cell_is_area_floor(c)) {
                u8 aid = (c->area_id > 0 && c->area_id <= MAX_AREAS_USABLE) ? c->area_id : 1;
                c->p0 = (u16)(AREATILE + aid);
            } else if (c->cell_type == CELL_PREFAB) {
                u16 oid = (c->p1 & TAG_HEIGHT_BIT) ? (u16)(c->p1 & 0x01FFu) : 0;
                if (oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE) {
                    /* Diag45 cells require a valid wall tile (1..63) in Plane 0 for the raycaster & editor */
                    c->p0 = (c->wall_tex >= 1 && c->wall_tex <= 63) ? c->wall_tex : 1;
                } else if ((c->p0 & 0xFFu) >= AREATILE) {
                    static const int dx[4] = { 0, 1, 0, -1 };
                    static const int dy[4] = { -1, 0, 1, 0 };
                    u8 aid = 1;
                    int d;
                    for (d = 0; d < 4; d++) {
                        const MapCellIR *nb = &lvl->cells[y + dy[d]][x + dx[d]];
                        if (nb->room_id == c->room_id && nb->area_id > 0) {
                            aid = nb->area_id;
                            break;
                        }
                    }
                    c->p0 = (u16)(AREATILE + aid);
                }
            }
        }
    }
}

static u16 get_banner_variant(u16 base_w) {
    switch (base_w) {
    case 1:
    case 2:  return 6;   /* Eagle on grey stone */
    case 8:  return 9;   /* Eagle on blue stone */
    case 12: return 10;  /* Plaque/emblem on wood */
    case 17: return 18;  /* Wreath/decor on red brick */
    case 19: return 25;  /* Emblem on steel */
    case 24:
    case 27: return 26;  /* Mossy stone variant */
    case 29: return 30;  /* Decorated stone */
    default: return 0;
    }
}

static int swing_side_is_safe(const DungeonLevelIR *lvl, int dx, int dy,
                              int fwd_dx, int fwd_dy, int hinge_dx, int hinge_dy) {
    int ox = dx + fwd_dx, oy = dy + fwd_dy;
    int fx = ox + fwd_dx, fy = oy + fwd_dy;
    int hx = ox + hinge_dx, hy = oy + hinge_dy;
    int ux = ox - hinge_dx, uy = oy - hinge_dy;
    const MapCellIR *oc;
    if (ox < 1 || ox >= MAPSIZE - 1 || oy < 1 || oy >= MAPSIZE - 1) return 0;
    oc = &lvl->cells[oy][ox];
    if (!cell_is_area_floor(oc)) return 0;

    if (oc->cell_type == CELL_ROOM_FLOOR) {
        if (oc->room_id >= 0 && oc->room_id < lvl->num_rooms &&
            (lvl->rooms[oc->room_id].w < 4 || lvl->rooms[oc->room_id].h < 4)) {
            return 0;
        }
        /* Ensure at least 2x2 room clearance forward and on free swing side */
        if (fx < 1 || fx >= MAPSIZE - 1 || fy < 1 || fy >= MAPSIZE - 1 ||
            lvl->cells[fy][fx].cell_type != CELL_ROOM_FLOOR) {
            return 0;
        }
        if (ux < 1 || ux >= MAPSIZE - 1 || uy < 1 || uy >= MAPSIZE - 1 ||
            lvl->cells[uy][ux].cell_type != CELL_ROOM_FLOOR) {
            return 0;
        }
        if (fx - hinge_dx < 1 || fx - hinge_dx >= MAPSIZE - 1 ||
            fy - hinge_dy < 1 || fy - hinge_dy >= MAPSIZE - 1 ||
            lvl->cells[fy - hinge_dy][fx - hinge_dx].cell_type != CELL_ROOM_FLOOR) {
            return 0;
        }
        /* Swing safely inside room (hinge side not blocked by another door or corridor mouth) */
        if (hx >= 0 && hx < MAPSIZE && hy >= 0 && hy < MAPSIZE &&
            (lvl->cells[hy][hx].cell_type == CELL_DOOR ||
             lvl->cells[hy][hx].cell_type == CELL_CORRIDOR ||
             lvl->cells[hy][hx].cell_type == CELL_ARCHWAY)) {
            return 0;
        }
        return 1;
    }
    return 0;
}

static void populate_architecture_and_entities(DungeonLevelIR *lvl, const LevelConfig *cfg, u32 *rng) {
    int x, y, r_idx;
    int has_spawn = 0, has_key = 0;
    u8 room_has_swing[MAX_ROOMS];
    u16 room_wall_choice[MAX_ROOMS];

    memset(room_has_swing, 0, sizeof(room_has_swing));
    for (r_idx = 0; r_idx < MAX_ROOMS; r_idx++) room_wall_choice[r_idx] = cfg->wall_tex;

    /* 0. Assign explicit safe door OIDs (swing w/ safe hinge into room only, vs sliding classic/top/split) */
    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            u16 bp = c->p0 & 0xFFu;
            int vert, ok0, ok1, r0 = -1, r1 = -1;
            if (c->cell_type != CELL_DOOR || c->lock_mask) continue;
            if (bp == DOOR_ELEV_V || bp == DOOR_ELEV_H) continue;
            vert = ((bp & 1) == 0); /* 90=V, 91=H */
            if (vert) {
                ok0 = swing_side_is_safe(lvl, x, y, -1, 0, 0, 1);
                ok1 = swing_side_is_safe(lvl, x, y,  1, 0, 0, 1);
                r0 = (lvl->cells[y][x - 1].cell_type == CELL_ROOM_FLOOR) ? lvl->cells[y][x - 1].room_id : -1;
                r1 = (lvl->cells[y][x + 1].cell_type == CELL_ROOM_FLOOR) ? lvl->cells[y][x + 1].room_id : -1;
            } else {
                ok0 = swing_side_is_safe(lvl, x, y, 0, -1, 1, 0);
                ok1 = swing_side_is_safe(lvl, x, y, 0,  1, 1, 0);
                r0 = (lvl->cells[y - 1][x].cell_type == CELL_ROOM_FLOOR) ? lvl->cells[y - 1][x].room_id : -1;
                r1 = (lvl->cells[y + 1][x].cell_type == CELL_ROOM_FLOOR) ? lvl->cells[y + 1][x].room_id : -1;
            }

            /* Prefer swinging INTO a room when safe; use wooden swing doors (~35%) cleanly */
            if ((ok0 || ok1) && (rng_next(rng) % 100) < 40) {
                u16 sw_oid;
                if (ok0 && (!ok1 || r0 >= 0)) sw_oid = OID_DOOR_SWING_0;
                else sw_oid = OID_DOOR_SWING_1;
                c->p1 = ir_make_height_tag(0, 0, sw_oid);
                if (sw_oid == OID_DOOR_SWING_0 && r0 >= 0 && r0 < MAX_ROOMS) room_has_swing[r0] = 1;
                if (sw_oid == OID_DOOR_SWING_1 && r1 >= 0 && r1 < MAX_ROOMS) room_has_swing[r1] = 1;
            } else {
                static const u16 slide_oids[3] = { OID_DOOR_CLASSIC, OID_DOOR_TOP, OID_DOOR_SPLIT };
                c->p1 = ir_make_height_tag(0, 0, slide_oids[rng_range(rng, 0, 2)]);
            }
        }
    }

    for (r_idx = 0; r_idx < lvl->num_rooms; r_idx++) {
        if (!lvl->rooms[r_idx].is_prefab && room_has_swing[r_idx]) {
            room_wall_choice[r_idx] = WALL_WOOD;
        }
    }

    /* Pass A: Room-first wall textures (all walls bordering a room keep that room's unified texture) */
    for (y = 0; y < MAPSIZE; y++) {
        for (x = 0; x < MAPSIZE; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            if (c->lock_mask) {
                u16 oid = (u16)(c->p1 & 0x01FFu);
                if (oid >= OID_PLAYER_N && oid <= OID_PLAYER_W) has_spawn = 1;
                if (oid == OID_KEY_GOLD || oid == OID_KEY_SILVER) has_key = 1;
                if (c->wall_tex == 0 && c->cell_type == CELL_PREFAB && (c->p0 & 0xFFu) <= 63 && c->p0 > 0) {
                    c->wall_tex = c->p0;
                }
                continue;
            }

            if (c->cell_type == CELL_WALL) {
                int best_r = -1, d;
                static const int dx[4] = { 0, 1, 0, -1 };
                static const int dy[4] = { -1, 0, 1, 0 };
                for (d = 0; d < 4; d++) {
                    int nx = x + dx[d], ny = y + dy[d];
                    if (nx < 0 || nx >= MAPSIZE || ny < 0 || ny >= MAPSIZE) continue;
                    if (lvl->cells[ny][nx].cell_type == CELL_ROOM_FLOOR) {
                        int rid = lvl->cells[ny][nx].room_id;
                        if (rid >= 0 && rid < lvl->num_rooms && (best_r < 0 || rid < best_r)) {
                            best_r = rid;
                        }
                    }
                }
                if (best_r < 0) {
                    /* Diagonal room corner fallback when not touching any corridor orthogonally */
                    int touches_corr = 0, ox, oy;
                    for (d = 0; d < 4; d++) {
                        int nx = x + dx[d], ny = y + dy[d];
                        if (nx >= 0 && nx < MAPSIZE && ny >= 0 && ny < MAPSIZE &&
                            (lvl->cells[ny][nx].cell_type == CELL_CORRIDOR || lvl->cells[ny][nx].cell_type == CELL_ARCHWAY)) {
                            touches_corr = 1;
                            break;
                        }
                    }
                    if (!touches_corr) {
                        for (oy = -1; oy <= 1 && best_r < 0; oy += 2) {
                            for (ox = -1; ox <= 1; ox += 2) {
                                int nx = x + ox, ny = y + oy;
                                if (nx >= 0 && nx < MAPSIZE && ny >= 0 && ny < MAPSIZE &&
                                    lvl->cells[ny][nx].cell_type == CELL_ROOM_FLOOR) {
                                    best_r = lvl->cells[ny][nx].room_id;
                                    break;
                                }
                            }
                        }
                    }
                }
                c->wall_tex = (best_r >= 0 && best_r < lvl->num_rooms) ? room_wall_choice[best_r] : cfg->corr_wall_tex;
                c->p0 = (c->wall_tex > 0 && c->wall_tex <= 63) ? c->wall_tex : 1;
            } else if (c->cell_type == CELL_CORRIDOR || c->cell_type == CELL_ARCHWAY) {
                c->floor_tex = cfg->corr_floor_tex;
                c->ceil_tex = cfg->corr_ceil_tex;
                c->p2 = ir_make_p2(c->floor_tex, c->ceil_tex, 0);
                c->vault_slate = cfg->vault_slate;
                /* Keep c->p1 == 0 on CELL_CORRIDOR so WL_GAME.CPP InitTileHeights() auto-builds
                   CELL_FULL90 (toroidal elbows), CELL_ARCHWAY, and CELL_GROIN_VAULT natively */
            } else if (c->cell_type == CELL_ROOM_FLOOR) {
                c->floor_tex = cfg->floor_tex;
                c->ceil_tex = cfg->ceil_tex;
                c->p2 = ir_make_p2(c->floor_tex, c->ceil_tex, 2); /* taller ceiling (+32) in rooms */
                c->vault_slate = cfg->vault_slate;
            } else if (c->cell_type == CELL_DOOR) {
                c->floor_tex = cfg->corr_floor_tex;
                c->ceil_tex = cfg->corr_ceil_tex;
                c->p2 = ir_make_p2(c->floor_tex, c->ceil_tex, 0);
            }
        }
    }

    /* NOTE: Corridor left/right wall consistency is handled per-face inside the renderer
       via corr_side_tex[][] so rooms keep 100% uniform perimeter walls without bleeding into corridors. */

    /* Apply decorative banners/emblems ONLY on flat straight walls (never at 90-degree corners) or back of 1-tile room alcoves */
    for (y = 2; y < MAPSIZE - 2; y++) {
        for (x = 2; x < MAPSIZE - 2; x++) {
            MapCellIR *c = &lvl->cells[y][x];
            int r_room = -1, near_bad = 0, ox, oy;
            int flat_ok = 0, niche_back_ok = 0;
            u16 dec_w;
            if (c->cell_type != CELL_WALL || c->lock_mask) continue;
            if (((x + y) & 1) != 0) continue;

            for (oy = -1; oy <= 1 && !near_bad; oy++) {
                for (ox = -1; ox <= 1; ox++) {
                    const MapCellIR *nb = &lvl->cells[y + oy][x + ox];
                    if (nb->cell_type == CELL_CORRIDOR || nb->cell_type == CELL_ARCHWAY ||
                        nb->cell_type == CELL_DOOR || nb->cell_type == CELL_ELEVATOR ||
                        nb->cell_type == CELL_PREFAB) {
                        near_bad = 1;
                        break;
                    }
                    if ((ox == 0 || oy == 0) && nb->cell_type == CELL_ROOM_FLOOR && nb->room_id >= 0) {
                        r_room = nb->room_id;
                    }
                }
            }
            if (near_bad || r_room < 0) continue;
            if (lvl->rooms[r_room].w < 4 || lvl->rooms[r_room].h < 4) continue;

            /* Check flat straight 3-wide wall face with all 3 front tiles open room floor (excludes all 90-deg corners) */
            if (lvl->cells[y][x - 1].cell_type == CELL_WALL && lvl->cells[y][x + 1].cell_type == CELL_WALL) {
                if (lvl->cells[y + 1][x].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y + 1][x - 1].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y + 1][x + 1].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y - 1][x].cell_type == CELL_WALL) flat_ok = 1;
                else if (lvl->cells[y - 1][x].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x - 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x + 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y + 1][x].cell_type == CELL_WALL) flat_ok = 1;
                /* Or recessed 1-tile niche back wall */
                else if (lvl->cells[y + 1][x].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y + 1][x - 1].cell_type == CELL_WALL &&
                         lvl->cells[y + 1][x + 1].cell_type == CELL_WALL &&
                         lvl->cells[y - 1][x].cell_type == CELL_WALL) niche_back_ok = 1;
                else if (lvl->cells[y - 1][x].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x - 1].cell_type == CELL_WALL &&
                         lvl->cells[y - 1][x + 1].cell_type == CELL_WALL &&
                         lvl->cells[y + 1][x].cell_type == CELL_WALL) niche_back_ok = 1;
            } else if (lvl->cells[y - 1][x].cell_type == CELL_WALL && lvl->cells[y + 1][x].cell_type == CELL_WALL) {
                if (lvl->cells[y][x + 1].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y - 1][x + 1].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y + 1][x + 1].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[y][x - 1].cell_type == CELL_WALL) flat_ok = 1;
                else if (lvl->cells[y][x - 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x - 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y + 1][x - 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y][x + 1].cell_type == CELL_WALL) flat_ok = 1;
                else if (lvl->cells[y][x + 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x + 1].cell_type == CELL_WALL &&
                         lvl->cells[y + 1][x + 1].cell_type == CELL_WALL &&
                         lvl->cells[y][x - 1].cell_type == CELL_WALL) niche_back_ok = 1;
                else if (lvl->cells[y][x - 1].cell_type == CELL_ROOM_FLOOR &&
                         lvl->cells[y - 1][x - 1].cell_type == CELL_WALL &&
                         lvl->cells[y + 1][x - 1].cell_type == CELL_WALL &&
                         lvl->cells[y][x + 1].cell_type == CELL_WALL) niche_back_ok = 1;
            }
            if (!flat_ok && !niche_back_ok) continue;

            dec_w = get_banner_variant(c->wall_tex);
            if (dec_w > 0 && dec_w <= 63 && (rng_next(rng) % 100) < 55) {
                c->wall_tex = dec_w;
                c->p0 = dec_w;
            }
        }
    }

    if (!has_spawn && lvl->num_rooms > 0) {
        int sx = lvl->rooms[0].cx;
        int sy = lvl->rooms[0].cy;
        lvl->cells[sy][sx].p1 = ir_make_height_tag(0, 2, OID_PLAYER_N);
        lvl->spawn_x = sx;
        lvl->spawn_y = sy;
    }

    if (!has_key && lvl->num_rooms >= 3) {
        int best_r = -1, best_d = -1;
        for (r_idx = 0; r_idx < lvl->num_rooms; r_idx++) {
            const RoomNode *rn = &lvl->rooms[r_idx];
            if (rn->role == ROLE_KEY && cell_is_area_floor(&lvl->cells[rn->cy][rn->cx])) {
                best_r = r_idx;
                break;
            }
        }
        if (best_r < 0) {
            for (r_idx = 1; r_idx < lvl->num_rooms; r_idx++) {
                const RoomNode *rn = &lvl->rooms[r_idx];
                int d;
                if (rn->role == ROLE_EXIT || rn->is_prefab) continue;
                d = abs(rn->cx - lvl->spawn_x) + abs(rn->cy - lvl->spawn_y);
                if (d > best_d) { best_d = d; best_r = r_idx; }
            }
        }
        if (best_r >= 0) {
            lvl->cells[lvl->rooms[best_r].cy][lvl->rooms[best_r].cx].p1 = ir_make_height_tag(0, 2, OID_KEY_GOLD);
        }
    }

    /* Populate procedural rooms with lighting, pillars, enemies, loot, and single-source 2x2 treasures/debris */
    for (r_idx = 0; r_idx < lvl->num_rooms; r_idx++) {
        const RoomNode *rn = &lvl->rooms[r_idx];
        int ex, ey, n_en, n_lt, k;
        if (rn->is_prefab) continue;

        /* Rule: Any 2x2 room (or small <=4x4 alcove) whose doors/openings come from <= 1 corridor/room gets loot + skeleton/debris */
        if (rn->part_count <= 1 && rn->w <= 4 && rn->h <= 4 && r_idx != 0) {
            u16 ext_areas[16];
            int n_ext = 0, single_source = 1;
            int px, py;
            for (py = rn->y0 - 1; py <= rn->y0 + rn->h; py++) {
                for (px = rn->x0 - 1; px <= rn->x0 + rn->w; px++) {
                    const MapCellIR *pc = &lvl->cells[py][px];
                    if (pc->cell_type == CELL_DOOR || pc->cell_type == CELL_ARCHWAY || pc->cell_type == CELL_CORRIDOR) {
                        u16 ea = 0;
                        if (px < rn->x0 && px > 0) ea = lvl->cells[py][px - 1].area_id;
                        else if (px >= rn->x0 + rn->w && px + 1 < MAPSIZE) ea = lvl->cells[py][px + 1].area_id;
                        else if (py < rn->y0 && py > 0) ea = lvl->cells[py - 1][px].area_id;
                        else if (py >= rn->y0 + rn->h && py + 1 < MAPSIZE) ea = lvl->cells[py + 1][px].area_id;
                        if (ea > 0) {
                            if (n_ext == 0) ext_areas[n_ext++] = ea;
                            else if (ext_areas[0] != ea) single_source = 0;
                        }
                    }
                }
            }
            if (single_source && (rn->w == 2 || rn->h == 2 || n_ext <= 1)) {
                static const u16 skel_pool[6] = { OID_SKEL_FLAT, OID_SKEL_RELAX, OID_DEBRIS_1, OID_DEBRIS_2, OID_DEBRIS_3, OID_POTS };
                static const u16 cache_pool[6] = { OID_AMMO, OID_MEDKIT, OID_FOOD, OID_TREASURE_1, OID_TREASURE_2, OID_TREASURE_3 };
                int tx0 = rn->x0, ty0 = rn->y0;
                int tx1 = rn->x0 + rn->w - 1, ty1 = rn->y0 + rn->h - 1;
                if (lvl->cells[ty0][tx0].p1 == 0) {
                    lvl->cells[ty0][tx0].p1 = ir_make_height_tag(0, 2, cache_pool[rng_range(rng, 0, 5)]);
                }
                if (lvl->cells[ty1][tx1].p1 == 0) {
                    lvl->cells[ty1][tx1].p1 = ir_make_height_tag(0, 2, skel_pool[rng_range(rng, 0, 5)]);
                }
            }
        }

        if (rn->w < 4 || rn->h < 4) continue;

        /* Symmetric pillars in >= 10x10 rooms (only on open 3x3 floor inside this room) */
        if (rn->w >= 10 && rn->h >= 10) {
            int px0 = rn->x0 + 2, px1 = rn->x0 + rn->w - 3;
            int py0 = rn->y0 + 2, py1 = rn->y0 + rn->h - 3;
            int coords[4][2];
            coords[0][0] = px0; coords[0][1] = py0;
            coords[1][0] = px1; coords[1][1] = py0;
            coords[2][0] = px0; coords[2][1] = py1;
            coords[3][0] = px1; coords[3][1] = py1;
            for (k = 0; k < 4; k++) {
                int cxp = coords[k][0], cyp = coords[k][1];
                int ox, oy, clear8 = 1;
                MapCellIR *pc = &lvl->cells[cyp][cxp];
                if (pc->cell_type != CELL_ROOM_FLOOR || pc->room_id != r_idx || pc->p1 != 0) continue;
                for (oy = -1; oy <= 1 && clear8; oy++) {
                    for (ox = -1; ox <= 1; ox++) {
                        const MapCellIR *nb = &lvl->cells[cyp + oy][cxp + ox];
                        if (nb->cell_type != CELL_ROOM_FLOOR || nb->room_id != r_idx) {
                            clear8 = 0; break;
                        }
                    }
                }
                if (clear8) pc->p1 = ir_make_height_tag(0, 2, OID_PILLAR);
            }
        }

        /* Chandeliers: 4x4..5x5 gets 1 centered light; >= 6x6 gets one centered per 3x3 block */
        if (rn->w >= 6 && rn->h >= 6) {
            int nx = rn->w / 3, ny = rn->h / 3;
            int sx = rn->x0 + (rn->w - nx * 3) / 2 + 1;
            int sy = rn->y0 + (rn->h - ny * 3) / 2 + 1;
            int ix, iy;
            for (iy = 0; iy < ny; iy++) {
                for (ix = 0; ix < nx; ix++) {
                    int lx = sx + ix * 3;
                    int ly = sy + iy * 3;
                    MapCellIR *lc = &lvl->cells[ly][lx];
                    if (lc->cell_type == CELL_ROOM_FLOOR && lc->room_id == r_idx && lc->p1 == 0) {
                        lc->p1 = ir_make_height_tag(0, 2, OID_CHANDELIER);
                        if (lvl->num_lights < MAX_PREFAB_EXT) {
                            ExtLightRec *el = &lvl->lights[lvl->num_lights++];
                            el->x = (u8)lx;
                            el->y = (u8)ly;
                            el->subx = 32;
                            el->suby = 32;
                            el->anchor = 0;
                            el->hcode = 8; /* wz=96 under ceiling chandelier */
                        }
                    }
                }
            }
        } else {
            MapCellIR *lc = &lvl->cells[rn->cy][rn->cx];
            if (lc->cell_type == CELL_ROOM_FLOOR && lc->room_id == r_idx && lc->p1 == 0) {
                lc->p1 = ir_make_height_tag(0, 2, OID_CHANDELIER);
                if (lvl->num_lights < MAX_PREFAB_EXT) {
                    ExtLightRec *el = &lvl->lights[lvl->num_lights++];
                    el->x = (u8)rn->cx;
                    el->y = (u8)rn->cy;
                    el->subx = 32;
                    el->suby = 32;
                    el->anchor = 0;
                    el->hcode = 8; /* wz=96 under ceiling chandelier */
                }
            }
        }

        if (r_idx == 0) continue; /* keep starting room calm */

        n_en = (rn->floor_tiles * cfg->enemy_density) / 2400;
        if (rn->floor_tiles >= 36 && cfg->enemy_density >= 20 && n_en == 0) n_en = 1;
        if (n_en > 6) n_en = 6;
        for (k = 0; k < n_en; k++) {
            int try_c;
            for (try_c = 0; try_c < 24; try_c++) {
                ex = rng_range(rng, rn->x0 + 1, rn->x0 + rn->w - 2);
                ey = rng_range(rng, rn->y0 + 1, rn->y0 + rn->h - 2);
                if (abs(ex - lvl->spawn_x) + abs(ey - lvl->spawn_y) < 7) continue;
                if (lvl->cells[ey][ex].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[ey][ex].room_id == r_idx &&
                    lvl->cells[ey][ex].p1 == 0) {
                    static const u16 pool[4] = { OID_GUARD_EASY, OID_GUARD_EASY, OID_OFFICER_EASY, OID_DOG_EASY };
                    u16 oid = pool[rng_range(rng, 0, 3)];
                    lvl->cells[ey][ex].p1 = ir_make_height_tag(0, 2, oid);
                    break;
                }
            }
        }

        n_lt = (rn->floor_tiles * cfg->loot_density) / 2600;
        if (rn->floor_tiles >= 24 && cfg->loot_density >= 20 && n_lt == 0 && (rng_next(rng) % 2) == 0) n_lt = 1;
        if (n_lt > 4) n_lt = 4;
        for (k = 0; k < n_lt; k++) {
            int try_c;
            for (try_c = 0; try_c < 24; try_c++) {
                ex = rng_range(rng, rn->x0, rn->x0 + rn->w - 1);
                ey = rng_range(rng, rn->y0, rn->y0 + rn->h - 1);
                if (lvl->cells[ey][ex].cell_type == CELL_ROOM_FLOOR &&
                    lvl->cells[ey][ex].room_id == r_idx &&
                    lvl->cells[ey][ex].p1 == 0) {
                    static const u16 lpool[5] = { OID_AMMO, OID_MEDKIT, OID_FOOD, OID_TREASURE_1, OID_TREASURE_2 };
                    u16 oid = lpool[rng_range(rng, 0, 4)];
                    lvl->cells[ey][ex].p1 = ir_make_height_tag(0, 2, oid);
                    break;
                }
            }
        }
    }
}

int generator_build_level(const LevelConfig *cfg, const LevelPrefabs *prefabs, DungeonLevelIR *out_lvl) {
    int retry;
    u32 base_seed = cfg->seed ? cfg->seed : 0x574D3344u;
    GenContext ctx;

    for (retry = 0; retry < 96; retry++) {
        u32 rng = base_seed + (u32)retry * 2654435761u;
        int start_r = -1;
        int start_cx = -1, start_cy = -1;

        memset(out_lvl, 0, sizeof(*out_lvl));
        memset(&ctx, 0, sizeof(ctx));
        sprintf(out_lvl->name, "%.15s", cfg->name);
        out_lvl->seed_used = rng;
        out_lvl->retries = retry;
        {
            int x, y;
            for (y = 0; y < MAPSIZE; y++) {
                for (x = 0; x < MAPSIZE; x++) {
                    out_lvl->cells[y][x].room_id = -1;
                    out_lvl->cells[y][x].cell_type = CELL_WALL;
                    out_lvl->cells[y][x].p0 = 1;
                }
            }
        }

        /* Stage 1: Anchor non-rectangular prefabs */
        if (prefabs && prefabs->prefab_start) {
            start_r = try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_start, &rng, 0, -1, -1);
            if (start_r < 0) continue;
            start_cx = out_lvl->rooms[start_r].cx;
            start_cy = out_lvl->rooms[start_r].cy;
        }
        if (prefabs && prefabs->prefab_exit) {
            if (try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_exit, &rng, 28, start_cx, start_cy) < 0) {
                if (try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_exit, &rng, 16, start_cx, start_cy) < 0) continue;
            }
        }
        if (prefabs && prefabs->prefab_mid) {
            if (try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_mid, &rng, 10, start_cx, start_cy) < 0) continue;
        }
        if (prefabs && prefabs->prefab_boss) {
            if (try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_boss, &rng, 18, start_cx, start_cy) < 0) continue;
        }
        if (prefabs && prefabs->num_extra_prefabs > 0) {
            int ex_i, ex_ok = 1;
            for (ex_i = 0; ex_i < prefabs->num_extra_prefabs; ex_i++) {
                if (!prefabs->prefab_extra[ex_i]) continue;
                if (try_place_prefab_random(out_lvl, &ctx, prefabs->prefab_extra[ex_i], &rng, 8, start_cx, start_cy) < 0) {
                    ex_ok = 0;
                    break;
                }
            }
            if (!ex_ok) continue;
        }

        /* Stage 2: Fill remaining space with 17 procedural room sizes */
        place_procedural_rooms(out_lvl, cfg, &rng);
        if (out_lvl->num_rooms < 4) continue;

        /* Stage 3: Build connected graph (MST + up to 3 loops, deg <= 3) */
        build_room_graph(out_lvl);

        /* Stage 4: Route 1-tile A* corridors + enforce >= 25% corridor ratio */
        if (!route_all_corridors(out_lvl, &ctx)) continue;
        expand_corridors_for_ratio(out_lvl, &rng);
        if (out_lvl->corridor_tiles * 3 < out_lvl->room_floor_tiles + 20) continue;

        /* Stage 5: Enforce <= 37 areas & <= 64 doors, textures, entities */
        enforce_doors_and_area_limit(out_lvl);
        if (!is_level_walkably_connected(out_lvl)) continue;
        if (out_lvl->num_areas > MAX_AREAS_USABLE || out_lvl->num_doors > MAXDOORS) continue;

        {
            int x, y, corr_final = 0, walk_final = 0;
            for (y = 0; y < MAPSIZE; y++) {
                for (x = 0; x < MAPSIZE; x++) {
                    const MapCellIR *mc = &out_lvl->cells[y][x];
                    if (mc->cell_type == CELL_CORRIDOR) corr_final++;
                    if (mc->cell_type == CELL_ROOM_FLOOR || mc->cell_type == CELL_CORRIDOR ||
                        mc->cell_type == CELL_ARCHWAY || (mc->cell_type == CELL_PREFAB && (mc->p0 & 0xFFu) >= AREATILE)) {
                        walk_final++;
                    }
                }
            }
            out_lvl->corridor_tiles = corr_final;
            if (walk_final > 0 && corr_final * 4 < walk_final) continue;
        }

        populate_architecture_and_entities(out_lvl, cfg, &rng);
        return 1;
    }
    return 0;
}

static void trim_cfg(char *s) {
    size_t n = strlen(s);
    char *p;
    while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r' || isspace((unsigned char)s[n - 1]))) {
        s[--n] = '\0';
    }
    p = s;
    while (*p && isspace((unsigned char)*p)) p++;
    if (p != s) memmove(s, p, strlen(p) + 1);
}

int generator_load_config(const char *path, DungeonBlockConfig *out_cfg) {
    FILE *fp;
    char line[512];
    int cur_lvl = -1;

    memset(out_cfg, 0, sizeof(*out_cfg));
    out_cfg->global_seed = 20261210u;

    fp = fopen(path, "r");
    if (!fp) return 0;

    while (fgets(line, sizeof(line), fp) != NULL) {
        char *eq;
        trim_cfg(line);
        if (line[0] == '\0' || line[0] == '#' || line[0] == ';') continue;

        if (line[0] == '[') {
            if (strncmp(line, "[LEVEL", 6) == 0 && out_cfg->num_levels < MAX_LEVELS) {
                LevelConfig *lc;
                cur_lvl = out_cfg->num_levels++;
                lc = &out_cfg->levels[cur_lvl];
                memset(lc, 0, sizeof(*lc));
                sprintf(lc->name, "FLOOR %02d", (cur_lvl + 1) & 63);
                strcpy(lc->theme, "Wolfmoon Keep");
                lc->wall_tex = 94;
                lc->floor_tex = 56;
                lc->ceil_tex = 63;
                lc->corr_wall_tex = 1;
                lc->corr_floor_tex = 56;
                lc->corr_ceil_tex = 63;
                lc->target_room_area = 1420;
                lc->enemy_density = 40;
                lc->loot_density = 35;
                lc->seed = out_cfg->global_seed + (u32)(cur_lvl * 1013 + 7);
            }
            continue;
        }

        eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        {
            char *key = line;
            char *val = eq + 1;
            trim_cfg(key);
            trim_cfg(val);

            if (cur_lvl < 0) {
                if (strcmp(key, "global_seed") == 0) out_cfg->global_seed = (u32)strtoul(val, NULL, 0);
            } else {
                LevelConfig *lc = &out_cfg->levels[cur_lvl];
                if (strcmp(key, "name") == 0) { strncpy(lc->name, val, 15); lc->name[15] = '\0'; }
                else if (strcmp(key, "theme") == 0) { strncpy(lc->theme, val, 31); lc->theme[31] = '\0'; }
                else if (strcmp(key, "wall_tex") == 0) lc->wall_tex = (u16)atoi(val);
                else if (strcmp(key, "floor_tex") == 0) lc->floor_tex = (u16)atoi(val);
                else if (strcmp(key, "ceil_tex") == 0) lc->ceil_tex = (u16)atoi(val);
                else if (strcmp(key, "corridor_wall_tex") == 0) lc->corr_wall_tex = (u16)atoi(val);
                else if (strcmp(key, "corridor_floor_tex") == 0) lc->corr_floor_tex = (u16)atoi(val);
                else if (strcmp(key, "corridor_ceil_tex") == 0) lc->corr_ceil_tex = (u16)atoi(val);
                else if (strcmp(key, "vault_slate") == 0) lc->vault_slate = (u8)atoi(val);
                else if (strcmp(key, "prefab_start") == 0) { strncpy(lc->prefab_start, val, 127); lc->prefab_start[127] = '\0'; }
                else if (strcmp(key, "prefab_mid") == 0) { strncpy(lc->prefab_mid, val, 127); lc->prefab_mid[127] = '\0'; }
                else if (strcmp(key, "prefab_exit") == 0) { strncpy(lc->prefab_exit, val, 127); lc->prefab_exit[127] = '\0'; }
                else if (strcmp(key, "prefab_boss") == 0) { strncpy(lc->prefab_boss, val, 127); lc->prefab_boss[127] = '\0'; }
                else if (strcmp(key, "prefab_extra") == 0) {
                    char buf[256];
                    char *tok;
                    strncpy(buf, val, sizeof(buf) - 1);
                    buf[sizeof(buf) - 1] = '\0';
                    tok = strtok(buf, ",");
                    while (tok && lc->num_extra_prefabs < MAX_EXTRA_PREFABS) {
                        trim_cfg(tok);
                        if (tok[0]) {
                            strncpy(lc->prefab_extra[lc->num_extra_prefabs], tok, 127);
                            lc->prefab_extra[lc->num_extra_prefabs][127] = '\0';
                            lc->num_extra_prefabs++;
                        }
                        tok = strtok(NULL, ",");
                    }
                }
                else if (strcmp(key, "target_room_area") == 0) lc->target_room_area = atoi(val);
                else if (strcmp(key, "enemy_density") == 0) lc->enemy_density = atoi(val);
                else if (strcmp(key, "loot_density") == 0) lc->loot_density = atoi(val);
                else if (strcmp(key, "seed") == 0) {
                    lc->seed = (u32)strtoul(val, NULL, 0);
                    lc->has_custom_seed = 1;
                }
            }
        }
    }
    fclose(fp);
    return (out_cfg->num_levels > 0) ? 1 : 0;
}
