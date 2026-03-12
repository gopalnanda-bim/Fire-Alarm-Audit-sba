# pyRevit Fire Alarm Audit

`Fire Alarm Audit` is a pyRevit tool for auditing fire alarm device placement with a project-specific rulebook.

## Important Setup Requirement
This repository intentionally does **not** include a ready-to-use `rulebook.json`.

Before first run, create:
- `FireAlarmAudit.extension/rules/rulebook.json`

Recommended method:
1. Copy `FireAlarmAudit.extension/rules/rulebook.example.json`
2. Rename the copy to `rulebook.json`
3. Edit values to match your own standards

If `rulebook.json` is missing, the tool stops and shows a setup message.

## What It Does
- Audits fire alarm devices by room/space.
- Applies configurable `Amax` / `Dh` logic from rulebook JSON.
- Flags count, spacing, and wall-distance issues.
- Uses one unified `Rooms` tab workflow with preview and CSV export.

## Install
Option A (ZIP download):
1. Download this repository as ZIP from GitHub.
2. Extract it.
3. Copy `FireAlarmAudit.extension` into `%AppData%\pyRevit\Extensions\`.

Option B (Git clone):
1. Clone this repository locally.
2. Copy `FireAlarmAudit.extension` into `%AppData%\pyRevit\Extensions\`.

Then:
1. Create `FireAlarmAudit.extension/rules/rulebook.json` from `rulebook.example.json`.
2. Reload pyRevit.
3. Run `DetectorAudit` from tab `Audit` panel `Detectors`.

## Requirements
- Revit + pyRevit (IronPython runtime).
- Fire alarm devices must be in category `OST_FireAlarmDevices`.

## Structure
```text
FireAlarmAudit.extension/
  Audit.tab/
    Detectors.panel/
      DetectorAudit.pushbutton/
        script.py
        icon.jpg
  lib/
    detector_audit.py
    detector_audit_ui.py
    detector_audit_ui.xaml
    rulebook_loader.py
    utils_units.py
  rules/
    rulebook.example.json
    # user must create rulebook.json locally
```

## Notes
- Runtime: pyRevit + Revit API
- No pip requirements file is needed.
- Validate in your own Revit models before production usage.
