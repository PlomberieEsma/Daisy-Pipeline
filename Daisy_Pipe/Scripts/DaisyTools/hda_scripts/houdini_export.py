import hou, os, re, time
from types import ModuleType
from typing import Any, Optional
from pxr import Sdf, Vt
from Scripts.DaisyTools.core.core import get_core, houdini_relative_path, USD_FILE_FORMAT, create_master, create_master_clips, USD_CAM_KEYFRAMES, resolve_root_prim
from Scripts.DaisyTools.core.get_entity_info import get_entity_info
from Scripts.DaisyTools.core.version_cleanup import check_version_limit_for_output
from Scripts.DaisyTools.core.dcc.launcher import get_main_window

PROXY_WEDGE = "proxy"
FILE_PER_FRAME = "fileperframe"
FRAME_TOKEN = ".$F4"

CAMERA_NODE_NAME = re.compile(r"^DaisyCam_sq\d+_sh\d+_camShape$")

NEXT_VERSION_PARM = "versions"
VERSION_NUM_PARM = "selectedversion"

DAISY_IMPORT_TYPE = "daisy_import"
LAYER_BREAK_TYPE = "layerbreak"
LAYER_BREAK_PARM = "layerbreak"
STRIP_PARM = "striplayerbreaks"
SAVE_STYLE_PARM = "savestyle"


# ---------- Version ----------

def _selected_version(hda: hou.Node) -> Optional[str]:
    #-----------------------------------------------------------------------#
    # Return the version chosen on the HDA                                  #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # returns None when Prism has to take the next available version        #
    #-----------------------------------------------------------------------#

    if hda.parm(NEXT_VERSION_PARM).evalAsInt():
        return None
    num = max(1, hda.parm(VERSION_NUM_PARM).evalAsInt())
    padding = getattr(get_core(), "versionPadding", 4)
    return f"v{num:0{padding}d}"


# ---------- Paths ----------

def _product_path(extension: str, version: Optional[str], wedge: Optional[str] = None) -> str:
    #-----------------------------------------------------------------------#
    # Generate the Prism product path of the current entity and task        #
    #                                                                       #
    # extension = file extension, with or without the dot                   #
    # version = version name (ex: v0001), None for the next available       #
    # wedge = optional wedge name (ex: proxy)                               #
    #-----------------------------------------------------------------------#

    info = get_entity_info()
    kwargs = dict(
        entity=info["entity"],
        task=info["task"],
        extension=f".{extension.lstrip('.')}",
        version=version,
        location="global",
    )
    if wedge:
        kwargs["wedge"] = wedge
    return get_core().products.generateProductPath(**kwargs)


def create_path(hda: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Build the export path of the main file, relative to the hip           #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    extension = hda.parm("extension").evalAsString()
    return houdini_relative_path(_product_path(extension, _selected_version(hda)))


def create_master_path(hda: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Build the path of the master file                                     #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    return _product_path(USD_FILE_FORMAT, "master")


def create_proxy_path(hda: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Build the export path of the proxy file, relative to the hip          #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    extension = hda.parm("extension").evalAsString()
    return houdini_relative_path(_product_path(extension, _selected_version(hda), wedge=PROXY_WEDGE))


def create_proxy_master_path(hda: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Build the path of the proxy master file                               #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    base, ext = os.path.splitext(create_master_path(hda))
    return f"{base}_{PROXY_WEDGE}{ext}"


MASTER_PATH_BUILDERS = {
    "masterpath": create_master_path,
    "proxymasterpath": create_proxy_master_path,
}


def has_proxy_input(hda: hou.Node) -> bool:
    #-----------------------------------------------------------------------#
    # Check if something is connected to the second input (proxy)           #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    inputs = hda.inputs()
    return len(inputs) > 1 and inputs[1] is not None


def _get_frame_range(hda: hou.Node) -> Optional[tuple[int, int]]:
    #-----------------------------------------------------------------------#
    # Return the (start, end) frame range of the export                     #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # returns None when the node exports a single frame                     #
    #-----------------------------------------------------------------------#

    if hda.parm("trange").evalAsInt() == 0:
        return None
    return (int(round(hda.parm("f1").eval())), int(round(hda.parm("f2").eval())))


def is_file_per_frame(hda: hou.Node) -> bool:
    #-----------------------------------------------------------------------#
    # Check if the export writes one file per frame                         #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    frame_range = _get_frame_range(hda)
    if not frame_range or frame_range[0] == frame_range[1]:
        return False
    return hda.parm("animationtype").evalAsString() == FILE_PER_FRAME


def _with_frame_token(path: str, per_frame: bool) -> str:
    #-----------------------------------------------------------------------#
    # Add the frame token to the path when exporting one file per frame     #
    #                                                                       #
    # path = export path                                                    #
    # per_frame = True when the export is file per frame                    #
    #-----------------------------------------------------------------------#

    if not per_frame:
        return path
    base, ext = os.path.splitext(path)
    return f"{base}{FRAME_TOKEN}{ext}"


def _base_path(hda: hou.Node, parm_name: str) -> str:
    #-----------------------------------------------------------------------#
    # Return the path of a parm without frame token, variables expanded     #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # parm_name = name of the path parm                                     #
    #-----------------------------------------------------------------------#

    raw = hda.parm(parm_name).unexpandedString().replace(FRAME_TOKEN, "")
    return hou.text.expandString(raw)


def _master_path(hda: hou.Node, master_parm: str) -> str:
    #-----------------------------------------------------------------------#
    # Return the master path, rebuild it if the parm is empty               #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # master_parm = name of the master path parm                            #
    #-----------------------------------------------------------------------#

    path = hda.parm(master_parm).eval()
    if not path:
        path = MASTER_PATH_BUILDERS[master_parm](hda)
        _set_path(hda.parm(master_parm), path)
    return path


def _set_path(parm: hou.Parm, value: str) -> None:
    #-----------------------------------------------------------------------#
    # Write a path in a parm, removing any expression or keyframe on it     #
    #                                                                       #
    # parm = parm to write                                                  #
    # value = path to set                                                   #
    #-----------------------------------------------------------------------#

    parm.deleteAllKeyframes()
    parm.set(value.replace("\\", "\\\\"))


def update_path(hda: Optional[hou.Node] = None, strict: bool = False, **kwargs: Any) -> None:
    #-----------------------------------------------------------------------#
    # Update every path parm of the HDA and the Deadline environment        #
    #                                                                       #
    # hda = Daisy Export node, taken from kwargs or the context if None     #
    # strict = raise the errors instead of only printing them               #
    #-----------------------------------------------------------------------#

    hda = hda or kwargs.get("node") or hou.pwd()
    for name in ("path", "masterpath", "proxypath", "proxymasterpath"):
        hda.parm(name).deleteAllKeyframes()
    try:
        per_frame = is_file_per_frame(hda)

        _set_path(hda.parm("path"), _with_frame_token(create_path(hda), per_frame))
        _set_path(hda.parm("masterpath"), create_master_path(hda))

        if has_proxy_input(hda):
            _set_path(hda.parm("proxypath"), _with_frame_token(create_proxy_path(hda), per_frame))
            _set_path(hda.parm("proxymasterpath"), create_proxy_master_path(hda))
        else:
            for name in ("proxypath", "proxymasterpath"):
                _set_path(hda.parm(name), "")
    except Exception as e:
        print(f"[{hda.path()}] update_path: {e}")
        if strict:
            raise

    try:
        _deadline().apply_farm_env(hda)
    except Exception as e:
        print(f"[{hda.path()}] farm env: {e}")
        if strict:
            raise


def _frame_paths(hda: hou.Node, file_parm: str) -> list[str]:
    #-----------------------------------------------------------------------#
    # Return the path of every frame file of the export                     #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # file_parm = name of the path parm                                     #
    #-----------------------------------------------------------------------#

    start, end = _get_frame_range(hda)
    parm = hda.parm(file_parm)
    return [parm.evalAtFrame(frame) for frame in range(int(start), int(end) + 1)]


# ---------- USD cache ----------

def _reload_layers(paths: list[str]) -> None:
    #-----------------------------------------------------------------------#
    # Reload the USD layers from disk so Houdini drops its cached version   #
    #                                                                       #
    # paths = list of layer paths                                           #
    #-----------------------------------------------------------------------#

    for path in paths:
        if not path:
            continue
        layer = Sdf.Layer.Find(path)
        if layer:
            try:
                layer.Reload(force=True)
            except Exception as e:
                print(f"reload {path}: {e}")


# ---------- Validation ----------

def _parm_value(node: hou.Node, name: str, default: Any = None) -> Any:
    #-----------------------------------------------------------------------#
    # Evaluate a parm, or return a default if it is missing or fails        #
    #                                                                       #
    # node = node holding the parm                                          #
    # name = parm name                                                      #
    # default = value returned when the parm cannot be evaluated            #
    #-----------------------------------------------------------------------#

    parm = node.parm(name)
    if parm is None:
        return default
    try:
        return parm.eval()
    except hou.Error:
        return default


def _on_off(value: Any) -> str:
    #-----------------------------------------------------------------------#
    # Return a toggle value as text (ON, OFF or unknown)                    #
    #                                                                       #
    # value = toggle value, None when unknown                               #
    #-----------------------------------------------------------------------#

    return "unknown" if value is None else ("ON" if value else "OFF")


def _stripping_nodes(hda: hou.Node) -> tuple[list[str], list[str]]:
    #-----------------------------------------------------------------------#
    # Find the upstream nodes that can empty the exported file              #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # returns the Daisy Import nodes with Layer Break on, and the           #
    # Layer Break nodes, as two lists of paths                              #
    #-----------------------------------------------------------------------#

    try:
        ancestors = hda.inputAncestors()
    except hou.Error:
        return [], []

    imports, breaks = [], []
    for node in ancestors:
        if node.isInsideLockedHDA():
            continue
        type_name = node.type().name()
        if DAISY_IMPORT_TYPE in type_name:
            if _parm_value(node, LAYER_BREAK_PARM, 0):
                imports.append(node.path())
        elif type_name == LAYER_BREAK_TYPE:
            breaks.append(node.path())
    return imports, breaks


def _empty_export_hint(hda: hou.Node) -> str:
    #-----------------------------------------------------------------------#
    # Build the message explaining why an export may be empty               #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    imports, breaks = _stripping_nodes(hda)

    lines = []
    if imports:
        lines.append("Daisy Import nodes with 'Layer Break' on upstream:")
        lines += [f"  - {path}" for path in imports]
        lines.append("Turn off their 'Layer Break' toggle (Advanced Settings) and export again.")
    if breaks:
        lines.append("Layer Break nodes upstream:")
        lines += [f"  - {path}" for path in breaks]
    if not imports and not breaks:
        lines.append(
            "No layer break upstream: check the node wired into Daisy Export, a Prune or a "
            "Configure Layer can empty the stage too."
        )

    lines.append(
        f"Write settings of this export: 'Strip Layers Above Layer Breaks' = "
        f"{_on_off(_parm_value(hda, STRIP_PARM))}, 'Save Style' = "
        f"{_parm_value(hda, SAVE_STYLE_PARM) or 'unknown'}."
    )
    return "\n".join(lines)


def _export_error(hda: hou.Node, path: str, error: Exception) -> str:
    #-----------------------------------------------------------------------#
    # Return the error message, with a hint if the exported file is empty   #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # path = exported file                                                  #
    # error = error raised while checking the file                          #
    #-----------------------------------------------------------------------#

    layer = Sdf.Layer.Find(path)
    if layer is not None and not layer.rootPrims and not layer.subLayerPaths:
        return f"{error}\n\n{_empty_export_hint(hda)}"
    return str(error)


def _check_export(hda: hou.Node, file_parm: str) -> None:
    #-----------------------------------------------------------------------#
    # Check that the exported file has a valid root prim                    #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # file_parm = name of the path parm                                     #
    #-----------------------------------------------------------------------#

    if is_file_per_frame(hda):
        frame_paths = _frame_paths(hda, file_parm)
        paths = [frame_paths[0], frame_paths[-1]] if frame_paths else []
    else:
        paths = [_base_path(hda, file_parm)]

    _reload_layers(paths)

    default_prim = (_parm_value(hda, "defaultprim", "") or "").lstrip("/")

    for path in paths:
        try:
            resolve_root_prim(path, default_prim)
        except Exception as e:
            raise hou.NodeError(_export_error(hda, path, e))


# ---------- Master ----------

def save_master(hda: Optional[hou.Node] = None, file_parm: str = "path", master_parm: str = "masterpath") -> Any:
    #-----------------------------------------------------------------------#
    # Create or update the master file pointing to the exported version     #
    #                                                                       #
    # hda = Daisy Export node, taken from the context if None               #
    # file_parm = name of the exported file parm                            #
    # master_parm = name of the master file parm                            #
    #-----------------------------------------------------------------------#

    hda = hda or hou.pwd()

    if not hda.parm("updatemaster").evalAsInt():
        return None

    file_path = _base_path(hda, file_parm)
    master_path = _master_path(hda, master_parm)

    if not file_path or not master_path:
        raise hou.NodeError(f"Missing paths: {file_parm}='{file_path}' {master_parm}='{master_path}'")

    default_prim = hda.parm("defaultprim").eval().lstrip("/")
    frame_range = _get_frame_range(hda)

    if is_file_per_frame(hda):
        frame_paths = _frame_paths(hda, file_parm)
        clips_path = f"{os.path.splitext(file_path)[0]}.clips.usda"
        _reload_layers(frame_paths + [clips_path, master_path])
        create_master_clips(frame_paths, frame_range, clips_path, default_prim=default_prim)
        _reload_layers([clips_path])
        result = create_master(clips_path, master_path, default_prim=default_prim, frame_range=frame_range)
    else:
        _reload_layers([file_path, master_path])
        result = create_master(file_path, master_path, default_prim=default_prim, frame_range=frame_range)

    _reload_layers([master_path])

    if not os.path.isfile(master_path):
        raise hou.NodeError(f"Master not written: '{master_path}'")

    print(f"[{hda.path()}] master updated: {master_path}")
    return result


# ---------- Camera keyframes ----------

def _parm_keyframes(parm: hou.Parm) -> set[int]:
    #-----------------------------------------------------------------------#
    # Return the frames where a parm has a keyframe                         #
    #                                                                       #
    # parm = parm to check, its referenced parm is used if it has none      #
    #-----------------------------------------------------------------------#

    keyframes = parm.keyframes()
    if not keyframes:
        referenced = parm.getReferencedParm()
        if referenced != parm:
            keyframes = referenced.keyframes()
    return {int(round(key.frame())) for key in keyframes}


def _values_differ(a: Any, b: Any, tolerance: float = 1e-6) -> bool:
    #-----------------------------------------------------------------------#
    # Compare two values, numbers are compared with a tolerance             #
    #                                                                       #
    # a, b = values to compare                                              #
    # tolerance = maximum difference between two numbers considered equal   #
    #-----------------------------------------------------------------------#

    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) > tolerance
    return a != b


def _camera_moves_at(parms: list[hou.Parm], frame: int) -> bool:
    #-----------------------------------------------------------------------#
    # Check if the camera really changes around a given frame               #
    #                                                                       #
    # parms = animated parms of the camera                                  #
    # frame = frame to check                                                #
    #-----------------------------------------------------------------------#

    for parm in parms:
        value = parm.evalAtFrame(frame)
        if any(_values_differ(value, parm.evalAtFrame(other)) for other in (frame - 1, frame + 1)):
            return True
    return False


def get_camera_keyframes() -> dict[str, list[int]]:
    #-----------------------------------------------------------------------#
    # Collect the keyframes of every Daisy camera of the stage              #
    #                                                                       #
    # returns a dict {camera prim name: sorted list of frames}              #
    #-----------------------------------------------------------------------#

    cameras = hou.lopNodeTypeCategory().nodeTypes()["camera"].instances()
    keyframes = {}
    for camera in cameras:
        primpath = camera.parm("primpath")
        prim_name = primpath.evalAsString().rstrip("/").split("/")[-1] if primpath else camera.name()
        if not CAMERA_NODE_NAME.match(prim_name):
            continue
        frames = set()
        animated_parms = []
        for parm in camera.parms():
            parm_frames = _parm_keyframes(parm)
            if parm_frames:
                frames |= parm_frames
                animated_parms.append(parm)
        frames = {frame for frame in frames if _camera_moves_at(animated_parms, frame)}
        if frames:
            keyframes.setdefault(prim_name, set()).update(frames)
    return {name: sorted(frames) for name, frames in keyframes.items()}


def write_camera_keyframes(file_path: str, keyframes: dict[str, list[int]]) -> None:
    #-----------------------------------------------------------------------#
    # Write the camera keyframes in the custom data of the camera prims     #
    #                                                                       #
    # file_path = exported USD file                                         #
    # keyframes = dict {camera prim name: list of frames}                   #
    #-----------------------------------------------------------------------#

    if not keyframes:
        return

    _reload_layers([file_path])
    layer = Sdf.Layer.FindOrOpen(file_path)
    if not layer:
        print(f"write_camera_keyframes: layer not found {file_path}")
        return

    def visit(path: Sdf.Path) -> None:
        if not path.IsPrimPath() or path.name not in keyframes:
            return
        spec = layer.GetPrimAtPath(path)
        if spec.typeName != "Camera":
            return
        custom_data = dict(spec.customData)
        custom_data[USD_CAM_KEYFRAMES] = Vt.IntArray(keyframes[path.name])
        spec.SetInfo("customData", custom_data)

    layer.Traverse(Sdf.Path.absoluteRootPath, visit)
    layer.Save()


# ---------- Thumbnail ----------

def update_thumbnail(hda: hou.Node, core: Any, path: str) -> None:
    #-----------------------------------------------------------------------#
    # Capture the viewport and save it as the product and scene preview     #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # core = Prism core                                                     #
    # path = exported file, the preview is saved next to it                 #
    #-----------------------------------------------------------------------#

    if not hda.parm("updateThumbnail").evalAsInt():
        return

    if not core.products.getUseProductPreviews():
        core.setConfig("globals", "capture_viewport_products", True, config="user")

    preview = core.products.generateProductPreview()
    if not preview:
        print(f"[{hda.path()}] update_thumbnail: no preview generated")
        return

    core.products.setProductPreview(os.path.dirname(path), preview)

    scene = core.getCurrentFileName()
    if scene:
        scene_preview = os.path.splitext(scene)[0] + "preview.jpg"
        if not preview.save(scene_preview, "JPG"):
            print(f"[{hda.path()}] update_thumbnail: failed to write {scene_preview}")


# ---------- Post-export ----------

def _wait_for_file(path: str, timeout: int = 30, interval: int = 2) -> bool:
    #-----------------------------------------------------------------------#
    # Wait until a file appears on disk (the network cache can be slow)     #
    #                                                                       #
    # path = file to wait for                                               #
    # timeout = maximum wait in seconds                                     #
    # interval = seconds between two checks                                 #
    #-----------------------------------------------------------------------#

    end = time.time() + timeout
    while True:
        folder = os.path.dirname(path)
        if os.path.isdir(folder):
            os.listdir(folder)
        if os.path.isfile(path):
            return True
        if time.time() >= end:
            return False
        time.sleep(interval)


def _check_written(hda: hou.Node, file_parm: str) -> None:
    #-----------------------------------------------------------------------#
    # Check that the exported file(s) exist on disk                         #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # file_parm = name of the path parm                                     #
    #-----------------------------------------------------------------------#

    if is_file_per_frame(hda):
        missing = [p for p in _frame_paths(hda, file_parm) if not _wait_for_file(p, timeout=10)]
        if missing:
            raise hou.NodeError(f"{len(missing)} missing frame(s), e.g. '{missing[0]}'")
    else:
        path = hda.parm(file_parm).eval()
        if not path or not _wait_for_file(path):
            raise hou.NodeError(f"Exported file not found: '{path}'")


def _finalize_export(hda: hou.Node, file_parm: str, master_parm: str, thumbnail: bool = True, master_info: bool = True, farm: bool = False) -> None:
    #-----------------------------------------------------------------------#
    # Check the export, update the master and write the version info        #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # file_parm = name of the exported file parm                            #
    # master_parm = name of the master file parm                            #
    # thumbnail = update the thumbnail                                      #
    # master_info = write the version info of the master                    #
    # farm = True when running on the farm (no UI, no version cleanup)      #
    #-----------------------------------------------------------------------#

    core = get_core()
    info = get_entity_info()
    entity = info["entity"]
    task = info["task"]

    path = _base_path(hda, file_parm)
    update_master = hda.parm("updatemaster").evalAsInt()

    _check_written(hda, file_parm)
    _check_export(hda, file_parm)

    if not is_file_per_frame(hda):
        write_camera_keyframes(path, get_camera_keyframes())

    master_path = None
    if update_master:
        save_master(hda, file_parm=file_parm, master_parm=master_parm)
        master_path = _master_path(hda, master_parm)

    details = dict(entity)
    details["version"] = core.products.getProductDataFromFilepath(path).get("version", "")
    details["sourceScene"] = core.getCurrentFileName()
    details["product"] = task
    details["comment"] = hda.parm("comment").eval()

    info_path = core.products.getVersionInfoPathFromProductFilepath(path)
    print(f"[finalize] versionInfo -> {info_path}")
    core.saveVersionInfo(filepath=info_path, details=details)
    print(f"[finalize] versionInfo written: {os.path.isfile(info_path)}")

    if thumbnail and not farm:
        update_thumbnail(hda, core, path)

    if master_path and master_info:
        master_info_path = core.products.getVersionInfoPathFromProductFilepath(master_path)
        core.saveVersionInfo(filepath=master_info_path, details=details)

    if not farm:
        check_version_limit_for_output(core, entity, task, path, parent=get_main_window())


def post_export(hda: Optional[hou.Node] = None) -> None:
    #-----------------------------------------------------------------------#
    # Finalize the main export once the ROP has written the file            #
    #                                                                       #
    # hda = Daisy Export node, taken from the context if None               #
    #-----------------------------------------------------------------------#

    hda = hda or hou.pwd()
    _finalize_export(hda, "path", "masterpath", thumbnail=True, master_info=True)


def proxy_post_export(hda: Optional[hou.Node] = None) -> None:
    #-----------------------------------------------------------------------#
    # Finalize the proxy export once the ROP has written the file           #
    #                                                                       #
    # hda = Daisy Export node, taken from the context if None               #
    #-----------------------------------------------------------------------#

    hda = hda or hou.pwd()
    if not has_proxy_input(hda):
        return
    _finalize_export(hda, "proxypath", "proxymasterpath", thumbnail=False, master_info=False)


# ---------- Export ----------

def _set_wait_text(wait: Any, text: str) -> None:
    #-----------------------------------------------------------------------#
    # Change the text of the wait popup and refresh the UI                  #
    #                                                                       #
    # wait = Prism wait popup                                               #
    # text = new message                                                    #
    #-----------------------------------------------------------------------#

    if getattr(wait, "msg", None):
        wait.msg.setText(text)
    try:
        from PySide6.QtCore import QCoreApplication
    except ImportError:
        from PySide2.QtCore import QCoreApplication
    QCoreApplication.processEvents()


def _render_rop(rop: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Execute a ROP and raise its errors                                    #
    #                                                                       #
    # rop = USD ROP to execute                                              #
    #-----------------------------------------------------------------------#

    rop.parm("execute").pressButton()
    errors = rop.errors()
    if errors:
        raise hou.NodeError(f"{rop.path()} : {' / '.join(errors)}")


def _report_error(hda: hou.Node, step: str, error: Exception) -> None:
    #-----------------------------------------------------------------------#
    # Print an error and show it in a popup when the UI is available        #
    #                                                                       #
    # hda = Daisy Export node                                               #
    # step = name of the step that failed                                   #
    # error = error raised                                                  #
    #-----------------------------------------------------------------------#

    msg = f"{step} : {error}"
    print(f"[{hda.path()}] {msg}")
    if hou.isUIAvailable():
        hou.ui.displayMessage(msg, severity=hou.severityType.Error, title="Daisy Export")


def on_export(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Export the stage locally with the USD ROPs, then finalize it          #
    #                                                                       #
    # kwargs = dict taken from the callback of the HDA                      #
    #-----------------------------------------------------------------------#

    hda = kwargs["node"]
    core = get_core()
    export_proxy = has_proxy_input(hda)

    try:
        wait = core.waitPopup(core, "Updating paths...", title="Daisy Export")
        with wait:
            update_path(hda, strict=True)

            _set_wait_text(wait, "Export USD en cours...")
            _render_rop(hda.node("usd_rop1"))

            if export_proxy:
                _set_wait_text(wait, "Exporting proxy...")
                _render_rop(hda.node("usd_rop2"))
    except Exception as e:
        _report_error(hda, "Export", e)
        return

    try:
        post_export(hda)
        if export_proxy:
            proxy_post_export(hda)
    except Exception as e:
        _report_error(hda, "Post-export", e)


# ---------- Farm ----------

def _deadline() -> ModuleType:
    #-----------------------------------------------------------------------#
    # Import deadline_for_hda only when needed                              #
    #                                                                       #
    # the module reads the Prism info when imported, so a top level import  #
    # would stop this file from loading without a Prism entity (farm...)    #
    #-----------------------------------------------------------------------#

    from Scripts.DaisyTools.hda_scripts import deadline_for_hda
    return deadline_for_hda


def on_farm_export(kwargs: dict[str, Any]) -> None:
    #-----------------------------------------------------------------------#
    # Send the export to Deadline                                           #
    #                                                                       #
    # kwargs = dict taken from the callback of the HDA                      #
    #-----------------------------------------------------------------------#

    hda = kwargs["node"]
    deadline = _deadline()
    try:
        deadline.check_pool(hda)  # no farm submit without a Deadline pool
        deadline.cleanup_pdgtemp()

        update_path(hda, strict=True)

        path = _base_path(hda, "path")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        update_thumbnail(hda, get_core(), path)

        hou.hipFile.save()
        deadline.find_scheduler(hda).parm("submitjob").pressButton()
    except Exception as e:
        _report_error(hda, "Envoi farm", e)
        return
    if hou.isUIAvailable():
        hou.ui.displayMessage("Export submitted to Deadline.", title="Daisy Export")


def farm_finalize(hda: hou.Node) -> None:
    #-----------------------------------------------------------------------#
    # Finalize the export on the farm, once the job has written the files   #
    #                                                                       #
    # hda = Daisy Export node                                               #
    #-----------------------------------------------------------------------#

    print(f"[farm_finalize] start {hda.path()} path={_base_path(hda, 'path')}")
    _finalize_export(hda, "path", "masterpath", thumbnail=False, master_info=True, farm=True)
    if has_proxy_input(hda):
        _finalize_export(hda, "proxypath", "proxymasterpath", thumbnail=False, master_info=False, farm=True)
