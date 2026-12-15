import maya.cmds as cmds

from DaisyTools.core.core import get_master_path, get_rig_file_info, LAYOUT_SCENE_GROUP
from DaisyTools.core.core import get_layout_rig_assets as get_layout_assets
from DaisyTools.setupAsset.maya.scene_loaders import reference_maya_scene
from DaisyTools.setupAsset.maya.shot.layout import MASTER_SHOT

# Rig product referenced in each shot department, RigH if the department is not listed
# The master of the product is referenced: same path whatever the rig version
RIG_SHOT_PRODUCTS = {
    "02_layout": "RigL",
}
DEFAULT_RIG_PRODUCT = "RigH"
# Everything in the MASTER shot stays low: it is the whole sequence in one scene
MASTER_RIG_PRODUCT = "RigL"

# ------------------------------------------------------------------------------ #
#                                 Rig references                                 #
# ------------------------------------------------------------------------------ #
#   Every asset of <defaultPrim>/scene in the layout is a rigged asset: the     #
#   master of its rig product is referenced at the root of the Maya scene.     #
#   Its namespace comes from its prim (April, Pufferfish_0,                     #
#   Pufferfish__Pufferfish_asset2): it is the link between the rig and the      #
#   layout, the anim export finds the prim back from it                         #
# ------------------------------------------------------------------------------ #

def get_layout_rig_assets(layout):
    #---------------------------------------------------------------------------#
    # List the rigged assets of the USD layout loaded in the scene              #
    # (see core.get_layout_rig_assets)                                          #
    #                                                                           #
    # layout = mayaUsdProxyShape of the layout (or None)                        #
    #                                                                           #
    # return a list of dicts {namespace, asset, asset_path, prim_path}          #
    #---------------------------------------------------------------------------#

    if not layout:
        return []

    import mayaUsd.ufe

    stage = mayaUsd.ufe.getStage(cmds.ls(layout, long=True)[0])
    assets = get_layout_assets(stage)
    if not assets:
        cmds.warning("No rigged asset under <defaultPrim>/%s in the layout: no rig to reference" % LAYOUT_SCENE_GROUP)
    return assets


def is_name_free(name):
    #--------------------------------------------------------------------------#
    # Check that a namespace can be given to a new reference as it is         #
    # An empty namespace (left by a removed rig) is deleted to free the name  #
    # A node with the same name blocks it: Maya would rename the namespace    #
    # (April -> April1) without telling                                       #
    #                                                                          #
    # name = namespace to check                                                #
    #                                                                          #
    # return True if the reference will get exactly this namespace            #
    #--------------------------------------------------------------------------#

    if cmds.namespace(exists=":" + name):
        if cmds.namespaceInfo(":" + name, listNamespace=True):
            return False
        cmds.namespace(removeNamespace=":" + name)
        print("Removed empty namespace: %s" % name)
    return not cmds.ls(name)


def get_scene_rigs(core):
    #-------------------------------------------------------------------------#
    # List the rigs already referenced in the scene (top references only)     #
    #                                                                         #
    # core = Prism core                                                       #
    #                                                                         #
    # return a tuple (set of the namespaces of the rigs,                      #
    #                 set of the assets of the rigs without namespace)        #
    #-------------------------------------------------------------------------#

    namespaces, legacy = set(), set()
    for path in cmds.file(query=True, reference=True) or []:
        try:
            namespace = cmds.referenceQuery(path, namespace=True).lstrip(":")
        except RuntimeError:
            continue
        if namespace:
            namespaces.add(namespace)
            continue
        # Rig referenced without namespace by an older import
        asset, _ = get_rig_file_info(core, cmds.referenceQuery(path, filename=True, withoutCopyNumber=True))
        if asset:
            legacy.add(asset)
    return namespaces, legacy


def reference_rig_scenes(core, info, layout=None):
    #------------------------------------------------------------------------#
    # Reference the master of the rig product of every rigged asset of the   #
    # layout, at the root of the scene, with the name of its prim as         #
    # namespace. The master keeps one path: a new rig version updates the    #
    # shots at their next opening, with their anim and namespaces            #
    # The rigs already in the scene are kept: a new click of the import      #
    # button only adds the assets added to the layout since                  #
    # The rig product depends on the department (RigL in layout, RigH else), #
    # and is always RigL in the MASTER shot                                  #
    #                                                                        #
    # core = Prism core                                                      #
    # info = dict returned by get_entity_info()                              #
    # layout = mayaUsdProxyShape of the layout (or None)                     #
    #                                                                        #
    # return the list of referenced scene paths                              #
    #------------------------------------------------------------------------#

    if info["entity"].get("shot") == MASTER_SHOT:
        rig_product = MASTER_RIG_PRODUCT
    else:
        rig_product = RIG_SHOT_PRODUCTS.get(info["department"], DEFAULT_RIG_PRODUCT)

    namespaces, legacy = get_scene_rigs(core)
    referenced, missing, blocked = [], [], []
    for item in get_layout_rig_assets(layout):
        instance, asset = item["namespace"], item["asset"]
        if instance in namespaces:
            continue
        if asset in legacy:
            # Already there without namespace: a second rig would collide with it
            cmds.warning("%s is referenced without namespace: not referenced again as %s" % (asset, instance))
            blocked.append(instance)
            continue
        if not is_name_free(instance):
            cmds.warning("The name %s is already used in the scene: rig not referenced" % instance)
            blocked.append(instance)
            continue

        entity = {"type": "asset", "asset_path": item["asset_path"], "asset": asset}
        scene = get_master_path(core, entity, rig_product)
        if not scene:
            cmds.warning("No %s master published for %s" % (rig_product, asset))
            missing.append(asset)
            continue

        if reference_maya_scene(scene, namespace=instance) is not None:
            namespaces.add(instance)
            referenced.append(scene)

    messages = []
    if missing:
        messages.append("No %s master published for:\n%s" % (rig_product, "\n".join(sorted(set(missing)))))
    if blocked:
        messages.append("Not referenced, the name is already used in the scene:\n%s" % "\n".join(blocked))
    if messages:
        core.popup("\n\n".join(messages), title="Daisy import", severity="warning")

    return referenced
