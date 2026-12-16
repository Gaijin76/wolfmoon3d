#ifndef GENERATOR_H
#define GENERATOR_H

#include "map_ir.h"
#include "prefab.h"

typedef struct {
    const PrefabDef *prefab_start;
    const PrefabDef *prefab_mid;
    const PrefabDef *prefab_exit;
    const PrefabDef *prefab_boss;
    const PrefabDef *prefab_extra[MAX_EXTRA_PREFABS];
    int num_extra_prefabs;
} LevelPrefabs;

int pathfinder_carve_corridor(DungeonLevelIR *lvl, int sx, int sy, int gx, int gy, int u_id, int v_id, int *out_len);

int generator_build_level(const LevelConfig *cfg, const LevelPrefabs *prefabs, DungeonLevelIR *out_lvl);

int generator_load_config(const char *path, DungeonBlockConfig *out_cfg);

#endif
