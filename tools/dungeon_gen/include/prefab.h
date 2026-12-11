#ifndef PREFAB_H
#define PREFAB_H

#include "map_ir.h"

#define MAX_PREFAB_SOCKETS 32

typedef enum {
    DIR_N = 0,
    DIR_E = 1,
    DIR_S = 2,
    DIR_W = 3
} SocketDir;

typedef struct {
    s16 lx, ly;
    u8  dir;
    u8  required;
    u16 door_p0;
    u8  used;
} PrefabSocket;

typedef struct {
    char name[32];
    u8   role;
    s16  w, h;
    u8   mask[MAP_CELLS];
    u16  p0[MAP_CELLS];
    u16  p1[MAP_CELLS];
    u16  p2[MAP_CELLS];
    u16  wtex[MAP_CELLS];
    u16  ftex[MAP_CELLS];
    u16  ctex[MAP_CELLS];
    PrefabSocket sockets[MAX_PREFAB_SOCKETS];
    int  num_sockets;
    ExtLightRec lights[MAX_PREFAB_EXT];
    int  num_lights;
    ExtSpriteRec sprites[MAX_PREFAB_EXT];
    int  num_sprites;
    int  mask_cells;
    int  open_cells;
} PrefabDef;

int prefab_load_w3p(const char *path, PrefabDef *out);
void prefab_reset_socket_usage(PrefabDef *pf);

#endif
