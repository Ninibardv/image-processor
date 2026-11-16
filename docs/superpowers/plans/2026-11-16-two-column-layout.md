# Two-column layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rearrange the Image Studio page into a photo column and a settings column that fit one laptop screen, with wording that suits the online version.

**Architecture:** Message wording moves into a small pure module (`notices.ts`) so it can be tested; `App.tsx` keeps all state and behaviour and only changes its markup; `App.css` gets the grid layout and compact controls.

**Tech Stack:** React 19, TypeScript, Vite, vitest, plain CSS.

**Spec:** `docs/superpowers/specs/2026-11-16-two-column-layout-design.md`

## Global Constraints

- Everything, including Generate & Save, fits in a 1366 × 700 px viewport without scrolling.
- Below 820 px wide the columns stack, photo first; scrolling is fine there.
- All current behaviour stays: click/drop/paste upload, file checks, name validation, 200–3000 px sizes with reset, WebP/PNG, Remove Background, levels, Sharpen Text (AI only, when available), Save dialog, timer, result note.
- Same colours, fonts and radius as now; no new dependencies.
- "Online" means the backend reports an upload limit (`status.maxUploadBytes !== null`); only Vercel does.

## Review Focus

- A tall portrait photo must show whole (contained), never stretch the left column past the screen.
- Long warnings (missing engine + AI note + error at once) must not push the button off screen: the notices area scrolls inside the panel instead.
- Status not loaded yet (`null`): no warnings, everything enabled, as now.
- Keyboard: segmented buttons keep `aria-pressed` and focus rings; the hidden file input keeps its focus ring on the upload area.
- Switching Enhancement to Off and back keeps the previously chosen level.

---

### Task 1: Notice wording for local and online

**Files:**
- Create: `frontend/src/notices.ts`
- Test: `frontend/src/notices.test.ts`

**Interfaces:**
- Produces: `isOnline(status: ServerStatus | null): boolean`, `realesrganWarning(online: boolean): string`, `backgroundWarning(online: boolean): string`

- [ ] **Step 1: Write the failing tests**

```ts
expect(isOnline(null)).toBe(false);
expect(isOnline({ ...status, maxUploadBytes: null })).toBe(false);
expect(isOnline({ ...status, maxUploadBytes: 4000000 })).toBe(true);
expect(realesrganWarning(false)).toContain("npm run setup");
expect(realesrganWarning(true)).toContain("desktop app");
expect(realesrganWarning(true)).not.toContain("npm run setup");
expect(backgroundWarning(false)).toContain("npm run setup");
expect(backgroundWarning(true)).toContain("isn't available online");
```

- [ ] **Step 2: Run** `npx vitest run src/notices.test.ts` — expect FAIL (module missing).

- [ ] **Step 3: Implement** in `notices.ts`. Exact copy:
  - local Real-ESRGAN: the current text from `App.tsx` ("Real-ESRGAN isn't installed, so AI Enhance will use the basic 2× upscaler. To install it, start Image Studio with its launcher while online, or run npm run setup.")
  - online Real-ESRGAN: "The online version has no graphics card for Real-ESRGAN, so AI Enhance uses the basic 2× upscaler. For full AI quality, use the desktop app."
  - local background: the current text from `App.tsx`.
  - online background: "Background removal isn't available online right now."

- [ ] **Step 4: Run** `npx vitest run src/notices.test.ts` — expect PASS.

- [ ] **Step 5: Commit** `git add frontend/src/notices.* && git commit -m "Word engine warnings for the online version"`

### Task 2: Two-column layout

**Files:**
- Modify: `frontend/src/App.tsx` (markup from `return (` to the end; the `levels` list)
- Modify: `frontend/src/App.css`

**Interfaces:**
- Consumes: Task 1's three functions.

- [ ] **Step 1: Restructure the markup** per the spec sketch: one-line header (eyebrow + "Image Studio."), then `.workspace` grid with `.photo-column` (the upload label, file name under it) and `.settings-panel` (name, size row with reset and WebP|PNG segmented control, Remove Background row, Enhancement segmented control `Off | Natural | Balanced | Strong | AI` with the chosen option's description under it, Sharpen Text row for AI, `.notices` block, Generate & Save, result note). Off sets `enhance=false` and leaves `level` alone; any level sets `enhance=true` and that level. Off's description: "Resized only, no correction". Remove the summary chips and the footer note. Use Task 1's functions for the two warnings.

- [ ] **Step 2: Restyle** in `App.css`: `.page` uses `height: 100dvh`, the grid takes the remaining height; photo column flexes, image `object-fit: contain`; settings panel is a flex column with `.notices` as `flex: 1; overflow-y: auto; min-height: 0` and the button after it; segmented controls replace the card grids; delete rules for removed elements. Below 820 px: one column, auto height.

- [ ] **Step 3: Verify** `npm run lint && npx tsc -b && npx vitest run && npm run build` — all pass.

- [ ] **Step 4: Verify in the browser** at 1366 × 700 and 1440 × 800 with Playwright on `http://localhost:5173`, with no photo and with a tall photo, Enhancement on AI: `document.documentElement.scrollHeight <= innerHeight` and the Generate button's bounding box is inside the viewport. At 390 px wide, columns stack. Screenshot each for the user.

- [ ] **Step 5: Commit** `git add frontend/src/App.tsx frontend/src/App.css && git commit -m "Fit Image Studio on one screen in two columns"`
