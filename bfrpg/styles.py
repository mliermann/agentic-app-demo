"""Archival editorial CSS stylesheet for Basic Fantasy Folio (zero JS required)."""

CSS = """
:root {
  --paper: #F9F7F2;
  --sheet: #FFFFFF;
  --wash: #EFECE5;
  --wash-subtle: #F4F1EA;
  --rule: #D4CEC2;
  --rule-strong: #9E9585;
  --ink: #1B1917;
  --ink-2: #4A453E;
  --ink-muted: #6B655B;
  --accent: #1E3A5F;
  --accent-hover: #142842;
  --accent-soft: #EBF0F5;
  --ok: #1E4D36;
  --ok-soft: #E9F2ED;
  --warn: #7F1D1D;
  --warn-soft: #F9ECEC;
  --radius: 4px;
  --radius-sm: 3px;
  --font-display: "Playfair Display", Georgia, "Times New Roman", serif;
  --font-body: "Source Serif 4", Georgia, "Times New Roman", serif;
  --font-mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}

*, *::before, *::after {
  box-sizing: border-box;
}

html {
  font-size: 16px;
  background: var(--paper);
  color: var(--ink);
  -webkit-font-smoothing: antialiased;
}

body {
  margin: 0;
  font-family: var(--font-body);
  font-size: 0.96rem;
  line-height: 1.55;
  background: var(--paper);
  color: var(--ink);
}

a {
  color: var(--accent);
  text-decoration: none;
}
a:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

h1, h2, h3, h4 {
  font-family: var(--font-display);
  font-weight: 600;
  margin: 0;
  color: var(--ink);
  line-height: 1.2;
  text-wrap: balance;
}

p {
  margin: 0 0 0.75rem 0;
}

.mono, .num {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
}

/* ── Top Navigation Bar (Strict 3-Zone Contract) ── */
.site-header {
  background: var(--sheet);
  border-bottom: 1px solid var(--rule);
  position: sticky;
  top: 0;
  z-index: 20;
}

.header-inner {
  max-width: 1240px;
  margin: 0 auto;
  padding: 0 24px;
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
}

.brand {
  font-family: var(--font-display);
  font-size: 1.25rem;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--ink);
  white-space: nowrap;
  flex-shrink: 0;
}
.brand:hover {
  text-decoration: none;
  color: var(--accent);
}

.site-nav {
  display: flex;
  align-items: center;
  gap: 18px;
  overflow-x: auto;
}

.site-nav a {
  font-family: var(--font-body);
  font-size: 0.92rem;
  font-weight: 500;
  color: var(--ink-2);
  white-space: nowrap;
  flex-shrink: 0;
  padding: 4px 0;
  border-bottom: 2px solid transparent;
  transition: color 160ms ease, border-color 160ms ease;
}
.site-nav a:hover {
  color: var(--ink);
  text-decoration: none;
  border-bottom-color: var(--rule-strong);
}
.site-nav a.active {
  color: var(--accent);
  border-bottom-color: var(--accent);
}

.header-action {
  flex-shrink: 0;
}

/* ── Buttons & Controls ── */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1;
  padding: 10px 18px;
  min-height: 38px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--rule-strong);
  background: var(--sheet);
  color: var(--ink);
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  text-decoration: none;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.btn:hover {
  background: var(--wash-subtle);
  border-color: var(--ink-2);
  text-decoration: none;
}
.btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.btn-primary {
  background: var(--accent);
  border-color: var(--accent);
  color: #FFFFFF;
}
.btn-primary:hover {
  background: var(--accent-hover);
  border-color: var(--accent-hover);
  color: #FFFFFF;
}

.btn-accent {
  background: #2C4A3E;
  border-color: #2C4A3E;
  color: #FFFFFF;
}
.btn-accent:hover {
  background: #20382E;
  border-color: #20382E;
  color: #FFFFFF;
}

.btn-subtle {
  background: transparent;
  border-color: var(--rule);
  color: var(--ink-2);
  font-weight: 500;
  padding: 8px 14px;
  min-height: 34px;
  font-size: 0.84rem;
}
.btn-subtle:hover {
  background: var(--wash);
  color: var(--ink);
}

.btn-danger {
  background: transparent;
  border-color: #D8B4B4;
  color: var(--warn);
  font-weight: 500;
  padding: 8px 14px;
  min-height: 34px;
  font-size: 0.84rem;
}
.btn-danger:hover {
  background: var(--warn-soft);
  border-color: var(--warn);
}

.btn-sm {
  padding: 6px 12px;
  min-height: 30px;
  font-size: 0.8125rem;
}

.btn-block {
  width: 100%;
}

/* ── Main Layout Container ── */
.page-shell {
  max-width: 1240px;
  margin: 0 auto;
  padding: 28px 24px 64px 24px;
}

/* ── Flash Notice ── */
.notice {
  padding: 12px 16px;
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 0.9rem;
  margin-bottom: 24px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.notice.ok {
  background: var(--ok-soft);
  color: var(--ok);
  border-color: #B7CFC2;
}
.notice.warn {
  background: var(--warn-soft);
  color: var(--warn);
  border-color: #DBB8B8;
}

/* ── Editorial Masthead ── */
.masthead {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  gap: 32px;
  align-items: center;
  padding-bottom: 28px;
  margin-bottom: 28px;
  border-bottom: 1px solid var(--rule);
}

.masthead-kicker {
  font-family: var(--font-mono);
  font-size: 0.78rem;
  color: var(--ink-muted);
  letter-spacing: 0.04em;
  margin-bottom: 8px;
}

.masthead h1 {
  font-size: clamp(2rem, 3.2vw, 2.75rem);
  letter-spacing: -0.02em;
  margin-bottom: 10px;
}

.masthead-lead {
  color: var(--ink-2);
  font-size: 1rem;
  max-width: 58ch;
  margin-bottom: 16px;
}

.masthead-art {
  display: flex;
  justify-content: flex-end;
  align-items: center;
}

.masthead-art img {
  width: 100%;
  max-width: 440px;
  height: auto;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: var(--radius);
  mix-blend-mode: multiply;
}

.masthead-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

/* ── Two-Column Workspace ── */
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 32px;
  align-items: start;
}

/* ── Open Ledger Sections (no nested cards-in-cards) ── */
.section-block {
  background: var(--sheet);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  padding: 24px 28px;
  margin-bottom: 24px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--rule);
}

.section-header h2 {
  font-size: 1.35rem;
}

.section-meta {
  font-size: 0.84rem;
  color: var(--ink-muted);
}

/* ── Form Elements ── */
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.form-grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.form-grid-4 {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.field-full {
  grid-column: 1 / -1;
}

label, .field-label {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--ink-2);
}

input[type="text"],
input[type="number"],
select,
textarea {
  font-family: var(--font-body);
  font-size: 0.93rem;
  color: var(--ink);
  background: var(--paper);
  border: 1px solid var(--rule-strong);
  border-radius: var(--radius-sm);
  padding: 8px 10px;
  min-height: 38px;
  width: 100%;
}

textarea {
  min-height: 76px;
  resize: vertical;
  line-height: 1.45;
}

textarea.code-editor {
  font-family: var(--font-mono);
  font-size: 0.82rem;
  min-height: 220px;
  background: #FAF9F6;
}

input:focus, select:focus, textarea:focus {
  outline: 2px solid var(--accent);
  outline-offset: 0;
  border-color: var(--accent);
  background: var(--sheet);
}

.checkbox-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  color: var(--ink-2);
  cursor: pointer;
}
.checkbox-row input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--accent);
  cursor: pointer;
}

.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
}

.action-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-top: 16px;
}

/* ── Ability Score Grid ── */
.ability-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-top: 18px;
}

.ability-cell {
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--rule);
  padding: 12px 10px 10px 10px;
  background: var(--wash-subtle);
}

.ability-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 6px;
}

.ability-abbr {
  font-family: var(--font-mono);
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--ink);
}

.ability-mod {
  font-family: var(--font-mono);
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--accent);
}
.ability-mod.neg { color: var(--warn); }
.ability-mod.pos { color: var(--ok); }

.ability-score-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.ability-big {
  font-family: var(--font-display);
  font-size: 1.9rem;
  font-weight: 700;
  line-height: 1;
  color: var(--ink);
  min-width: 2ch;
}

.ability-dice {
  font-family: var(--font-mono);
  font-size: 0.76rem;
  color: var(--ink-muted);
  margin-top: 6px;
  min-height: 1.2em;
}

.die-dropped {
  text-decoration: line-through;
  opacity: 0.55;
}

.ability-hint {
  font-size: 0.78rem;
  color: var(--ink-muted);
  margin-top: 2px;
}

.swap-bar {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--rule);
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
}

/* ── Tables (Clean Hairline Rules) ── */
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
}

.data-table th {
  text-align: left;
  font-family: var(--font-body);
  font-weight: 600;
  font-size: 0.82rem;
  color: var(--ink-muted);
  padding: 8px 10px;
  border-bottom: 1px solid var(--rule-strong);
  white-space: nowrap;
}

.data-table td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--rule);
  vertical-align: middle;
}

.data-table tr:last-child td {
  border-bottom: none;
}

.data-table .num-col {
  text-align: right;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* ── Sticky Preview Rail ── */
.preview-rail {
  position: sticky;
  top: 84px;
  background: var(--sheet);
  border: 1px solid var(--rule-strong);
  border-radius: var(--radius);
  padding: 22px 22px 20px 22px;
}

.preview-title {
  font-family: var(--font-display);
  font-size: 1.5rem;
  margin-bottom: 4px;
  word-break: break-word;
}

.preview-sub {
  font-size: 0.88rem;
  color: var(--ink-muted);
  padding-bottom: 14px;
  border-bottom: 1px solid var(--rule);
  margin-bottom: 14px;
}

.stat-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
  padding: 10px 0 14px 0;
  border-bottom: 1px solid var(--rule);
  margin-bottom: 14px;
}

.stat-box {
  text-align: center;
}

.stat-val {
  font-family: var(--font-display);
  font-size: 1.4rem;
  font-weight: 700;
  line-height: 1.1;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.stat-lbl {
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--ink-muted);
  margin-top: 2px;
}

.mini-scores {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
  margin-bottom: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--rule);
}

.mini-score {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  padding: 4px 8px;
  background: var(--wash-subtle);
  font-family: var(--font-mono);
  font-size: 0.84rem;
  font-variant-numeric: tabular-nums;
}

.mini-saves {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--rule);
  font-size: 0.85rem;
}

.mini-save-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}

.preview-note {
  font-size: 0.82rem;
  color: var(--warn);
  padding: 8px 10px;
  background: var(--warn-soft);
  border: 1px solid #DBB8B8;
  border-radius: var(--radius-sm);
  margin-bottom: 12px;
}

.preview-ok {
  font-size: 0.82rem;
  color: var(--ok);
  margin-bottom: 12px;
}

.preview-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}

.export-links {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px;
  margin-top: 4px;
}

/* ── Race/Class Option Rows ── */
.choice-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.choice-item {
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
  padding: 12px 14px;
  background: var(--paper);
}
.choice-item.selected {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.choice-item.invalid {
  opacity: 0.72;
}

.choice-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 4px;
}

.choice-title {
  font-family: var(--font-display);
  font-size: 1.02rem;
  font-weight: 600;
}

.choice-meta {
  font-family: var(--font-mono);
  font-size: 0.74rem;
  color: var(--ink-muted);
}

.choice-desc {
  font-size: 0.84rem;
  color: var(--ink-2);
  margin-bottom: 6px;
}

.choice-req {
  font-size: 0.78rem;
  color: var(--ink-muted);
}
.choice-req.warn {
  color: var(--warn);
}

/* ── Checklists (Languages / Spells) ── */
.check-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 14px;
}

.divider {
  border: none;
  border-top: 1px solid var(--rule);
  margin: 20px 0;
}

.kv-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 0.88rem;
  color: var(--ink-2);
}

.bullet-list {
  margin: 0;
  padding-left: 18px;
  font-size: 0.9rem;
  color: var(--ink-2);
}
.bullet-list li {
  margin-bottom: 5px;
}

/* ── Footer ── */
.site-footer {
  border-top: 1px solid var(--rule);
  padding: 20px 24px;
  color: var(--ink-muted);
  font-size: 0.84rem;
  max-width: 1240px;
  margin: 0 auto;
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

/* ── Printable Archival Character Sheet ── */
.sheet-toolbar {
  max-width: 860px;
  margin: 0 auto 20px auto;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: var(--sheet);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.char-sheet {
  max-width: 860px;
  margin: 0 auto;
  background: #FFFFFF;
  border: 1.5px solid #1B1917;
  padding: 28px 32px;
  color: #1B1917;
}

.cs-header {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr) 170px;
  gap: 18px;
  align-items: center;
  border-bottom: 2px solid #1B1917;
  padding-bottom: 14px;
  margin-bottom: 16px;
}

.cs-crest {
  width: 68px;
  height: 68px;
  object-fit: contain;
  mix-blend-mode: multiply;
}

.cs-name {
  font-family: var(--font-display);
  font-size: 2rem;
  font-weight: 700;
  line-height: 1.05;
  margin-bottom: 4px;
}

.cs-meta {
  font-size: 0.92rem;
  color: #3A3630;
}

.cs-xp-box {
  border: 1px solid #1B1917;
  padding: 8px 10px;
  font-size: 0.78rem;
  font-family: var(--font-mono);
  line-height: 1.5;
}

.cs-grid-main {
  display: grid;
  grid-template-columns: 205px minmax(0, 1fr);
  gap: 20px;
  margin-bottom: 16px;
}

.cs-abilities {
  border: 1px solid #1B1917;
}

.cs-ab-row {
  display: grid;
  grid-template-columns: 44px 1fr 48px;
  align-items: center;
  padding: 7px 10px;
  border-bottom: 1px solid #D4CEC2;
  font-family: var(--font-mono);
}
.cs-ab-row:last-child {
  border-bottom: none;
}

.cs-ab-score {
  font-family: var(--font-display);
  font-size: 1.35rem;
  font-weight: 700;
  text-align: center;
}

.cs-ab-mod {
  text-align: right;
  font-weight: 600;
  font-size: 0.98rem;
}

.cs-vitals {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
  margin-bottom: 14px;
}

.cs-vital-box {
  border: 1.25px solid #1B1917;
  padding: 8px 6px;
  text-align: center;
}

.cs-vital-val {
  font-family: var(--font-display);
  font-size: 1.55rem;
  font-weight: 700;
  line-height: 1.1;
}

.cs-vital-lbl {
  font-family: var(--font-mono);
  font-size: 0.68rem;
  color: #4A453E;
  margin-top: 3px;
}

.cs-block {
  border: 1px solid #1B1917;
  padding: 10px 12px;
  margin-bottom: 12px;
}

.cs-block-title {
  font-family: var(--font-mono);
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  border-bottom: 1px solid #D4CEC2;
  padding-bottom: 4px;
  margin-bottom: 8px;
  color: #1B1917;
}

.cs-saves-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
  text-align: center;
}

.cs-save-item {
  border: 1px solid #D4CEC2;
  padding: 6px 4px;
}

.cs-save-num {
  font-family: var(--font-display);
  font-size: 1.35rem;
  font-weight: 700;
}

.cs-save-lbl {
  font-size: 0.7rem;
  color: #4A453E;
  line-height: 1.2;
}

.cs-two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.cs-notes-lines {
  background: repeating-linear-gradient(
    to bottom,
    transparent,
    transparent 23px,
    #DCD6CB 24px
  );
  min-height: 96px;
  padding: 2px 0;
  font-size: 0.88rem;
  line-height: 24px;
}

.cs-footer {
  margin-top: 14px;
  padding-top: 8px;
  border-top: 1px solid #D4CEC2;
  display: flex;
  justify-content: space-between;
  font-size: 0.74rem;
  color: #6B655B;
  font-family: var(--font-mono);
}

/* ── Plugins & Extensions Page ── */
.ext-art {
  width: 100%;
  max-width: 280px;
  height: auto;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  mix-blend-mode: multiply;
}

/* ── Responsive ── */
@media (max-width: 980px) {
  .workspace {
    grid-template-columns: 1fr;
  }
  .preview-rail {
    position: static;
  }
  .masthead {
    grid-template-columns: 1fr;
  }
  .masthead-art {
    justify-content: flex-start;
  }
  .header-inner {
    gap: 16px;
    padding: 0 16px;
  }
}

@media (max-width: 680px) {
  .form-grid, .form-grid-3, .form-grid-4, .ability-grid, .choice-list, .check-grid, .cs-grid-main, .cs-two-col {
    grid-template-columns: 1fr;
  }
  .cs-header {
    grid-template-columns: 1fr;
  }
  .cs-vitals, .cs-saves-grid {
    grid-template-columns: repeat(2, 1fr);
  }
  .header-inner {
    height: auto;
    padding: 12px 16px;
    flex-wrap: wrap;
  }
  .site-header {
    position: static;
  }
  .site-nav {
    order: 3;
    width: 100%;
    gap: 16px;
  }
}

/* ── Pure Print Stylesheet (no JS needed) ── */
@media print {
  @page {
    size: letter portrait;
    margin: 0.4in;
  }
  body {
    background: #FFFFFF !important;
    color: #000000 !important;
  }
  .site-header, .site-footer, .sheet-toolbar, .notice {
    display: none !important;
  }
  .page-shell {
    padding: 0 !important;
    max-width: none !important;
  }
  .char-sheet {
    border: 1.5px solid #000000 !important;
    padding: 18px 20px !important;
    max-width: none !important;
    margin: 0 !important;
    box-shadow: none !important;
  }
  .cs-notes-lines {
    background: repeating-linear-gradient(
      to bottom,
      transparent,
      transparent 23px,
      #BBBBBB 24px
    ) !important;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
  .party-sheet-page {
    page-break-after: always;
    break-after: page;
  }
  .party-sheet-page:last-child {
    page-break-after: auto;
    break-after: auto;
  }
}

.party-sheet-page {
  margin-bottom: 28px;
}

.retinue-sheet-page {
  margin-top: 24px;
}

@media print {
  .retinue-sheet-page {
    page-break-before: always;
    break-before: page;
    margin-top: 0;
  }
}

.masthead-rand-form {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.masthead-rand-form select {
  width: auto;
  min-height: 38px;
  padding: 6px 10px;
  font-size: 0.875rem;
}

.spell-level-group {
  margin-bottom: 16px;
}

.spell-level-head {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--accent);
  border-bottom: 1px solid var(--rule);
  padding-bottom: 4px;
  margin-bottom: 10px;
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}

.party-summary-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}

.party-stat-cell {
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--rule);
  background: var(--wash-subtle);
  padding: 12px 14px;
}

.party-stat-val {
  font-family: var(--font-display);
  font-size: 1.55rem;
  font-weight: 700;
  line-height: 1.1;
  color: var(--ink);
}

.party-stat-lbl {
  font-family: var(--font-mono);
  font-size: 0.76rem;
  color: var(--ink-muted);
  margin-top: 3px;
}

@media (max-width: 680px) {
  .party-summary-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

/* ── Printable Party Overview & Summary Sheet ── */
.party-overview-sheet .po-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18px;
  border-bottom: 2px solid #1B1917;
  padding-bottom: 12px;
  margin-bottom: 14px;
}

.po-vitals {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 6px;
  margin-bottom: 12px;
}

.po-vital-box {
  border: 1.25px solid #1B1917;
  padding: 6px 5px;
  text-align: center;
}

.po-vital-val {
  font-family: var(--font-display);
  font-size: 1.25rem;
  font-weight: 700;
  line-height: 1.1;
}

.po-vital-lbl {
  font-family: var(--font-mono);
  font-size: 0.62rem;
  color: #4A453E;
  margin-top: 2px;
}

.po-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.78rem;
}

.po-table th {
  text-align: left;
  font-family: var(--font-mono);
  font-size: 0.68rem;
  font-weight: 600;
  color: #1B1917;
  padding: 5px 5px;
  border-bottom: 1.25px solid #1B1917;
  white-space: nowrap;
}

.po-table td {
  padding: 5px 5px;
  border-bottom: 1px solid #DCD6CB;
  vertical-align: top;
}

.po-table tr:last-child td {
  border-bottom: none;
}

.po-table .num-col {
  text-align: right;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.po-rank-row {
  display: grid;
  grid-template-columns: 78px minmax(0, 1fr);
  gap: 8px;
  font-size: 0.8rem;
  padding: 3px 0;
  border-bottom: 1px solid #EBE6DC;
}

.po-rank-row:last-child {
  border-bottom: none;
}

.roster-export-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  margin-bottom: 16px;
  background: var(--wash-subtle);
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
}

.roster-check-cell {
  width: 34px;
  text-align: center;
}

.roster-check-cell input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--accent);
  cursor: pointer;
}

@media (max-width: 680px) {
  .po-vitals {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media print {
  .party-overview-sheet {
    page-break-after: always;
    break-after: page;
  }
  .po-vitals {
    grid-template-columns: repeat(6, 1fr) !important;
  }
  .po-table {
    font-size: 0.72rem !important;
  }
  .encounter-overview-sheet {
    page-break-after: auto;
    break-after: auto;
  }
}

/* ── Encounter Generator & Printable Overview ── */
.enc-kv-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}

.enc-detail-box {
  border-top: 2px solid var(--ink);
  border-bottom: 1px solid var(--rule);
  background: var(--wash-subtle);
  padding: 12px 14px;
}

.enc-detail-lbl {
  font-family: var(--font-mono);
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 4px;
}

.enc-detail-val {
  font-size: 0.92rem;
  line-height: 1.45;
  color: var(--ink);
}

.enc-rx-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  padding: 12px 14px;
  margin-bottom: 18px;
  border: 1px solid var(--rule-strong);
  background: var(--sheet);
  border-radius: var(--radius-sm);
}

.enc-rx-lbl {
  font-family: var(--font-mono);
  font-size: 0.7rem;
  color: var(--ink-muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.enc-rx-val {
  font-family: var(--font-display);
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--ink);
  margin-top: 2px;
}

.enc-rx-sub {
  font-size: 0.82rem;
  color: var(--ink-2);
  margin-top: 2px;
}

@media (max-width: 680px) {
  .enc-kv-grid,
  .enc-rx-bar {
    grid-template-columns: 1fr;
  }
}

/* ── Milestone 1.3: House Rules, Level Controls & Ink-Saver Print Mode ── */
.house-rules-details {
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
  background: var(--paper);
  padding: 10px 14px;
  margin-top: 14px;
}

.house-rules-details summary {
  cursor: pointer;
  font-family: var(--font-mono);
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--ink);
  letter-spacing: 0.02em;
}

.house-rules-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  margin-top: 12px;
}

.level-controls-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  margin-bottom: 14px;
  background: var(--wash-subtle);
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
}

.preview-advisory {
  font-size: 0.8rem;
  color: var(--ink-2);
  padding: 7px 10px;
  background: var(--wash-subtle);
  border: 1px solid var(--rule);
  border-radius: var(--radius-sm);
  margin-bottom: 10px;
}

.prog-log-line {
  font-size: 0.8rem;
  color: var(--ink-muted);
  margin-top: 8px;
  line-height: 1.45;
}

@media (max-width: 680px) {
  .house-rules-grid {
    grid-template-columns: 1fr;
  }
}

/* Ink-Saver Mode: pure white paper, sharp black/grey rules, zero fills */
body.ink-saver,
body.ink-saver .page-shell,
body.ink-saver .char-sheet,
body.ink-saver .party-overview-sheet,
body.ink-saver .encounter-overview-sheet,
body.ink-saver .cs-vital-box,
body.ink-saver .cs-xp-box,
body.ink-saver .cs-ab-row,
body.ink-saver .cs-save-item,
body.ink-saver .cs-block,
body.ink-saver .po-vital-box,
body.ink-saver .po-table th,
body.ink-saver .po-table td,
body.ink-saver .sheet-toolbar,
body.ink-saver .lieutenant-box {
  background: #FFFFFF !important;
  color: #000000 !important;
  box-shadow: none !important;
}

body.ink-saver .char-sheet {
  border: 1.25px solid #000000 !important;
}

body.ink-saver .cs-header,
body.ink-saver .party-overview-sheet .po-header,
body.ink-saver .po-table th {
  border-bottom-color: #000000 !important;
}

body.ink-saver .cs-block,
body.ink-saver .cs-abilities,
body.ink-saver .cs-xp-box,
body.ink-saver .cs-vital-box,
body.ink-saver .po-vital-box,
body.ink-saver .lieutenant-box {
  border-color: #000000 !important;
}

body.ink-saver .cs-block-title,
body.ink-saver .cs-ab-row,
body.ink-saver .cs-save-item,
body.ink-saver .po-table td,
body.ink-saver .cs-footer,
body.ink-saver .po-rank-row {
  border-color: #666666 !important;
  color: #000000 !important;
}

body.ink-saver .cs-meta,
body.ink-saver .cs-vital-lbl,
body.ink-saver .po-vital-lbl,
body.ink-saver .cs-save-lbl,
body.ink-saver .cs-footer,
body.ink-saver .cs-footer * {
  color: #222222 !important;
}

body.ink-saver .ink-hide {
  display: none !important;
}

body.ink-saver .cs-header.has-crest {
  grid-template-columns: minmax(0, 1fr) 170px;
}

body.ink-saver .cs-notes-lines {
  background: repeating-linear-gradient(
    to bottom,
    transparent,
    transparent 23px,
    #888888 24px
  ) !important;
}

/* ── Level-0 Funnel Squad & 4-Up Compact Grid ── */
.funnel-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.peon-card {
  background: #FFFFFF;
  border: 1.25px solid #1B1917;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-width: 0;
}

.peon-card-head {
  background: var(--wash-subtle);
  border-bottom: 1px solid #1B1917;
  padding: 9px 12px;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}

.peon-card-name {
  font-family: var(--font-display);
  font-size: 1.15rem;
  font-weight: 700;
  line-height: 1.15;
  color: var(--ink);
}

.peon-card-meta {
  font-size: 0.8rem;
  color: var(--ink-2);
  margin-top: 2px;
}

.peon-card-body {
  padding: 10px 12px;
  font-size: 0.84rem;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}

.peon-vitals-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 5px;
  text-align: center;
}

.peon-vital {
  border: 1px solid var(--rule);
  padding: 4px 3px;
  background: var(--wash-subtle);
}

.peon-vital-v {
  font-family: var(--font-display);
  font-size: 1.1rem;
  font-weight: 700;
  line-height: 1.1;
}

.peon-vital-l {
  font-family: var(--font-mono);
  font-size: 0.62rem;
  color: var(--ink-muted);
}

.peon-ab-row {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 3px;
  text-align: center;
  font-family: var(--font-mono);
  font-size: 0.7rem;
}

.peon-ab-cell {
  border: 1px solid var(--rule-light);
  padding: 3px 2px;
}

.peon-saves-row {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 3px;
  text-align: center;
  font-family: var(--font-mono);
  font-size: 0.66rem;
}

.peon-save-cell {
  border: 1px solid var(--rule-light);
  padding: 3px 2px;
  background: var(--wash-subtle);
}

.peon-kv {
  font-size: 0.8rem;
  line-height: 1.38;
  color: var(--ink-2);
}

.peon-kv strong {
  color: var(--ink);
}

.peon-notes-box {
  border: 1px solid var(--rule-light);
  min-height: 44px;
  padding: 4px 6px;
  font-family: var(--font-mono);
  font-size: 0.66rem;
  color: var(--ink-muted);
  display: flex;
  justify-content: space-between;
}

.peon-card-foot {
  border-top: 1px solid var(--rule);
  background: var(--wash-subtle);
  padding: 8px 10px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}

.peon-grad-form {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  align-items: center;
}

.peon-grad-form select {
  width: auto;
  min-height: 30px;
  padding: 3px 6px;
  font-size: 0.78rem;
}

.peon-sheet-4up {
  max-width: 820px;
  margin: 0 auto 24px auto;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.peon-sheet-4up .peon-card {
  min-height: 455px;
}

@media (max-width: 820px) {
  .funnel-grid {
    grid-template-columns: 1fr;
  }
}

@media print {
  .peon-sheet-4up {
    max-width: none !important;
    margin: 0 !important;
    gap: 8px !important;
    page-break-after: always;
    break-after: page;
  }
  .peon-sheet-4up:last-child {
    page-break-after: auto;
    break-after: auto;
  }
  .peon-sheet-4up .peon-card {
    min-height: 4.85in !important;
    border: 1px solid #000000 !important;
    break-inside: avoid;
  }
}

body.ink-saver .peon-card,
body.ink-saver .peon-card-head,
body.ink-saver .peon-card-foot,
body.ink-saver .peon-vital,
body.ink-saver .peon-save-cell,
body.ink-saver .peon-ab-cell,
body.ink-saver .peon-notes-box {
  background: #FFFFFF !important;
  color: #000000 !important;
  border-color: #000000 !important;
}

/* ── Spell Lists Manager Page ── */
.spell-meta-tag {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 0.72rem;
  font-weight: 600;
  padding: 2px 6px;
  border: 1px solid var(--rule);
  background: var(--wash-subtle);
  color: var(--ink-2);
  white-space: nowrap;
}

.spell-meta-tag.override {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--paper);
}

.spell-meta-tag.custom {
  border-color: var(--ok);
  color: var(--ok);
  background: var(--paper);
}

.spell-dir-row-active td {
  background: var(--wash-subtle);
}

.spell-toolbar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.spell-level-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.spell-level-tab {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 0.78rem;
  padding: 4px 10px;
  border: 1px solid var(--rule);
  color: var(--ink-2);
  text-decoration: none;
  background: var(--paper);
}

.spell-level-tab:hover {
  border-color: var(--ink);
  color: var(--ink);
}

.spell-level-tab.active {
  border-color: var(--accent);
  background: var(--accent);
  color: #FFFFFF;
}

.spell-editor-panel {
  border: 1px solid var(--accent);
  background: var(--wash-subtle);
  padding: 14px 16px;
  margin-bottom: 18px;
}

.spell-fold {
  border: 1px solid var(--rule);
  background: var(--paper);
  margin-bottom: 14px;
}

.spell-fold > summary {
  cursor: pointer;
  padding: 10px 14px;
  font-family: var(--font-mono);
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--ink);
  list-style: none;
}

.spell-fold > summary::-webkit-details-marker {
  display: none;
}

.spell-fold > summary::before {
  content: "▸ ";
  color: var(--accent);
}

.spell-fold[open] > summary::before {
  content: "▾ ";
}

.spell-fold-body {
  padding: 12px 14px 14px;
  border-top: 1px solid var(--rule);
}

.spell-action-group {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  flex-wrap: nowrap;
}

.spell-print-sheet {
  max-width: 820px;
  margin: 0 auto 24px;
  background: #FFFFFF;
  color: var(--ink);
  border: 1.5px solid var(--ink);
  padding: 22px 24px;
}

.spell-print-section {
  break-inside: auto;
  margin-bottom: 14px;
}

.spell-print-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.78rem;
  margin-top: 4px;
}

.spell-print-table th,
.spell-print-table td {
  border: 1px solid #C8C0B2;
  padding: 4px 6px;
  vertical-align: top;
  text-align: left;
}

.spell-print-table th {
  background: #F4F0E8;
  font-family: var(--font-mono);
  font-size: 0.68rem;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--ink);
}

.spell-print-table tbody tr:nth-child(even) td {
  background: #FAF8F4;
}

.spell-print-table tr {
  break-inside: avoid;
  page-break-inside: avoid;
}

.spell-print-page-break {
  break-before: page;
  page-break-before: always;
}

@media print {
  .spell-print-sheet {
    max-width: none;
    border: none;
    padding: 0;
    margin: 0;
  }
}

body.ink-saver .spell-print-sheet,
body.ink-saver .spell-print-table th,
body.ink-saver .spell-print-table td {
  background: #FFFFFF !important;
  color: #000000 !important;
  border-color: #000000 !important;
}

body.ink-saver .spell-print-table th {
  border-width: 1.5px !important;
}
"""
