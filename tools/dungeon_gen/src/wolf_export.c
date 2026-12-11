#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "wolf_export.h"

#define RLEW_TAG 0xABCDu
#define NEARTAG  0xA7u
#define FARTAG   0xA8u

static void write_u16_le(FILE *fp, u16 v) {
    u8 b[2];
    b[0] = (u8)(v & 0xFFu);
    b[1] = (u8)((v >> 8) & 0xFFu);
    fwrite(b, 1, 2, fp);
}

static void write_s32_le(FILE *fp, s32 v) {
    u8 b[4];
    u32 uv = (u32)v;
    b[0] = (u8)(uv & 0xFFu);
    b[1] = (u8)((uv >> 8) & 0xFFu);
    b[2] = (u8)((uv >> 16) & 0xFFu);
    b[3] = (u8)((uv >> 24) & 0xFFu);
    fwrite(b, 1, 4, fp);
}

/* RLEW + Carmack-escaped stream matching ID_CA.CPP and gen_nethack_map.py */
static int compress_plane(const u16 *words, int nwords, u8 *out_buf, int max_out) {
    static u16 rlew[MAP_CELLS * 3 + 4];
    int rlen = 0;
    int i = 0;
    int pos = 2; /* reserve 2 bytes for expanded_bytes */
    u16 exp_bytes;

    rlew[rlen++] = (u16)(nwords * 2);
    while (i < nwords) {
        u16 val = words[i];
        int cnt = 1;
        while (i + cnt < nwords && words[i + cnt] == val && cnt < 0xFFFF) {
            cnt++;
        }
        if (cnt > 3 || val == RLEW_TAG) {
            rlew[rlen++] = RLEW_TAG;
            rlew[rlen++] = (u16)cnt;
            rlew[rlen++] = val;
        } else {
            int k;
            for (k = 0; k < cnt; k++) rlew[rlen++] = val;
        }
        i += cnt;
    }

    exp_bytes = (u16)(rlen * 2);
    out_buf[0] = (u8)(exp_bytes & 0xFFu);
    out_buf[1] = (u8)((exp_bytes >> 8) & 0xFFu);

    for (i = 0; i < rlen; i++) {
        u16 w = rlew[i];
        u8 hi = (u8)((w >> 8) & 0xFFu);
        u8 lo = (u8)(w & 0xFFu);
        if (hi == NEARTAG || hi == FARTAG) {
            if (pos + 3 > max_out) return -1;
            out_buf[pos++] = 0x00u;
            out_buf[pos++] = hi;
            out_buf[pos++] = lo;
        } else {
            if (pos + 2 > max_out) return -1;
            out_buf[pos++] = lo;
            out_buf[pos++] = hi;
        }
    }
    return pos;
}

static int is_open_val(const MapCellIR *c) {
    if (c->cell_type == CELL_ROOM_FLOOR || c->cell_type == CELL_CORRIDOR || c->cell_type == CELL_ARCHWAY) return 1;
    if (c->cell_type == CELL_PREFAB && (c->p0 & 0xFFu) >= AREATILE) return 1;
    return 0;
}

int wolf_validate_level(const DungeonLevelIR *lvl, char *err_buf, int err_buf_sz) {
    int x, y;
    int bad_2x2 = 0;
    int open_walk = 0;
    int corr_cnt = 0;
    int same_area_doors = 0;
    int close_wall_doors = 0;
    int bad_door_jambs = 0;
    int pillars = 0;

    for (y = 1; y < MAPSIZE - 2; y++) {
        for (x = 1; x < MAPSIZE - 2; x++) {
            const MapCellIR *c00 = &lvl->cells[y][x];
            const MapCellIR *c10 = &lvl->cells[y][x + 1];
            const MapCellIR *c01 = &lvl->cells[y + 1][x];
            const MapCellIR *c11 = &lvl->cells[y + 1][x + 1];
            if (c00->cell_type == CELL_CORRIDOR &&
                c10->cell_type == CELL_CORRIDOR &&
                c01->cell_type == CELL_CORRIDOR &&
                c11->cell_type == CELL_CORRIDOR) {
                bad_2x2++;
            }
        }
    }

    for (y = 1; y < MAPSIZE - 1; y++) {
        for (x = 1; x < MAPSIZE - 1; x++) {
            const MapCellIR *c = &lvl->cells[y][x];
            if (c->cell_type == CELL_WALL &&
                is_open_val(&lvl->cells[y][x - 1]) && is_open_val(&lvl->cells[y][x + 1]) &&
                is_open_val(&lvl->cells[y - 1][x]) && is_open_val(&lvl->cells[y + 1][x])) {
                pillars++;
            }
            if (c->cell_type == CELL_DOOR && !c->lock_mask) {
                u16 a1 = 0, a2 = 0;
                int d;
                int is_vert = ((c->p0 & 1) == 0);
                if (is_vert) {
                    if (lvl->cells[y - 1][x].cell_type != CELL_WALL || lvl->cells[y + 1][x].cell_type != CELL_WALL ||
                        !is_open_val(&lvl->cells[y][x - 1]) || !is_open_val(&lvl->cells[y][x + 1])) {
                        bad_door_jambs++;
                    }
                } else {
                    if (lvl->cells[y][x - 1].cell_type != CELL_WALL || lvl->cells[y][x + 1].cell_type != CELL_WALL ||
                        !is_open_val(&lvl->cells[y - 1][x]) || !is_open_val(&lvl->cells[y + 1][x])) {
                        bad_door_jambs++;
                    }
                }
                if (is_open_val(&lvl->cells[y][x - 1]) && is_open_val(&lvl->cells[y][x + 1])) {
                    a1 = lvl->cells[y][x - 1].p0;
                    a2 = lvl->cells[y][x + 1].p0;
                } else if (is_open_val(&lvl->cells[y - 1][x]) && is_open_val(&lvl->cells[y + 1][x])) {
                    a1 = lvl->cells[y - 1][x].p0;
                    a2 = lvl->cells[y + 1][x].p0;
                }
                if (a1 >= AREATILE && a2 >= AREATILE) {
                    if (a1 == a2) same_area_doors++;
                }
                for (d = 1; d <= 3 && x - d >= 1; d++) {
                    u8 ct = lvl->cells[y][x - d].cell_type;
                    if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
                    if (ct == CELL_DOOR || ct == CELL_ELEVATOR) { close_wall_doors++; break; }
                }
                for (d = 1; d <= 3 && y - d >= 1; d++) {
                    u8 ct = lvl->cells[y - d][x].cell_type;
                    if (ct != CELL_WALL && ct != CELL_DOOR && ct != CELL_ELEVATOR) break;
                    if (ct == CELL_DOOR || ct == CELL_ELEVATOR) { close_wall_doors++; break; }
                }
            }
        }
    }

    for (y = 0; y < MAPSIZE; y++) {
        for (x = 0; x < MAPSIZE; x++) {
            const MapCellIR *c = &lvl->cells[y][x];
            if (c->cell_type == CELL_CORRIDOR) corr_cnt++;
            if (is_open_val(c)) {
                open_walk++;
            }
        }
    }

    if (bad_2x2 > 0) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Found %d 2x2 corridor blocks", bad_2x2);
        return 0;
    }
    if (same_area_doors > 0) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Found %d same-area door(s)", same_area_doors);
        return 0;
    }
    if (close_wall_doors > 0) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Found %d close same-wall door(s)", close_wall_doors);
        return 0;
    }
    if (bad_door_jambs > 0) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Found %d door(s) without solid wall jambs", bad_door_jambs);
        return 0;
    }
    if (lvl->num_areas > NUMAREAS) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Area count %d > %d", lvl->num_areas, NUMAREAS);
        return 0;
    }
    if (lvl->num_doors > MAXDOORS) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Door count %d > %d", lvl->num_doors, MAXDOORS);
        return 0;
    }
    if (open_walk > 0 && corr_cnt * 4 < open_walk) {
        if (err_buf && err_buf_sz > 64) sprintf(err_buf, "Corridor ratio %d/%d < 25%%", corr_cnt, open_walk);
        return 0;
    }
    if (err_buf && err_buf_sz > 110) {
        sprintf(err_buf, "OK (rooms=%d, corr=%d/%d=%.1f%%, areas=%d, doors=%d, pillars=%d)",
                lvl->num_rooms, corr_cnt, open_walk,
                open_walk ? (100.0 * corr_cnt / (double)open_walk) : 0.0,
                lvl->num_areas, lvl->num_doors, pillars);
    }
    return 1;
}

void wolf_print_ascii(const DungeonLevelIR *lvl) {
    int x, y;
    printf("=== %s (rooms=%d, corr=%d, areas=%d, doors=%d, seed=0x%08X) ===\n",
           lvl->name, lvl->num_rooms, lvl->corridor_tiles, lvl->num_areas, lvl->num_doors, lvl->seed_used);
    for (y = 0; y < MAPSIZE; y++) {
        for (x = 0; x < MAPSIZE; x++) {
            const MapCellIR *c = &lvl->cells[y][x];
            u16 oid = (u16)(c->p1 & 0x01FFu);
            char ch = '#';
            if (x == lvl->spawn_x && y == lvl->spawn_y) ch = '@';
            else if (c->cell_type == CELL_ELEVATOR) ch = 'E';
            else if (c->cell_type == CELL_DOOR) ch = '+';
            else if (c->cell_type == CELL_ARCHWAY) ch = '^';
            else if (c->cell_type == CELL_CORRIDOR) ch = ':';
            else if (c->cell_type == CELL_ROOM_FLOOR) {
                if (oid == OID_KEY_GOLD || oid == OID_KEY_SILVER) ch = 'K';
                else if (oid >= OID_GUARD_EASY) ch = 'M';
                else ch = '.';
            } else if (c->cell_type == CELL_PREFAB) {
                u16 bp = c->p0 & 0xFFu;
                if (bp < AREATILE) ch = '%';
                else if ((c->p1 & TAG_HEIGHT_BIT) && (oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) ch = '/';
                else if (oid == OID_KEY_GOLD || oid == OID_KEY_SILVER) ch = 'K';
                else ch = ',';
            }
            putchar(ch);
        }
        putchar('\n');
    }
}

int wolf_export_block(const char *out_dir, const DungeonLevelIR *levels, int num_levels) {
    char path[512];
    FILE *fmh, *fgm, *fwt;
    s32 offsets[100];
    static u8 cbuf0[32768], cbuf1[32768], cbuf2[32768];
    static u16 p0[MAP_CELLS], p1[MAP_CELLS], p2[MAP_CELLS];
    static u8 base_wtx[100 * MAP_CELLS];
    int m, x, y;

    if (num_levels <= 0 || num_levels > 100 || strlen(out_dir) > 460) return 0;

    for (m = 0; m < 100; m++) offsets[m] = -1;
    memset(base_wtx, 0, sizeof(base_wtx));

    sprintf(path, "%s/GAMEMAPS.WL6", out_dir);
    fgm = fopen(path, "wb");
    if (!fgm) return 0;
    fwrite("TED5v1.0", 1, 8, fgm);

    for (m = 0; m < num_levels; m++) {
        const DungeonLevelIR *lvl = &levels[m];
        int l0, l1, l2;
        s32 hdr_off, op0, op1, op2;
        char name16[16];

        for (y = 0; y < MAPSIZE; y++) {
            for (x = 0; x < MAPSIZE; x++) {
                int idx = y * MAPSIZE + x;
                p0[idx] = lvl->cells[y][x].p0;
                p1[idx] = lvl->cells[y][x].p1;
                p2[idx] = lvl->cells[y][x].p2;
                base_wtx[m * MAP_CELLS + idx] = (lvl->cells[y][x].wall_tex <= 255) ? (u8)lvl->cells[y][x].wall_tex : 0;
            }
        }

        l0 = compress_plane(p0, MAP_CELLS, cbuf0, sizeof(cbuf0));
        l1 = compress_plane(p1, MAP_CELLS, cbuf1, sizeof(cbuf1));
        l2 = compress_plane(p2, MAP_CELLS, cbuf2, sizeof(cbuf2));
        if (l0 < 0 || l1 < 0 || l2 < 0) {
            fclose(fgm);
            return 0;
        }

        hdr_off = (s32)ftell(fgm);
        offsets[m] = hdr_off;
        op0 = hdr_off + 38;
        op1 = op0 + l0;
        op2 = op1 + l1;

        write_s32_le(fgm, op0);
        write_s32_le(fgm, op1);
        write_s32_le(fgm, op2);
        write_u16_le(fgm, (u16)l0);
        write_u16_le(fgm, (u16)l1);
        write_u16_le(fgm, (u16)l2);
        write_u16_le(fgm, MAPSIZE);
        write_u16_le(fgm, MAPSIZE);
        memset(name16, 0, sizeof(name16));
        strncpy(name16, lvl->name, 15);
        fwrite(name16, 1, 16, fgm);

        fwrite(cbuf0, 1, (size_t)l0, fgm);
        fwrite(cbuf1, 1, (size_t)l1, fgm);
        fwrite(cbuf2, 1, (size_t)l2, fgm);
    }
    fclose(fgm);

    sprintf(path, "%s/MAPHEAD.WL6", out_dir);
    fmh = fopen(path, "wb");
    if (!fmh) return 0;
    write_u16_le(fmh, RLEW_TAG);
    for (m = 0; m < 100; m++) write_s32_le(fmh, offsets[m]);
    fclose(fmh);

    /* Write WMTEX.WL6 with WMTX + WMX2 v5 */
    sprintf(path, "%s/WMTEX.WL6", out_dir);
    fwt = fopen(path, "wb");
    if (!fwt) return 0;
    fwrite("WMTX", 1, 4, fwt);
    write_u16_le(fwt, 100);
    fwrite(base_wtx, 1, sizeof(base_wtx), fwt);

    fwrite("WMX2", 1, 4, fwt);
    write_u16_le(fwt, 5); /* ver = 5 */
    write_u16_le(fwt, (u16)num_levels);

    for (m = 0; m < num_levels; m++) {
        const DungeonLevelIR *lvl = &levels[m];
        u16 tex_cnt = 0, vs_cnt = 0;
        int i;

        for (y = 0; y < MAPSIZE; y++) {
            for (x = 0; x < MAPSIZE; x++) {
                const MapCellIR *c = &lvl->cells[y][x];
                if (c->wall_tex > 0 || c->floor_tex > 0 || c->ceil_tex > 0) tex_cnt++;
                if (c->vault_slate) vs_cnt++;
            }
        }

        write_u16_le(fwt, (u16)m);
        write_u16_le(fwt, (u16)lvl->num_lights);
        for (i = 0; i < lvl->num_lights; i++) {
            const ExtLightRec *lt = &lvl->lights[i];
            u8 rec[6];
            rec[0] = lt->x; rec[1] = lt->y; rec[2] = lt->subx; rec[3] = lt->suby; rec[4] = lt->anchor; rec[5] = lt->hcode;
            fwrite(rec, 1, 6, fwt);
        }

        write_u16_le(fwt, (u16)lvl->num_sprites);
        for (i = 0; i < lvl->num_sprites; i++) {
            const ExtSpriteRec *sp = &lvl->sprites[i];
            u8 rec[4];
            rec[0] = sp->tx; rec[1] = sp->ty; rec[2] = sp->subx; rec[3] = sp->suby;
            fwrite(rec, 1, 4, fwt);
            write_u16_le(fwt, sp->oid);
            fputc(sp->z_mode, fwt);
            fputc(sp->rot_lock, fwt);
        }

        write_u16_le(fwt, tex_cnt);
        for (y = 0; y < MAPSIZE; y++) {
            for (x = 0; x < MAPSIZE; x++) {
                const MapCellIR *c = &lvl->cells[y][x];
                if (c->wall_tex > 0 || c->floor_tex > 0 || c->ceil_tex > 0) {
                    fputc(x, fwt);
                    fputc(y, fwt);
                    write_u16_le(fwt, c->wall_tex);
                    write_u16_le(fwt, c->floor_tex);
                    write_u16_le(fwt, c->ceil_tex);
                }
            }
        }

        write_u16_le(fwt, vs_cnt);
        for (y = 0; y < MAPSIZE; y++) {
            for (x = 0; x < MAPSIZE; x++) {
                if (lvl->cells[y][x].vault_slate) {
                    fputc(x, fwt);
                    fputc(y, fwt);
                    fputc(1, fwt);
                }
            }
        }

        write_u16_le(fwt, 0); /* doorTeleports = 0 */
    }
    fclose(fwt);
    return 1;
}
