CC = gcc
CFLAGS = -std=c89 -O2 -Wall -Wextra -Iinclude

SRCS = src/main.c src/prefab.c src/pathfinder.c src/generator.c src/wolf_export.c
OBJS = $(SRCS:.c=.o)
TARGET = w3d_gen

all: $(TARGET)

$(TARGET): $(OBJS)
	$(CC) $(CFLAGS) -o $(TARGET) $(OBJS)

%.o: %.c
	$(CC) $(CFLAGS) -c $< -o $@

# Optional Open Watcom V2 32-bit DOS target (when wcl386 is on PATH)
dos:
	wcl386 -bt=dos -l=dos4g -w4 -ox -Iinclude -fe=w3d_gen.exe src/main.c src/prefab.c src/pathfinder.c src/generator.c src/wolf_export.c

test: $(TARGET)
	mkdir -p out_test
	./$(TARGET) --cfg data/dungeon_block.cfg --prefab-dir .. --out out_test --ascii

clean:
	rm -f $(OBJS) $(TARGET) w3d_gen.exe *.obj *.err
