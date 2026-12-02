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
import json, re, os, time, shutil, subprocess, tempfile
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

core = get_core()
info = get_entity_info()
assert core is not None
assert info is not None

seq_and_sht_name = info["name"]
shot_entity = info["entity"]
project_path = core.sequencePath.replace("\\", "/")
project_path = project_path.removesuffix("/03_Production/Shots")
department = info["department"]
task = info["task"]

sequence_name = shot_entity["sequence"]
shot_name = shot_entity["shot"]

#get variables from pipeline.json
config_file_path = f"{project_path}/00_Pipeline/pipeline.json"
with open(config_file_path, mode="r", encoding="utf-8") as read_file:
    pipeline_file = json.load(read_file)

version_padding = pipeline_file["globals"]["versionPadding"] # number of digits to compose a version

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

    version_parm = node.parm(f"version{index}")
    if version_parm is None:
        raise Error(f"no version parm for the layer {index} ({identifier_name}) on {node.path()}")
    version = f"v{version_parm.eval():0{version_padding}d}"

    # create the folders to put the exr files
    updated_entity = dict(shot_entity)  # copy, don't change the shot entity
    updated_entity.update({"department": "Render", "task": task})
    render_folder = core.mediaProducts.createIdentifier(entity=updated_entity, identifier=identifier_name)

    # create the version folder if it doesn't exist and the aov one
    if render_folder != None and len(os.listdir(render_folder)) == 0:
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
        message = "Aucun layer envoyé (ROP <layer>_RENDER introuvable ou bypassé)."
    else:
        lines = "\n".join(f"  {name}  ({job_id})" for name, job_id in jobs)
        message = f"Envoyé sur Deadline :\n{lines}"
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

        job_file = os.path.join(submit_dir, f"{name}_job.txt")
        plugin_file = os.path.join(submit_dir, f"{name}_plugin.txt")
        _write_info_file(job_file, [("Name", name), ("Frames", _frames_string(rop))] + common)
        _write_info_file(plugin_file, [
            ("SceneFile", hip_path),
            ("OutputDriver", rop.path()),
            ("Version", houdini_version),
            ("IgnoreInputs", "False"),
        ])

        result = subprocess.run([_deadline_cmd(), "-SubmitJob", job_file, plugin_file],
                                capture_output=True, text=True, timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        job_id = re.search(r"JobID=(\S+)", result.stdout)
        if job_id:
            jobs.append((name, job_id.group(1)))
        else:
            errors.append(f"{name}:\n{result.stdout}\n{result.stderr}".strip())

    shutil.rmtree(submit_dir, ignore_errors=True)
    if errors:
        raise Error("Deadline SubmitJob failed for:\n\n" + "\n\n".join(errors))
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
BATCH_NAME_PARM = "deadline_jobbatchname"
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

    # same batch name as the Render Manager jobs (scene name)
    # set() follows the channel reference to the HDA parm if there is one
    batch_parm = scheduler.parm(BATCH_NAME_PARM)
    if batch_parm is not None:
        batch_parm.set(_batch_name())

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
