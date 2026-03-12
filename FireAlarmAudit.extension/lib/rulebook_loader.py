# -*- coding: utf-8 -*-
import os
import json
import codecs
import traceback

MISSING_RULEBOOK_MSG = (
    "Missing rulebook.json.\n"
    "Create <EXTENSION_ROOT>/rules/rulebook.json from rulebook.example.json and configure your rules."
)


def _find_extension_root(start_path):
    if not start_path:
        return None
    cur = os.path.abspath(start_path)
    while cur:
        if cur.lower().endswith(".extension"):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _load_json(path):
    with codecs.open(path, "r", "utf-8") as f:
        return json.load(f)


def _validate_rulebook(rb):
    try:
        tables = rb.get("tables", {})
        logic = rb.get("logic", {})
        cov = logic.get("coverage", {})
        dist = logic.get("distance_warnings", {})

        if not isinstance(tables.get("height_to_amax"), list):
            return "tables.height_to_amax missing or invalid"
        if not isinstance(tables.get("amax_to_dh"), dict):
            return "tables.amax_to_dh missing or invalid"
        if not cov.get("quantity_formula"):
            return "logic.coverage.quantity_formula missing"
        if cov.get("quantity_formula") != "ceil(area_m2 / amax_m2)":
            return "Unsupported quantity_formula (expected ceil(area_m2 / amax_m2))"
        if "block_if_height_gt_m" not in cov:
            return "logic.coverage.block_if_height_gt_m missing"
        if "min_wall_distance_m" not in dist:
            return "logic.distance_warnings.min_wall_distance_m missing"
    except Exception:
        return "Rulebook structure invalid"
    return None


def load_rulebook(base_path):
    """Return (rulebook_dict, path_used, error_message)."""
    candidates = [base_path, __file__, os.getcwd()]
    ext_root = None
    for cand in candidates:
        ext_root = _find_extension_root(cand)
        if ext_root:
            break
    if not ext_root:
        return None, None, "Extension root not found"

    search_paths = [os.path.join(ext_root, "rules", "rulebook.json")]
    for path in search_paths:
        if os.path.exists(path):
            try:
                rb = _load_json(path)
                err = _validate_rulebook(rb)
                if err:
                    return None, path, err
                return rb, path, None
            except Exception as exc:
                return None, path, "Failed to load rulebook: {}".format(exc)

    return None, None, MISSING_RULEBOOK_MSG


def debug_dump_error(err):
    try:
        return traceback.format_exc()
    except Exception:
        return str(err)
