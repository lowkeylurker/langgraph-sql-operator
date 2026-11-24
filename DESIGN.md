# Design: QueryGuard (`langgraph-sql-operator`)

The locked system (`06: Emerald Studio`). Every Hallmark run reads this first and pages share it. Change it on purpose; the file is the rule.

## System
- Genre: `modern-minimal`
- Shape of the first page: `app screen` (Split 2-column Data & SQL Studio: left chat/thinking/HITL approval column, right tabbed Result Grid / SQL / Graph Trace / Schema canvas)
- Theme: `custom` (vibe: `"Supabase-inspired dual-mode SQL studio"`)
- Axes: `light/grotesk-sans/chromatic-emerald` · posture: `restrained` · modes: `light+dark`

## Tokens
`frontend/src/tokens.css` is the source of truth (exported as Tailwind CSS v4 `@theme static` + `:root` + `[data-mode="dark"]`). The roles:

```css
:root {
  --color-paper: oklch(98.2% 0.005 162);
  --color-paper-2: oklch(95.8% 0.007 162);
  --color-paper-3: oklch(92.8% 0.009 162);
  --color-ink: oklch(18% 0.015 165);
  --color-ink-2: oklch(34% 0.014 165);
  --color-muted: oklch(49% 0.014 165);
  --color-rule: oklch(88% 0.01 162);
  --color-rule-2: oklch(78% 0.014 162);
  --color-accent: oklch(46% 0.145 158);
  --color-accent-soft: oklch(93% 0.035 158);
  --color-accent-ink: oklch(98.5% 0.004 160);
  --color-focus: oklch(46% 0.145 158);
  --color-warn: oklch(54% 0.155 75);
  --color-warn-soft: oklch(94% 0.045 80);
  --color-error: oklch(52% 0.19 25);
  --color-error-soft: oklch(94% 0.04 25);
  --color-success: oklch(48% 0.14 155);
  --color-code: oklch(19% 0.014 165);
  --color-code-text: oklch(93% 0.008 160);
  --font-display: "Rethink Sans", ui-sans-serif, system-ui, sans-serif;
  --font-body: "Figtree", ui-sans-serif, system-ui, sans-serif;
  --font-outlier: "JetBrains Mono", ui-monospace, monospace;
  --radius-card: 10px;
  --radius-control: 8px;
  --radius-pill: 999px;
  --rule-hair: 1px;
  --shadow-card: 0 1px 2px oklch(18% 0.015 165 / 0.05);
}

[data-mode="dark"] {
  --color-paper: oklch(14.5% 0.009 165);
  --color-paper-2: oklch(18% 0.011 165);
  --color-paper-3: oklch(21.5% 0.012 165);
  --color-ink: oklch(94.5% 0.006 160);
  --color-ink-2: oklch(81% 0.009 162);
  --color-muted: oklch(64% 0.012 162);
  --color-rule: oklch(27% 0.012 165);
  --color-rule-2: oklch(36% 0.015 165);
  --color-accent: oklch(72% 0.14 158);
  --color-accent-soft: oklch(25% 0.045 158);
  --color-accent-ink: oklch(14% 0.02 162);
  --color-focus: oklch(72% 0.14 158);
  --color-warn: oklch(78% 0.14 78);
  --color-warn-soft: oklch(26% 0.045 78);
  --color-error: oklch(72% 0.16 25);
  --color-error-soft: oklch(25% 0.045 25);
  --color-success: oklch(72% 0.14 158);
  --color-code: oklch(12% 0.008 165);
  --color-code-text: oklch(93% 0.008 160);
  --shadow-card: none;
}
```

The spacing scale (`--space-3xs`..`--space-4xl`), type scale (`--text-xs`..`--text-3xl`), easings, durations, and z-index layers live in `frontend/src/tokens.css`.

## Layout & Semantics
- **Split 2-Column Studio:** Top header (`thread_id` selector, DB indicator, Light/Dark mode toggle); Left column (`~40%`, chat stream, collapsible `<details>` reasoning steps, inline HITL Approval Card, prompt composer); Right column (`~60%`, tabbed Studio Canvas: `Data Grid`, `SQL Query`, `Graph Trace`, `Schema (4)`).
- **Semantic Accents:** Emerald (`--color-accent`) marks primary actions, active tabs, and verified DB states; Amber (`--color-warn`) marks `interrupt_before` HITL approval gates and self-correction retries; Error red (`--color-error`) marks destructive reject buttons and exhausted retry errors.

## Controls
- Primary: `--color-accent` fill with `--color-accent-ink` text · `8px` (`--radius-control`) · `36px` height (`44px` coarse hit target)
- Secondary / Quiet: `1px solid var(--color-rule)` on `--color-paper-2` · `8px` (`--radius-control`) · `34px–36px` height
- Destructive: `1px solid var(--color-error)` with `--color-error` text on transparent fill (`--color-error-soft` on hover)

## Motion
- Character: `brisk` (`120ms` micro / `220ms` short, `--ease-out`); `transform` and `opacity` only; instant `:focus-visible` ring; `prefers-reduced-motion: reduce` collapses all transitions.

## Exports
- `frontend/src/tokens.css` (Tailwind v4 `@theme static` + `:root` + `[data-mode="dark"]` + OS `@media (prefers-color-scheme: dark)` fallback)
- `frontend/src/base.css` (layered into `@import "./base.css" layer(base);` via `frontend/src/index.css`)
