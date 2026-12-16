#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "map_ir.h"
#include "prefab.h"
#include "generator.h"
#include "wolf_export.h"

#define MAX_CACHED_PREFABS 32

typedef struct {
    char path[128];
    PrefabDef def;
    int valid;
} PrefabCacheEntry;

static const PrefabDef *load_cached_prefab(PrefabCacheEntry *cache, int *cnt, const char *base_dir, const char *rel) {
    char full[256];
    int i;
    if (!rel || !rel[0]) return NULL;
    for (i = 0; i < *cnt; i++) {
        if (strcmp(cache[i].path, rel) == 0) return cache[i].valid ? &cache[i].def : NULL;
    }
    if (*cnt >= MAX_CACHED_PREFABS) return NULL;
    {
        PrefabCacheEntry *e = &cache[(*cnt)++];
        strncpy(e->path, rel, sizeof(e->path) - 1);
        e->path[sizeof(e->path) - 1] = '\0';
        if (strlen(rel) > 120) return NULL;
        if (base_dir && base_dir[0] && rel[0] != '/') {
            if (strlen(base_dir) > 120) return NULL;
            sprintf(full, "%.120s/%.120s", base_dir, rel);
        } else {
            sprintf(full, "%.240s", rel);
        }
        e->valid = prefab_load_w3p(full, &e->def);
        if (!e->valid) {
            fprintf(stderr, "Warning: could not load prefab '%s'\n", full);
            return NULL;
        }
        return &e->def;
    }
}

int main(int argc, char **argv) {
    const char *cfg_path = "data/dungeon_block.cfg";
    const char *prefab_dir = "..";
    const char *out_dir = "out_test";
    int print_ascii_flag = 0;
    int override_seed = 0;
    int random_seed = 0;
    u32 cli_seed = 0;
    int i;

    static DungeonBlockConfig cfg;
    static DungeonLevelIR levels[MAX_LEVELS];
    static PrefabCacheEntry pcache[MAX_CACHED_PREFABS];
    int pcache_n = 0;

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--cfg") == 0 && i + 1 < argc) cfg_path = argv[++i];
        else if (strcmp(argv[i], "--prefab-dir") == 0 && i + 1 < argc) prefab_dir = argv[++i];
        else if (strcmp(argv[i], "--out") == 0 && i + 1 < argc) out_dir = argv[++i];
        else if (strcmp(argv[i], "--seed") == 0 && i + 1 < argc) {
            cli_seed = (u32)strtoul(argv[++i], NULL, 0);
            override_seed = 1;
        }
        else if (strcmp(argv[i], "--random") == 0) {
            random_seed = 1;
        }
        else if (strcmp(argv[i], "--ascii") == 0) print_ascii_flag = 1;
        else if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
            printf("Usage: %s [--cfg path] [--prefab-dir dir] [--out dir] [--seed N | --random] [--ascii]\n", argv[0]);
            return 0;
        }
    }

    if (!generator_load_config(cfg_path, &cfg)) {
        fprintf(stderr, "Error: failed to load config '%s'\n", cfg_path);
        return 1;
    }

    if (random_seed && !override_seed) {
        u32 t = (u32)time(NULL);
        cli_seed = t ^ (t << 13) ^ 0x9E3779B9u;
        if (cli_seed == 0) cli_seed = 1u;
        override_seed = 1;
    }
    if (override_seed) {
        cfg.global_seed = cli_seed;
        for (i = 0; i < cfg.num_levels; i++) {
            if (!cfg.levels[i].has_custom_seed) {
                cfg.levels[i].seed = cli_seed + (u32)(i * 1013 + 7);
            }
        }
    }

    printf("Wolfmoon3D Procedural Dungeon Generator (cfg=%s, global_seed=0x%08X, levels=%d)\n",
           cfg_path, cfg.global_seed, cfg.num_levels);

    for (i = 0; i < cfg.num_levels; i++) {
        LevelPrefabs lp;
        char vmsg[256];
        int ex_i;
        memset(&lp, 0, sizeof(lp));
        lp.prefab_start = load_cached_prefab(pcache, &pcache_n, prefab_dir, cfg.levels[i].prefab_start);
        lp.prefab_mid   = load_cached_prefab(pcache, &pcache_n, prefab_dir, cfg.levels[i].prefab_mid);
        lp.prefab_exit  = load_cached_prefab(pcache, &pcache_n, prefab_dir, cfg.levels[i].prefab_exit);
        lp.prefab_boss  = load_cached_prefab(pcache, &pcache_n, prefab_dir, cfg.levels[i].prefab_boss);
        for (ex_i = 0; ex_i < cfg.levels[i].num_extra_prefabs && ex_i < MAX_EXTRA_PREFABS; ex_i++) {
            const PrefabDef *ep = load_cached_prefab(pcache, &pcache_n, prefab_dir, cfg.levels[i].prefab_extra[ex_i]);
            if (ep) lp.prefab_extra[lp.num_extra_prefabs++] = ep;
        }

        if (!generator_build_level(&cfg.levels[i], &lp, &levels[i])) {
            fprintf(stderr, "Error: level %d (%s) failed generation constraints after retries.\n",
                    i, cfg.levels[i].name);
            return 2;
        }
        if (!wolf_validate_level(&levels[i], vmsg, sizeof(vmsg))) {
            fprintf(stderr, "Validation failed on level %d (%s): %s\n", i, levels[i].name, vmsg);
            if (print_ascii_flag) wolf_print_ascii(&levels[i]);
            return 3;
        }
        printf("  Level %d [%s] seed=0x%08X%s: %s (retries=%d)\n",
               i + 1, levels[i].name, cfg.levels[i].seed,
               cfg.levels[i].has_custom_seed ? " [pinned]" : "",
               vmsg, levels[i].retries);
        if (print_ascii_flag) {
            wolf_print_ascii(&levels[i]);
        }
    }

    if (!wolf_export_block(out_dir, levels, cfg.num_levels)) {
        fprintf(stderr, "Error: failed exporting WL6/WMTEX files to '%s'\n", out_dir);
        return 4;
    }

    printf("Exported %d levels to %s/{MAPHEAD.WL6, GAMEMAPS.WL6, WMTEX.WL6}\n", cfg.num_levels, out_dir);
    return 0;
}
