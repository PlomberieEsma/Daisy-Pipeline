#                           .=     ,        =.
#                   _  _   /'/    )\,/,/(_   \ \
#                    `//-.|  (  ,\\)\//\)\/_  ) |
#                    //___\   `\\\/\\/\/\\///'  /
#                 ,-"~`-._ `"--'_   `"'"`  _ \`'"~-,_
#                 \       `-.  '_`.      .'_` \ ,-"~`/
#                  `.__.-'`/  ( -\        /- )|-.__,'
#                    ||   |    \ O)  /^\ (O / |
#                    `\\  |         /   `\    /
#                      \\  \       /      `\ /
#                       `\\ `-.  /' .---.--.\
#                         `\\/`~(, '()      ('
#                          /(O) \\   _,.-.,_)
#                         //  \\ `\'`      /
#                        / |  ||   `""'"~"`
#                      /'  |__||
#                            `o
#      ___       _                    _          ___
#     / _ \___ _(_)__ __ __     ___  (_)__  ___ / (_)__  ___
#    / // / _ `/ (_-</ // /    / _ \/ / _ \/ -_) / / _ \/ -_)
#   /____/\_,_/_/___/\_, /    / .__/_/ .__/\__/_/_/_//_/\__/
#                   /___/    /_/    /_/
#
#   by Noa Escourbanies, Leeloo Trinh-Thieu and Thomas Rubio
#   art by Joan G. Stark (Spunk)

import argparse, os, sys

TILE_ENV = "DAISY_TILE"
TILES_X_ENV = "DAISY_TILES_X"
TILES_Y_ENV = "DAISY_TILES_Y"


def render_poster_tile() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hip", required=True, help="scene to open")
    parser.add_argument("--rop", required=True, help="path of the usdrender ROP")
    parser.add_argument("--frame", required=True, type=int, help="frame to render")
    parser.add_argument("--tile", required=True, type=int, help="tile index (Deadline task)")
    parser.add_argument("--tiles-x", required=True, type=int)
    parser.add_argument("--tiles-y", required=True, type=int)
    args = parser.parse_args()

    # set before loading the scene: the ROP expressions read them
    os.environ[TILE_ENV] = str(args.tile)
    os.environ[TILES_X_ENV] = str(args.tiles_x)
    os.environ[TILES_Y_ENV] = str(args.tiles_y)

    import hou  # type: ignore

    print(f"tile {args.tile + 1}/{args.tiles_x * args.tiles_y} of {args.rop}, frame {args.frame}")
    try:
        hou.hipFile.load(args.hip, suppress_save_prompt=True, ignore_load_warnings=True)
    except hou.LoadWarning as warning:
        print(f"load warning: {warning}")

    rop = hou.node(args.rop)
    if rop is None:
        print(f"ERROR: ROP not found: {args.rop}")
        return 1

    try:
        rop.render(frame_range=(args.frame, args.frame), verbose=True, output_progress=True)
    except hou.OperationFailed as error:
        print(f"ERROR: render failed: {error}")
        return 1

    if rop.errors():
        print("ERROR: " + "\n".join(rop.errors()))
        return 1

    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(render_poster_tile())
