#ifndef WOLF_EXPORT_H
#define WOLF_EXPORT_H

#include "map_ir.h"

int wolf_export_block(const char *out_dir, const DungeonLevelIR *levels, int num_levels);
void wolf_print_ascii(const DungeonLevelIR *lvl);
int wolf_validate_level(const DungeonLevelIR *lvl, char *err_buf, int err_buf_sz);

#endif
