# Actions — DH Lib UI 0.8.0 Explorer pilot

Baseline: Actions 0.4.0. DEV preview only, not a release candidate.

- Use the upstream working Tree/Explorer implementation byte-for-byte (22px desktop rows, 8px indentation, contextual guides, mobile touch geometry).
- Existing objects only: no unused press slots in Explorer. Physical key objects remain visible even with no bindings. Generic Presses container is flattened. Available unassigned presses are accessible from device/key context menus in press-count order.
- Add assignment opens the existing editor as a draft. Add schedule opens the existing schedule draft, from Explorer toolbar or root context menu. All writes remain on explicit Save using existing validation.
- Compact friendly names in Tree; complete entity IDs and technical details in tooltip, unchanged editor identity.
- Preserve selection, disclosure, scroll, occurrence IDs, draft guard, live state and domain logic. No new requests or runtime processes.

Library source: local /home/dev/projects/dh-app-libraries working tree, not released.
Preview asset SHA256:
  JS dd6c6055c847f3ed44f07b1e1196304fd92169ecc1d69673d056e07577d50f7a
  CSS 2ccb05105e3becef7cfe5991c39358c5a174a83975ef2c4acb38b60bb426a7ec

Do not publish this preview: the production pin still references 0.7.0. After the
actual 0.8.0 tag is available, replace both assets from the immutable tag, update
the lock file and pinned-version regression, repeat both browser suites and all
Python tests, then prepare the Actions patch release. No HOME/CORE changes.
