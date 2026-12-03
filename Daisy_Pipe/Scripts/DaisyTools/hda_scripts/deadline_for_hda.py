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

#import modules
import hou # type: ignore
import json, re, os, time, shutil, subprocess, tempfile, glob
from typing import Any
from Scripts.DaisyTools.core.core import get_core
from Scripts.DaisyTools.core.get_entity_info import get_entity_info


print("execute rename_shot.py\n\n")

# title
try:
    from Scripts.DaisyTools.core.ascii_art import print_title
    print_title()
except:
    print("\nDaisy Pipeline\n\nby Noa Escourbanies, Leeloo Trinh-Thieu et Thomas Rubio\n\n")



class Error(Exception):
    # use to raise errors in the script
    pass

##########################################################################################################################################
#=========================================================== SET VARIABLES ===============================================================
##########################################################################################################################################

# The Prism / shot info is read when needed, not at import: this module is also
# imported by the Daisy Export in asset scenes (no sequence / shot there)

def _shot_context() -> dict[str, Any]:
    #-----------------------------------------------------------------------#
    # Prism core, shot entity, task and version padding of the scene        #
    # Raise an error if the scene is not a shot                             #
    #-----------------------------------------------------------------------#
    core = get_core()
    info = get_entity_info()
    if core is None or info is None:
        raise Error("no Prism entity found for this scene")
    shot_entity = info["entity"]
    if "sequence" not in shot_entity or "shot" not in shot_entity:
        raise Error("this scene is not a shot, the render folders can't be created")

    project_path = core.sequencePath.replace("\\", "/").removesuffix("/03_Production/Shots")
    with open(f"{project_path}/00_Pipeline/pipeline.json", mode="r", encoding="utf-8") as read_file:
        pipeline_file = json.load(read_file)

    return {
        "core": core,
        "shot_entity": shot_entity,
        "task": info["task"],
        "version_padding": pipeline_file["globals"]["versionPadding"],  # number of digits of a version
    }

LAYERS_MULTIPARM = "deadline_layers" # multiparm of the Deadline tab, synced with "render_layers"
LAYER_START = 0 # multistartoffset of the layers multiparms in the HDA

##########################################################################################################################################
#=========================================================== SET FUNCTIONS ===============================================================
##########################################################################################################################################

def create_render_folders(node: hou.Node, index: int, identifier_name: str) -> None:
    #-----------------------------------------------------------------------#
    # Create the folders for render files                                   #
    #                                                                       #
    # node = Daisy Render Manager node                                      #
    # index = index of the layer in the layers multiparms                   #
    # identifier_name = name of the identifier in Prism for this render     #
    #-----------------------------------------------------------------------#

    context = _shot_context()
    core = context["core"]
    shot_entity = context["shot_entity"]
    task = context["task"]

    version_parm = node.parm(f"version{index}")
    if version_parm is None:
        raise Error(f"no version parm for the layer {index} ({identifier_name}) on {node.path()}")
    version = f"v{version_parm.eval():0{context['version_padding']}d}"

    # create the folders to put the exr files
    updated_entity = dict(shot_entity)  # copy, don't change the shot entity
    updated_entity.update({"department": "Render", "task": task})
    render_folder = core.mediaProducts.createIdentifier(entity=updated_entity, identifier=identifier_name)

    # create the version folder if it doesn't exist and the aov one
    # (checked per version: a new version must be created even if older ones exist)
    if render_folder != None and not os.path.isdir(os.path.join(render_folder, version)):
        core.mediaProducts.createVersion(entity=updated_entity, identifier=identifier_name, version=version)
        core.mediaProducts.createAov(entity=updated_entity, identifier=identifier_name, version=version, aov="rgb")

    # put idnetifiers in a group named "Render"
    identifiers = core.mediaProducts.getIdentifiersByType(entity=shot_entity)
    identifiers_3d = identifiers["3d"]

    render_idents = []
    for ident in identifiers_3d:
        if ident["department"] == "Render":
            render_idents.append(ident)
    core.mediaProducts.setIdentifiersGroup(identifiers=render_idents, group="Render")

def render_single_layer(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Launch a render with Deadline for a single layer                      #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#

    node = kwargs["node"]
    if not _pool_ok(node):
        return
    multiparm_index = int(kwargs["script_multiparm_index"])
    layer_name = node.parm(f"deadline_layer_name{multiparm_index}").eval()

    create_render_folders(node, multiparm_index, layer_name)
    jobs = submit_layers(node, [layer_name])
    _notify_sent(jobs)

def _notify_sent(jobs: list[tuple[str, str]]) -> None:
    #-----------------------------------------------------------------------#
    # Tell the user the render was sent (same popup as the Daisy Export)    #
    #                                                                       #
    # jobs = list of (layer name, Deadline job id)                          #
    #-----------------------------------------------------------------------#
    if not jobs:
        message = "No layer submitted (<layer>_RENDER ROP not found or bypassed)."
    else:
        lines = "\n".join(f"  {name}  ({job_id})" for name, job_id in jobs)
        message = f"Submitted to Deadline:\n{lines}"
    print(message)
    if hou.isUIAvailable():
        hou.ui.displayMessage(message, title="Daisy Render Manager")

def _layer_names(hda: hou.Node) -> list[tuple[int, str]]:
    #-----------------------------------------------------------------------#
    # Index and name of all the layers of the HDA (Deadline tab multiparm)  #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    #-----------------------------------------------------------------------#
    count = hda.parm(LAYERS_MULTIPARM).eval()
    layers = []
    for i in range(LAYER_START, LAYER_START + count):
        parm = hda.parm(f"deadline_layer_name{i}")
        if parm is not None:
            layers.append((i, parm.eval()))
    return layers


def _chunk_size(hda: hou.Node) -> int:
    #-----------------------------------------------------------------------#
    # Number of frames rendered by one Deadline job                         #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    #-----------------------------------------------------------------------#
    parm = hda.parm(CHUNK_PARM)
    size = parm.eval() if parm is not None else DEFAULT_CHUNK
    return max(1, int(size))


def _frame_chunks(start: int, end: int, step: int, size: int) -> list[tuple[int, int]]:
    #-----------------------------------------------------------------------#
    # Split a frame range in packs of frames                                #
    # ex: (1001, 1012, 1, 5) -> [(1001,1005), (1006,1010), (1011,1012)]     #
    #                                                                       #
    # start, end, step = frame range of the layer                           #
    # size = number of frames in a pack                                     #
    #-----------------------------------------------------------------------#
    frames = list(range(start, end + 1, max(1, step)))
    return [(frames[i], frames[min(i + size, len(frames)) - 1]) for i in range(0, len(frames), size)]


def generate_layer_items(item_holder: Any, top_node: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Generate the work items of this HDA (Python Processor)                #
    # One work item = one pack of frames of a layer = one Deadline job      #
    # Bypassed render ROPs are skipped                                      #
    #                                                                       #
    # item_holder = item_holder of the python processor                     #
    # top_node = the python processor node (hou.pwd())                      #
    #-----------------------------------------------------------------------#
    hda = top_node.parent()
    while hda is not None and hda.parm(LAYERS_MULTIPARM) is None:
        hda = hda.parent()
    if hda is None:
        raise RuntimeError(f"{top_node.path()} is not inside a Daisy Render Manager")

    only_layer = hda.userData(ONLY_LAYER_KEY)  # set by "Render this layer"
    size = _chunk_size(hda)
    for _, name in _layer_names(hda):
        if only_layer and name != only_layer:
            continue
        rop = hou.node(f"/stage/{name}_RENDER")
        if rop is None or rop.isBypassed():
            continue
        f1 = int(round(rop.parm("f1").eval()))
        f2 = int(round(rop.parm("f2").eval()))
        step = max(1, int(round(rop.parm("f3").eval())))
        for start, end in _frame_chunks(f1, f2, step, size):
            item = item_holder.addWorkItem()
            item.setFrame(start)  # shown in the Frames column of Deadline
            item.setStringAttrib("rop_path", rop.path())
            item.setStringAttrib("layer", name)
            item.setIntAttrib("start", start)
            item.setIntAttrib("end", end)
            item.setIntAttrib("step", step)


def render_all_layers(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Launch a render on Deadline for all the layers (cook the TOP graph)   #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#
    node = kwargs["node"]
    if not _pool_ok(node):
        return
    layers = _layer_names(node)
    for index, name in layers:
        create_render_folders(node, index, name)
    jobs = submit_layers(node, [name for _, name in layers])
    _notify_sent(jobs)


def _job_setting(hda: hou.Node, name: str, default: Any = "") -> Any:
    #-----------------------------------------------------------------------#
    # Value of a Deadline parm of the HDA (pool, group, priority...)        #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    # name = parm name, ex: deadline_jobpool                                #
    # default = value if the parm doesn't exist                             #
    #-----------------------------------------------------------------------#
    parm = hda.parm(name)
    if parm is None:
        try:
            parm = find_scheduler(hda).parm(name)
        except RuntimeError:
            parm = None
    return parm.eval() if parm is not None else default


def check_pool(hda: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Stop the farm submit if no Deadline pool is chosen                    #
    # Used by the Daisy Render Manager and the Daisy Export                 #
    #                                                                       #
    # hda = Daisy Export or Daisy Render Manager node                       #
    #-----------------------------------------------------------------------#
    pool = str(_job_setting(hda, "deadline_jobpool")).strip()
    if not pool or pool.lower() == "none":
        raise Error("No Deadline pool selected (Job Pool is \"none\").\n"
                    "Choose a pool in the Deadline tab before sending to the farm.")


def _pool_ok(hda: hou.Node) -> bool:
    #-----------------------------------------------------------------------#
    # check_pool with a popup instead of an error, for the HDA buttons      #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    #-----------------------------------------------------------------------#
    try:
        check_pool(hda)
    except Error as e:
        print(e)
        if hou.isUIAvailable():
            hou.ui.displayMessage(str(e), title="Daisy Render Manager",
                                  severity=hou.severityType.Error)
        return False
    return True


def _batch_name() -> str:
    #-----------------------------------------------------------------------#
    # Deadline batch name: the scene name without extension + send time     #
    # ex: sq010_sh0010_Lighting_v0008 2026-12-02 10:37:44                   #
    #-----------------------------------------------------------------------#
    scene_name = os.path.splitext(hou.hipFile.basename())[0]
    return f"{scene_name} {time.strftime('%Y-%m-%d %H:%M:%S')}"


def _secondary_pool(hda: hou.Node) -> list[tuple[str, str]]:
    #-----------------------------------------------------------------------#
    # Job info entry of the secondary pool, from the HDA parm               #
    # Empty list if the parm doesn't exist or is empty / "none"             #
    #                                                                       #
    # hda = Daisy Export or Daisy Render Manager node                       #
    #-----------------------------------------------------------------------#
    parm = hda.parm(SECONDARY_POOL_PARM)
    pool = parm.evalAsString().strip() if parm is not None else ""
    if not pool or pool.lower() == "none":
        return []
    return [("SecondaryPool", pool)]


def _frames_string(rop: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Frame range of the render ROP in the Deadline format: 1001-1100x2     #
    #                                                                       #
    # rop = render ROP of the layer                                         #
    #-----------------------------------------------------------------------#
    f1 = int(round(rop.parm("f1").eval()))
    f2 = int(round(rop.parm("f2").eval()))
    step = max(1, int(round(rop.parm("f3").eval())))
    return f"{f1}-{f2}" + (f"x{step}" if step > 1 else "")


def _write_info_file(path: str, entries: list[tuple[str, Any]]) -> None:
    #-----------------------------------------------------------------------#
    # Write a Deadline job / plugin info file (key=value per line)          #
    #                                                                       #
    # path = file to write                                                  #
    # entries = list of (key, value), empty values are skipped              #
    #-----------------------------------------------------------------------#
    with open(path, "w", encoding="utf-8") as f:
        for key, value in entries:
            if value is not None and str(value) != "":
                f.write(f"{key}={value}\n")


def submit_layers(hda: hou.Node, layer_names: list[str]) -> list[tuple[str, str]]:
    #-----------------------------------------------------------------------#
    # Submit one Deadline job per layer, all in the same batch              #
    # Each job renders its ROP by packs of "Frames per task" frames         #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    # layer_names = layers to render                                        #
    # returns the list of (layer name, job id)                              #
    #-----------------------------------------------------------------------#
    check_pool(hda)  # also checked by the buttons, this one guards other callers
    poster = _poster_settings(hda)
    if poster:
        for name in layer_names:
            rop = hou.node(f"/stage/{name}_RENDER")
            if rop is not None and not rop.isBypassed():
                _setup_tile_expressions(rop)

    hou.hipFile.save()  # the farm opens the saved scene
    hip_path = hou.hipFile.path()
    batch_name = _batch_name()
    houdini_version = ".".join(str(v) for v in hou.applicationVersion()[:2])

    task_env, graph_only_env, job_info = _load_farm_env()
    env = [(k, hou.text.expandString(str(v))) for k, v in task_env + graph_only_env]

    common = [
        ("Plugin", "Houdini"),
        ("BatchName", batch_name),
        ("ChunkSize", _chunk_size(hda)),
        ("Pool", _job_setting(hda, "deadline_jobpool")),
        ("Group", _job_setting(hda, "deadline_jobgroup")),
        ("Priority", _job_setting(hda, "deadline_jobpriority", 50)),
        ("Comment", _job_setting(hda, "deadline_jobcomment")),
        ("Department", "Render"),
    ]
    common += _secondary_pool(hda)
    common += [(k, v) for k, v in job_info]
    common += [(f"EnvironmentKeyValue{i}", f"{k}={v}") for i, (k, v) in enumerate(env)]

    submit_dir = tempfile.mkdtemp(prefix="daisy_deadline_")
    jobs = []
    errors = []
    for name in layer_names:
        rop = hou.node(f"/stage/{name}_RENDER")
        if rop is None or rop.isBypassed():
            print(f"[{name}] skipped: /stage/{name}_RENDER not found or bypassed")
            continue

        # the renderer doesn't create the output folder: without it the frames are lost
        try:
            _create_output_folder(name, rop, poster)
        except (Error, OSError) as e:
            errors.append(f"{name}: can't create the output folder: {e}")
            continue

        plugin_info = [
            ("SceneFile", hip_path),
            ("OutputDriver", rop.path()),
            ("Version", houdini_version),
            ("IgnoreInputs", "False"),
        ]

        if poster:
            jobs += _submit_poster_layer(submit_dir, name, rop, common, hip_path, poster, errors)
            continue

        job_id = _submit_job(submit_dir, name,
                             [("Name", name), ("Frames", _frames_string(rop))] + common,
                             plugin_info, errors)
        if job_id:
            jobs.append((name, job_id))

    shutil.rmtree(submit_dir, ignore_errors=True)
    if errors:
        raise Error("Deadline SubmitJob failed for:\n\n" + "\n\n".join(errors))
    return jobs


def _create_output_folder(name: str, rop: hou.Node, poster: dict[str, Any] | None) -> None:
    #-----------------------------------------------------------------------#
    # Create the folder where the layer writes its images (productName of   #
    # its render settings) if it doesn't exist                              #
    #                                                                       #
    # name = layer name                                                     #
    # rop = render ROP of the layer                                         #
    # poster = settings from _poster_settings, None for a normal render     #
    #-----------------------------------------------------------------------#
    if poster and poster["frame"] is not None:
        frame = poster["frame"]
    else:
        frame = int(round(rop.parm("f1").eval()))
    folder = _product_folder(name, frame)
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
        print(f"[{name}] output folder created: {folder}")


def _submit_job(submit_dir: str, stem: str, job_entries: list[tuple[str, Any]],
                plugin_entries: list[tuple[str, Any]], errors: list[str]) -> str | None:
    #-----------------------------------------------------------------------#
    # Write the info files of one job and submit it with deadlinecommand    #
    #                                                                       #
    # submit_dir = temp folder for the info files                           #
    # stem = name of the info files                                         #
    # job_entries, plugin_entries = content of the job / plugin info files  #
    # errors = list where the error message is added if the submit fails   #
    # returns the job id, None if the submit failed                         #
    #-----------------------------------------------------------------------#
    job_file = os.path.join(submit_dir, f"{stem}_job.txt")
    plugin_file = os.path.join(submit_dir, f"{stem}_plugin.txt")
    _write_info_file(job_file, job_entries)
    _write_info_file(plugin_file, plugin_entries)

    result = subprocess.run([_deadline_cmd(), "-SubmitJob", job_file, plugin_file],
                            capture_output=True, text=True, timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    job_id = re.search(r"JobID=(\S+)", result.stdout)
    if job_id:
        return job_id.group(1)
    errors.append(f"{stem}:\n{result.stdout}\n{result.stderr}".strip())
    return None


##########################################################################################################################################
#=========================================================== POSTER / TILES ==============================================================
##########################################################################################################################################

# Poster mode: one big still image split in tiles. One Deadline job renders the
# tiles (one task per tile, the task number is the tile index, run with hython
# by render_tile.py), then a second job stitches them (stitch_tiles.py).
# The tile settings reach the ROP through environment variables, so a local
# render (variables not set) is not tiled.

POSTER_MODE_PARM = "tile_toggle"   # toggle on the HDA
POSTER_TILES_PARM = "tile_size"    # integer with 2 components (tiles in X, tiles in Y)
POSTER_FRAME_PARM = "tile_frame"   # integer, frame to render
DEFAULT_POSTER_TILES = (4, 6)

TILE_ENV = "DAISY_TILE"
TILES_X_ENV = "DAISY_TILES_X"
TILES_Y_ENV = "DAISY_TILES_Y"
TILE_SUFFIX = "_tile%02d"  # the stitch script looks for this suffix

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
STITCH_SCRIPT = f"{_SCRIPTS_DIR}/stitch_tiles.py"
RENDER_TILE_SCRIPT = f"{_SCRIPTS_DIR}/render_tile.py"


def _poster_settings(hda: hou.Node) -> dict[str, Any] | None:
    #-----------------------------------------------------------------------#
    # Read the poster parms of the HDA                                      #
    # None if the poster mode is off or the parm doesn't exist              #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    #-----------------------------------------------------------------------#
    mode = hda.parm(POSTER_MODE_PARM)
    if mode is None or not mode.eval():
        return None
    tiles = hda.parmTuple(POSTER_TILES_PARM)
    tiles_x, tiles_y = tiles.eval() if tiles is not None else DEFAULT_POSTER_TILES
    frame = hda.parm(POSTER_FRAME_PARM)
    return {
        "tiles_x": max(1, int(tiles_x)),
        "tiles_y": max(1, int(tiles_y)),
        "frame": int(frame.eval()) if frame is not None else None,
    }


def _env_int_expr(var: str, default: int) -> str:
    #-----------------------------------------------------------------------#
    # Python expression reading an integer environment variable             #
    #-----------------------------------------------------------------------#
    return f'int(__import__("os").environ.get("{var}", "{default}"))'


def _setup_tile_expressions(rop: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Link the "Tiled Render" parms of the usdrender ROP to the tile        #
    # environment variables set on each Deadline tile job                   #
    #                                                                       #
    # rop = render ROP of the layer                                         #
    #-----------------------------------------------------------------------#
    if rop.parm("husk_tile") is None or rop.parmTuple("husk_tilecount") is None:
        raise Error(f"{rop.path()} has no Tiled Render parms (husk_tile), "
                    f"this Houdini version can't render posters in tiles")

    py = hou.exprLanguage.Python
    rop.parm("husk_tile").setExpression(f"int({_env_int_expr(TILES_X_ENV, 0)} > 0)", py)
    for parm, var in zip(rop.parmTuple("husk_tilecount"), (TILES_X_ENV, TILES_Y_ENV)):
        parm.setExpression(_env_int_expr(var, 1), py)
    rop.parm("husk_tileindex").setExpression(_env_int_expr(TILE_ENV, 0), py)
    if rop.parm("husk_tilesuffix") is not None:
        rop.parm("husk_tilesuffix").set(TILE_SUFFIX)


def _product_folder(name: str, frame: int) -> str:
    #-----------------------------------------------------------------------#
    # Folder of the rendered images of a layer (productName of its render   #
    # settings, evaluated at the poster frame)                              #
    #                                                                       #
    # name = layer name                                                     #
    # frame = poster frame                                                  #
    #-----------------------------------------------------------------------#
    settings = hou.node(f"/stage/{name}_settings")
    if settings is None or settings.parm("productName") is None:
        raise Error(f"/stage/{name}_settings not found, can't find where the tiles are rendered")
    path = settings.parm("productName").evalAtFrame(frame)
    return os.path.dirname(path).replace("\\", "/")


def _houdini_executables() -> dict[str, str]:
    #-----------------------------------------------------------------------#
    # hython (renders the tiles), Python of Houdini (no license needed,     #
    # runs the stitch script) and itilestitch                               #
    # The farm machines must have Houdini installed at the same path        #
    #-----------------------------------------------------------------------#
    hfs = hou.text.expandString("$HFS")
    hython = os.path.join(hfs, "bin", "hython.exe")
    pythons = sorted(glob.glob(os.path.join(hfs, "python3*", "python.exe")))
    return {
        "hython": hython.replace("\\", "/"),
        "python": (pythons[-1] if pythons else hython).replace("\\", "/"),
        "itilestitch": os.path.join(hfs, "bin", "itilestitch.exe").replace("\\", "/"),
    }


def _submit_poster_layer(submit_dir: str, name: str, rop: hou.Node, common: list[tuple[str, Any]],
                         hip_path: str, poster: dict[str, Any],
                         errors: list[str]) -> list[tuple[str, str]]:
    #-----------------------------------------------------------------------#
    # Submit the tiles job (one task per tile), then a stitch job that      #
    # waits for it                                                          #
    #                                                                       #
    # submit_dir = temp folder for the info files                           #
    # name = layer name                                                     #
    # rop = render ROP of the layer                                         #
    # common = job info entries shared by all the jobs                      #
    # hip_path = saved scene opened by the farm                             #
    # poster = settings from _poster_settings                               #
    # errors = list where the errors are added                              #
    # returns the list of (label, job id) to show to the user               #
    #-----------------------------------------------------------------------#
    tiles_x, tiles_y = poster["tiles_x"], poster["tiles_y"]
    count = tiles_x * tiles_y
    frame = poster["frame"] if poster["frame"] is not None else int(round(rop.parm("f1").eval()))
    exes = _houdini_executables()

    # CommandLine jobs: the Plugin and ChunkSize of common are replaced
    command_common = [(key, value) for key, value in common if key not in ("Plugin", "ChunkSize")]

    # tiles job: task N renders the tile N (<STARTFRAME> = task number)
    tile_arguments = (f'"{RENDER_TILE_SCRIPT}" --hip "{hip_path}" --rop "{rop.path()}" '
                      f'--frame {frame} --tile <STARTFRAME> --tiles-x {tiles_x} --tiles-y {tiles_y}')
    tiles_id = _submit_job(submit_dir, f"{name}_tiles", [
        ("Name", f"{name} tiles {tiles_x}x{tiles_y}"),
        ("Plugin", "CommandLine"),
        ("Frames", f"0-{count - 1}"),
        ("ChunkSize", 1),
    ] + command_common, [("Executable", exes["hython"]), ("Arguments", tile_arguments)], errors)
    if tiles_id is None:
        return []

    # stitch job: waits for all the tiles
    out_dir = _product_folder(name, frame)
    stitch_arguments = f'"{STITCH_SCRIPT}" --dir "{out_dir}" --tiles {count} --stitch "{exes["itilestitch"]}"'
    stitch_id = _submit_job(submit_dir, f"{name}_stitch", [
        ("Name", f"{name} stitch"),
        ("Plugin", "CommandLine"),
        ("Frames", frame),
        ("JobDependencies", tiles_id),
    ] + command_common, [("Executable", exes["python"]), ("Arguments", stitch_arguments)], errors)

    jobs = [(f"{name}: {count} tiles ({tiles_x}x{tiles_y})", tiles_id)]
    if stitch_id is not None:
        jobs.append((f"{name}: stitch", stitch_id))
    return jobs


##########################################################################################################################################
#=========================================================== FARM / DEADLINE =============================================================
##########################################################################################################################################

ONLY_LAYER_KEY = "daisy_only_layer"
FARM_TOPNET = "topnet1"
FARM_SCHEDULER = "deadlinescheduler1"

FARM_ENV_FILE = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "lib", "farm_env.json"))

TASK_ENV_COUNT = "deadline_envmulti"
TASK_ENV_NAME = "deadline_envname{}"
TASK_ENV_VALUE = "deadline_envvalue{}"
JOB_KV_COUNT = "deadline_jobfilekvpair"
JOB_KV_KEY = "deadline_jobfilekey{}"
JOB_KV_VALUE = "deadline_jobfilevalue{}"
MULTIPARM_START = 1
CMD_INHERIT_ENV = "deadline_cmdinheritlocalenv"
SECONDARY_POOL_PARM ="deadline_secondary_jobpool"  # parm of the Daisy Export / Render Manager HDAs
CHUNK_PARM = "framesperbatch"  # "Frames per task" parm of the HDA (Deadline ChunkSize)
DEFAULT_CHUNK = 5

PDGTEMP_MAX_AGE_HOURS = 24


def _load_farm_env() -> tuple[list[tuple[str, str]], list[tuple[str, str]], list[tuple[str, str]]]:
    #-----------------------------------------------------------------------#
    # Read the farm environment variables from lib/farm_env.json            #
    #                                                                       #
    # returns three lists of (name, value): the variables sent to the       #
    # tasks, the ones only sent to the graph, and the job info keys         #
    #-----------------------------------------------------------------------#

    with open(FARM_ENV_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return (
        list(data.get("task_env", {}).items()),
        list(data.get("graph_only_env", {}).items()),
        list(data.get("job_info", {}).items()),
    )

_DEADLINE_CACHE = {}
DEADLINE_CACHE_SECONDS = 60


def _deadline_cmd() -> str:
    #-----------------------------------------------------------------------#
    # Return the path of deadlinecommand, from DEADLINE_PATH if it is set   #
    #-----------------------------------------------------------------------#

    root = os.environ.get("DEADLINE_PATH", "")
    exe = os.path.join(root, "deadlinecommand.exe" if os.name == "nt" else "deadlinecommand")
    return exe if os.path.isfile(exe) else "deadlinecommand"


def _deadline_list(flag: str, timeout: int = 15) -> list[str]:
    #-----------------------------------------------------------------------#
    # Ask deadlinecommand for a list (pools, groups...), cached for a while #
    #                                                                       #
    # flag = deadlinecommand argument (ex: -pools)                          #
    # timeout = maximum wait in seconds                                     #
    #-----------------------------------------------------------------------#

    # the menu script runs every time the menu is opened
    cached = _DEADLINE_CACHE.get(flag)
    if cached and cached[1] and time.time() - cached[0] < DEADLINE_CACHE_SECONDS:
        return cached[1]
    try:
        out = subprocess.run([_deadline_cmd(), flag], capture_output=True, text=True,
                             timeout=timeout,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        items = [line.strip() for line in out.splitlines() if line.strip()]
    except Exception as e:
        print(f"deadline {flag}: {e}")
        return cached[1] if cached else []
    _DEADLINE_CACHE[flag] = (time.time(), items)
    return items


def get_deadline_pools() -> list[str]:
    #-----------------------------------------------------------------------#
    # Return the list of the Deadline pools                                 #
    #-----------------------------------------------------------------------#

    return _deadline_list("-pools")


def get_deadline_groups() -> list[str]:
    #-----------------------------------------------------------------------#
    # Return the list of the Deadline groups                                #
    #-----------------------------------------------------------------------#

    return _deadline_list("-groups")


def _menu(items: list[str]) -> list[str]:
    #-----------------------------------------------------------------------#
    # Format a list as a Houdini menu: [token, label, token, label...]      #
    #                                                                       #
    # items = menu entries, "none" is used if the list is empty             #
    #-----------------------------------------------------------------------#

    return [x for item in (items or ["none"]) for x in (item, item)]


def pool_menu(*args: Any, **kwargs: Any) -> list[str]:
    #-----------------------------------------------------------------------#
    # Menu script of the pool parm, list the Deadline pools                 #
    #-----------------------------------------------------------------------#

    return _menu(get_deadline_pools())


def group_menu(*args: Any, **kwargs: Any) -> list[str]:
    #-----------------------------------------------------------------------#
    # Menu script of the group parm, list the Deadline groups               #
    #-----------------------------------------------------------------------#

    return _menu(get_deadline_groups())


def _fill_multiparm(node: hou.Node, count_parm: str, key_fmt: str, value_fmt: str, pairs: list[tuple[str, str]]) -> None:
    #-----------------------------------------------------------------------#
    # Fill a multiparm with (key, value) pairs                              #
    #                                                                       #
    # node = node holding the multiparm                                     #
    # count_parm = name of the multiparm counter                            #
    # key_fmt = name of the key parm, with {} for the index                 #
    # value_fmt = name of the value parm, with {} for the index             #
    # pairs = list of (key, value)                                          #
    #-----------------------------------------------------------------------#

    # start from zero each time so nothing piles up from one send to another
    node.parm(count_parm).set(0)
    node.parm(count_parm).set(len(pairs))
    for i, (key, value) in enumerate(pairs, start=MULTIPARM_START):
        node.parm(key_fmt.format(i)).set(key)
        node.parm(value_fmt.format(i)).set(value)


def find_scheduler(hda: hou.Node) -> hou.Node:
    #-----------------------------------------------------------------------#
    # Find the Deadline scheduler inside the HDA                            #
    # Try the default path first, then search recursively                   #
    #                                                                       #
    # hda = HDA node                                                        #
    #-----------------------------------------------------------------------#

    scheduler = hda.node(f"{FARM_TOPNET}/{FARM_SCHEDULER}")
    if scheduler is not None:
        return scheduler
    for child in hda.allSubChildren():
        if "deadlinescheduler" in child.type().name().lower():
            return child
    raise RuntimeError(
        f"no Deadline scheduler found in {hda.path()} "
        f"(expected {FARM_TOPNET}/{FARM_SCHEDULER})"
    )


def apply_farm_env(hda: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Set the environment variables and job info on the Deadline scheduler  #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    scheduler = find_scheduler(hda)
    studio_env, graph_only_env, job_info = _load_farm_env()

    # deadlinecommand needs the local environment (PROGRAMDATA...) to find
    # deadline.ini, otherwise: "Could not retrieve NetworkRoot"
    # the scheduler parm is linked to the HDA one, so set the HDA one first
    inherit_parm = hda.parm(CMD_INHERIT_ENV) or scheduler.parm(CMD_INHERIT_ENV)
    if inherit_parm is not None:
        inherit_parm.set(1)

    task_env = studio_env
    graph_env = task_env + graph_only_env

    _fill_multiparm(scheduler, TASK_ENV_COUNT, TASK_ENV_NAME, TASK_ENV_VALUE, task_env)

    job_kv = [(f"EnvironmentKeyValue{i}", f"{k}={v}") for i, (k, v) in enumerate(graph_env)]
    job_kv += job_info
    # the PDG scheduler has no secondary pool parm: send it as a job info key
    job_kv += _secondary_pool(hda)
    _fill_multiparm(scheduler, JOB_KV_COUNT, JOB_KV_KEY, JOB_KV_VALUE, job_kv)


def cleanup_pdgtemp(max_age_hours: int = PDGTEMP_MAX_AGE_HOURS) -> None:
    #-----------------------------------------------------------------------#
    # Delete the old PDG temp folders, never the ones of a running job      #
    #                                                                       #
    # max_age_hours = folders older than this are deleted                   #
    #-----------------------------------------------------------------------#

    root = hou.text.expandString("$HIP/pdgtemp")
    if not os.path.isdir(root):
        return
    limit = time.time() - max_age_hours * 3600
    for name in os.listdir(root):
        folder = os.path.join(root, name)
        try:
            if os.path.isdir(folder) and os.path.getmtime(folder) < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass
