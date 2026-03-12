# -*- coding: utf-8 -*-
import os
import traceback

from pyrevit import revit
from pyrevit import forms
from pyrevit import script

import rulebook_loader
import detector_audit
import detector_audit_ui

_window = None

doc = revit.doc
uidoc = revit.uidoc
logger = script.get_logger()


def _find_extension_root(start_path):
    cur = os.path.abspath(start_path or "")
    while cur:
        if cur.lower().endswith(".extension"):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _expected_rulebook_path():
    try:
        ext = _find_extension_root(script.get_script_path())
        if not ext:
            ext = _find_extension_root(__file__)
        if not ext:
            return ""
        return os.path.join(ext, "rules", "rulebook.json")
    except Exception:
        return ""


def _run_audit(
    selected_family_name,
    override_category,
    scope_mode,
    _load_rulebook=rulebook_loader.load_rulebook,
    _run_detector_audit=detector_audit.run_audit,
    _doc=doc,
    _uidoc=uidoc,
    _script_path=script.get_script_path(),
    _fallback_script_path=__file__,
    _fallback_rulebook_path=_expected_rulebook_path(),
    _traceback_format_exc=traceback.format_exc,
):
    rb = None
    rb_path = ""
    err = None
    try:
        rb, rb_path, err = _load_rulebook(_script_path)
    except Exception:
        rb, rb_path, err = _load_rulebook(_fallback_script_path)

    if err or rb is None:
        out = {}
        out["error"] = err or "Rulebook load failed."
        out["_rulebook_path"] = rb_path or _fallback_rulebook_path
        return out

    try:
        result = _run_detector_audit(_doc, _uidoc, rb, selected_family_name, override_category, scope_mode)
    except Exception as exc:
        out = {
            "error": str(exc),
            "trace": _traceback_format_exc(),
            "_rulebook_path": rb_path or _fallback_rulebook_path,
        }
        return out
    if isinstance(result, dict):
        result["_rulebook_path"] = rb_path or _fallback_rulebook_path
    return result


try:
    _rb, _rb_path, _rb_err = rulebook_loader.load_rulebook(script.get_script_path())
    if not _rb_path:
        _rb_path = _expected_rulebook_path()

    ui = detector_audit_ui.DetectorAuditWindow(doc, uidoc, _rb_path, _rb_err, _run_audit)
    ui.Title = "Fire Alarm Audit"
    _window = ui
    ui.Show()
except Exception:
    err = traceback.format_exc()
    logger.error(err)
    forms.alert(err, title="Fire Alarm Audit Error")
