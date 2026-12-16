#ifndef MAP_IR_H
#define MAP_IR_H

#define MAPSIZE          64
#define MAP_CELLS        (MAPSIZE * MAPSIZE)
#define AREATILE         107
#define NUMAREAS         37
#define MAX_AREAS_USABLE 36
#define MAXDOORS         64

#define MAX_ROOMS        64
#define MAX_EDGES        192
#define MAX_PREFAB_EXT   128
#define MAX_LEVELS       20
#define MAX_EXTRA_PREFABS 8

/* Wolf3D / Wolfmoon3D Plane 0 constants */
#define DOOR_VERT        90
#define DOOR_HORIZ       91
#define DOOR_GOLD_V      92
#define DOOR_GOLD_H      93
#define DOOR_SILV_V      94
#define DOOR_SILV_H      95
#define DOOR_ELEV_V      100
#define DOOR_ELEV_H      101

/* Wolfmoon3D Plane 1 entity & special geometry OIDs */
#define OID_PLAYER_N     19
#define OID_PLAYER_E     20
#define OID_PLAYER_S     21
#define OID_PLAYER_W     22
#define OID_BARREL       24
#define OID_TABLE_CHAIRS 25
#define OID_LAMP_FLOOR   26
#define OID_CHANDELIER   27
#define OID_RED_COLUMN   30
#define OID_CEIL_LIGHT   37
#define OID_ARMOR        39
#define OID_KEY_GOLD     43
#define OID_KEY_SILVER   44
#define OID_FOOD         47
#define OID_MEDKIT       48
#define OID_AMMO         49
#define OID_MG           50
#define OID_TREASURE_1   52
#define OID_TREASURE_2   53
#define OID_TREASURE_3   54
#define OID_TREASURE_4   55
#define OID_GUARD_EASY   108
#define OID_GUARD_MED    144
#define OID_GUARD_HARD   180
#define OID_OFFICER_EASY 116
#define OID_OFFICER_MED  152
#define OID_SS_EASY      126
#define OID_SS_MED       162
#define OID_DOG_EASY     134
#define OID_MUTANT_EASY  216

#define OID_DOOR_CLASSIC 401
#define OID_DOOR_TOP     402
#define OID_DOOR_SPLIT   403
#define OID_DOOR_SWING_0 405
#define OID_DOOR_SWING_1 406

#define OID_SKEL_FLAT    32
#define OID_SKEL_RELAX   42
#define OID_DEBRIS_1     64
#define OID_DEBRIS_2     65
#define OID_DEBRIS_3     66
#define OID_POTS         67

#define WALL_WOOD        12

#define OID_GROIN_VAULT  262
#define OID_ARCHWAY      371
#define OID_PILLAR       373
#define OID_DIAG45_NW    389
#define OID_DIAG45_NE    390
#define OID_DIAG45_SW    391
#define OID_DIAG45_SE    392

#define TAG_HEIGHT_BIT   0x8000u

typedef unsigned char  u8;
typedef signed char    s8;
typedef unsigned short u16;
typedef signed short   s16;
typedef unsigned int   u32;
typedef signed int     s32;

typedef enum {
    CELL_WALL = 0,
    CELL_ROOM_FLOOR = 1,
    CELL_CORRIDOR = 2,
    CELL_DOOR = 3,
    CELL_PREFAB = 4,
    CELL_ELEVATOR = 5,
    CELL_ARCHWAY = 6
} CellKind;

typedef enum {
    ROLE_GENERIC = 0,
    ROLE_START   = 1,
    ROLE_KEY     = 2,
    ROLE_EXIT    = 3,
    ROLE_BOSS    = 4
} RoomRole;

typedef struct {
    u8  cell_type;
    s16 room_id;
    u16 p0;
    u16 p1;
    u16 p2;
    u16 wall_tex;
    u16 floor_tex;
    u16 ceil_tex;
    u8  vault_slate;
    u8  lock_mask;  /* 1 = protected cell belonging to a placed prefab MASK == 1 */
    u8  area_id;    /* 0..36 relative to AREATILE (107..143) */
} MapCellIR;

typedef struct {
    s16 id;
    u8  role;
    u8  is_prefab;
    u8  is_huge;
    u8  degree;
    u8  part_count;
    s16 x0, y0, w, h;
    s16 cx, cy;
    u16 floor_tiles;
} RoomNode;

typedef struct {
    s16 u, v;
    u8  is_loop;
    u8  connected;
} GraphEdge;

typedef struct {
    u8 x, y;
    u8 subx, suby;
    u8 anchor;
    u8 hcode;
} ExtLightRec;

typedef struct {
    u8  tx, ty;
    u8  subx, suby;
    u16 oid;
    u8  z_mode;
    u8  rot_lock;
} ExtSpriteRec;

typedef struct {
    char name[16];
    MapCellIR cells[MAPSIZE][MAPSIZE];
    RoomNode rooms[MAX_ROOMS];
    int num_rooms;
    GraphEdge edges[MAX_EDGES];
    int num_edges;
    ExtLightRec lights[MAX_PREFAB_EXT];
    int num_lights;
    ExtSpriteRec sprites[MAX_PREFAB_EXT];
    int num_sprites;

    int room_floor_tiles;
    int corridor_tiles;
    int num_areas;
    int num_doors;
    int num_huge_rooms;
    int spawn_x, spawn_y;
    u32 seed_used;
    int retries;
} DungeonLevelIR;

typedef struct {
    char name[16];
    char theme[32];
    u16 wall_tex;
    u16 floor_tex;
    u16 ceil_tex;
    u16 corr_wall_tex;
    u16 corr_floor_tex;
    u16 corr_ceil_tex;
    u8  vault_slate;
    char prefab_start[128];
    char prefab_mid[128];
    char prefab_exit[128];
    char prefab_boss[128];
    char prefab_extra[MAX_EXTRA_PREFABS][128];
    int  num_extra_prefabs;
    int target_room_area;
    int enemy_density;   /* 0..100 */
    int loot_density;    /* 0..100 */
    u32 seed;
    u8  has_custom_seed;
} LevelConfig;

typedef struct {
    u32 global_seed;
    int num_levels;
    LevelConfig levels[MAX_LEVELS];
} DungeonBlockConfig;

u16 ir_make_height_tag(u8 fcode, u8 ccode, u16 oid);
u16 ir_make_p2(u16 fl, u16 cl, u8 hcode);
int ir_is_door_p0(u16 p0);

#endif
