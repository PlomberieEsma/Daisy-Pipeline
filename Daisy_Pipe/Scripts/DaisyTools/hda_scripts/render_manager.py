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
import json, re, os
from typing import Any, Optional
from Scripts.DaisyTools.core.core import get_core
from Scripts.DaisyTools.core.get_entity_info import get_entity_info
from Scripts.DaisyTools.hda_scripts.houdini_export import _deadline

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

project_resolution = pipeline_file["globals"]["resolution"] # project resolution
version_padding = pipeline_file["globals"]["versionPadding"] # number of digits to compose a version

##########################################################################################################################################
#=========================================================== SET FUNCTIONS ===============================================================
##########################################################################################################################################

def get_render_folder(kwargs: dict[str, Any], identifier_name: str) -> dict[str,str]:
    #-------------------------------------------------------------------------------#
    # Get the render folder path even if it doesn't exist                           #
    #                                                                               #
    # kwargs = dict taken from the callbgack of the HDA                             #
    # identifier_name = name of the identifier in Prism for this render             #
    #-------------------------------------------------------------------------------#
    node = kwargs["node"]
    multiparm_index = int(kwargs["script_multiparm_index"])
    updated_entity = shot_entity
    updated_entity.update({"department": "Render", "task": task})
    render_folder = core.mediaProducts.getIdentifierPathFromEntity(entity=updated_entity)
    render_folder = render_folder.replace("\\", "/")
    env_var_folder_to_del = render_folder.split("/03_Production")[0]
    env_var_folder = render_folder.replace(env_var_folder_to_del, "$PRISM_JOB")

    version = node.parm(f"version{multiparm_index}").eval()
    version = f"v{version:0{version_padding}d}"

    render_path = f"{env_var_folder}/{identifier_name}/{version}"
    return {"render_path": render_path, "version": version}

def create_layer(kwargs: dict[str, Any]) -> None:
    #-------------------------------------------------------------------------------#
    # Create a layer rendersettings and set the current node to unhide parameters   #
    #                                                                               #
    # kwargs = dict taken from the callbgack of the HDA                             #
    #-------------------------------------------------------------------------------#

    # set HDA parameters
    node = kwargs["node"]
    multiparm_index = int(kwargs["script_multiparm_index"])
    node.parm(f"is_layer{multiparm_index}").set(1)
    node.parm(f"deadline_is_layer{multiparm_index}").set(1)

    layer_name = node.parm(f"layer_name{multiparm_index}").eval()
    render_folder = get_render_folder(kwargs, layer_name)["render_path"]
    version = node.parm(f"version{multiparm_index}").eval()
    version = f"v{version:0{version_padding}d}"
    file_extension = "exr"

    # convert the layer type parm value
    layer_type_number = node.parm(f"layer_type{multiparm_index}").eval()
    if layer_type_number == 0:
        file_extension = "exr"
        product_type = "openexr"
    elif layer_type_number == 1:
        file_extension = "exr"
        product_type = "cryptomatte"

    render_file_name = f"{layer_name}_{version}.$F4.{file_extension}"
    render_path = f"{render_folder}/{render_file_name}"

    # get the input null for render settings
    nulls_in_scene = hou.lopNodeTypeCategory().nodeTypes()["null"].instances()
    null_render_input = None
    for null in nulls_in_scene:
        if null.name() == "RENDER":
            null_render_input = null
            break

    layer_name = node.parm(f"layer_name{multiparm_index}").eval()
    
    # create renderman render settings, configure primitive, restructure scenegraph and null
    lopnet = hou.node("/stage")
    box_render = hou.node("/stage").findNetworkBox("/stage/render_box")
    box_render_color = box_render.color()

    rendersettings_node1 = lopnet.createNode("rendermanrendersettings")
    rendersettings_node1.setName(f"{layer_name}_settings")
    rendersettings_node1.setInput(0, null_render_input)
    rendersettings_node1.parm("resolution1").set(project_resolution[0])
    rendersettings_node1.parm("resolution2").set(project_resolution[1])
    rendersettings_node1.parm("camera").set(f"/{seq_and_sht_name}/cam/DaisyCam_{sequence_name}_{shot_name}/DaisyCam_{sequence_name}_{shot_name}_geo/DaisyCam_{sequence_name}_{shot_name}_Offset/DaisyCam_{sequence_name}_{shot_name}_Hook/DaisyCam_{sequence_name}_{shot_name}_Move/DaisyCam_{sequence_name}_{shot_name}_group/DaisyCam_{sequence_name}_{shot_name}_cam/DaisyCam_{sequence_name}_{shot_name}_camShape")
    rendersettings_node1.parm("disableMotionBlur").set(1)
    rendersettings_node1.parm("disableDepthOfField").set(1)
    rendersettings_node1.parm("productName").set(render_path)
    rendersettings_node1.parm("productType").set(product_type)

    configure_prim_node1 = lopnet.createNode("configureprimitive")
    configure_prim_node1.setName(f"{layer_name}_config")
    configure_prim_node1.setInput(0, rendersettings_node1)
    configure_prim_node1.setColor(box_render_color)
    configure_prim_node1.parm("primpattern").set("/Render")
    configure_prim_node1.parm("setkind").set(1)
    configure_prim_node1.parm("kind").set("group")
    configure_prim_node1.parm("settype").set(1)
    configure_prim_node1.parm("type").set("UsdGeomScope")# scope

    restructure_scene_node1 = lopnet.createNode("restructurescenegraph")
    restructure_scene_node1.setName(f"{layer_name}_reparent")
    restructure_scene_node1.setInput(0, configure_prim_node1)
    restructure_scene_node1.setColor(box_render_color)
    restructure_scene_node1.parm("primpattern").set("/Render")
    restructure_scene_node1.parm("primnewparent").set(f"/{seq_and_sht_name}")

    null_layer1 = lopnet.createNode("null")
    null_layer1.setName(f"{layer_name}_OUT")
    null_layer1.setInput(0, restructure_scene_node1)
    null_layer1.setColor(box_render_color)

    render_rop1 = lopnet.createNode("usdrender_rop")
    render_rop1.setName(f"{layer_name}_RENDER")
    render_rop1.setInput(0, null_layer1)
    render_rop1.parm("trange").set(1)# Render Specific Frame Range
    render_rop1.parm("f1").setExpression(f"ch(\"../{node.name()}/start_end_inc{multiparm_index}x\")")# start frame
    render_rop1.parm("f2").setExpression(f"ch(\"../{node.name()}/start_end_inc{multiparm_index}y\")")# end frame
    render_rop1.parm("f3").setExpression(f"ch(\"../{node.name()}/start_end_inc{multiparm_index}z\")")# increment
    render_rop1.parm("renderer").set("HdPrmanLoaderRendererPlugin")# RenderMan RIS -> "HdPrmanXpuLoaderRendererPlugin" for XPU
    render_rop1.parm("rendersettings").set(f"/{seq_and_sht_name}/Render/rendersettings")
    render_rop1.parm("husk_instantshutter").set(1)# disable motion blur
    render_rop1.parm("dosnapshot").set(0)# snapshot intervall

    #-------------------------------- rearange nodes ---------------------------------#
    rendersettings_in_scene = hou.lopNodeTypeCategory().nodeTypes()["rendermanrendersettings"].instances()
    x_offset = (len(rendersettings_in_scene)-1)*3

    rendersettings_node1.move([null_render_input.position()[0]+x_offset,null_render_input.position()[1]-3])
    configure_prim_node1.move([rendersettings_node1.position()[0],rendersettings_node1.position()[1]-1])
    restructure_scene_node1.move([rendersettings_node1.position()[0],rendersettings_node1.position()[1]-2])
    null_layer1.move([rendersettings_node1.position()[0],rendersettings_node1.position()[1]-3])
    render_rop1.move([rendersettings_node1.position()[0],rendersettings_node1.position()[1]-4])

    box_render.addItem(rendersettings_node1)
    box_render.addItem(configure_prim_node1)
    box_render.addItem(restructure_scene_node1)
    box_render.addItem(null_layer1)
    box_render.addItem(render_rop1)

    box_render.fitAroundContents()

def delete_layer(kwargs: dict[str, Any]) -> None:
    #-------------------------------------------------------------------------------#
    # Delete selected layer                                                         #
    # Clear all layers when "clear" button is pressed                               #
    #                                                                               #
    # kwargs = dict taken from the callbgack of the HDA                             #
    #-------------------------------------------------------------------------------#

    node = kwargs["node"]

    script_value = int(kwargs["script_value"])
    render_layers = node.parm("render_layers").eval()

    rendersettings_in_scene = hou.lopNodeTypeCategory().nodeTypes()["rendermanrendersettings"].instances()
    if rendersettings_in_scene == ():
        return

    rendersettings_in_scene = list(rendersettings_in_scene)
    rendersettings_len = len(rendersettings_in_scene)

    # check if layers have nodes associated or not
    valid_count_block = render_layers

    for i in range(render_layers):
        is_layer_block = bool(node.parm(f"is_layer{i}").eval())
        if is_layer_block == False:
            valid_count_block -= 1

    count_difference = valid_count_block - rendersettings_len

    # check if the user want to delete
    if count_difference > 0 :
        # "+" button
        return

    if script_value == 0:
        # CLEAR button
        # if there is no shot in the HDA
        print("clear layers")

        for rendersettings in rendersettings_in_scene:
            if rendersettings.name().endswith("_settings") == False:
                continue

            layer_name = rendersettings.name().replace("_settings", "")
            # destroy other nodes
            configure_prim_node = hou.node(f"/stage/{layer_name}_config")
            restructure_scene_node = hou.node(f"/stage/{layer_name}_reparent")
            null_layer = hou.node(f"/stage/{layer_name}_OUT")
            render_rop = hou.node(f"/stage/{layer_name}_RENDER")

            render_rop.destroy()
            null_layer.destroy()
            restructure_scene_node.destroy()
            configure_prim_node.destroy()

            # destroy rendersettings node
            rendersettings.destroy()

        return

    if count_difference < 0 and rendersettings_in_scene != []:
        # "-" button or "del" key

        for rendersettings in rendersettings_in_scene:
            # check all rendersettings nodes
            if rendersettings.name().endswith("_settings") == False:
                continue

            layer_name_node = rendersettings.name().replace("_settings", "")
            to_delete = True
            for i in range(render_layers):
                # check all parm blocks
                layer_name_block = node.parm(f"layer_name{i}").eval()
                is_layer_block = bool(node.parm(f"is_layer{i}").eval())

                if is_layer_block == False:
                    # if the layer doesn't have nodes associated
                    continue

                if layer_name_block == layer_name_node:
                    # if the nodes and the HDA have both the layer
                    to_delete = False
                    break

            if to_delete == True:
                # if the layer is in the nodes but not in the HDA, delete nodes
                print(f"delete {layer_name_node}")

                # destroy other nodes
                configure_prim_node = hou.node(f"/stage/{layer_name_node}_config")
                restructure_scene_node = hou.node(f"/stage/{layer_name_node}_reparent")
                null_layer = hou.node(f"/stage/{layer_name_node}_OUT")
                render_rop = hou.node(f"/stage/{layer_name_node}_RENDER")

                render_rop.destroy()
                null_layer.destroy()
                restructure_scene_node.destroy()
                configure_prim_node.destroy()

                # destroy rendersettings node
                rendersettings.destroy()

def update_layer_name(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Modify the name of a layer                                            #
    # Triggered when the name field is modified in the HDA                  #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#

    # set HDA parameters
    node = kwargs["node"]

    multiparm_index = int(kwargs["script_multiparm_index"])
    script_value = kwargs["script_value"]
    layer_name = node.parm(f"layer_name{multiparm_index}").eval()
    render_layers = node.parm("render_layers").eval()
    new_name = script_value

    # add number at the end of the layer name if the name already exist
    for layer_number in range(render_layers):
        name = node.parm(f"layer_old_name{layer_number}").eval()
        if new_name in name:
            final_digits = re.search(r'\d+$', name)
            if final_digits != None:
                final_digits = final_digits.group()
            if bool(final_digits) == False:
                new_name = f"{new_name}1"
            else:
                new_name = new_name.replace(final_digits, "")
                new_name = f"{new_name}{int(final_digits)+1}"
    new_name = new_name.replace(" ", "_")

    # apply name
    kwargs["parm"].set(new_name)
    node.parm(f"deadline_layer_name{multiparm_index}").set(new_name)

    # rename nodes and change render settings
    layer_old_name = node.parm(f"layer_old_name{multiparm_index}").eval()

    try:
        rendersettings_node1 = hou.node(f"/stage/{layer_old_name}_settings")
        rendersettings_node1.setName(f"{new_name}_settings")
        settings_node = hou.node(f"/stage/{layer_name}_settings")
        product_name = settings_node.parm("productName")

        # modify the path
        old_path = product_name.eval()
        old_path = old_path.replace("\\", "/")
        old_path_to_del = old_path.split("/03_Production")[0]
        old_path = old_path.replace(old_path_to_del, "$PRISM_JOB")
        old_path_to_del2 = old_path.split(".")[-2]
        old_path = old_path.replace(old_path_to_del2, "$F4")
        new_path = old_path.replace(layer_old_name, new_name)

        product_name.set(new_path)

        configure_prim_node1 = hou.node(f"/stage/{layer_old_name}_config")
        configure_prim_node1.setName(f"{new_name}_config")

        restructure_scene_node1 = hou.node(f"/stage/{layer_old_name}_reparent")
        restructure_scene_node1.setName(f"{new_name}_reparent")

        null_layer1 = hou.node(f"/stage/{layer_old_name}_OUT")
        null_layer1.setName(f"{new_name}_OUT")

        render_rop1 = hou.node(f"/stage/{layer_old_name}_RENDER")
        render_rop1.setName(f"{new_name}_RENDER")
    except AttributeError:
        pass

    node.parm(f"layer_old_name{multiparm_index}").set(new_name)

def update_version(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Modify the version of a layer                                         #
    # Triggered when the version field is modified in the HDA               #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#
    node = kwargs["node"]
    multiparm_index = int(kwargs["script_multiparm_index"])
    layer_name = node.parm(f"layer_name{multiparm_index}").eval()
    version = node.parm(f"version{multiparm_index}").eval()
    version = f"v{version:0{4}d}"

    settings_node = hou.node(f"/stage/{layer_name}_settings")
    product_name_parm = settings_node.parm("productName")

    # modify the path
    old_path = product_name_parm.eval()
    old_path = old_path.replace("\\", "/")
    old_path_to_del = old_path.split("/03_Production")[0]
    old_path = old_path.replace(old_path_to_del, "$PRISM_JOB")
    old_path_to_del2 = old_path.split(".")[-2]
    old_path = old_path.replace(old_path_to_del2, "$F4")
    to_replace = old_path.split("/")[-2]
    new_path = old_path.replace(to_replace, version)

    product_name_parm.set(new_path)

def update_type(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Modify the file type of a layer                                       #
    # Triggered when the file_type field is modified in the HDA             #
    #                                                                       #
    # kwargs = dict taken from the callbgack of the HDA                     #
    #-----------------------------------------------------------------------#
    node = kwargs["node"]
    multiparm_index = int(kwargs["script_multiparm_index"])
    layer_name = node.parm(f"layer_name{multiparm_index}").eval()

    # convert the layer type parm value
    layer_type_number = node.parm(f"layer_type{multiparm_index}").eval()
    if layer_type_number == 0:
        file_extension = "exr"
        product_type = "openexr"
        renderer = "HdPrmanLoaderRendererPlugin"# Rman RIS
    elif layer_type_number == 1:
        file_extension = "exr"
        product_type = "cryptomatte"
        renderer = "HdPrmanXpuLoaderRendererPlugin"# Rman XPU

    settings_node = hou.node(f"/stage/{layer_name}_settings")
    product_name_parm = settings_node.parm("productName")
    product_type_parm = settings_node.parm("productType")

    rop_node = hou.node(f"/stage/{layer_name}_RENDER")
    renderer_parm = rop_node.parm("renderer")

    # modify the path
    old_path = product_name_parm.eval()
    old_path = old_path.replace("\\", "/")
    old_path_to_del = old_path.split("/03_Production")[0]
    old_path = old_path.replace(old_path_to_del, "$PRISM_JOB")
    old_path_to_del2 = old_path.split(".")[-2]
    old_path = old_path.replace(old_path_to_del2, "$F4")
    to_replace = old_path.split(".")[-1]
    new_path = old_path.replace(to_replace, file_extension)

    product_name_parm.set(new_path)
    product_type_parm.set(product_type)
    renderer_parm.set(renderer)

def on_create(hda: Optional[hou.Node] = None, strict: bool = False, **kwargs: Any) -> None:
    #-----------------------------------------------------------------------#
    # Set studio environment variable to deadline scheduler                 #
    # Triggered when creating the node                                      #
    #                                                                       #
    #-----------------------------------------------------------------------#

    hda = hda or kwargs.get("node") or hou.pwd()
    try:
        _deadline().apply_farm_env(hda)
    except Exception as e:
        print(f"[{hda.path()}] farm env: {e}")
        if strict:
            raise