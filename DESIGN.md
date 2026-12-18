# DESIGN.md: OSP Logbook

> Design direction approved during the iPhone-first redesign. This file only records
> decisions that were already made; edit it when the design changes.

## Identity

- Product: internal logbook for an OSP fire brigade (Polish: Ochotnicza Straż Pożarna).
- Personality: calm, native, trustworthy, fast. It is a daily tool for the firehouse,
  felt at home on a firefighter's phone, not a marketing site.
- The UI speaks Polish. All copy is Polish, matter-of-fact and specific.
- Visual language: iOS system design (genuine platform idiom, not a copy of a specific
  app). It should feel like a built-in iOS app.

## Palette

- Background: pure black `#000000`.
- Grouped cells / surfaces: `#1c1c1e`.
- Secondary fills: `#2c2c2e` (buttons, chips).
- Tertiary fills: `#3a3a3c`.
- Labels: `rgba(235,235,245,.6)` secondary, `rgba(235,235,245,.3)` tertiary.
- Separators: `rgba(84,84,88,.6)`.
- Accent (the fire identity): `#e65100`, reserved for the primary action only
  (darkened from `#ff5e00` for WCAG AA contrast on black).
- Filled primary buttons (`.btn-primary`, `.search-btn`, `.fab`, `.login-btn`):
  `#c44500` background with white text (5.0:1); pressed/hover `#a33900`.
- System colors used strictly for meaning: red `#ff453a` (error/overdue),
  green `#30d158` (success/completed), yellow `#ffd60a` (warning).
- Neutrals do not count toward the core palette. Active palette: black + greys +
  1 accent + 3 semantic system colors. No gradients, no glows, no orbs.

## Typography

- System font stack: `-apple-system, "SF Pro Text", system-ui, "Segoe UI"`.
- Hierarchies mirror iOS: large-title (28r, 700), title3 (20r), headline (17r, 600),
  body (17r), subheadline (15r), footnote (13r), caption (12r).
- Numbers (odometers, prices, stats) use tabular figures via `font-variant-numeric`.
- No uppercase micro-labels, no wide letter-spacing, no monospace.

## Components

- **Navigation bar**: large title that collapses to inline on scroll; `+` action
  reserved for the primary creation action on Start.
- **Tab bar**: 49pt, 5 items, safe-area aware (home indicator), selected item tinted
  with the accent.
- **Lists**: inset grouped (`border-radius 10r`), rows inside with hairline separators
  and leading padding 16r. Sections separated, not bordered.
- **Cells**: title (body, white) + subtitle (footnote, secondary label).
- **Cards on Start**: `.stats-grid` (3 tiles) and `.vehicle-cell*` (name + plate +
  last-trip line + per-vehicle action buttons); iOS Settings/Home Screen idiom.
- **Forms**: grouped cells; every field is a row with label + input, 44px min height.
- **Buttons**: `.btn` base, `.btn-primary` (accent fill, white text), `.btn-secondary`
  (tertiary-fill cell), `.btn-danger` (red text, iOS destructive idiom), `.btn-sm`.
- **Chips**: segmented-control idiom for period filters (month/quarter, this/last).
- **Bottom sheet**: docked, rounded 10r top corners, grabber, drag-to-dismiss + Esc.
- **Empty states**: centered icon + short Polish message + primary action.
- **Loading state**: skeleton placeholder matching final cell geometry (never screenshots).
- **Error state**: inline `.alert` blocks or full-screen error page with "Wróć na start".
- **Toast**: compact, bottom of screen, auto-dismiss, no icon churn.
- **Icon style**: one-line SVG strokes matching SF Symbols weight; fire logo = flame.

## Motion

- System springs only: `cubic-bezier(.32,.72,0,1)` / ~0.4s. No bounce, no fade-up
  choreography, no parallax. Motion is for feedback (button press, pressables dim),
  sheet dismissal, and list/tab transitions. Respect `prefers-reduced-motion`.

## Accessibility

- Minimum tap target 44x44pt.
- WCAG AA contrast on all text; secondary label `rgba(235,235,245,.6)` is used only
  where AA still passes on the intended fill.
- Every interactive element is keyboard-operable with a visible focus state.
- All states present: empty, loading, error, offline (service worker).

## Copy rules

- Polish, calm tone: buttons describe the exact action ("Drukuj kartę drogową",
  "Zapisz", "Kopiuj"); no "Get Started"-style CTAs.
- No em dashes. No marketing buzzwords. Numbers shown only from real data.
- Statuses use concrete words: "Oczekuje", "Wykonane", "Zaległe".

## Dials

- ENERGY: 2 (native, calm)
- RHYTHM: 2 (groups of rows; a few hero tiles on Start, lists everywhere else)
- MOTION: 2 (interactive feedback only, system springs)
