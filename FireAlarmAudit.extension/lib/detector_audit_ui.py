# -*- coding: utf-8 -*-
import os
import System

from pyrevit import forms, DB
from System.Collections.Generic import List
from System import Environment
import clr

clr.AddReference("PresentationFramework")
import Microsoft.Win32
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Shapes import Polyline, Ellipse, Line
from System.Windows.Media import SolidColorBrush, Color
from System.Windows.Threading import DispatcherTimer


class _RoomRowView(object):
    def __init__(self, data):
        self.Data = data
        self.Name = data.get("name") or ""
        self.Number = data.get("number") or ""
        self.Level = data.get("level") or ""
        self.Height = "" if data.get("height_m") is None else "{:.2f}".format(float(data.get("height_m")))
        self.Area = "" if data.get("area_m2") is None else "{:.2f}".format(float(data.get("area_m2")))
        self.Amax = "" if data.get("amax_m2") is None else str(data.get("amax_m2"))
        self.Dh = "" if data.get("dh_m") is None else "{:.2f}".format(float(data.get("dh_m")))
        self.Expected = "" if data.get("expected") is None else str(data.get("expected"))
        self.Actual = str(data.get("actual", ""))
        self.Detectors = str(len(data.get("detectors") or []))
        self.Status = "Issue" if (data.get("issues") or []) else "OK"
        self.Issues = ", ".join(data.get("issues") or [])


class DetectorAuditWindow(forms.WPFWindow):
    def __init__(self, doc, uidoc, rulebook_path, rulebook_error, run_callback):
        xaml_path = os.path.join(os.path.dirname(__file__), "detector_audit_ui.xaml")
        forms.WPFWindow.__init__(self, xaml_path)
        self.doc = doc
        self.uidoc = uidoc
        self.run_callback = run_callback
        self.rulebook_path = rulebook_path or ""
        self.rulebook_error = rulebook_error or ""

        self.selected_type_id = None
        self.selected_family_name = None
        self.selected_info = ""
        self.room_rows = []
        self.detector_rows = []
        self.summary = {}
        self._room_by_id = {}
        self._current_room_id = None

        self._resize_timer = DispatcherTimer()
        self._resize_timer.Interval = System.TimeSpan.FromMilliseconds(150)
        self._resize_timer.Tick += self._on_resize_tick
        self.PreviewCanvas.SizeChanged += self._on_canvas_size_changed

        self._update_rulebook_banner(self.rulebook_path, self.rulebook_error)
        self.ChooseTypeBtn.Click += self._on_choose_type
        self.RunBtn.Click += self._on_run
        self.AllCategoryCheck.Click += self._update_run_state
        self.ShowIssuesCheck.Click += self._refresh_room_grid
        self.RoomsGrid.SelectionChanged += self._on_room_selection_changed
        self.RoomsGrid.MouseDoubleClick += self._on_room_double_click
        self.SelectBtn.Click += self._on_select_btn
        self.ZoomBtn.Click += self._on_zoom_btn
        self.ExportBtn.Click += self._on_export
        self.CopyBtn.Click += self._on_copy

        self._clear_preview("Select a room to preview.")
        self._update_run_state(None, None)

    def _update_run_state(self, sender, args):
        self.RunBtn.IsEnabled = bool(self.selected_family_name or self.AllCategoryCheck.IsChecked)

    def _set_status(self, text):
        self.StatusText.Text = text or ""

    def _update_rulebook_banner(self, rulebook_path, rulebook_error):
        self.rulebook_path = rulebook_path or ""
        self.rulebook_error = rulebook_error or ""
        self.RulebookInfo.Text = "Rulebook required: place rulebook.json in the rules folder of this extension."
        self.RulebookPath.Text = "Current rulebook path: {}".format(self.rulebook_path or "(not found)")
        if self.rulebook_error:
            self.RulebookStatus.Text = "Rulebook status: {}".format(self.rulebook_error)
            self.RulebookStatus.Foreground = SolidColorBrush(Color.FromArgb(255, 255, 160, 160))
        else:
            self.RulebookStatus.Text = "Rulebook status: Loaded"
            self.RulebookStatus.Foreground = SolidColorBrush(Color.FromArgb(255, 150, 230, 170))

    def _on_choose_type(self, sender, args):
        try:
            items = []
            symbols = DB.FilteredElementCollector(self.doc).OfCategory(DB.BuiltInCategory.OST_FireAlarmDevices).OfClass(DB.FamilySymbol)
            for sym in symbols:
                try:
                    fam = sym.Family if hasattr(sym, "Family") else None
                    fname = fam.Name if fam else ""
                    tname = sym.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString()
                    label = "{} : {}".format(fname, tname)
                    items.append((fname, label))
                except Exception:
                    continue
            if not items:
                forms.alert("No fire alarm device families found in this model.", title="Fire Alarm Audit")
                return
            items.sort(key=lambda x: x[1].lower())
            labels = [i[1] for i in items]
            choice = forms.SelectFromList.show(labels, title="Choose Fire Alarm Family")
            if not choice:
                return
            fam_name = items[labels.index(choice)][0]
            self.selected_family_name = fam_name
            self.selected_type_id = None
            self.selected_info = choice
            self.SelectedInfo.Text = choice
            self._update_run_state(None, None)
        except Exception as exc:
            forms.alert("Type selection failed: {}".format(exc), title="Fire Alarm Audit")

    def _get_scope_mode(self):
        try:
            itm = self.ScopeCombo.SelectedItem
            if hasattr(itm, "Content"):
                return itm.Content.ToString()
            return str(itm)
        except Exception:
            return "Active View"

    def _on_run(self, sender, args):
        try:
            self._set_status("Running...")
            res = self.run_callback(
                self.selected_family_name,
                bool(self.AllCategoryCheck.IsChecked),
                self._get_scope_mode()
            )
            if not res:
                self._set_status("")
                return

            if res.get("error"):
                err = res.get("error") or ""
                err_l = err.lower()
                trace = res.get("trace") or ""
                rb_path = res.get("_rulebook_path") or self.rulebook_path
                is_rulebook_config_error = (
                    "missing rulebook" in err_l
                    or "failed to load rulebook" in err_l
                    or "rulebook structure" in err_l
                    or "rulebook not loaded" in err_l
                    or "logic.coverage" in err_l
                    or "tables." in err_l
                )
                if is_rulebook_config_error:
                    self._update_rulebook_banner(rb_path, err)
                else:
                    msg = err
                    if trace:
                        msg = "{}\n\n{}".format(err, trace)
                    forms.alert(msg, title="Fire Alarm Audit")
                self._set_status("")
                return

            self.room_rows = res.get("space_rows") or []
            self.detector_rows = res.get("detector_rows") or []
            self.summary = res.get("summary") or {}

            rb_path = res.get("_rulebook_path")
            if rb_path:
                self.rulebook_path = rb_path
            self._update_rulebook_banner(self.rulebook_path, "")

            self._build_lookups()
            self._refresh_room_grid(None, None)
            self._set_status(
                "Rooms: {} | Rooms with issues: {} | Detectors in scope: {} | Detector issues: {} | {}".format(
                    self.summary.get("rooms_total", len(self.room_rows)),
                    self.summary.get("rooms_with_issues", 0),
                    self.summary.get("total_detectors", 0),
                    self.summary.get("detectors_with_issues", 0),
                    self.summary.get("scope_note", "")
                )
            )
        except Exception as exc:
            forms.alert("Audit run failed: {}".format(exc), title="Fire Alarm Audit")
            self._set_status("")

    def _refresh_room_grid(self, sender, args):
        show_only = bool(self.ShowIssuesCheck.IsChecked)
        rows = []
        for room in self.room_rows:
            if show_only and not room.get("issues"):
                continue
            rows.append(_RoomRowView(room))
        self.RoomsGrid.ItemsSource = rows
        try:
            if rows:
                self.RoomsGrid.SelectedIndex = 0
            else:
                self._clear_preview("No rooms in current result.")
        except Exception:
            pass

    def _selected_room_data(self):
        try:
            row = self.RoomsGrid.SelectedItem or self.RoomsGrid.CurrentItem
            if row and hasattr(row, "Data"):
                return row.Data
        except Exception:
            pass
        return None

    def _select_element_ids(self, ids):
        if not ids:
            return
        try:
            lst = List[DB.ElementId]()
            for i in ids:
                lst.Add(DB.ElementId(int(i)))
            self.uidoc.Selection.SetElementIds(lst)
        except Exception:
            pass

    def _zoom_to_ids(self, ids):
        if not ids:
            return
        try:
            lst = List[DB.ElementId]()
            for i in ids:
                lst.Add(DB.ElementId(int(i)))
            self.uidoc.ShowElements(lst)
        except Exception:
            pass

    def _on_room_double_click(self, sender, args):
        room = self._selected_room_data()
        if not room:
            return
        ids = room.get("detectors") or []
        self._select_element_ids(ids)
        self._zoom_to_ids(ids)

    def _on_room_selection_changed(self, sender, args):
        room = self._selected_room_data()
        if not room:
            self._clear_preview("Select a room to preview.")
            return
        self._current_room_id = room.get("id")
        self._render_room_preview(room)

    def _on_select_btn(self, sender, args):
        room = self._selected_room_data()
        if not room:
            return
        self._select_element_ids(room.get("detectors") or [])

    def _on_zoom_btn(self, sender, args):
        room = self._selected_room_data()
        if not room:
            return
        self._zoom_to_ids(room.get("detectors") or [])

    def _on_export(self, sender, args):
        dlg = Microsoft.Win32.SaveFileDialog()
        dlg.FileName = "fire_alarm_audit.csv"
        try:
            dlg.InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.Desktop)
        except Exception:
            pass
        result = dlg.ShowDialog()
        if not result:
            return
        path = dlg.FileName
        try:
            lines = []
            lines.append("Rooms")
            lines.append("Name,Number,Level,Height_m,Area_m2,Amax_m2,DhAllowed_m,Expected,Actual,Detectors,Issues")
            for room in self.room_rows:
                if self.ShowIssuesCheck.IsChecked and not room.get("issues"):
                    continue
                line = [
                    (room.get("name") or "").replace(",", " "),
                    (room.get("number") or "").replace(",", " "),
                    (room.get("level") or "").replace(",", " "),
                    "" if room.get("height_m") is None else "{:.2f}".format(float(room.get("height_m"))),
                    "" if room.get("area_m2") is None else "{:.2f}".format(float(room.get("area_m2"))),
                    "" if room.get("amax_m2") is None else str(room.get("amax_m2")),
                    "" if room.get("dh_m") is None else "{:.2f}".format(float(room.get("dh_m"))),
                    "" if room.get("expected") is None else str(room.get("expected")),
                    str(room.get("actual", 0)),
                    str(len(room.get("detectors") or [])),
                    "|".join(room.get("issues") or []),
                ]
                lines.append(",".join(line))
            lines.append("")
            lines.append("Detectors with issues")
            lines.append("ElementId,Level,Room,MinWallDist_m,MaxCoverageDist_m,NearestDetDist_m,Issues")
            for det in self.detector_rows:
                if not det.get("issues"):
                    continue
                line = [
                    str(det.get("id")),
                    (det.get("level") or "").replace(",", " "),
                    (det.get("space_name") or "").replace(",", " "),
                    "" if det.get("min_wall_dist_m") is None else "{:.2f}".format(float(det.get("min_wall_dist_m"))),
                    "" if det.get("max_coverage_dist_m") is None else "{:.2f}".format(float(det.get("max_coverage_dist_m"))),
                    "" if det.get("nearest_detector_dist_m") is None else "{:.2f}".format(float(det.get("nearest_detector_dist_m"))),
                    "|".join(det.get("issues") or []),
                ]
                lines.append(",".join(line))
            with open(path, "w") as f:
                f.write("\n".join(lines))
            self._set_status("CSV saved to {}".format(path))
        except Exception as exc:
            forms.alert("Export failed: {}".format(exc), title="Fire Alarm Audit")

    def _on_copy(self, sender, args):
        txt = "Fire Alarm Audit: Rooms {} | Rooms with issues {} | Detectors {}".format(
            self.summary.get("rooms_total", 0),
            self.summary.get("rooms_with_issues", 0),
            self.summary.get("total_detectors", 0),
        )
        try:
            forms.clipboard_copy(txt)
            self._set_status("Summary copied")
        except Exception:
            self._set_status("")

    def _clear_preview(self, message):
        try:
            self.PreviewCanvas.Children.Clear()
            self.PreviewMessage.Text = message or ""
            self.PreviewDebug.Text = ""
        except Exception:
            pass

    def _render_room_preview(self, room):
        try:
            preview = self._build_preview_data(room)
            loops = preview.get("loops") or []
            dets = preview.get("detectors") or []
            radius_ft = preview.get("radius_ft")
            if not loops and not dets:
                self._clear_preview("No geometry found for this room.")
                return

            self.PreviewCanvas.Children.Clear()
            canvas_w = max(float(self.PreviewCanvas.ActualWidth or 0), 320.0)
            canvas_h = max(float(self.PreviewCanvas.ActualHeight or 0), 240.0)
            margin = 12.0

            pts_for_bbox = []
            for lp in loops:
                pts_for_bbox.extend(lp)
            pts_for_bbox.extend(dets)
            if not pts_for_bbox:
                self._clear_preview("No preview geometry available.")
                return

            minx = min([p[0] for p in pts_for_bbox])
            miny = min([p[1] for p in pts_for_bbox])
            maxx = max([p[0] for p in pts_for_bbox])
            maxy = max([p[1] for p in pts_for_bbox])

            span_x = max(maxx - minx, 1e-6)
            span_y = max(maxy - miny, 1e-6)
            pad_x = span_x * 0.08
            pad_y = span_y * 0.08
            minx -= pad_x
            maxx += pad_x
            miny -= pad_y
            maxy += pad_y
            span_x = maxx - minx
            span_y = maxy - miny

            usable_w = max(canvas_w - 2 * margin, 20.0)
            usable_h = max(canvas_h - 2 * margin, 20.0)
            px_per_ft = min(usable_w / span_x, usable_h / span_y)
            if px_per_ft <= 0:
                px_per_ft = 1.0
            px_per_m = px_per_ft * 3.280839895

            def _map(pt):
                x = margin + (pt[0] - minx) * px_per_ft
                y = canvas_h - margin - (pt[1] - miny) * px_per_ft
                return x, y

            boundary_brush = SolidColorBrush(Color.FromArgb(220, 110, 190, 255))
            det_brush = SolidColorBrush(Color.FromArgb(230, 255, 190, 70))
            radius_brush = SolidColorBrush(Color.FromArgb(80, 255, 210, 110))

            for lp in loops:
                if not lp:
                    continue
                poly = Polyline()
                poly.Stroke = boundary_brush
                poly.StrokeThickness = 1.2
                for pt in lp:
                    sx, sy = _map(pt)
                    poly.Points.Add(System.Windows.Point(sx, sy))
                self.PreviewCanvas.Children.Add(poly)

            if radius_ft and radius_ft > 0:
                rpx = float(radius_ft) * px_per_ft
                for pt in dets:
                    sx, sy = _map(pt)
                    el = Ellipse()
                    el.Width = rpx * 2.0
                    el.Height = rpx * 2.0
                    el.Stroke = radius_brush
                    el.StrokeThickness = 1.0
                    Canvas.SetLeft(el, sx - rpx)
                    Canvas.SetTop(el, sy - rpx)
                    self.PreviewCanvas.Children.Add(el)

            for pt in dets:
                sx, sy = _map(pt)
                dot = Ellipse()
                dot.Width = 5
                dot.Height = 5
                dot.Fill = det_brush
                Canvas.SetLeft(dot, sx - 2.5)
                Canvas.SetTop(dot, sy - 2.5)
                self.PreviewCanvas.Children.Add(dot)

            self._draw_scale_bar(canvas_w, canvas_h, margin, px_per_m)

            issues_txt = ", ".join(room.get("issues") or [])
            cov = room.get("coverage_ok")
            cov_txt = "Coverage: OK" if cov is True else ("Coverage: Insufficient" if cov is False else "Coverage: n/a")
            self.PreviewMessage.Text = "{} {} | Detectors: {} | {}".format(
                room.get("name") or "",
                room.get("number") or "",
                len(room.get("detectors") or []),
                cov_txt,
            )
            self.PreviewDebug.Text = issues_txt or "No issues."
        except Exception:
            self._clear_preview("Preview unavailable.")

    def _build_preview_data(self, room):
        data = {"loops": [], "detectors": [], "radius_ft": None}
        try:
            dh_m = room.get("dh_m")
            if dh_m is not None:
                data["radius_ft"] = DB.UnitUtils.ConvertToInternalUnits(float(dh_m), DB.UnitTypeId.Meters)
        except Exception:
            data["radius_ft"] = None

        try:
            spatial = room.get("element")
            if spatial:
                data["loops"] = self._extract_boundary_loops(spatial)
        except Exception:
            data["loops"] = []

        try:
            det_ids = room.get("detectors") or []
            data["detectors"] = self._get_detector_points(det_ids)
        except Exception:
            data["detectors"] = []

        return data

    def _extract_boundary_loops(self, spatial):
        loops = []
        try:
            opts = DB.SpatialElementBoundaryOptions()
            opts.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Finish
            segs = spatial.GetBoundarySegments(opts)
            if not segs or len(segs) == 0:
                opts.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Center
                segs = spatial.GetBoundarySegments(opts)
            if not segs:
                return loops
            for seglist in segs:
                pts = []
                for seg in seglist:
                    curve = seg.GetCurve()
                    tess = None
                    try:
                        tess = curve.Tessellate()
                    except Exception:
                        tess = None
                    if tess and len(tess) > 0:
                        for xyz in tess:
                            pts.append((xyz.X, xyz.Y))
                    else:
                        try:
                            s = curve.GetEndPoint(0)
                            e = curve.GetEndPoint(1)
                            pts.append((s.X, s.Y))
                            pts.append((e.X, e.Y))
                        except Exception:
                            continue
                if pts:
                    if pts[0] != pts[-1]:
                        pts.append(pts[0])
                    loops.append(self._downsample_points(pts, 400))
        except Exception:
            pass
        return loops

    def _get_detector_points(self, det_ids):
        pts = []
        if not det_ids:
            return pts
        for did in det_ids:
            try:
                eid = DB.ElementId(int(did))
                el = self.doc.GetElement(eid)
                if not el:
                    continue
                loc = el.Location
                if hasattr(loc, "Point"):
                    p = loc.Point
                    pts.append((p.X, p.Y))
                elif hasattr(loc, "Curve"):
                    c = loc.Curve
                    p = c.Evaluate(0.5, True)
                    pts.append((p.X, p.Y))
            except Exception:
                continue
        return pts

    def _build_lookups(self):
        self._room_by_id = {}
        for room in self.room_rows:
            rid = room.get("id")
            if rid is not None:
                self._room_by_id[rid] = room

    def _downsample_points(self, pts, cap):
        try:
            if not pts:
                return []
            if len(pts) <= cap:
                return pts
            step = max(int(len(pts) / float(cap)), 1)
            return [pts[i] for i in range(0, len(pts), step)]
        except Exception:
            return pts

    def _on_canvas_size_changed(self, sender, args):
        try:
            self._resize_timer.Stop()
            self._resize_timer.Start()
        except Exception:
            pass

    def _on_resize_tick(self, sender, args):
        try:
            self._resize_timer.Stop()
            if self._current_room_id is None:
                return
            room = self._room_by_id.get(self._current_room_id)
            if room:
                self._render_room_preview(room)
        except Exception:
            pass

    def _draw_scale_bar(self, canvas_w, canvas_h, margin, px_per_meter):
        try:
            target_m = 5.0
            px = target_m * px_per_meter
            if px < 30:
                target_m = 2.0
                px = target_m * px_per_meter
            if px > 0.6 * canvas_w:
                target_m = 10.0
                px = target_m * px_per_meter
            if px < 20 or px > canvas_w:
                return
            y = canvas_h - margin - 14
            x0 = margin
            x1 = x0 + px
            brush = SolidColorBrush(Color.FromArgb(200, 220, 220, 220))
            base = Line()
            base.X1 = x0
            base.Y1 = y
            base.X2 = x1
            base.Y2 = y
            base.Stroke = brush
            base.StrokeThickness = 1.4
            t1 = Line()
            t1.X1 = x0
            t1.Y1 = y - 4
            t1.X2 = x0
            t1.Y2 = y + 4
            t1.Stroke = brush
            t1.StrokeThickness = 1.4
            t2 = Line()
            t2.X1 = x1
            t2.Y1 = y - 4
            t2.X2 = x1
            t2.Y2 = y + 4
            t2.Stroke = brush
            t2.StrokeThickness = 1.4
            self.PreviewCanvas.Children.Add(base)
            self.PreviewCanvas.Children.Add(t1)
            self.PreviewCanvas.Children.Add(t2)
            lbl = TextBlock()
            lbl.Text = "{:.0f} m".format(target_m)
            lbl.Foreground = brush
            lbl.FontSize = 10
            Canvas.SetLeft(lbl, x0 + px / 2.0 - 12)
            Canvas.SetTop(lbl, y - 16)
            self.PreviewCanvas.Children.Add(lbl)
        except Exception:
            pass
