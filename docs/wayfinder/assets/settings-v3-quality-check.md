# Settings v3 Quality Check

## Design-system adherence

- [x] Uses the colors, typography, spacing, radii, and component rules from [settings-v3-design.md](settings-v3-design.md).
- [x] Uses a secondary navigation sidebar instead of top module tabs.
- [x] Uses one vertical stack of full-width list cards; no bento spans or uneven card sizes.
- [x] Uses one consistent row pattern for status, enable/disable, edit, and delete.
- [x] Uses inline SVG icons instead of raster icons or text abbreviations.
- [x] Includes a light/dark theme toggle with semantic color variables.

## Interaction verification

Browser-verified with Playwright:

- [x] All eight Agent Runner list cards render at the same width.
- [x] Organization switching filters repositories correctly.
- [x] Repository connect and remove actions update visible state.
- [x] Provider create action opens the modal and updates in-memory state.
- [x] Enable/disable switches update `aria-checked` and prototype state.
- [x] Edit opens an accessible dialog and Save closes it with feedback.
- [x] Module navigation switches between Agent Runner and Works Bot.
- [x] Theme toggle switches the root theme.
- [x] No uncaught browser errors.

## Accessibility checks

- [x] Semantic `nav`, `main`, `section`, `table`, and dialog landmarks.
- [x] Skip link to the Settings main region.
- [x] Visible `:focus-visible` outline.
- [x] Accessible names on icon-only buttons.
- [x] Switches expose `role="switch"` and `aria-checked`.
- [x] Status is communicated with text, not color alone.
- [x] Mobile layout increases button and switch target sizes.
- [ ] Full automated WCAG 2.1 AA audit and screen-reader pass remain production tasks.

## Responsive and performance checks

- [x] Desktop secondary navigation becomes a horizontal scroll strip on narrow screens.
- [x] Tables scroll horizontally or stack within their card on mobile.
- [x] No external fonts, images, or runtime dependencies.
- [x] CSS and JavaScript are inline for a single-file prototype.
- [x] Motion is limited to short hover/focus/toast transitions.

## Prototype limitations

- State is in memory only and resets on reload.
- Add/Edit forms are generic and do not validate Provider-specific fields.
- Delete actions are immediate in the prototype; production requires confirmation and audit.
- GitHub App, credential validation, and Worker operations are represented but not connected to real services.
