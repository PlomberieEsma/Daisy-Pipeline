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
import json, os
from time import perf_counter
from typing import Any
from pxr import Usd, UsdGeom # type: ignore
from Scripts.DaisyTools.core.core import get_core
from Scripts.DaisyTools.core.get_entity_info import get_entity_info
from Scripts.DaisyTools.template_scripts.create_toolbox import create_toolbox

print("execute template_set_dress.py\n\n")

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

env_var_path = f"$PRISM_JOB/03_Production/Shots/{seq_and_sht_name}"

node_position = [0,0]

#get variables from config.json
config_file_path = f"{project_path}/00_Pipeline/Plugins/Daisy_Pipe/Scripts/DaisyTools/lib/config.json"
with open(config_file_path, mode="r", encoding="utf-8") as read_file:
    config_file = json.load(read_file)

usd_file_format = config_file["global"]["usd_file_format"]

##########################################################################################################################################
#=========================================================== SET FUNCTIONS ===============================================================
##########################################################################################################################################

def nodes_general():
    #-------------------------------------------------------------------------------#
    # This function creates the houdini node template for a general purpose         #
    # return the list of all nodes in a dictionary                                  #
    #-------------------------------------------------------------------------------#

    start_counter = perf_counter()

    # delete the HDA node to avoid it to influence the layout
    node_template = hou.node("/stage/create_template1")
    node_template.destroy()

    node_list = {}


    #-------------------------------- create nodes ---------------------------------#
    lopnet = hou.node("/stage")

    import_shot1 = lopnet.createNode("Daisy::daisy_import")
    import_shot1.setName("import_shot1")
    import_shot1.parm("layerbreak").set(0)
    import_shot1.parm("mayascale").set(0)

    sop_create1 = lopnet.createNode("sopcreate")
    sop_create1.setName("sop_create1")
    sop_create1.setInput(0, import_shot1)

    daisy_export1 = lopnet.createNode("Daisy::daisy_export::1.0")
    daisy_export1.setName("daisy_export1")
    daisy_export1.setInput(0, sop_create1)
    daisy_export1.parm("mayascale").set(0)
    daisy_export1.parm("defaultprim").set(f"/{seq_and_sht_name}")
    daisy_export1.parm("metersperunit").set(1)

    sticky_note1 = lopnet.createStickyNote()
    sticky_note1.setText("You need to chose a task to import\nSelect the import node, click on \"Browse Asset\" and chose what you want")

    node_list.update({
        "import_shot1": import_shot1,
        "sop_create1": sop_create1,
        "daisy_export1": daisy_export1,
        "sticky_note1": sticky_note1
    })

    #-------------------------------- arange nodes ---------------------------------#
    lopnet.layoutChildren()

    node_list["sop_create1"].move([0, -3])
    node_list["daisy_export1"].move([0, -6])
    node_list["sticky_note1"].move([-5, -1])

    node_list["import_shot1"].setSelected(1, clear_all_selected=True)

    elapsed_counter = perf_counter() - start_counter
    print(f"\n\nTotal time: {elapsed_counter:.2f} seconds")

    return node_list
