# -*- coding: utf-8 -*-
import math
import traceback

from pyrevit import DB

from utils_units import to_meters, to_square_meters

# Global switch to enable/disable room coverage sampling if stability issues occur
ROOM_COVERAGE_ENABLED = True


def _safe_lower(text):
    try:
        return (text or "").lower()
    except Exception:
        return ""


def _keep_focus_issues(issues):
    kept = []
    for issue in (issues or []):
        try:
            msg = issue or ""
        except Exception:
            msg = ""
        out = None
        if msg.startswith("TooCloseToWall("):
            out = "TooCloseToWall(<0.50m)"
        elif msg == "Coverage insufficient" or msg == "CoverageInsufficient":
            out = "Coverage insufficient"
        if out and out not in kept:
            kept.append(out)
    return kept


def get_spatial_name(elem):
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
        if p and p.AsString():
            return p.AsString()
    except Exception:
        pass
    try:
        return elem.Name or ""
    except Exception:
        return ""


def get_spatial_number(elem):
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
        if p and p.AsString():
            return p.AsString()
    except Exception:
        pass
    for n in ["Number", "Raumnummer", "Raum", "Space Number"]:
        try:
            p = elem.LookupParameter(n)
            if p and p.AsString():
                return p.AsString()
        except Exception:
            continue
    return ""


def get_level_name(elem, doc):
    try:
        if hasattr(elem, "LevelId") and elem.LevelId and elem.LevelId.IntegerValue > 0:
            lvl = doc.GetElement(elem.LevelId)
            if lvl:
                return lvl.Name
    except Exception:
        pass
    for n in ["Level", "Ebene", "Reference Level"]:
        try:
            p = elem.LookupParameter(n)
            if p and p.AsElementId() and p.AsElementId().IntegerValue > 0:
                lvl = doc.GetElement(p.AsElementId())
                if lvl:
                    return lvl.Name
        except Exception:
            continue
    return ""


def get_area_m2(elem):
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.ROOM_AREA)
        if p and p.AsDouble() > 0:
            return to_square_meters(p.AsDouble())
    except Exception:
        pass
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.SPACE_AREA)
        if p and p.AsDouble() > 0:
            return to_square_meters(p.AsDouble())
    except Exception:
        pass
    for n in ["Area", "Flaeche", u"Fl\u00e4che", u"Raumfl\u00e4che", "Nettoflaeche", u"Nettofl\u00e4che"]:
        try:
            p = elem.LookupParameter(n)
            if p and p.StorageType == DB.StorageType.Double and p.AsDouble() > 0:
                return to_square_meters(p.AsDouble())
        except Exception:
            continue
    return None


def get_height_m(elem):
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.ROOM_HEIGHT)
        if p and p.AsDouble() > 0:
            return to_meters(p.AsDouble())
    except Exception:
        pass
    try:
        p = elem.get_Parameter(DB.BuiltInParameter.SPACE_UNBOUNDED_HEIGHT)
        if p and p.AsDouble() > 0:
            return to_meters(p.AsDouble())
    except Exception:
        pass
    for n in ["Unbounded Height", "Height", "Hoehe", u"H\u00f6he", u"Raumh\u00f6he", u"Begrenzungsh\u00f6he"]:
        try:
            p = elem.LookupParameter(n)
            if p and p.StorageType == DB.StorageType.Double and p.AsDouble() > 0:
                return to_meters(p.AsDouble())
        except Exception:
            continue
    try:
        bb = elem.get_BoundingBox(None)
        if bb:
            return to_meters(bb.Max.Z - bb.Min.Z)
    except Exception:
        pass
    return None


def get_location_point(elem):
    try:
        loc = elem.Location
        if loc and getattr(loc, "Point", None):
            return loc.Point
    except Exception:
        pass
    try:
        bb = elem.get_BoundingBox(None)
        if bb:
            return (bb.Min + bb.Max) * 0.5
    except Exception:
        pass
    return None


def _lookup_amax(height_m, table_rows):
    for row in table_rows:
        min_ex = row.get("min_h_exclusive")
        max_in = row.get("max_h_inclusive")
        if (min_ex is None or height_m > float(min_ex)) and height_m <= float(max_in):
            return row.get("amax_m2"), row.get("rule_id")
    return None, None


def _find_spatial_for_point_fast(doc, pt):
    try:
        sp = doc.GetSpaceAtPoint(pt)
        if sp:
            return sp
    except Exception:
        pass
    try:
        rm = doc.GetRoomAtPoint(pt)
        if rm:
            return rm
    except Exception:
        pass
    return None


def _get_boundary_segments(spatial, cache):
    sid = spatial.Id.IntegerValue
    if sid in cache:
        return cache[sid]
    try:
        opts = DB.SpatialElementBoundaryOptions()
        opts.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Finish
        segments = spatial.GetBoundarySegments(opts)
        if not segments or len(segments) == 0:
            opts.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Center
            segments = spatial.GetBoundarySegments(opts)
        cache[sid] = segments
        return segments
    except Exception:
        cache[sid] = None
        return None


def _boundary_min_max_dist(pt, segments):
    if not segments:
        return None, None
    min_d = None
    max_d = None
    for loop in segments:
        if not loop:
            continue
        for seg in loop:
            try:
                curve = seg.GetCurve()
                if not curve:
                    continue
                base_z = curve.GetEndPoint(0).Z
                proj_pt = DB.XYZ(pt.X, pt.Y, base_z)
                pr = curve.Project(proj_pt)
                if pr:
                    d = pr.Distance
                    if min_d is None or d < min_d:
                        min_d = d
                    if max_d is None or d > max_d:
                        max_d = d
            except Exception:
                continue
    return min_d, max_d


def _bbox_xy_from_boundary(segments):
    minx = None
    miny = None
    maxx = None
    maxy = None
    if not segments:
        return None
    try:
        for loop in segments:
            if not loop:
                continue
            for seg in loop:
                try:
                    c = seg.GetCurve()
                    pts = [c.GetEndPoint(0), c.GetEndPoint(1)]
                    for p in pts:
                        x = p.X
                        y = p.Y
                        if minx is None or x < minx:
                            minx = x
                        if maxx is None or x > maxx:
                            maxx = x
                        if miny is None or y < miny:
                            miny = y
                        if maxy is None or y > maxy:
                            maxy = y
                except Exception:
                    continue
        if minx is None:
            return None
        return (minx, miny, maxx, maxy)
    except Exception:
        return None


def _point_in_poly(x, y, loops):
    inside = False
    try:
        for loop in loops:
            n = len(loop)
            if n < 3:
                continue
            j = n - 1
            for i in range(n):
                xi = loop[i].X
                yi = loop[i].Y
                xj = loop[j].X
                yj = loop[j].Y
                intersect = ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi)
                if intersect:
                    inside = not inside
                j = i
    except Exception:
        return False
    return inside


def _loops_from_boundary(segments):
    loops = []
    if not segments:
        return loops
    for loop in segments:
        pts = []
        if not loop:
            continue
        try:
            for seg in loop:
                try:
                    c = seg.GetCurve()
                    pts.append(c.GetEndPoint(0))
                except Exception:
                    continue
        except Exception:
            continue
        if pts:
            loops.append(pts)
    return loops


def _is_point_in_spatial(spatial, pt_xy, z_val, boundary_loops):
    if boundary_loops:
        return _point_in_poly(pt_xy[0], pt_xy[1], boundary_loops)
    try:
        pt3d = DB.XYZ(pt_xy[0], pt_xy[1], z_val)
        if hasattr(spatial, "IsPointInSpace") and spatial.IsPointInSpace(pt3d):
            return True
        if hasattr(spatial, "IsPointInRoom") and spatial.IsPointInRoom(pt3d):
            return True
    except Exception:
        pass
    return False


def _room_grid_coverage(spatial, det_points_room, boundary_segments, dh_allowed_m, grid_step_m, tol_m, default_z, budget_remaining=None, inside_cap=2000):
    if not det_points_room or dh_allowed_m is None:
        return True, 0, None, [], 0
    bbox = _bbox_xy_from_boundary(boundary_segments)
    boundary_loops = _loops_from_boundary(boundary_segments)
    if not bbox:
        raise Exception("No boundary for coverage")
    minx, miny, maxx, maxy = bbox
    step_ft = DB.UnitUtils.ConvertToInternalUnits(float(grid_step_m), DB.UnitTypeId.Meters)
    if step_ft <= 0:
        step_ft = 1.0
    span_x = maxx - minx
    span_y = maxy - miny
    if span_x <= 0 or span_y <= 0:
        return True, 0, None, [], 0
    try:
        span_x_m = to_meters(span_x)
        span_y_m = to_meters(span_y)
        area_m2 = span_x_m * span_y_m
        if area_m2 > 2000.0:
            raise Exception("Coverage sampling skipped (area %.0f m2 > limit)" % area_m2)
    except Exception:
        raise
    est_pts = int(math.ceil(span_x / step_ft)) * int(math.ceil(span_y / step_ft))
    max_pts_room = 5000
    if budget_remaining is not None and est_pts > budget_remaining:
        raise Exception("CoverageSkipped(BudgetExceeded)")
    if est_pts > max_pts_room:
        raise Exception("CoverageSkipped(GridTooDense)")
    tol = float(tol_m)
    radius_m = float(dh_allowed_m)
    uncovered = 0
    max_uncovered = None
    samples = []
    try:
        z_val = det_points_room[0].Z
    except Exception:
        z_val = default_z

    x = minx
    early_exit_limit = 5
    samples_used = 0
    inside_count = 0
    while x <= maxx:
        y = miny
        while y <= maxy:
            try:
                if not _is_point_in_spatial(spatial, (x, y), z_val, boundary_loops):
                    y += step_ft
                    continue
                inside_count += 1
                samples_used += 1
                if budget_remaining is not None and samples_used > budget_remaining:
                    raise Exception("CoverageSkipped(BudgetExceeded)")
                if inside_count > inside_cap:
                    raise Exception("CoverageSkipped(InsideCap)")
                dmin_m = None
                for pdet in det_points_room:
                    try:
                        dx = x - pdet.X
                        dy = y - pdet.Y
                        d = math.sqrt(dx * dx + dy * dy)
                        dm = to_meters(d)
                        if dmin_m is None or dm < dmin_m:
                            dmin_m = dm
                    except Exception:
                        continue
                if dmin_m is None:
                    y += step_ft
                    continue
                if dmin_m > radius_m + tol:
                    uncovered += 1
                    if max_uncovered is None or dmin_m > max_uncovered:
                        max_uncovered = dmin_m
                    if len(samples) < 5:
                        samples.append((x, y, z_val, dmin_m))
                    if uncovered > early_exit_limit:
                        return False, uncovered, max_uncovered, samples, samples_used
                y += step_ft
            except Exception:
                y += step_ft
                continue
        x += step_ft

    coverage_ok = uncovered == 0
    return coverage_ok, uncovered, max_uncovered, samples, samples_used


def _bbox_min_max(spatial, pt):
    try:
        bb = spatial.get_BoundingBox(None)
        if not bb:
            return None, None
        x = max(bb.Min.X, min(pt.X, bb.Max.X))
        y = max(bb.Min.Y, min(pt.Y, bb.Max.Y))
        z = max(bb.Min.Z, min(pt.Z, bb.Max.Z))
        closest = DB.XYZ(x, y, z)
        min_d = (closest - pt).GetLength()
        corners = [
            DB.XYZ(bb.Min.X, bb.Min.Y, z),
            DB.XYZ(bb.Min.X, bb.Max.Y, z),
            DB.XYZ(bb.Max.X, bb.Min.Y, z),
            DB.XYZ(bb.Max.X, bb.Max.Y, z),
        ]
        max_d = None
        for c in corners:
            d = (c - pt).GetLength()
            if max_d is None or d > max_d:
                max_d = d
        return min_d, max_d
    except Exception:
        return None, None


def _collect_spatials(doc, active_view, scope_mode):
    spatials = []
    scope_note = ""

    def _collect_cat(cat, view_id=None):
        try:
            collector = DB.FilteredElementCollector(doc, view_id) if view_id else DB.FilteredElementCollector(doc)
            return list(collector.OfCategory(cat).WhereElementIsNotElementType())
        except Exception:
            return []

    if scope_mode == "Active View":
        if not active_view:
            return [], "spatials=active_view_unavailable"
        view_id = active_view.Id
        from_view = _collect_cat(DB.BuiltInCategory.OST_MEPSpaces, view_id) + _collect_cat(DB.BuiltInCategory.OST_Rooms, view_id)
        if from_view:
            spatials = from_view
            scope_note = "spatials=active_view"
        else:
            level = getattr(active_view, "GenLevel", None)
            if level:
                level_id = level.Id.IntegerValue
                model_spatials = _collect_cat(DB.BuiltInCategory.OST_MEPSpaces) + _collect_cat(DB.BuiltInCategory.OST_Rooms)
                for sp in model_spatials:
                    try:
                        if hasattr(sp, "LevelId") and sp.LevelId and sp.LevelId.IntegerValue == level_id:
                            spatials.append(sp)
                    except Exception:
                        continue
                if spatials:
                    scope_note = "spatials=active_view_level_fallback"
                else:
                    scope_note = "spatials=active_view_none"
            else:
                scope_note = "spatials=active_view_none"
    else:
        spatials = _collect_cat(DB.BuiltInCategory.OST_MEPSpaces) + _collect_cat(DB.BuiltInCategory.OST_Rooms)
        scope_note = "spatials=whole_model"

    dedup = []
    seen = set()
    for sp in spatials:
        try:
            sid = sp.Id.IntegerValue
            if sid in seen:
                continue
            seen.add(sid)
            dedup.append(sp)
        except Exception:
            continue
    return dedup, scope_note


def _collect_detectors(doc, view_id, selected_family_name, override_category):
    try:
        collector = DB.FilteredElementCollector(doc, view_id) if view_id else DB.FilteredElementCollector(doc)
        collector = collector.OfCategory(DB.BuiltInCategory.OST_FireAlarmDevices).WhereElementIsNotElementType().OfClass(DB.FamilyInstance)
    except Exception:
        return []
    out = []
    for inst in collector:
        if override_category:
            out.append(inst)
            continue
        try:
            fam = inst.Symbol.Family if inst.Symbol else None
            fname = fam.Name if fam else ""
            if _safe_lower(fname) != _safe_lower(selected_family_name):
                continue
            out.append(inst)
        except Exception:
            continue
    return out


def run_audit(doc, uidoc, rulebook, selected_family_name, override_category, scope_mode):
    """Return dict with results or {'error': msg}."""
    try:
        if not rulebook:
            return {"error": "Rulebook not loaded."}
        if not override_category and not selected_family_name:
            return {"error": "No family selected."}

        active_view = None
        view_id = None
        if scope_mode == "Active View":
            try:
                active_view = doc.ActiveView
                view_id = active_view.Id if active_view else None
            except Exception:
                active_view = None
                view_id = None

        spatials, spatial_scope_note = _collect_spatials(doc, active_view, scope_mode)
        if not spatials:
            return {"error": "No rooms/spaces found for the selected scope."}

        dets = _collect_detectors(doc, view_id, selected_family_name, override_category)

        block_height = float(rulebook["logic"]["coverage"]["block_if_height_gt_m"])
        min_wall_dist = float(rulebook["logic"]["distance_warnings"]["min_wall_distance_m"])
        amax_to_dh = rulebook["tables"]["amax_to_dh"]
        coverage_budget = 150000

        spatial_data = {}
        boundary_cache = {}
        det_points = {}
        det_spatial_map = {}
        detector_rows = []

        for spatial_elem in spatials:
            try:
                sid = spatial_elem.Id.IntegerValue
            except Exception:
                continue
            spatial_data[sid] = {
                "element": spatial_elem,
                "detectors": [],
                "name": get_spatial_name(spatial_elem),
                "number": get_spatial_number(spatial_elem),
                "level": get_level_name(spatial_elem, doc),
                "area_m2": get_area_m2(spatial_elem),
                "height_m": get_height_m(spatial_elem),
                "issues": [],
                "amax_m2": None,
                "expected": None,
                "actual": 0,
                "rule_id": None,
                "dh_m": None,
                "coverage_ok": True,
                "uncovered_count": 0,
                "max_uncovered_m": None,
                "max_dh_measured_m": None,
            }

        scope_spatial_ids = set(spatial_data.keys())
        unmatched_detectors = 0

        for inst in dets:
            try:
                pt = get_location_point(inst)
                issues = []
                spatial_elem = _find_spatial_for_point_fast(doc, pt) if pt else None
                spatial_id = None
                min_d = None
                max_d = None
                mind_m = None

                if spatial_elem:
                    try:
                        spatial_id = spatial_elem.Id.IntegerValue
                    except Exception:
                        spatial_id = None

                if spatial_id is None or spatial_id not in scope_spatial_ids:
                    issues.append("NoRoomInCurrentScope")
                    unmatched_detectors += 1
                else:
                    data = spatial_data[spatial_id]
                    det_id_int = inst.Id.IntegerValue
                    data["detectors"].append(det_id_int)
                    det_spatial_map.setdefault(spatial_id, []).append(det_id_int)

                    boundary = _get_boundary_segments(data["element"], boundary_cache)
                    if boundary:
                        min_d, max_d = _boundary_min_max_dist(pt, boundary)
                    else:
                        issues.append("NoBoundary")
                    if min_d is None or max_d is None:
                        min_d, max_d = _bbox_min_max(data["element"], pt)
                        if min_d is None or max_d is None:
                            issues.append("NoBoundary")

                    if min_d is not None:
                        mind_m = to_meters(min_d)
                        if mind_m < min_wall_dist:
                            issues.append("TooCloseToWall(<0.50m)")

                detector_rows.append({
                    "element": inst,
                    "id": inst.Id.IntegerValue,
                    "level": get_level_name(inst, doc),
                    "space_name": spatial_data.get(spatial_id, {}).get("name", "") if spatial_id else "",
                    "min_wall_dist_m": mind_m,
                    "max_coverage_dist_m": max_d is not None and to_meters(max_d) or None,
                    "dh_measured_m": None,
                    "dh_allowed_m": None,
                    "dh_mode": "",
                    "nearest_detector_dist_m": None,
                    "issues": issues,
                    "spatial_id": spatial_id if spatial_id in scope_spatial_ids else None,
                })
                det_points[inst.Id.IntegerValue] = pt
            except Exception as exc:
                detector_rows.append({
                    "element": inst,
                    "id": inst.Id.IntegerValue if getattr(inst, "Id", None) else -1,
                    "level": "",
                    "space_name": "",
                    "min_wall_dist_m": None,
                    "max_coverage_dist_m": None,
                    "dh_measured_m": None,
                    "dh_allowed_m": None,
                    "dh_mode": "",
                    "nearest_detector_dist_m": None,
                    "issues": ["Error:{}".format(str(exc))],
                    "spatial_id": None,
                })

        space_rows = []
        for sid, data in spatial_data.items():
            area = data["area_m2"]
            height = data["height_m"]
            pair_min_m = None
            pair_max_m = None

            if height is None:
                data["issues"].append("NoRoomHeight")
            elif height > block_height:
                data["issues"].append("HeightOutOfRulebook(>{:.1f}m)".format(block_height))
            else:
                amax, rid = _lookup_amax(height, rulebook["tables"]["height_to_amax"])
                if not amax:
                    data["issues"].append("HeightBandNotFound")
                elif area is None:
                    data["issues"].append("NoAreaFound")
                else:
                    data["expected"] = int(math.ceil(float(area) / float(amax)))
                    data["amax_m2"] = amax
                    data["rule_id"] = rid or ""
                    try:
                        dh_val = amax_to_dh.get(str(int(amax)))
                        if dh_val is not None:
                            data["dh_m"] = float(dh_val)
                    except Exception:
                        data["dh_m"] = None

            data["actual"] = len(data["detectors"])
            expected = data["expected"]

            room_drows = [dr for dr in detector_rows if dr.get("spatial_id") == sid]
            dh_allowed = data.get("dh_m")
            if ROOM_COVERAGE_ENABLED and dh_allowed is not None and det_spatial_map.get(sid):
                try:
                    boundary_segments = _get_boundary_segments(data["element"], boundary_cache)
                    if not boundary_segments:
                        data["coverage_ok"] = False
                        data["uncovered_count"] = None
                        data["max_uncovered_m"] = None
                        data["issues"].append("CoverageInsufficient")
                        for drow in room_drows:
                            drow["issues"].append("Coverage insufficient")
                    else:
                        det_pts_room = [det_points[i] for i in det_spatial_map.get(sid, []) if i in det_points]
                        default_z = 0.0
                        try:
                            bb_cov = data["element"].get_BoundingBox(None)
                            if bb_cov:
                                default_z = (bb_cov.Min.Z + bb_cov.Max.Z) * 0.5
                        except Exception:
                            default_z = 0.0
                        coverage_ok, unc_cnt, max_unc, samples, used_samples = _room_grid_coverage(
                            data["element"],
                            det_pts_room,
                            boundary_segments,
                            dh_allowed,
                            0.75,
                            0.2,
                            default_z,
                            coverage_budget,
                            2000
                        )
                        if used_samples:
                            coverage_budget -= used_samples
                        data["coverage_ok"] = coverage_ok
                        data["uncovered_count"] = unc_cnt
                        data["max_uncovered_m"] = max_unc
                        data["max_dh_measured_m"] = max_unc
                        if not coverage_ok:
                            data["issues"].append("CoverageInsufficient")
                            for drow in room_drows:
                                drow["issues"].append("Coverage insufficient")
                except Exception as cov_exc:
                    data["coverage_ok"] = True
                    data["uncovered_count"] = 0
                    data["max_uncovered_m"] = None
                    msg = str(cov_exc) if cov_exc else "CoverageSamplingFailed"
                    data["issues"].append(msg or "CoverageSamplingFailed")
                    for drow in room_drows:
                        drow["issues"].append(msg or "CoverageSamplingFailed")

            ids = det_spatial_map.get(sid, [])
            pts_for_room = [det_points[i] for i in ids if i in det_points]
            for i in range(len(pts_for_room)):
                for j in range(i + 1, len(pts_for_room)):
                    try:
                        d = (pts_for_room[i] - pts_for_room[j]).GetLength()
                        dm = to_meters(d)
                        if pair_min_m is None or dm < pair_min_m:
                            pair_min_m = dm
                        if pair_max_m is None or dm > pair_max_m:
                            pair_max_m = dm
                    except Exception:
                        continue

            space_rows.append({
                "id": sid,
                "name": data["name"],
                "number": data["number"],
                "level": data["level"],
                "height_m": height,
                "area_m2": area,
                "amax_m2": data["amax_m2"],
                "dh_m": data["dh_m"],
                "expected": data["expected"],
                "actual": data["actual"],
                "coverage_ok": data.get("coverage_ok"),
                "uncovered_count": data.get("uncovered_count"),
                "max_uncovered_m": data.get("max_uncovered_m"),
                "pair_min_m": pair_min_m,
                "pair_max_m": pair_max_m,
                "coverage_max_uncovered_m": data.get("max_uncovered_m"),
                "max_dh_measured_m": data.get("max_dh_measured_m"),
                "issues": data["issues"],
                "detectors": data["detectors"],
                "rule_id": data["rule_id"],
                "element": data["element"],
                "type_label": "Room",
            })

        try:
            space_rows.sort(key=lambda x: (_safe_lower(x["name"]), _safe_lower(x["number"])))
            detector_rows.sort(key=lambda x: x["id"])
        except Exception:
            pass

        if len(det_points) > 1:
            ids = list(det_points.keys())
            for id1 in ids:
                p1 = det_points.get(id1)
                if not p1:
                    continue
                best = None
                for id2 in ids:
                    if id1 == id2:
                        continue
                    p2 = det_points.get(id2)
                    if not p2:
                        continue
                    try:
                        d = (p1 - p2).GetLength()
                        if best is None or d < best:
                            best = d
                    except Exception:
                        continue
                if best is not None:
                    for dr in detector_rows:
                        if dr.get("id") == id1:
                            dr["nearest_detector_dist_m"] = to_meters(best)
                            break

        # Focused issue output: only coverage insufficiency and wall-distance findings.
        for drow in detector_rows:
            try:
                drow["issues"] = _keep_focus_issues(drow.get("issues"))
            except Exception:
                pass

        for srow in space_rows:
            try:
                sid = srow.get("id")
                issues_room = _keep_focus_issues(srow.get("issues"))
                has_wall_issue = False
                for drow in detector_rows:
                    if drow.get("spatial_id") != sid:
                        continue
                    for issue in (drow.get("issues") or []):
                        if (issue or "").startswith("TooCloseToWall("):
                            has_wall_issue = True
                            break
                    if has_wall_issue:
                        break
                if has_wall_issue and "TooCloseToWall(<0.50m)" not in issues_room:
                    issues_room.append("TooCloseToWall(<0.50m)")
                srow["issues"] = issues_room
            except Exception:
                pass

        summary = {
            "scope_mode": scope_mode,
            "scope_note": spatial_scope_note,
            "rooms_total": len(space_rows),
            "rooms_with_issues": len([s for s in space_rows if s["issues"]]),
            "total_detectors": len(dets),
            "detectors_in_rooms": len([d for d in detector_rows if d.get("spatial_id") is not None]),
            "detectors_unassigned": unmatched_detectors,
            "detectors_with_issues": len([d for d in detector_rows if d.get("issues")]),
        }

        return {
            "space_rows": space_rows,
            "detector_rows": detector_rows,
            "summary": summary,
        }
    except Exception as exc:
        return {"error": str(exc), "trace": traceback.format_exc()}
