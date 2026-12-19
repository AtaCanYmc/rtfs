# rtfs design system

Midnight, an editorial workbench. A film print on a desk: warm paper in light, near-black ink in dark, one red mark that means "look here."

This file documents the visual language used by the marketing site and playground. It is written to be copied from, not admired.

## Source of truth

| Surface | File | Role |
| :--- | :--- | :--- |
| Landing page | `docs/index.html` | Canonical tokens, components, motion, voice. |
| Playground | `docs/playground.html` | Same tokens; denser, tool-like application. |
| Documentation | `docs/assets/docs.css`, `docs/assets/docs.js`, `scripts/build_site.py` | Same tokens; long-form reading, no Tailwind. |
| Logo | `assets/logo.svg` | Wordmark and favicon geometry. |

Tokens live twice on purpose: as CSS variables in `:root` / `:root.dark`, and in the Tailwind CDN config that maps `obsidian`, `ivory`, `vermilion`, etc. onto those variables. Documentation pages repeat them in `docs/assets/docs.css`. Change every copy. Never hard-code a hex value in markup when a token exists.

## Principles

1. **The page is a screenplay.** Scenes are numbered, eyebrows are scene slugs, the footer says "The End." Structure is narrative, not a feature grid with a hero stapled on.
2. **One accent does the pointing.** Vermilion marks action, alerts, and the current scene. Amber marks focus, characters, and machine output. Everything else is paper and ink.
3. **Hairlines instead of boxes.** Structure comes from 1px rules and generous whitespace. Shadows are rare; borders are the grid.
4. **Serif speaks, mono works.** Display copy is set in Instrument Serif. Commands, labels, metadata, and code are JetBrains Mono. Inter carries body text only.

## Color

Dark is the reference theme. Light is a full inversion with warmer paper, not a tint.

### Dark (default)

| Token | Value | Use |
| :--- | :--- | :--- |
| `obsidian` | `#08080A` | Page background, footer. |
| `panel` | `#0B0B0E` | Sticky surfaces, side rails. |
| `sheet` | `#101013` | Cards, editors, input wells. |
| `charcoal` | `#111114` | Nested blocks, hover fill at low alpha. |
| `elevated` | `#16161A` | Popovers, raised rows. |
| `ivory` | `#F2EFE9` | Primary text. Warm, never pure white. |
| `slateMuted` | `#8A8A93` | Secondary text, metadata, disabled. |
| `vermilion` | `#FF3B30` | Primary action, alerts, scene markers, selection. |
| `amberCinema` | `#E5A93C` | Focus ring, character cues, links in dark. |
| `ok` | `#A7F3D0` | Strings in code, success status. |
| `hairline` | `rgba(255,255,255,.08)` | Default 1px rule. |
| `hairlineStrong` | `rgba(255,255,255,.16)` | Hover and emphasis rule. |

### Light

| Token | Value | Notes |
| :--- | :--- | :--- |
| `obsidian` | `#FAF9F6` | Warm paper, not white. |
| `panel` | `#F4F2ED` | |
| `sheet` | `#FFFFFF` | |
| `charcoal` | `#EEEBE5` | |
| `elevated` | `#E6E2DA` | |
| `ivory` | `#18181B` | Ink, not black. |
| `slateMuted` | `#52525B` | |
| `vermilion` | `#DC2626` | Darkened for text contrast on paper. |
| `amberCinema` | `#B45309` | Darkened for the same reason. |
| `ok` | `#047857` | Strings in code, success status. |
| `hairline` | `rgba(0,0,0,.08)` | |
| `hairlineStrong` | `rgba(0,0,0,.16)` | |

Rules:

- Text on `obsidian` is `ivory` or `slateMuted`. Do not use `slateMuted` below 12px for essential copy.
- Vermilion is fill or rule, not long-form text. On light backgrounds use the darkened vermilion token.
- Alpha is part of the system: `bg-charcoal/30`, `text-ivory/80`, `border-hairline/…` are legitimate emphasis steps.
- The browser chrome color is `#08080A` (`<meta name="theme-color">`), even in light mode, because the site opens dark-first.

## Typography

Loaded once from Google Fonts:

| Family | Stack | Role |
| :--- | :--- | :--- |
| Instrument Serif | `"Instrument Serif", Georgia, serif` | Display headlines, pull quotes, "The End." |
| Inter | `Inter, -apple-system, BlinkMacSystemFont, sans-serif` | Body copy, navigation, descriptions. |
| JetBrains Mono | `"JetBrains Mono", ui-monospace, SFMono-Regular, monospace` | Eyebrows, commands, code, tables, timecode. |

### Scale

| Level | Classes | Notes |
| :--- | :--- | :--- |
| Hero | `font-serif text-[3.4rem] sm:text-[5.25rem] lg:text-[6.5rem] leading-[0.98] tracking-[-0.02em]` | One per page. |
| Section title | `font-serif text-4xl sm:text-5xl tracking-tight` | Scene headlines. |
| Card title | `font-serif text-3xl` | |
| Body | `text-sm` / `text-base` (+ `leading-relaxed`) | Inter, `slateMuted` for support copy. |
| Eyebrow | `font-mono text-[11px] uppercase tracking-[0.16em]` | Vermilion for scene slugs, amber for machine labels. |
| Micro | `font-mono text-[10px] uppercase tracking-wider` | Badges, stats, unit labels. |

Casing: eyebrows and machine labels are uppercase; headlines and body are sentence case. Never all-caps a sentence in Inter — it reads like a warning label.

## Layout

- Container: `max-w-[1320px] mx-auto px-5 sm:px-8`.
- Vertical rhythm: sections are `py-20 sm:py-28`; the hero is `pt-16 pb-20 sm:pt-24 sm:pb-28`.
- Separation: `border-b border-hairline`. Sections end on a rule, like scene breaks.
- Navigation: sticky, `h-14`, `bg-obsidian/85 backdrop-blur-md border-b border-hairline`.
- Grids: 1 column on mobile, 2 on `md`, 4 on `lg` for capability cells. Cells are divided by hairlines, not gaps with shadows.
- Radii: `rounded-md` for controls (22 uses), `rounded-lg` for panels, `rounded-full` for status dots and pills. Nothing larger.
- Spacing inside cards: `p-7 sm:p-9`.

## Components

### Eyebrow / scene slug

```html
<div class="font-mono text-[11px] uppercase tracking-[0.16em] text-vermilion mb-2.5">
  SCENE 04 // ARCHITECTURE
</div>
```

The scene number is part of the copy, not decoration. Keep the ` // ` separator and the uppercase.

### Primary action

Vermilion fill, white text, mono, one line.

```html
<button class="px-3 py-1 rounded text-xs font-mono font-semibold bg-vermilion text-white hover:opacity-90">
  Run Pyodide
</button>
```

Secondary actions are outlined, not filled:

```html
<a class="px-3 py-1.5 rounded border border-hairline hover:border-hairline-strong text-slateMuted hover:text-ivory transition-colors">
  Changelog
</a>
```

### Card / workbench cell

```html
<div class="p-7 sm:p-9 border-r border-b border-hairline bg-charcoal/30 hover:bg-charcoal/60 transition-colors">
  <span class="font-mono text-[11px] text-amberCinema tracking-wider">01 / PROVIDERS</span>
  <h3 class="font-serif text-3xl text-ivory mb-3">Multi-Source Async Aggregation</h3>
  <p class="text-sm text-slateMuted leading-relaxed">…</p>
</div>
```

Rules: number the cell, title it in serif, explain it in one short paragraph. No drop shadows, no gradients, no icon soup.

### Terminal / code

Terminal wells use `bg-sheet`, `border border-hairline`, a mono header strip (`STDOUT // RTFS CLI v0.1.11`), and syntax tokens:

| Class | Color |
| :--- | :--- |
| `.tok-key` | amber |
| `.tok-str` | `#A7F3D0` |
| `.tok-num` | `#FF7B72` |
| `.tok-tag` | `#FF5F56` |
| `.tok-muted` | `#6E6E78` |
| `.tok-bold` | ivory, 600 |

Inline code is `font-mono text-xs text-ivory` inside body copy. Commands are always copyable, never broken across lines.

### Tabs

Selected state is amber underline, not a filled pill:

```css
[role="tab"][aria-selected="true"]::after {
  content: "";
  position: absolute;
  inset: auto 0 0;
  border-block-end: 2px solid var(--color-amber);
}
```

### Status

A pulsing dot plus a mono label. The dot is `rec-dot`; the pulse stops under reduced motion. Status color follows meaning: amber for ready, vermilion for recording/alert, muted for idle.

### Film grain

A fixed, non-interactive SVG noise layer at `opacity: .032`, `z-index: 50`, `pointer-events: none`. It is the only texture in the system. Do not add more.

## Motion

| Behavior | Spec |
| :--- | :--- |
| Reveal on scroll | `opacity 0 → 1`, `translateY(18px) → 0`, `0.8s cubic-bezier(0.16, 1, 0.3, 1)` |
| Hover color/border | `transition-colors` (150ms default) |
| Press | `transform: translateY(1px)` |
| Toast | `0.25s`, translate + fade, `cubic-bezier(0.16, 1, 0.3, 1)` |
| REC pulse | `recPulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite` |
| Terminal cursor | `blink 1s step-end infinite` |

All non-essential motion is wrapped in `@media (prefers-reduced-motion: no-preference)`. Reduced motion must leave content visible and static, never at `opacity: 0`.

## Accessibility

- Focus is always visible: `:focus-visible` → `outline: 2px solid var(--color-amber); outline-offset: 2px`.
- Interactive elements get `cursor: pointer`; disabled elements get `cursor: not-allowed`.
- Decorative layers (film grain, guide lines) are `aria-hidden` or `pointer-events: none`.
- Scene labels are text, not background images, so they survive translation and screen readers.
- Target size: controls are at least 28px tall in dense toolbars; primary buttons are 32px+.
- Color is never the only signal: alerts also carry text, tabs also carry underline weight, status also carries a label.
- The theme toggle persists in `localStorage` under `rtfs-theme` and falls back to `prefers-color-scheme`.

## Voice

Deadpan, specific, slightly cinematic. The product is a parser; the copy never pretends otherwise.

| Do | Don't |
| :--- | :--- |
| "The screenplay never leaves the tab." | "Revolutionary AI-powered screenplay magic." |
| "SCENE 03 // CLI WORKBENCH" | "Features" |
| "20 commands. Uniform `--json`." | "A rich, powerful command suite." |
| "FADE OUT." / "The End." | "Thanks for visiting!" |

Numbers are written as numerals. Commands are shown as commands. Claims are tied to something the repo actually does.

## Do / Don't

- **Do** reuse the named tokens; **don't** sample colors from screenshots.
- **Do** reach for a hairline rule before a card shadow.
- **Do** let a section breathe at `py-20 sm:py-28`; **don't** stack cards edge to edge without a rule.
- **Do** keep one serif headline per block; **don't** set body copy in Instrument Serif.
- **Do** keep vermilion rare enough that it still means something.

## Checklist for a new section

1. Give it a scene number and an uppercase mono eyebrow.
2. Write the headline in Instrument Serif, sentence case, one idea.
3. Put the proof in mono: a command, a path, a version, a count.
4. Separate it from the previous scene with `border-b border-hairline`.
5. Check both themes, keyboard focus, reduced motion, and 390px width before calling it done.
