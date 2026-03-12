# Changelog

## 0.2.0 - 2026-03-12
- Refactored to a single unified room workflow (one `Rooms` tab).
- Fixed active-view behavior to avoid whole-model detector fallback when scope is `Active View`.
- Added active-view room/space collection with level-based fallback when view collectors return no spatials.
- Removed legacy split audit pipeline and deleted obsolete module references.
- Removed extra tabs and related UI plumbing in favor of one unified `Rooms` tab.
- Rebuilt room preview + selection workflow for the simplified UI.
- Simplified `rulebook.example.json` to room-based logic only.
- Updated `rulebook_loader` validation for the simplified rulebook schema.

## 0.1.0 - 2026-03-12
- Created a clean GitHub-ready copy containing only the Fire Alarm Audit tool.
- Excluded unrelated tools and generated output snapshots.
- Switched to a user-provided rulebook workflow:
  - Added `rules/rulebook.example.json`.
  - `rules/rulebook.json` must be created by each user.
- Standardized loader behavior to `rules/rulebook.json`.
- Improved missing rulebook setup messaging.
- Renamed extension/tab/panel/button paths to generic names.
- Replaced branded UI and runtime text with generic English labels.
- Updated rulebook template to English-only sample values.
- Fixed CSV export header/row mismatch.
