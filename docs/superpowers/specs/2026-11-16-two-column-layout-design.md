# Two-column layout for Image Studio

## Why

The page is one long column: upload, filename, format, size, background,
enhancement, then the button. Every photo means scrolling down to the
button and back up. The user wants it to fit on one screen, with a more
intuitive arrangement.

## Goals

- Everything fits on a laptop screen (about 1366 × 700 px of browser
  space) without scrolling, including the Generate & Save button.
- All current features and their behaviour stay the same.
- The online version (Vercel) shows messages that make sense there.

Non-goals: new features (batch processing, before/after preview), a new
colour scheme or brand.

Anti-goal: hiding settings behind menus or extra clicks; the user
should see and change everything at a glance.

## Approaches

- **A. Two columns (picked by the user):** photo on the left, every
  setting in a compact panel on the right, button at the bottom of the
  panel.
- B. Toolbar on top, photo below: most room for the photo, but the
  enhancement choice moves into a dropdown and explanations don't fit.
- C. Step by step (upload, settings, save): simple, but more clicks per
  photo.

## Design

```
┌ Image Studio.  THE DESIGN MALL / TOOLS ──────────────────────────┐
│ ┌──────────────────────────┐  ┌───────────────────────────────┐ │
│ │                          │  │ File name  [chair-oak-01    ] │ │
│ │   ↑ Drop, click or       │  │            chair-oak-01.webp  │ │
│ │     paste a photo        │  │ Size [3000]×[3000] ↻ Format [WebP|PNG]│
│ │                          │  │ Remove Background         (●) │ │
│ │   (the photo shows here  │  │ Enhancement                    │ │
│ │    once chosen)          │  │ [Off|Natural|Balanced|Strong|AI]│ │
│ │                          │  │ Recommended                   │ │
│ │                          │  │ Sharpen Text & Logos  (●) (AI) │ │
│ │                          │  │ notices / errors              │ │
│ │  chair-oak-01.jpg  ✕     │  │ [     Generate & Save ↓     ] │ │
│ └──────────────────────────┘  └───────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────┘
```

- **Page:** fills the browser height; a one-line header replaces the
  three-line heading and the footer note goes.
- **Left column:** the upload area, which grows to fill the column and
  shows the photo (whole, never cropped) once chosen, with its file name
  under it. Click, drop and paste work as now.
- **Right column, top to bottom:**
  - File name, with the final name (`name.webp`) and validation as now.
  - Size: width × height on one line with the reset button, and the
    format as a two-part switch beside it. Hints shrink to one line.
  - Remove Background: one row with its switch.
  - Enhancement: one segmented control, Off / Natural / Balanced /
    Strong / AI, replacing the switch plus four cards. The chosen
    level's description shows under it in one line.
  - Sharpen Text & Logos: one row, only for AI, as now.
  - Notices (AI note, missing engine, errors, result note) under the
    settings, short.
  - Generate & Save, always at the bottom of the panel.
- The summary chips go: the settings themselves are now in view.
- **Online wording:** when the backend reports an upload limit (only
  on Vercel), the missing Real-ESRGAN message says the online version
  uses the basic upscaler and the desktop app gives full AI quality,
  instead of telling the user to run setup. The missing background model
  message likewise says it isn't available online right now.
- **Narrow screens (phones, below about 820 px):** the columns stack,
  photo first; scrolling is fine there.

## Left to the builder

Exact spacing, font sizes and the look of the segmented controls, kept
in the current style (same colours, fonts, radius).
