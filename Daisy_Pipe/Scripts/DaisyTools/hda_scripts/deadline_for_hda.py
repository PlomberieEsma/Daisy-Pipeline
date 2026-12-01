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
import json, re, os, time, shutil, subprocess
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

##########################################################################################################################################
#=========================================================== SET FUNCTIONS ===============================================================
##########################################################################################################################################

def create_render_folders(kwargs: dict[str, Any], identifier_name: str) -> None:
    #-----------------------------------------------------------------------#
    # Create the folders for render files                                   #
    #                                                                       #
    # identifier_name = name of the identifier in Prism for this render     #
    #-----------------------------------------------------------------------#

    node = kwargs["node"]
    multiparm_index = int(kwargs["script_multiparm_index"])
    version = node.parm(f"version{multiparm_index}").eval()
    version = f"v{version:0{version_padding}d}"

    # create the folders to put the exr files
    updated_entity = shot_entity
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

    create_render_folders(kwargs, layer_name)
    _cook_layers(node, layer_name)

def _layer_names(hda: hou.Node) -> list[str]:
    #-----------------------------------------------------------------------#
    # Names of all the layers of the HDA (Deadline tab multiparm)           #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    #-----------------------------------------------------------------------#
    names = []
    i = 1
    while hda.parm(f"deadline_layer_name{i}") is not None:
        names.append(hda.parm(f"deadline_layer_name{i}").eval())
        i += 1
    return names


def generate_layer_items(item_holder: Any, top_node: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Generate one work item per layer of this HDA (Python Processor)       #
    # Bypassed render ROPs are skipped                                      #
    #                                                                       #
    # item_holder = item_holder of the python processor                     #
    # top_node = the python processor node (hou.pwd())                      #
    #-----------------------------------------------------------------------#
    hda = top_node.parent()
    while hda is not None and hda.parm("deadline_layer_name1") is None:
        hda = hda.parent()
    if hda is None:
        raise RuntimeError(f"{top_node.path()} is not inside a Daisy Render Manager")

    only_layer = hda.userData(ONLY_LAYER_KEY)  # set by "Render this layer"
    for name in _layer_names(hda):
        if only_layer and name != only_layer:
            continue
        rop = hou.node(f"/stage/{name}_RENDER")
        if rop is None or rop.isBypassed():
            continue
        item = item_holder.addWorkItem()
        item.setStringAttrib("rop_path", rop.path())
        item.setStringAttrib("layer", name)
        item.setIntAttrib("start", int(round(rop.parm("f1").eval())))
        item.setIntAttrib("end", int(round(rop.parm("f2").eval())))


def render_all_layers(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Launch a render on Deadline for all the layers (cook the TOP graph)   #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#
    node = kwargs["node"]
    for name in _layer_names(node):
        create_render_folders(kwargs, name)
    _cook_layers(node, None)


def _cook_layers(hda: hou.Node, only_layer: str | None) -> None:
    #-----------------------------------------------------------------------#
    # Regenerate the work items and cook the TOP graph                      #
    #                                                                       #
    # hda = Daisy Render Manager node                                       #
    # only_layer = layer name to render, None = all the layers              #
    #-----------------------------------------------------------------------#
    children = {c.name(): c for c in hda.allSubChildren()}
    processor = children.get("pythonprocessor_layers")
    out = children.get("waitforall_render")
    if processor is None or out is None:
        raise RuntimeError(f"pythonprocessor_layers / waitforall_render not found in {hda.path()}")

    if only_layer:
        hda.setUserData(ONLY_LAYER_KEY, only_layer)
    else:
        hda.destroyUserData(ONLY_LAYER_KEY, must_exist=False)

    processor.dirtyAllWorkItems(True)  # regenerate with the new filter
    out.cook(block=False)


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

    task_env = studio_env
    graph_env = task_env + graph_only_env

    _fill_multiparm(scheduler, TASK_ENV_COUNT, TASK_ENV_NAME, TASK_ENV_VALUE, task_env)

    job_kv = [(f"EnvironmentKeyValue{i}", f"{k}={v}") for i, (k, v) in enumerate(graph_env)]
    job_kv += job_info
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
