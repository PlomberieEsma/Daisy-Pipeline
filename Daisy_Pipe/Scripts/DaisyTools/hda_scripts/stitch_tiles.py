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

import argparse, os, re, subprocess, sys

TILE_RE = re.compile(r"_tile(\d+)")


def find_groups(folder: str) -> dict[str, list[tuple[int, str]]]:
    #-----------------------------------------------------------------------#
    # Group the tile files by final image name                              #
    #                                                                       #
    # folder = render folder                                                #
    # returns {final image name: [(tile index, tile file name)...]}         #
    #-----------------------------------------------------------------------#
    groups = {}
    for file_name in sorted(os.listdir(folder)):
        if not file_name.lower().endswith(".exr"):
            continue
        match = TILE_RE.search(file_name)
        if match is None:
            continue
        final_name = file_name[:match.start()] + file_name[match.end():]
        groups.setdefault(final_name, []).append((int(match.group(1)), file_name))
    return groups


def stitch_poster_tiles() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True, help="render folder with the tiles")
    parser.add_argument("--tiles", required=True, type=int, help="expected number of tiles per image")
    parser.add_argument("--stitch", required=True, help="path of itilestitch")
    args = parser.parse_args()

    folder = args.dir
    if not os.path.isdir(folder):
        print(f"ERROR: folder not found: {folder}")
        return 1

    groups = find_groups(folder)
    if not groups:
        print(f"ERROR: no tile (*_tileNN*.exr) found in {folder}")
        return 1

    tiles_dir = os.path.join(folder, "tiles")
    os.makedirs(tiles_dir, exist_ok=True)

    for final_name, tiles in sorted(groups.items()):
        tiles.sort()
        if len(tiles) != args.tiles:
            print(f"ERROR: {final_name}: {len(tiles)}/{args.tiles} tiles found")
            return 1

        tile_paths = [os.path.join(folder, file_name) for _, file_name in tiles]
        final_path = os.path.join(folder, final_name)
        print(f"stitch {len(tile_paths)} tiles -> {final_path}")
        result = subprocess.run([args.stitch, final_path] + tile_paths, capture_output=True, text=True)
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        if result.returncode != 0 or not os.path.isfile(final_path):
            print(f"ERROR: itilestitch failed for {final_name} (code {result.returncode})")
            return 1

        # keep the tiles, out of the way of the final images
        for (_, file_name), path in zip(tiles, tile_paths):
            os.replace(path, os.path.join(tiles_dir, file_name))

    print("done")
    return 0



if __name__ == "__main__":
    sys.exit(stitch_poster_tiles())
