"""Verify X2D mixed-nozzle slicing and auxiliary layer ratios in G-code."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_SETTINGS = "Metadata/project_settings.config"
MODEL_SETTINGS = "Metadata/model_settings.config"
FIXTURE = Path(__file__).resolve().parent / "data" / "x2d-petg-support.3mf"
FEATURES = {"Outer wall": 0, "Support": 1, "Support interface": 1}
TOOL = re.compile(r"T(\d+)(?:\s+H-?\d+)?")
EXTRUSION = re.compile(r"(?:^|\s)E(\d*\.\d+|\d+)(?:\s|$)")
XY_MOVE = re.compile(r"(?:^|\s)[XY]-?\d")
WIPE_REHEAT = re.compile(r"^M104 T(\d+) S(\d+) .*Wipe tower reheat before wipe")
AUXILIARY_LAYER_RATIO = "x2d_auxiliary_layer_ratio"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def resolve_filament(directory, name):
    preset = json.loads((directory / f"{name}.json").read_text(encoding="utf-8-sig"))
    parent = preset.get("inherits")
    merged = resolve_filament(directory, parent) if parent else {}
    for include in preset.pop("include", []):
        merged.update(resolve_filament(directory, include))
    return merged | preset


def update_project(path, diameters, ratio, layer_height, auxiliary_only, raft_layers):
    diameter_strings = [str(diameter) for diameter in diameters]
    with ZipFile(FIXTURE) as source, ZipFile(path, "w", ZIP_DEFLATED) as project:
        for name in source.namelist():
            data = source.read(name)
            if name == PROJECT_SETTINGS:
                settings = json.loads(data)
                settings.update(
                    nozzle_diameter=diameter_strings,
                    extruder_nozzle_diameter=diameter_strings,
                    filament_diameter_map=diameter_strings,
                    min_layer_height=["0.04" if diameter == 0.2 else "0.08" for diameter in diameters],
                    max_layer_height=["0.14" if diameter == 0.2 else "0.28" for diameter in diameters],
                )
                settings["layer_height"] = str(layer_height)
                if ratio is not None:
                    settings[AUXILIARY_LAYER_RATIO] = str(ratio)
                if auxiliary_only:
                    settings.update(enable_support="0", enable_prime_tower="0")
                if raft_layers:
                    settings.update(raft_layers=str(raft_layers), initial_layer_print_height="0.20")
                data = json.dumps(settings).encode()
            elif auxiliary_only and name == MODEL_SETTINGS:
                model = ET.fromstring(data)
                model.find("object/metadata[@key='extruder']").set("value", "2")
                data = ET.tostring(model, encoding="utf-8", xml_declaration=True)
            project.writestr(name, data)


def check_gcode(payload, temperatures=None, raft_layers=0):
    active_material = None
    feature = ""
    height = None
    print_z = None
    extrusion = {role: set() for role in FEATURES}
    heights = {role: Counter() for role in FEATURES}
    reheat = set()
    raft_heights = set()
    model_started = False
    for line in payload.decode().splitlines():
        if line.startswith("; FEATURE: "):
            feature = line.removeprefix("; FEATURE: ").strip()
        if line.startswith("; LAYER_HEIGHT: "):
            height = round(float(line.removeprefix("; LAYER_HEIGHT: ")), 4)
        if line.startswith("; Z_HEIGHT: "):
            print_z = float(line.removeprefix("; Z_HEIGHT: "))
        command = line.partition(";")[0].strip()
        tool = TOOL.fullmatch(command)
        if tool:
            active_material = int(tool[1])
            feature = ""
        heat = WIPE_REHEAT.match(line)
        if heat:
            reheat.add((int(heat[1]), int(heat[2])))
        if feature in extrusion and command.startswith(("G1 ", "G2 ", "G3 ")) and XY_MOVE.search(command):
            amount = EXTRUSION.search(command)
            if amount and float(amount[1]) > 0:
                extrusion[feature].add(active_material)
                require(height is not None, f"Missing extrusion height in {feature}")
                heights[feature][height] += 1
                if raft_layers and not model_started:
                    if feature == "Outer wall":
                        model_started = True
                    elif feature in ("Support", "Support interface"):
                        require(print_z is not None, f"Missing raft height coordinate in {feature}")
                        raft_heights.add((print_z, height))

    if temperatures is not None:
        for feature, material in FEATURES.items():
            require(extrusion[feature] == {material}, f"Incorrect filament in {feature}: {extrusion[feature]}")
        require(reheat == {(1, temperatures[0]), (0, temperatures[1])},
                f"Unexpected X2D main/auxiliary reheating: {sorted(reheat)}")
    if raft_layers:
        require(len({z for z, _ in raft_heights}) >= raft_layers,
                f"Missing printed auxiliary raft layers: {sorted(raft_heights)}")
        require(all(0 < height <= 0.28 for _, height in raft_heights),
                f"Auxiliary raft exceeded the 0.28 mm thickness limit: {sorted(raft_heights)}")
    return heights


def check_package(path, diameters, temperatures, ratio=None, raft_layers=0):
    with ZipFile(path) as package:
        settings = json.loads(package.read(PROJECT_SETTINGS))
        plate = ET.fromstring(package.read("Metadata/slice_info.config")).find("plate")
        payload = package.read("Metadata/plate_1.gcode")
        checksum = package.read("Metadata/plate_1.gcode.md5").decode().strip()

    require(settings["printer_model"] == "Bambu Lab X2D", "Incorrect project machine")
    require(settings["multi_nozzle_diameter_mode"] == "1", "Multi-diameter slicing was disabled")
    require(settings.get(AUXILIARY_LAYER_RATIO, "2") == str(ratio or 2),
            "Auxiliary layer ratio did not survive the project export")
    require([float(value) for value in settings["nozzle_diameter"]] == diameters,
            f"Incorrect project nozzle diameters: {settings['nozzle_diameter']}")
    require(list(map(int, settings["physical_extruder_map"])) == [1, 0], "Incorrect X2D physical tool order")
    require(hashlib.md5(payload, usedforsecurity=False).hexdigest() == checksum.lower(),
            "Exported G-code checksum is invalid")
    require(plate is not None, "Missing exported plate metadata")

    metadata = {item.get("key"): item.get("value") for item in plate.findall("metadata")}
    reported = [float(value) for value in metadata["nozzle_diameters"].split(",")]
    require(reported == diameters, f"Incorrect plate nozzle diameters: {reported}")
    require(metadata.get("filament_maps") == "1 2", "Incorrect exported filament mapping")
    require(metadata.get("enable_filament_dynamic_map") == "false", "Unexpected dynamic nozzle mapping")

    nozzles = {int(item.get("extruder_id")): item for item in plate.findall("nozzle")}
    filaments = {int(item.get("id")): item for item in plate.findall("filament")}
    for extruder, material, diameter in zip((1, 2), ("PLA", "PETG"), diameters):
        nozzle = nozzles[extruder]
        filament = filaments[extruder]
        role_attr = "used_for_object" if material == "PLA" else "used_for_support"
        require(filament.get("type") == material and float(filament.get("used_g")) > 0,
                f"Missing {material} usage at filament {extruder}")
        require(filament.get(role_attr) == "true", f"{material} has no {role_attr} role")
        require(float(filament.get("nozzle_diameter")) == diameter, f"Wrong {material} diameter")
        require(float(nozzle.get("nozzle_diameter")) == diameter, f"Wrong extruder {extruder} diameter")
        require(filament.get("group_id") == nozzle.get("id"), f"{material} routed to wrong nozzle")

    return check_gcode(payload, temperatures, raft_layers)


def run_case(exe, directory, diameters, *, ratio=None, layer_height=0.10, auxiliary_only=False, raft_layers=0,
             extra_args=()):
    directory.mkdir(parents=True, exist_ok=True)
    project = directory / "support.3mf"
    update_project(project, diameters, ratio, layer_height, auxiliary_only, raft_layers)
    profiles = exe.parent / "resources" / "profiles" / "BBL" / "filament"
    filament_paths = []
    temperatures = []
    for material, diameter in zip(("Generic PLA", "Generic PETG"), diameters):
        config = resolve_filament(profiles, f"{material} @BBL X2D {diameter:g} nozzle")
        path = directory / f"{material}.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        filament_paths.append(path)
        temperatures.append(int(config["nozzle_temperature"][0]))

    output = directory / "support.gcode.3mf"
    result_file = directory / "result.json"
    output.unlink(missing_ok=True)
    result_file.unlink(missing_ok=True)
    command = [
        str(exe), "--datadir", str(directory / "studio-data"), "--outputdir", str(directory),
        "--load-filaments", ";".join(map(str, filament_paths)),
        "--filament-diameter-map", ";".join(map(str, diameters)),
        "--debug", "4", *extra_args, "--slice", "1", "--export-3mf", output.name, str(project),
    ]
    with (directory / "slice.log").open("wb") as log:
        result = subprocess.run(command, cwd=directory, stdout=log, stderr=subprocess.STDOUT, timeout=180)
    require(result_file.is_file(), f"Missing result.json in {directory} (exit {result.returncode})")
    detail = json.loads(result_file.read_text(encoding="utf-8"))
    return result.returncode, detail, output, temperatures


def check_success(exe, directory, diameters, main_height, support_height, *, ratio=None, layer_height=0.10):
    code, detail, output, temperatures = run_case(exe, directory, diameters, ratio=ratio, layer_height=layer_height)
    require(code == 0 and detail["return_code"] == 0 and output.is_file(),
            f"Slice failed ({code}) in {directory}: {detail.get('error_string')}")
    heights = check_package(output, diameters, temperatures, ratio)
    require(heights["Outer wall"].most_common(1)[0][0] == main_height,
            f"Unexpected nominal main wall height: {heights['Outer wall']}")
    require(heights["Support"].most_common(1)[0][0] == support_height,
            f"Expected {support_height:g} mm for the most common support height, got {heights['Support']}")
    require(max(heights["Support"]) <= support_height and max(heights["Support interface"]) <= support_height,
            f"PETG support exceeds the requested height: {heights}")
    print(f"{directory.name}: PLA walls {main_height:g} mm, nominal PETG support {support_height:g} mm: passed")


def check_out_of_range(exe, directory):
    code, detail, output, _ = run_case(exe, directory, [0.2, 0.4], ratio=4, layer_height=0.16)
    require(code != 0 and detail["return_code"] != 0 and not output.is_file(),
            f"Out-of-range 0.32 mm auxiliary layers were not rejected: {detail}")

    # The standard CLI result uses a generic validation error. In diagnostic mode
    # it also exposes the message that Studio shows, while the upper limit still applies.
    code, detail, output, _ = run_case(exe, directory / "diagnostic", [0.2, 0.4], ratio=4,
                                       layer_height=0.16, extra_args=("--no-check",))
    message = detail.get("error_string", "")
    require(code != 0 and detail["return_code"] != 0 and not output.is_file(),
            f"Out-of-range 0.32 mm auxiliary layers were not rejected in diagnostic mode: {detail}")
    require("0.28" in message and ("layer height" in message.lower() or "层高" in message),
            f"Slice failed without explaining the auxiliary layer-height limit: {message}")
    print(f"{directory.name}: out-of-range auxiliary height correctly rejected")


def check_raft(exe, directory):
    diameters = [0.2, 0.4]
    code, detail, output, temperatures = run_case(
        exe, directory, diameters, ratio=4, layer_height=0.14, raft_layers=5
    )
    require(code == 0 and detail["return_code"] == 0 and output.is_file(),
            f"Raft slice failed ({code}): {detail.get('error_string')}")
    check_package(output, diameters, temperatures, ratio=4, raft_layers=5)
    print(f"{directory.name}: PETG raft printed at or below the 0.28 mm auxiliary limit")


def check_auxiliary_only(exe, directory, ratio=None):
    code, detail, output, _ = run_case(
        exe, directory, [0.2, 0.4], ratio=ratio, layer_height=0.16, auxiliary_only=True
    )
    require(code == 0 and detail["return_code"] == 0 and output.is_file(),
            f"Single-nozzle slice failed ({code}): {detail.get('error_string')}")
    with ZipFile(output) as package:
        plate = ET.fromstring(package.read("Metadata/slice_info.config")).find("plate")
        used = [entry for entry in plate.findall("filament") if float(entry.get("used_g", "0")) > 0]
        require(len(used) == 1 and used[0].get("type") == "PETG" and used[0].get("nozzle_diameter") == "0.40",
                f"Expected to slice the model using only the 0.4 mm PETG nozzle: {[entry.attrib for entry in used]}")
        heights = check_gcode(package.read("Metadata/plate_1.gcode"))["Outer wall"]
    require(next(iter(heights), None) == 0.10 and heights.most_common(1)[0][0] == 0.16,
            f"Single-nozzle layer heights changed: {heights}")
    print(f"{directory.name}: auxiliary-only first layer 0.10 mm, nominal layer 0.16 mm: passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path, help="Path to the bundled bambu-studio executable")
    parser.add_argument("--output-dir", type=Path, default=Path("x2d-smoke"))
    parser.add_argument("--baseline-only", action="store_true", help="Check the automatic layer heights of older builds")
    args = parser.parse_args()
    exe = args.studio.resolve(strict=True)
    root = args.output_dir.resolve()
    check_success(exe, root / "X2D-0.2-0.4-auto", [0.2, 0.4], 0.05, 0.10)
    check_success(exe, root / "X2D-0.4-0.2-auto", [0.4, 0.2], 0.10, 0.05)
    check_auxiliary_only(exe, root / "X2D-auxiliary-only-default")
    if not args.baseline_only:
        check_success(exe, root / "X2D-0.2-0.4-2x", [0.2, 0.4], 0.05, 0.10, ratio=2)
        check_success(exe, root / "X2D-0.2-0.4-3x", [0.2, 0.4], 0.08, 0.24, ratio=3, layer_height=0.16)
        check_success(exe, root / "X2D-0.2-0.4-4x", [0.2, 0.4], 0.06, 0.24, ratio=4, layer_height=0.12)
        check_success(exe, root / "X2D-0.2-0.4-4x-at-limit", [0.2, 0.4], 0.07, 0.28, ratio=4, layer_height=0.14)
        check_success(exe, root / "X2D-0.4-0.2-4x-ignored", [0.4, 0.2], 0.10, 0.05, ratio=4)
        check_auxiliary_only(exe, root / "X2D-auxiliary-only-4x-ignored", ratio=4)
        check_raft(exe, root / "X2D-0.2-0.4-4x-raft")
        check_out_of_range(exe, root / "X2D-0.2-0.4-4x-too-tall")


if __name__ == "__main__":
    main()
