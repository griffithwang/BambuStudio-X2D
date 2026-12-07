"""Slice the X2D PETG support project with both supported nozzle orders."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_SETTINGS = "Metadata/project_settings.config"
FIXTURE = Path(__file__).resolve().parent / "data" / "x2d-petg-support.3mf"
FEATURES = {"Outer wall": 0, "Support": 1, "Support interface": 1}
TOOL = re.compile(r"T(\d+)(?:\s+H-?\d+)?")
EXTRUSION = re.compile(r"(?:^|\s)E(\d*\.\d+|\d+)(?:\s|$)")
XY_MOVE = re.compile(r"(?:^|\s)[XY]-?\d")
WIPE_REHEAT = re.compile(r"^M104 T(\d+) S(\d+) .*Wipe tower reheat before wipe")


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


def update_project(path, diameters):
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
                data = json.dumps(settings).encode()
            project.writestr(name, data)


def check_gcode(payload, temperatures):
    active_material = None
    feature = ""
    extrusion = {role: set() for role in FEATURES}
    reheat = set()
    for line in payload.decode().splitlines():
        if line.startswith("; FEATURE: "):
            feature = line.removeprefix("; FEATURE: ").strip()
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

    for feature, material in FEATURES.items():
        require(extrusion[feature] == {material}, f"Incorrect filament in {feature}: {extrusion[feature]}")
    require(reheat == {(1, temperatures[0]), (0, temperatures[1])},
            f"Unexpected X2D main/auxiliary reheating: {sorted(reheat)}")


def check_package(path, diameters, temperatures):
    with ZipFile(path) as package:
        settings = json.loads(package.read(PROJECT_SETTINGS))
        plate = ET.fromstring(package.read("Metadata/slice_info.config")).find("plate")
        payload = package.read("Metadata/plate_1.gcode")
        checksum = package.read("Metadata/plate_1.gcode.md5").decode().strip()

    require(settings["printer_model"] == "Bambu Lab X2D", "Incorrect project machine")
    require(settings["multi_nozzle_diameter_mode"] == "1", "Multi-diameter slicing was disabled")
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

    check_gcode(payload, temperatures)


def run_case(exe, directory, diameters):
    directory.mkdir(parents=True, exist_ok=True)
    project = directory / "support.3mf"
    update_project(project, diameters)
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
        "--debug", "4", "--slice", "1", "--export-3mf", output.name, str(project),
    ]
    with (directory / "slice.log").open("wb") as log:
        result = subprocess.run(command, cwd=directory, stdout=log, stderr=subprocess.STDOUT, timeout=180)
    detail = result_file.read_text(encoding="utf-8") if result_file.is_file() else "missing result.json"
    require(result.returncode == 0 and output.is_file(),
            f"Slice failed ({result.returncode}) in {directory}: {detail}")
    check_package(output, diameters, temperatures)
    print(f"X2D main {diameters[0]:g} mm PLA / auxiliary {diameters[1]:g} mm PETG support: passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path, help="Path to the bundled bambu-studio executable")
    parser.add_argument("--output-dir", type=Path, default=Path("x2d-smoke"))
    args = parser.parse_args()
    exe = args.studio.resolve(strict=True)
    for main_diameter, auxiliary_diameter in ((0.2, 0.4), (0.4, 0.2)):
        case = args.output_dir.resolve() / f"X2D-{main_diameter:g}-{auxiliary_diameter:g}"
        run_case(exe, case, [main_diameter, auxiliary_diameter])


if __name__ == "__main__":
    main()
