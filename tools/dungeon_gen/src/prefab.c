#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include "prefab.h"

static void trim_line(char *s) {
    size_t len;
    char *p;
    if (!s) return;
    len = strlen(s);
    while (len > 0 && (s[len - 1] == '\n' || s[len - 1] == '\r' || isspace((unsigned char)s[len - 1]))) {
        s[--len] = '\0';
    }
    p = s;
    while (*p && isspace((unsigned char)*p)) p++;
    if (p != s) memmove(s, p, strlen(p) + 1);
}

static u8 parse_role(const char *r) {
    if (strcmp(r, "START") == 0) return ROLE_START;
    if (strcmp(r, "KEY") == 0) return ROLE_KEY;
    if (strcmp(r, "EXIT") == 0) return ROLE_EXIT;
    if (strcmp(r, "BOSS") == 0) return ROLE_BOSS;
    return ROLE_GENERIC;
}

static u8 parse_dir(const char *d) {
    if (d[0] == 'E' || d[0] == 'e') return DIR_E;
    if (d[0] == 'S' || d[0] == 's') return DIR_S;
    if (d[0] == 'W' || d[0] == 'w') return DIR_W;
    return DIR_N;
}

static void auto_detect_sockets_from_mask(PrefabDef *pf) {
    static const int dx[4] = { 0, 1, 0, -1 };
    static const int dy[4] = { -1, 0, 1, 0 };
    static const u16 def_door[4] = { DOOR_HORIZ, DOOR_VERT, DOOR_HORIZ, DOOR_VERT };
    int x, y, d, nx, ny;
    u16 p0;

    if (pf->num_sockets > 0) return;
    for (y = 0; y < pf->h; y++) {
        for (x = 0; x < pf->w; x++) {
            if (!pf->mask[y * pf->w + x]) continue;
            p0 = pf->p0[y * pf->w + x];
            if (!ir_is_door_p0(p0)) continue;
            for (d = 0; d < 4; d++) {
                nx = x + dx[d];
                ny = y + dy[d];
                if (nx < 0 || nx >= pf->w || ny < 0 || ny >= pf->h || !pf->mask[ny * pf->w + nx]) {
                    if (pf->num_sockets < MAX_PREFAB_SOCKETS) {
                        PrefabSocket *sk = &pf->sockets[pf->num_sockets++];
                        sk->lx = (s16)x;
                        sk->ly = (s16)y;
                        sk->dir = (u8)d;
                        sk->required = 1;
                        sk->door_p0 = p0 ? p0 : def_door[d];
                        sk->used = 0;
                    }
                }
            }
        }
    }
}

void prefab_reset_socket_usage(PrefabDef *pf) {
    int i;
    if (!pf) return;
    for (i = 0; i < pf->num_sockets; i++) pf->sockets[i].used = 0;
}

int prefab_load_w3p(const char *path, PrefabDef *out) {
    FILE *fp;
    char line[2048];
    char sec[32];
    int in_sec = 0;
    int row_idx = 0;
    int version = 1;
    int has_mask = 0;
    int i, x, y;

    if (!path || !out) return 0;
    memset(out, 0, sizeof(*out));
    fp = fopen(path, "r");
    if (!fp) return 0;

    sec[0] = '\0';
    while (fgets(line, sizeof(line), fp) != NULL) {
        trim_line(line);
        if (line[0] == '\0' || line[0] == '#') continue;

        if (in_sec) {
            char end_tag[40];
            sprintf(end_tag, "END_%s", sec);
            if (strcmp(line, end_tag) == 0) {
                in_sec = 0;
                continue;
            }
            if (strcmp(sec, "MASK") == 0 && row_idx < out->h) {
                char *tok = strtok(line, " \t");
                x = 0;
                while (tok && x < out->w) {
                    out->mask[row_idx * out->w + x] = (u8)(atoi(tok) ? 1 : 0);
                    x++;
                    tok = strtok(NULL, " \t");
                }
                row_idx++;
            } else if ((strcmp(sec, "PLANE0") == 0 || strcmp(sec, "PLANE1") == 0 || strcmp(sec, "PLANE2") == 0) && row_idx < out->h) {
                u16 *dst = (sec[5] == '0') ? out->p0 : ((sec[5] == '1') ? out->p1 : out->p2);
                char *tok = strtok(line, " \t");
                x = 0;
                while (tok && x < out->w) {
                    dst[row_idx * out->w + x] = (u16)strtoul(tok, NULL, 0);
                    x++;
                    tok = strtok(NULL, " \t");
                }
                row_idx++;
            } else if (strcmp(sec, "WMTEX") == 0) {
                int lx, ly, wId, fId, cId;
                if (sscanf(line, "%d %d %d %d %d", &lx, &ly, &wId, &fId, &cId) == 5) {
                    if (lx >= 0 && lx < out->w && ly >= 0 && ly < out->h) {
                        int idx = ly * out->w + lx;
                        out->wtex[idx] = (u16)wId;
                        out->ftex[idx] = (u16)fId;
                        out->ctex[idx] = (u16)cId;
                    }
                }
            } else if (strcmp(sec, "EXT_LIGHTS") == 0) {
                int lx, ly, sx, sy, anc, hc;
                if (sscanf(line, "%d %d %d %d %d %d", &lx, &ly, &sx, &sy, &anc, &hc) == 6) {
                    if (out->num_lights < MAX_PREFAB_EXT) {
                        ExtLightRec *lt = &out->lights[out->num_lights++];
                        lt->x = (u8)lx; lt->y = (u8)ly;
                        lt->subx = (u8)sx; lt->suby = (u8)sy;
                        lt->anchor = (u8)anc; lt->hcode = (u8)hc;
                    }
                }
            } else if (strcmp(sec, "EXT_SPRITES") == 0) {
                int lx, ly, sx, sy, oid, zm, rl;
                if (sscanf(line, "%d %d %d %d %d %d %d", &lx, &ly, &sx, &sy, &oid, &zm, &rl) == 7) {
                    if (out->num_sprites < MAX_PREFAB_EXT) {
                        ExtSpriteRec *sp = &out->sprites[out->num_sprites++];
                        sp->tx = (u8)lx; sp->ty = (u8)ly;
                        sp->subx = (u8)sx; sp->suby = (u8)sy;
                        sp->oid = (u16)oid; sp->z_mode = (u8)zm; sp->rot_lock = (u8)rl;
                    }
                }
            }
            continue;
        }

        if (strncmp(line, "VERSION ", 8) == 0) {
            version = atoi(line + 8);
            (void)version;
        } else if (strncmp(line, "NAME ", 5) == 0) {
            strncpy(out->name, line + 5, sizeof(out->name) - 1);
            out->name[sizeof(out->name) - 1] = '\0';
        } else if (strncmp(line, "ROLE ", 5) == 0) {
            out->role = parse_role(line + 5);
        } else if (strncmp(line, "SIZE ", 5) == 0) {
            int pw = 0, ph = 0;
            if (sscanf(line + 5, "%d %d", &pw, &ph) == 2 && pw > 0 && ph > 0 && pw <= MAPSIZE && ph <= MAPSIZE) {
                out->w = (s16)pw;
                out->h = (s16)ph;
                for (i = 0; i < pw * ph; i++) out->mask[i] = 1;
            }
        } else if (strncmp(line, "SOCKET ", 7) == 0) {
            int lx, ly, req, dp0 = DOOR_VERT;
            char dch[8];
            if (sscanf(line + 7, "%d %d %7s %d %d", &lx, &ly, dch, &req, &dp0) >= 4) {
                if (out->num_sockets < MAX_PREFAB_SOCKETS) {
                    PrefabSocket *sk = &out->sockets[out->num_sockets++];
                    sk->lx = (s16)lx;
                    sk->ly = (s16)ly;
                    sk->dir = parse_dir(dch);
                    sk->required = (u8)(req ? 1 : 0);
                    sk->door_p0 = (u16)dp0;
                    sk->used = 0;
                }
            }
        } else if (strcmp(line, "MASK") == 0) {
            has_mask = 1;
            memset(out->mask, 0, sizeof(out->mask));
            strcpy(sec, "MASK");
            in_sec = 1;
            row_idx = 0;
        } else if (strcmp(line, "PLANE0") == 0 || strcmp(line, "PLANE1") == 0 || strcmp(line, "PLANE2") == 0) {
            strcpy(sec, line);
            in_sec = 1;
            row_idx = 0;
        } else if (strncmp(line, "WMTEX", 5) == 0 || strncmp(line, "EXT_LIGHTS", 10) == 0 || strncmp(line, "EXT_SPRITES", 11) == 0) {
            sscanf(line, "%31s", sec);
            in_sec = 1;
            row_idx = 0;
        }
    }
    fclose(fp);

    if (out->w <= 0 || out->h <= 0) return 0;
    if (!has_mask) {
        for (i = 0; i < out->w * out->h; i++) out->mask[i] = 1;
    }

    out->mask_cells = 0;
    out->open_cells = 0;
    for (y = 0; y < out->h; y++) {
        for (x = 0; x < out->w; x++) {
            int idx = y * out->w + x;
            u16 bp = out->p0[idx] & 0xFFu;
            u16 oid = (out->p1[idx] & TAG_HEIGHT_BIT) ? (out->p1[idx] & 0x01FFu) : 0;
            if (!out->mask[idx]) continue;
            out->mask_cells++;
            if (bp >= AREATILE && !(oid >= OID_DIAG45_NW && oid <= OID_DIAG45_SE)) {
                out->open_cells++;
            }
        }
    }
    auto_detect_sockets_from_mask(out);
    return 1;
}
