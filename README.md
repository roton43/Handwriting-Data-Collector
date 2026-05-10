# Handwriting Research Pipeline

A reproducible pipeline for collecting, exporting, aligning, and featurizing
handwriting samples for forensic handwriting and writer-behavior research.

The project contains three main tools:

- `forensic_handwriting_collector.py`: fullscreen data collection GUI for Wacom
  tablet input, optional camera capture, participant metadata, fixed prompts,
  freehand writing, ink-only exports, cropped images, and normalized images.
- `generate_aligned_handwriting_dataset.py`: regenerates aligned per-sample CSV
  files, copies matching images, and builds a master feature index with 90+
  kinematic and temporal features.
- `merge_participant_metadata.py`: merges participant-level demographic metadata
  from an Excel sheet into the generated master feature table.

## Research Pipeline Overview

```text
Participant setup
      |
      v
Wacom/camera collection GUI
      |
      v
Raw samples under Data/Participants/<participant_id>/
      |
      v
Aligned CSV/images + engineered features
      |
      v
Master feature index
      |
      v
Optional demographic metadata merge
      |
      v
Analysis-ready research dataset
```

## Repository Layout

```text
.
|-- forensic_handwriting_collector.py
|-- generate_aligned_handwriting_dataset.py
|-- merge_participant_metadata.py
|-- requirements.txt
|-- .gitignore
`-- README.md
```

Generated data is intentionally ignored by git. Keep raw handwriting data,
participant metadata, camera captures, and derived datasets outside version
control unless your ethics and data-governance process explicitly allows it.

## What The Collector Records

The collector captures online handwriting events from a Wacom-compatible Linux
evdev device. For each task, it writes a raw CSV containing:

| Column | Meaning |
| --- | --- |
| `timestamp` | Input event timestamp |
| `raw_x`, `raw_y` | Raw tablet coordinates |
| `canvas_x`, `canvas_y` | Screen/canvas mapped coordinates |
| `pressure` | Pen pressure |
| `tilt_x`, `tilt_y` | Pen tilt, if provided by the device |
| `distance` | Pen distance/proximity, if provided by the device |
| `pen_down` | Binary touch state |
| `stroke` | Incrementing stroke counter |
| `mode` | `fixed` or `freehand` |
| `category` | `sentence`, `word`, `topic`, `shape`, `wave`, or `freehand` |
| `script` | `EN`, `BN`, or `MIX` |
| `task_label`, `task_prompt` | Prompt identifier and displayed prompt text |
| `sample_id` | User-entered sample identifier |
| `session_id` | Session label, such as `S1`, `S2`, or `S3` |
| `writing_condition` | Condition label, such as `Normal`, `Fast`, `Slow`, `Disguised`, or `Fatigued` |
| `task_index` | Task index within the selected mode |

For each saved online task, the collector also exports:

- PostScript: `ps/*.ps`
- PNG: `png/*.png`
- PDF: `pdf/*.pdf`
- Cropped ink image: `png_cropped/*.png`
- Letterboxed normalized image: `png_norm/*_224x224.png`

Offline camera mode stores still images under each participant folder and logs
the capture in `metadata.json`.

## System Requirements

Recommended platform:

- Ubuntu/Linux desktop environment
- Python 3.10+; the current local environment uses Python 3.13
- Wacom-compatible tablet exposed through `/dev/input/event*`
- Optional camera exposed through `/dev/video*`
- Bengali-capable font, such as Noto Sans Bengali or Noto Serif Bengali

Recommended Ubuntu packages:

```bash
sudo apt update
sudo apt install -y \
  python3-venv python3-tk \
  build-essential pkg-config \
  libcairo2-dev gobject-introspection libgirepository1.0-dev \
  gir1.2-pango-1.0 \
  v4l-utils ghostscript \
  fonts-noto-core fonts-noto-extra
```

Notes:

- `python3-tk` provides Tkinter for the GUI when using system Python.
- `v4l-utils` provides `v4l2-ctl`, used for camera auto-detection.
- `ghostscript` is commonly required by Pillow when converting PostScript
  canvas exports into PNG/PDF files.
- `gobject-introspection` and `libgirepository1.0-dev` are needed when
  rebuilding `PyGObject`, which enables Pango/PangoCairo Bengali shaping.

## Minimal Python Dependencies

The project-level Python dependency set is:

| Package | Used for |
| --- | --- |
| `pandas` | CSV/Excel loading, feature table generation, metadata merge |
| `numpy` | Kinematics, geometry, and numerical feature extraction |
| `tqdm` | Progress bars during dataset regeneration |
| `Pillow` | Canvas export conversion, image loading, cropping, normalization |
| `evdev` | Reading Wacom tablet events from Linux input devices |
| `opencv-python` | Camera preview and offline image capture |
| `openpyxl` | Reading participant metadata from `.xlsx` files |
| `pycairo` | Cairo drawing backend used with Pango/PangoCairo |
| `PyGObject` | `gi` bindings for Pango/PangoCairo Bengali text shaping |
| `setuptools`, `wheel` | Build/install support for packages with native extensions |

Transitive helper packages such as `python-dateutil`, `six`, and `et-xmlfile`
may also appear in pinned requirements because they are used by `pandas` and
`openpyxl`.

## Python Environment Setup

Create and activate a clean virtual environment:

```bash
python3 -m venv my_venv
source my_venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
```

Smoke-test the core imports:

```bash
python - <<'PY'
import pandas
import numpy
import cv2
import openpyxl
import cairo
import gi
from PIL import Image
from evdev import InputDevice

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

print("Environment OK")
PY
```

Check package consistency:

```bash
python -m pip check
```

Dependency hygiene:

- Keep `requirements.txt` focused on packages needed by this project.
- Avoid generating `requirements.txt` from a machine-wide environment that
  contains unrelated packages, such as ROS, desktop, or robotics dependencies.
- If a fresh installation fails on `PyGObject`, install the Ubuntu packages
  listed above, then rerun `python -m pip install -r requirements.txt`.

## Hardware Permissions

The Wacom tablet and camera must be readable by the user running the GUI.

Check Wacom devices:

```bash
ls -l /dev/input/by-id | grep -i wacom
ls -l /dev/input/event*
```

Check camera devices:

```bash
v4l2-ctl --list-devices
ls -l /dev/video*
```

If access is denied, add the user to the relevant groups, then log out and log
back in:

```bash
sudo usermod -aG input,video "$USER"
```

## Running The Collector

Start the GUI:

```bash
source my_venv/bin/activate
python forensic_handwriting_collector.py
```

The collector starts fullscreen. Press `Esc` to exit.

Workflow:

1. Enter participant metadata.
2. Select session and writing condition.
3. Choose one of the collection modes:
   - `Offline (Auto Camera)`: still-image capture from the detected camera.
   - `Fixed`: English and Bengali prompts, words, topics, shapes, and waves.
   - `Free-hand`: five Bengali and five English free-writing canvases.
4. Write on the tablet. Samples are recorded automatically.
5. Use `Next (auto save)` to save the current task and continue.

The default data root is:

```text
Data/Participants/
```

Each participant is stored under:

```text
Data/Participants/<participant_id>/
```

## Generated Data Structure

Example participant tree:

```text
Data/
`-- Participants/
    `-- P001/
        |-- metadata.json
        |-- fixed/
        |   |-- sentence/
        |   |   |-- EN/
        |   |   |   |-- csv/
        |   |   |   |-- ps/
        |   |   |   |-- png/
        |   |   |   |-- pdf/
        |   |   |   |-- png_cropped/
        |   |   |   `-- png_norm/
        |   |   `-- BN/
        |   |-- word/
        |   |-- topic/
        |   |-- shape/
        |   `-- wave/
        |-- freehand/
        |   |-- EN/
        |   `-- BN/
        `-- offline/
            `-- images/
                |-- EN/
                |-- BN/
                `-- MIX/
```

`metadata.json` stores participant-level metadata, device details, session
state, export settings, and per-sample paths.

## Regenerating The Aligned Dataset

The feature-generation script exposes this function:

```python
regenerate_aligned_dataset(root_dir, output_root)
```

Recommended usage from the project root:

```bash
source my_venv/bin/activate
python - <<'PY'
from generate_aligned_handwriting_dataset import regenerate_aligned_dataset

regenerate_aligned_dataset(
    root_dir="Data/Participants",
    output_root="Data/Merged_Data"
)
PY
```

Outputs:

```text
Data/Merged_Data/
|-- aligned_csv/
|-- aligned_images/
`-- master_feature_index.csv
```

Important:

- The `if __name__ == "__main__"` block in
  `generate_aligned_handwriting_dataset.py` currently contains local absolute
  paths. Either edit those paths for your machine or use the function call
  shown above.
- The image alignment logic searches for PNG files whose names contain the task
  label. Review `aligned_images/` after generation to confirm that images and
  CSV rows match correctly.

## Engineered Features

`generate_aligned_handwriting_dataset.py` calculates 90+ features from each
online handwriting sample.

Signals:

- Speed
- Acceleration
- Jerk
- Pressure
- Curvature
- Distance

Per-signal descriptors:

- Mean
- Standard deviation
- Variance
- Minimum
- Maximum
- Range
- Median
- Skew
- Kurtosis
- Interquartile range
- Coefficient of variation
- 10th, 25th, 75th, and 90th percentiles

Additional temporal features:

- `feat_air_break_count`
- `feat_thinking_time_ratio`
- `feat_total_writing_duration`

The resulting `master_feature_index.csv` includes:

- Participant folder
- Unique sample ID
- Image availability flag
- Original task/session metadata
- Engineered `feat_*` columns

## Merging Participant Metadata

`merge_participant_metadata.py` is designed to merge an Excel file containing
participant-level attributes into `master_feature_index.csv`.

Expected Excel columns:

```text
participant, age, gender, handedness
```

The script currently contains local absolute paths. For reproducible use, either
edit those paths or run a parameterized merge like this:

```bash
source my_venv/bin/activate
python - <<'PY'
import pandas as pd

master_path = "Data/Merged_Data/master_feature_index.csv"
metadata_path = "Data/Handwriting.xlsx"
output_path = "Data/updated_master_feature_index.csv"

master = pd.read_csv(master_path)
metadata = pd.read_excel(metadata_path)

master.columns = master.columns.str.strip()
metadata.columns = metadata.columns.str.strip()

left_key = "participant" if "participant" in master.columns else "participant_folder"
right_key = "participant"

merged = master.merge(
    metadata[[right_key, "age", "gender", "handedness"]],
    left_on=left_key,
    right_on=right_key,
    how="left"
)

merged = merged.sort_values(by=left_key, ascending=True)
merged.to_csv(output_path, index=False)
print(f"Saved {output_path}")
PY
```

## Reproducible Research Protocol

Use the following checklist for clean data collection and analysis:

1. Use pseudonymized participant IDs, such as `P001`, `P002`, and `P003`.
2. Record the same session and condition labels across participants.
3. Keep hardware consistent where possible, especially tablet model, screen
   mapping, and camera placement.
4. Verify Wacom pressure and coordinate signals before collecting a full batch.
5. Save raw data before running any feature-generation or cleaning step.
6. Keep raw data immutable; write processed outputs to a separate folder.
7. Version-control code, README, and requirements, not private participant data.
8. Record any excluded samples and exclusion reasons in a separate audit sheet.
9. Preserve `metadata.json` files with the raw participant folders.
10. Rebuild `master_feature_index.csv` from raw data whenever scripts change.

## Quality Control

Basic checks after collection:

```bash
find Data/Participants -name "*.csv" | wc -l
find Data/Participants -name "*.png" | wc -l
find Data/Participants -name "metadata.json" | wc -l
```

Check that scripts compile:

```bash
python -m py_compile \
  forensic_handwriting_collector.py \
  generate_aligned_handwriting_dataset.py \
  merge_participant_metadata.py
```

Inspect the generated master table:

```bash
python - <<'PY'
import pandas as pd

df = pd.read_csv("Data/Merged_Data/master_feature_index.csv")
print(df.shape)
print(df.columns[:25].tolist())
print(df.filter(regex="^feat_").shape[1], "feature columns")
print(df["has_image"].value_counts(dropna=False))
PY
```

## Troubleshooting

### `No Wacom evdev device found`

Check that the tablet is connected and visible:

```bash
ls -l /dev/input/by-id | grep -i wacom
```

If the device exists but the app cannot read it, check user permissions:

```bash
groups
sudo usermod -aG input "$USER"
```

Log out and log back in after changing groups.

### `No module named gi`

Install the system build dependencies, then reinstall Python requirements:

```bash
sudo apt install -y gobject-introspection libgirepository1.0-dev gir1.2-pango-1.0
source my_venv/bin/activate
python -m pip install --force-reinstall PyGObject==3.48.2
```

### `Pango shaping: OFF`

Install `PyGObject`, Pango GIR files, and Bengali fonts. Then rerun the import
smoke test in this README.

### Camera not found

Check camera visibility:

```bash
v4l2-ctl --list-devices
ls -l /dev/video*
```

If permission is denied:

```bash
sudo usermod -aG video "$USER"
```

Then log out and log back in.

### Canvas export conversion warning

Install Ghostscript:

```bash
sudo apt install -y ghostscript
```

Then rerun the collector and confirm that `png/`, `pdf/`, `png_cropped/`, and
`png_norm/` are populated after saving a task.

## Privacy And Ethics

This project stores identifiable or potentially re-identifiable behavioral data.
For responsible research use:

- Obtain informed consent before collection.
- Use pseudonymized participant IDs.
- Avoid storing names unless your approved protocol requires them.
- Keep raw data in access-controlled storage.
- Do not publish raw handwriting samples without explicit permission.
- Review `metadata.json` before sharing any dataset.

## Known Implementation Notes

- `BASE_DIR` in `forensic_handwriting_collector.py` defaults to `Data`.
- `generate_aligned_handwriting_dataset.py` and
  `merge_participant_metadata.py` contain local absolute paths in their
  `__main__`/top-level code. Prefer the parameterized examples in this README
  for reproducible runs.
- Fixed-mode collection currently includes English and Bengali sentences,
  words, paragraph topics, shape prompts, and wave prompts.
- Freehand mode creates five Bengali and five English canvases.
- Normalized image export uses `224x224` letterboxing while preserving aspect
  ratio.

## Recommended Next Improvements

For a more production-grade research pipeline, consider adding:

- `argparse` command-line arguments for all input/output paths.
- A sample `config.yaml` for sessions, conditions, prompts, and output roots.
- Automated validation that every raw CSV has a matching exported image.
- Unit tests for feature extraction on known synthetic trajectories.
- A data dictionary file for final dataset releases.
- A changelog that records feature-definition changes across experiments.

## License

No license file is currently included. Add a license before distributing this
code or dataset outside your research group.
# Handwriting-Data-Collector
