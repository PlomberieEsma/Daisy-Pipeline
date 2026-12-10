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
from DaisyTools.core.dcc.launcher import get_dcc
from DaisyTools.setupAsset.maya.setup_geo import setup_geo, geo_is_complete
import json, os, re

#path to the export usd parameters which are stocked in a json file
_pkg_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(_pkg_root, "lib", "usdParamsExport.json"), "r") as f:
    usdExportParams = json.load(f)

#pipeline-wide settings (extensions, limits, ...) stocked in config.json
with open(os.path.join(_pkg_root, "lib", "config.json"), "r", encoding="utf-8") as f:
    daisyConfig = json.load(f)

USD_FILE_FORMAT = daisyConfig["global"]["usd_file_format"]
USD_CAM_KEYFRAMES = "daisy:cameraKeyframes"
#product holding one .mb per DaisyCam, published by the MASTER shot and imported
#by each shot of the sequence (see saveas/exportCamera.py)
CAMERA_PRODUCT = "Camera"
CAMERA_RIG_PREFIX = "DaisyCam"
MASTER_SHOT = "MASTER"
#rig products published by the rig tasks of each asset (product named as the task):
#the shots reference their master, which keeps one path whatever the rig version
RIG_PRODUCTS = ("RigL", "RigH")
#group of the layout holding the rigged assets (chars and props): <defaultPrim>/scene
LAYOUT_SCENE_GROUP = "scene"
#prim of the asset USD in the layout: <asset>_asset, <asset>_asset2, ...
ASSET_PRIM_PATTERN = re.compile(r"^(.+)_asset(\d*)$")
#asset path in the path of the asset USD: .../Assets/<Char/April>/Export/USD/...
ASSET_PATH_PATTERN = re.compile(r"[/\\]Assets[/\\](.+?)[/\\]Export[/\\]")
#between the group and the asset prim in the namespace of an extra asset prim of a group
NAMESPACE_SEPARATOR = "__"


def get_core():
    
    #import Prism Pipeline and pcore without UI
    
    try:
        # pyrefly: ignore [missing-import]
        import PrismInit
        core = PrismInit.pcore if getattr(PrismInit, "pcore", None) else PrismInit.prismInit(prismArgs=["noUI"])
    except Exception as e:
        print(f"[Daisy] Prism not found. Please check that Prism is installed and configured correctly. Error: {e}")
        return None
    return core

    #To use it import the fonction in other modules using "from Daisy_Pipe.DaisyTools.core.core import get_core" then execute with "core = get_core()"
    #You can then use core.exampleOfPrismFonction to call prism fonction


def find_or_create_entity_group(group_name):

    #Find the top-level group named after the entity/default_prim, or create it and
    #parent any loose top-level content into it (used for generic whole-scene export)

    # pyrefly: ignore [missing-import]
    import maya.cmds as cmds

    group_path = "|" + group_name
    if cmds.objExists(group_path) and cmds.nodeType(group_path) == "transform":
        return group_path

    group_path = "|" + cmds.group(empty=True, name=group_name)

    topNodes = [
        n for n in cmds.ls(assemblies=True, long=True)
        if n.split("|")[-1] not in ("persp", "top", "front", "side") and n != group_path
    ]
    if topNodes:
        cmds.parent(topNodes, group_path)

    return group_path


def create_selection_set(selectedobj, set_name):
    
    #Create maya quick selection set from selected objects

    # pyrefly: ignore [missing-import]
    import maya.cmds as cmds

    if cmds.objExists(set_name) and cmds.nodeType(set_name) == "objectSet":
        cmds.delete(set_name)
        
    #If selection set already existe we delete it to recreate a new one with the same name

    set_name = cmds.sets(selectedobj, name=set_name)

    return set_name


#Maps the "Subdivision Method" combo labels (state UI) to the real mayaUSDExport
#"defaultMeshScheme" flag values
SUBDIVISION_METHOD_MAP = {
    "Catmull-Clark": "catmullClark",
    "Bilinear": "bilinear",
    "Loop": "loop",
    "None": "none",
}


def write_usd(preset_name, file_path, default_prim="", selection_only=True, overrides=None, frame_range=None, is_shot=False, is_animation=False):

    #Write usd using mayaUsdPlugin if launched inside maya
    #overrides: dict of extra/override mayaUSDExport flags (e.g. from the state UI)
    #frame_range: (start, end) tuple/list to export an animated frameRange, or None for a static export

    dcc = get_dcc() #get in which dcc software the code is being executed (ex: Maya, Houdini)

    if dcc == "maya": #if we are in Maya we execute this code
        # pyrefly: ignore [missing-import]
        import maya.cmds as cmds

        if not cmds.pluginInfo("mayaUsdPlugin", q=True, loaded=True):
            cmds.loadPlugin("mayaUsdPlugin")

            #check if mayaUsdPlugin is loaded, if not we load it

        config = dict(usdExportParams["common"]) #get default export parameters from json file

        if preset_name in usdExportParams["presets"]:
            config.update(usdExportParams["presets"][preset_name])
        #departments without a dedicated preset just use the common export settings

        config["file"] = file_path
        config["defaultPrim"] = default_prim
        config["selection"] = True

        if overrides:
            config.update(overrides)

        if frame_range:
            config["frameRange"] = list(frame_range)

        if preset_name == "mod":

            root_exists = cmds.objExists("|" + default_prim) and cmds.nodeType("|" + default_prim) == "transform"

            if not root_exists or not geo_is_complete("|" + default_prim):
                master_grp = setup_geo(default_prim=default_prim)
                print(f"{master_grp} setup")
            else:
                master_grp = "|" + default_prim

            geo_set_name = default_prim + "_geoSet"
            existing_set = cmds.objExists(geo_set_name) and cmds.nodeType(geo_set_name) == "objectSet"

            if selection_only and existing_set:
                #the export selection set already exists: reuse it instead of the live viewport selection
                selection = cmds.sets(geo_set_name, query=True) or []
                if not selection:
                    raise RuntimeError(f"The selection set '{geo_set_name}' exists but is empty.")
                cmds.select(selection, replace=True)
            elif selection_only:
                selection = cmds.ls(selection=True, long=True)
                if not selection:
                    raise RuntimeError(
                        "No geometry selected: select the nodes to "
                        "export before running the USD export."
                    )
                if not is_shot and not is_animation:
                    #no set yet: build it from the geo added to the Maya Objects list, for reuse next time
                    #animation exports never author the set - they only reuse an existing one
                    create_selection_set(selection, geo_set_name)
            else:
                cmds.select(master_grp)
                selection = [master_grp]
                if not is_shot and not is_animation:
                    create_selection_set(selection, geo_set_name)

        else:
            #generic departments: no dedicated geo hierarchy, just export whatever is selected
            if selection_only:
                selection = cmds.ls(selection=True, long=True)
                if not selection:
                    raise RuntimeError(
                        "No geometry selected: select the nodes to "
                        "export before running the USD export."
                    )
            else:
                group_path = find_or_create_entity_group(default_prim)
                cmds.select(group_path, replace=True)

        # namespaces must never be baked into exported USD prim paths, for
        # either assets or shots - enforce this unconditionally regardless
        # of preset
        config["stripNamespaces"] = True

        cmds.mayaUSDExport(**config)

def resolve_root_prim(layer_path, wanted=""):

    #Return the name of the root prim actually present in a usd file:
    #the wanted name if it exists, else the file's defaultPrim, else its only root prim

    from pxr import Sdf, Usd

    layer = Sdf.Layer.FindOrOpen(layer_path)
    if layer is None:
        raise RuntimeError(f"Could not open {layer_path}")

    roots = [p.name for p in layer.rootPrims]

    #a layer carrying only subLayers is legitimate - that is what create_master writes,
    #and what the usd rop writes when it keeps its sublayers. Its prims only exist on
    #the composed stage, so compose it. GetAllChildren, not GetChildren: an overlay
    #layer holds "over" prims, which the default predicate filters out.
    #LoadNone keeps payloads out: only the root prim names are needed
    if layer.subLayerPaths and (not roots or (wanted and wanted not in roots)):
        stage = Usd.Stage.Open(layer, Usd.Stage.LoadNone)
        roots += [p.GetName() for p in stage.GetPseudoRoot().GetAllChildren() if p.GetName() not in roots]

    if wanted in roots:
        return wanted
    if layer.defaultPrim and layer.defaultPrim in roots:
        return layer.defaultPrim

    file_name = os.path.basename(layer_path)

    #empty export: the rop succeeded but wrote stage metadata only. Checked before the
    #single root case, otherwise an empty file is reported as having "several" roots
    if not roots:
        orphan = f" Its defaultPrim '{layer.defaultPrim}' points at nothing." if layer.defaultPrim else ""
        raise RuntimeError(
            f"{file_name} contains no prim: the export is empty, only stage metadata was written.{orphan}"
        )

    if len(roots) == 1:
        return roots[0]

    #defaultPrim set but missing: the root group was renamed between two versions
    if layer.defaultPrim:
        raise RuntimeError(
            f"{file_name}: its defaultPrim '{layer.defaultPrim}' matches none of the root prims {roots}, "
            f"and none is named '{wanted}': rename the root group or fix the defaultPrim."
        )

    #several roots: a master can only sublayer one of them
    raise RuntimeError(
        f"{file_name} has several root prims {roots} and none is named '{wanted}': "
        f"group the export under a single root."
    )

def get_master_path(core, entity, product):

    #Return the preferred file of the master version of a Prism product
    #(e.g. the layout assembly of a shot), or None if the product has no master

    versions = core.products.getVersionsFromProduct(entity, product)
    master = next((v for v in versions if v.get("version") == "master"), None)
    if not master:
        return None
    return core.products.getPreferredFileFromVersion(master)

def get_rig_file_info(core, path):

    #Return (asset, rig product) of a rig file referenced in a shot: the master of a
    #rig product, or the rig work scene referenced by the older imports.
    #(None, None) if the file is not a rig

    data = core.products.getProductDataFromFilepath(path) or {}
    product = data.get("product")
    if product not in RIG_PRODUCTS:
        data = core.getScenefileData(path) or {}
        product = data.get("task")
    if product not in RIG_PRODUCTS:
        return None, None
    asset = data.get("asset") or (data.get("asset_path") or "").replace("\\", "/").split("/")[-1]
    return asset or None, product

def get_prim_asset_path(prim):

    #Return the Prism asset path (e.g.: Char/April) referenced by an asset prim of the
    #layout, read in its references (also through an internal reference), or None

    for spec in prim.GetPrimStack():
        refs = spec.referenceList
        for ref in list(refs.explicitItems) + list(refs.prependedItems) + list(refs.appendedItems):
            match = ASSET_PATH_PATTERN.search(ref.assetPath or "")
            if match:
                return match.group(1).replace("\\", "/")
    return None

def get_layout_rig_assets(stage):

    #List the rigged assets of a layout stage: the asset prims under <defaultPrim>/scene.
    #A rig is linked to its prim by its namespace. Both layouts of several copies are read:
    #  scene/April/April_asset                  -> April
    #  scene/Pufferfish/Pufferfish_asset2       -> Pufferfish__Pufferfish_asset2
    #  scene/Pufferfish_0/Pufferfish_asset      -> Pufferfish_0 (instance of an inactive
    #                                              scene/Pufferfish, which is skipped)
    #Return a list of dicts {namespace, asset, asset_path, prim_path}, prim_path relative
    #to the defaultPrim (e.g.: scene/Pufferfish_0/Pufferfish_asset), in the USD order

    from pxr import Usd

    root = stage.GetDefaultPrim() if stage else None
    scene = root.GetChild(LAYOUT_SCENE_GROUP) if root else None
    if not scene:
        return []

    # children of the instances (Pufferfish_0) are instance proxies
    predicate = Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate)
    assets = []
    # GetChildren skips the inactive prims (the source of the instances)
    for group in scene.GetChildren():
        for prim in group.GetFilteredChildren(predicate):
            match = ASSET_PRIM_PATTERN.match(prim.GetName())
            if not match:
                continue
            asset_path = get_prim_asset_path(prim)
            asset = asset_path.split("/")[-1] if asset_path else None
            # the prim must be named as the asset it references (skips __class__, set_dress...)
            if not asset or match.group(1) != asset:
                continue
            namespace = group.GetName()
            if prim.GetName() != asset + "_asset":
                namespace += NAMESPACE_SEPARATOR + prim.GetName()
            assets.append({
                "namespace": namespace,
                "asset": asset,
                "asset_path": asset_path,
                "prim_path": "%s/%s/%s" % (LAYOUT_SCENE_GROUP, group.GetName(), prim.GetName()),
            })
    return assets

def get_master_shot_entity(entity):

    #Return the entity of the MASTER shot of the same sequence

    master = {"type": "shot", "sequence": entity["sequence"], "shot": MASTER_SHOT}
    if "episode" in entity:
        master["episode"] = entity["episode"]
    return master

def get_camera_file(core, entity, extension=".mb"):

    #Return the camera file published for a shot, or None if there is none.
    #The Camera product holds one file per DaisyCam of the sequence, so the master
    #version is a folder: the file of the shot is the one its name ends with.
    #The shot's own product comes first, the MASTER one is the fallback, as the
    #layout does in get_layout (saveas/exportShotAnim.py)

    shot = entity.get("shot")
    if not shot:
        return None

    suffix = "_%s%s" % (shot, extension)
    entities = [entity]
    if shot != MASTER_SHOT:
        entities.append(get_master_shot_entity(entity))

    for candidate in entities:
        master_path = get_master_path(core, candidate, CAMERA_PRODUCT)
        if not master_path:
            continue
        folder = os.path.dirname(master_path)
        for name in sorted(os.listdir(folder)):
            if name.endswith(suffix):
                return os.path.join(folder, name)

    return None

def get_source_scene(core, product_path):

    #Return the scene a product was published from: the cache path data first,
    #then the versioninfo of the version. None if neither knows it

    data = core.paths.getCachePathData(product_path) or {}
    src = data.get("sourceScene")
    if src:
        return src

    info_path = core.products.getVersionInfoPathFromProductFilepath(product_path)
    if info_path and os.path.exists(info_path):
        return core.getConfig("sourceScene", configPath=info_path)
    return None

def create_master(file_path, master_path, default_prim="", frame_range=None):

    #Create a master usd file with sublayer pointing to the lastest version of the entity usd file

    from pxr import Usd, Sdf #import Usd and Sdf library from Pxr

    default_prim = resolve_root_prim(file_path, default_prim)

    start_frame, end_frame = frame_range if frame_range else (1, 1)

    #store the sublayer path relative to the master file so the project stays
    #portable across drives/machines instead of baking in an absolute path
    try:
        relative_file_path = os.path.relpath(file_path, os.path.dirname(master_path)).replace("\\", "/")
        if not relative_file_path.startswith("."):
            relative_file_path = "./" + relative_file_path
    except ValueError:
        # Disques différents : pas de relatif possible, on garde l'absolu
        print(f"create_master: no relative path possible between {file_path} and {master_path}")
        relative_file_path = file_path.replace("\\", "/")

    if not os.path.exists(master_path): #check if master usd file already exists if not we create it

        master_stage = Usd.Stage.CreateNew(master_path) #create new master usd file
        root_layer = master_stage.GetRootLayer() #get root layer of master usd file

        root_layer.defaultPrim = default_prim #set default prim
        root_layer.startTimeCode = start_frame #set start time code
        root_layer.endTimeCode = end_frame #set end time code
        master_stage.SetMetadata("metersPerUnit", 0.01) #set meters per unit

        root_layer.subLayerPaths.append(relative_file_path) #append relative file path to sublayer paths

        root_layer.Save()

        print(f"File created: {master_path}")

    else: #if master usd file already exists we update the sublayer paths and framerange
        layer = Sdf.Layer.FindOrOpen(master_path) #find master usd file

        layer.subLayerPaths.clear() #clear sublayer paths
        layer.subLayerPaths.append(relative_file_path) #append relative file path to sublayer paths

        if default_prim:
            layer.defaultPrim = default_prim

        layer.startTimeCode = start_frame #keep the framerange in sync with the current export
        layer.endTimeCode = end_frame

        layer.Save() #save master usd file

        print(f"SubLayer updated: {master_path}")


def create_master_clips(frame_paths, frame_range, clips_path, default_prim=""):

    from pxr import Sdf, UsdUtils

    start_frame, end_frame = frame_range
    frames = list(range(int(start_frame), int(end_frame) + 1))

    for frame, frame_path in zip(frames, frame_paths):
        promote_defaults_to_time_samples(frame_path, frame)

    base = os.path.splitext(clips_path)[0]
    for p in (clips_path, base + ".topology.usda", base + ".manifest.usda"):
        if os.path.exists(p):
            os.remove(p)

    #the entity name isn't always the real root prim (Maya selection exports
    #keep the Maya node names), so use the root prim actually in the frames
    prim_name = resolve_root_prim(frame_paths[0], default_prim)

    result = Sdf.Layer.CreateNew(clips_path)
    UsdUtils.StitchClips(result, frame_paths, Sdf.Path("/" + prim_name), float(start_frame), float(end_frame))

    result.defaultPrim = prim_name
    result.pseudoRoot.SetInfo("metersPerUnit", 0.01)
    result.Save()

    print(f"Clips file created: {clips_path}")

    return clips_path

def houdini_relative_path(file_path, env_var="$PRISM_JOB"):
    if not file_path:
        return file_path

    project_path = get_core().projectPath

    norm_file = os.path.normpath(file_path).replace("\\", "/")
    norm_project = os.path.normpath(project_path).replace("\\", "/").rstrip("/")

    if norm_file.lower() == norm_project.lower():
        return env_var

    if norm_file.lower().startswith(norm_project.lower() + "/"):
        return env_var + norm_file[len(norm_project):]

    return norm_file

def promote_defaults_to_time_samples(frame_path, frame):

    #Value Clips only read time samples: any value Houdini wrote as a default
    #in a per-frame file is ignored. Convert those defaults into a time sample
    #at the file's frame so the clip actually animates.

    from pxr import Sdf

    layer = Sdf.Layer.FindOrOpen(frame_path)
    if layer is None:
        return

    to_promote = []

    def visit(path):
        if not path.IsPropertyPath():
            return
        spec = layer.GetAttributeAtPath(path)
        if spec is None or not spec.HasDefaultValue():
            return
        if spec.variability == Sdf.VariabilityUniform:
            return
        if layer.GetNumTimeSamplesForPath(path):
            return
        to_promote.append((path, spec.default))

    layer.Traverse(Sdf.Path.absoluteRootPath, visit)

    for path, value in to_promote:
        layer.SetTimeSample(path, float(frame), value)

    if to_promote:
        layer.Save()