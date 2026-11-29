# Nexa Settings v3 Design System

## Design review

The v2 prototype had four structural problems:

1. Module switching used top-level tabs, but the requested information architecture is a secondary navigation menu.
2. Bento spans such as 4/5/7/8 created uneven card sizes and a scattered reading order.
3. Tables, compact lists, metrics, and actions changed shape from block to block.
4. Dense 8px action labels and small toggles did not meet comfortable admin-console interaction targets.

## Layout

- Platform sidebar remains the global application shell.
- Settings uses a persistent secondary sidebar for modules: Agent Runner, Works Bot, Message Platform, Graphify.
- The content area is one vertical stack of full-width Settings list cards.
- No top module tabs, bento spans, uneven card grids, or permanent blank detail panel.
- Edit opens a focused modal/drawer; the underlying list remains visible.

## Colors

Light theme:

- Primary: `#5B57C9`
- Primary soft: `#EFEEFF`
- Background: `#F5F6FA`
- Surface: `#FFFFFF`
- Border: `#E2E7EF`
- Text primary: `#1D2739`
- Text secondary: `#6F7A8F`
- Success: `#18794E`
- Warning: `#9B6617`
- Danger: `#B03B45`
- Info: `#286A9C`

Dark theme uses the same semantic roles with `#0F1727` background, `#172235` surface, and `#2A3850` borders.

## Typography

- Font family: Inter, ui-sans-serif, system-ui.
- Page title: 24px / 700.
- Card title: 14px / 700.
- Row title: 12px / 650.
- Body: 12px / 400.
- Caption: 10px / 450.
- Table header: 10px / 700, uppercase where useful.

## Spacing

- Base unit: 4px.
- Standard values: 4, 8, 12, 16, 20, 24, 32, 40.
- Card padding: 20px.
- Row vertical padding: 12px.
- Card gap: 16px.
- Secondary navigation width: 232px.
- Platform sidebar width: 216px.

## Components

### Settings list card

- Full content width.
- 12px radius, 1px border, subtle shadow.
- Header: icon, title, description, aligned actions.
- Body: one consistent list or table treatment.
- Footer only for operational controls such as Pause, Drain, Refresh, or Export.

### List row

- Minimum 52px height.
- Primary text on the left, status in the middle, actions on the right.
- Enable/disable uses a labeled switch with a visible state.
- Edit and Delete use icon buttons with accessible labels and tooltips.
- Destructive actions use danger color and confirmation in production.

### Controls

- Standard button height: 36px; mobile minimum 44px.
- Icon button: 36×36px; mobile 44×44px.
- Focus ring: 2px primary outline with 3px offset.
- Toggle: 40×22px with a visible label, not color alone.

### Modal

- Used for create/edit forms.
- 560px maximum width, responsive to viewport.
- Escape closes, focus moves into the dialog, and focus returns to the trigger in production.

## Motion

- 150–200ms ease transitions for hover, focus, toggle, and modal entry.
- Respect `prefers-reduced-motion`.
- No scroll-triggered or decorative animation in dense admin views.

## Accessibility

- WCAG 2.1 AA contrast targets.
- Semantic `nav`, `main`, `section`, `table`, and dialog landmarks.
- Visible keyboard focus for every interactive element.
- No meaning conveyed by color alone.
- Status text accompanies toggles and badges.
- Responsive tables become stacked rows on narrow screens.
