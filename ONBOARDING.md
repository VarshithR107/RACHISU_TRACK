# Rachisu Track — New Engineer Onboarding

Welcome. This file is your machine-setup script. Open it in Claude Code (you should already have it installed) inside the cloned repo, then say **"follow ONBOARDING.md"** — Claude will walk you through each step and run the commands.

If you don't have Claude Code yet: install from https://claude.ai/code first, then come back here.

---

## What this app is

Rachisu Track is the construction-expense management app for Rachisu Constructions, Bangalore. Production runs at https://app.rachisu.com — self-hosted on an OCI VM via Coolify. Next.js 14 (App Router) · TypeScript · Supabase (self-hosted) · Tailwind. Mobile and desktop are separate route trees but share APIs and types.

Before you write code, read these three files in order:
1. `CLAUDE.md` — project constitution. Conventions, the Golden Rule, the Audit Checklist, the Common Mistakes table.
2. `.claude/commands/feature.md` — the 7-step protocol you MUST follow for any new feature.
3. `.claude/commands/bugfix.md` — the protocol for fixing reported bugs (anti-waste rules).

Don't skip these. The patterns are unusual on purpose and the codebase enforces them.

---

## Step-by-step setup

### 1. Verify prerequisites

```bash
node --version    # need >= 20
npm --version     # need >= 10
git --version     # any recent
```

If node is missing or old: install via `nvm` (`brew install nvm` on macOS) and `nvm install 20`.

### 2. Clone and install

```bash
git clone git@github.com:sureshchikkanna/rachisu-track-app.git
cd rachisu-track-app
npm install
```

### 3. Get your `.env.local`

Suresh will send this in a password manager (1Password / Bitwarden share — NOT email). 11 required vars listed in `CLAUDE.md` → "Required Environment Variables". Drop the bundle at the repo root as `.env.local` (already gitignored). Don't commit it. Don't paste it into Slack.

### 4. Verify the build

```bash
npx tsc --noEmit                  # must be clean — zero errors
npm run dev                       # opens http://localhost:3000
```

Log in at http://localhost:3000/login with the user account Suresh creates for you at `/masters/users` (your role determines what you see — ADMIN sees everything).

### 5. Run the tests once

```bash
CI=true npm test                  # Jest unit tests — should pass
```

Skip Playwright system tests on the first run — they need `.env.test` (the dedicated `playwright-test@rachisu.com` account credentials). Suresh will send those when you actually need to write or run E2E tests.

### 6. Read the constitution

In Claude Code: `read CLAUDE.md` — then ask it to summarize the parts that matter most for whatever your first task is. The most-referenced sections:
- Architecture — actual directory structure (don't trust your intuition; verify)
- Audit Checklist — the 5 questions before any code
- Common Mistakes table — every gotcha that's bit someone here

### 7. First task

Don't take a real feature on day 1. Ask Suresh for a **read-only bug investigation** — trace a stale petty bug report through the code without writing a fix. That puts you through the `/bugfix` protocol with no production risk.

---

## How we work

- **Deploys:** `git push origin main`. Coolify auto-builds on OCI in ~3-4 min. Never `npx vercel ...` (the Vercel project is disconnected).
- **DB migrations:** SQL files in `docs/migrations/NNN-name.sql`. Applied via psql on the OCI VM — see `CLAUDE.md` → "Deployment Workflow" for the exact `scp` + `ssh` + `docker exec` chain. Do NOT apply migrations until you have your own OCI SSH key (Suresh will provision when needed — don't share his).
- **Strict-mentor session rules:** every Claude Code session re-injects rules at startup. Push back on flawed plans, demand proof before marking things done, no filler praise, no option-menu clarifying questions. Read them — they apply to you when working with Claude.
- **In-path bug fixes:** if you spot an obvious bug while doing other work, fix it in the same commit. Don't queue, don't ask. Mention it in the commit body. See `CLAUDE.md` Dev Rule #11.

### Mandatory: Antigravity critic loop on every non-trivial change

You have Antigravity Pro. We use it as a 2-level code reviewer that sits between Claude writing the code and the commit landing. The loop:

1. Claude writes the diff in your Claude Code session.
2. Claude sends the diff to Antigravity for critique (it knows the codebase via `--add-dir`).
3. Claude reads the findings and either:
   - **Agrees** → applies the fix → re-sends for confirmation.
   - **Disagrees** → pushes back with reasoning (Claude often has more codebase context than Antigravity).
4. **If deadlock** (one round of pushback and they still disagree) → Claude pings Suresh with both positions. Don't ship until Suresh adjudicates.
5. Once both agree → proceed with the normal commit + tsc + tests workflow from `CLAUDE.md`.

When to invoke the loop: new features, multi-file refactors, anything in the "PAUSE AND ASK" autonomy class (shared infra, financial logic, RLS, DDL, payments). Skip the loop only for typo fixes, lint-only fixes, comment-only edits, and doc changes.

The Antigravity binary name varies per install — on Suresh's machine it's `agy`. Check yours with `which agy` or `which antigravity` first. The concept is universal; the binary name isn't.

Log a one-line summary of the critic exchange in your commit body so the audit trail shows what was reviewed and whether anything was contested.

---

## Design language

The visual system is CSS variables + Tailwind. Don't introduce new colors or new button styles — extend the existing ones. Full token list lives in `CLAUDE.md` → "Design System". The five you'll use 95% of the time:

| Token | Use for |
|---|---|
| `--nav` (#0f172a) | Dark sidebar background |
| `--accent` (#ea580c) | Primary CTAs, orange "Approve" buttons, MATERIAL badges |
| `--ok` (green) | APPROVED status, success toasts, "Paid" states |
| `--warn` (amber) | PENDING / SUBMITTED states |
| `--danger` (red) | REJECTED, VOIDED, destructive buttons, error toasts |

Component patterns (import — never re-implement):
- Buttons: `btn-primary` (orange CTA), `btn-secondary` (outline), `btn-danger` (red)
- Status badges: `statusBadge(status)` from `@/lib/utils/badges`
- Currency: `inr(amount)` from `@/lib/utils/currency` — always Indian-format (₹ + lakh/crore separators)
- Dates: `formatDate(date)` from `@/lib/utils/dates`
- Toast: bottom-center, auto-dismiss 3s. Use the shared toast helper, don't roll your own.

UX rules that are non-negotiable:
- **No "Apply Filters" button.** Filters auto-refresh on change, always.
- **Searchable dropdowns** for any list > 6 items (use `SearchableSelect`).
- **Single-scroll forms** — no tabs unless the sections are logically distinct.
- **Inline sub-forms**, not modals-within-modals.
- **Button-level loading spinners** (not full-page blanks). Skeleton loaders for list pages.
- **Mobile pages start with `<MobilePageHeader title="..." backHref="..." />`** — never a custom header.

Known bugs we never want to reintroduce (full detail in `CLAUDE.md` → "Known Bugs"):
- BUG-001: action buttons rendered off-screen. Always use `display:flex; flex-wrap:wrap; gap:0.5rem` on toolbar rows. Test at 1280px viewport.
- BUG-002: long project names (80+ chars) spilling out of badges. Always `max-width + overflow:hidden + text-overflow:ellipsis + white-space:nowrap`.
- BUG-003: boolean settings rendering as text inputs showing "true". Settings renderer must branch on value type — boolean → Toggle, number → NumberInput, string → TextInput.

---

## Reusable building blocks — check these before you write anything new

| What | Where | When to reach for it |
|---|---|---|
| `DataTable` | `components/desktop/masters/DataTable.tsx` | Any sortable list with search + row actions |
| `FormModal` | `components/desktop/masters/FormModal.tsx` | Any create/edit form. `wide` prop for wide layouts |
| `SearchableSelect` | `components/desktop/ui/SearchableSelect.tsx` | Any dropdown with > 6 options |
| `VendorContextPanel` | `components/desktop/ui/VendorContextPanel.tsx` | Vendor PO summary + outstanding + TDS settings |
| `ExpenseForm` | `components/desktop/expenses/ExpenseForm.tsx` | Full expense create/edit — reuse, never rebuild |
| `ExpenseDetail` | `components/desktop/expenses/ExpenseDetail.tsx` | Expense detail slide panel |
| `DocViewerPanel` | `components/desktop/expenses/DocViewerPanel.tsx` | Document preview (expenses, projects, vendors) |
| `MobilePageHeader` | `components/mobile/MobilePageHeader.tsx` | Required on every mobile page |

If you find yourself building a new component that "feels like" one of these, stop and either extend the existing one with a prop or ask Suresh.

---

## Key utilities — use these, never re-implement

| What | Where | One-line |
|---|---|---|
| `generateId` | `lib/utils/generate-id.ts` | `await generateId(supabase, 'EXP', year, companyId)` → `EXP-2026-0042` |
| `logAudit` | `lib/utils/audit.ts` | Fire-and-forget — never await it. Call after every state change |
| `notify` / `createNotification` | `lib/utils/notify.ts` | In-app notification after approval/reject |
| `sendPushToUser` | `lib/utils/push.ts` | Web Push to a mobile subscriber |
| `checkRole` / `requireRole` | `lib/utils/roles.ts` | Role guard inside API routes |
| `checkAI` | `lib/utils/ai-checks.ts` | Validate AI response shape |
| `rateLimit` | `lib/utils/rate-limit.ts` | Rate-limit AI routes |
| `callAI` | `lib/utils/ai.ts` | The ONLY way to call Gemini. Model IDs in `lib/utils/ai-models.ts` — never hardcode a model string |
| `loadSelfGstins` | `lib/utils/self-gstins.ts` | "Are we the buyer?" check using `company_gstin` table |
| `cloudinaryUpload` | `lib/utils/cloudinary-upload.ts` | All file uploads (documents, photos, receipts) |

---

## ID prefixes (always via `generateId`)

```
EXP-YYYY-NNNNNN   Expenses
PMT-YYYY-NNNNNN   Payments  (PMT — not PAY)
ATB / ATR         Attendance batch / record
GRN-YYYY-NNNNNN   Goods receipt notes
VEN-YYYY-NNNNNN   Vendors
WRK-YYYY-NNNNNN   Workers
PO-YYYY-NNNNNN    Purchase orders
RCH-YYYY-NNN      Projects (prefix from company settings)
```

Two recent prod bugs were caused by mis-using the legacy global ID counter — read `CLAUDE.md` → "ID Formats" + the migration-114 comment in `docs/migrations/114-generate-next-id-tenant-aware.sql` before touching any ID-generating code path. Always pass `companyId` to `generateId`.

---

## Roles (5 fixed)

`ADMIN` · `MANAGER` · `ACCOUNTANT` · `SUPERVISOR` · `VIEWER`

Check role in API routes via `requireRole(supabase, user.email, 'MANAGER')`. Never trust client-side role state. Approvals / rejections / voids require MANAGER or ADMIN. Full permission matrix referenced throughout `app/api/*` — grep `requireRole` to see actual gates.

---

## Module map — desktop ↔ mobile parity

Every desktop module has a mobile twin unless marked. Mobile is not a stripped-down preview — it's full-fat for site supervisors. Full table in `CLAUDE.md` → "Desktop ↔ Mobile Parity". Headline:

- Both platforms: Expenses, Attendance, Approvals, Capture, Documents, Inventory, Payments, Procurement, Projects, Masters, GST
- Mobile-only: GRN (`/m/grn`), Work Orders (`/m/work`)
- Desktop-only: Ledger, Reports, Payroll, CPWD Assistant, Audit Trail

When you build a new feature, **mobile is not optional** — it ships in the same PR as desktop. If you can't fit both in one PR, stop and discuss scope with Suresh.

---

## The most common mistakes — read this before your first commit

The full list lives in `CLAUDE.md` → "Common Mistakes". Top 8 that bite new contributors:

1. **Calling `supabase.from()` inside a React component** → use `/api/[module]` instead. No Supabase in components, ever.
2. **Declaring DB types inside a page or component file** → add to `/types/database.ts`. UI-state types can stay inline.
3. **Creating `/lib/calculations/`** → doesn't exist. Use `lib/utils/[module].ts`.
4. **Updating only desktop, skipping mobile** → always both, same PR.
5. **Hardcoding a Gemini model string** → import from `lib/utils/ai-models.ts`.
6. **Using `SpeechRecognition` for voice** → MediaRecorder + Gemini transcription.
7. **Awaiting `logAudit()`** → fire-and-forget. Never await, never block on it.
8. **Adding a new patchable field to `/api/masters` without updating `PATCH_ALLOWLIST`** → PATCH silently returns 403. Add the field to the allowlist in `app/api/masters/route.ts`.

---

## Logging conventions (server-side)

Every `console.log` in API routes starts with a bracketed tag so Coolify logs are greppable. Tags currently in use: `[petty]`, `[paid-by-me]`, `[auto-approve]`, `[digest]`, `[enrich]`, `[ai]`, `[duplicate]`, `[backfill]`. Format: tag → entity-ID (human-readable `EXP-YYYY-NNNNNN`, not UUID) → user email → decision → reason. Full spec in `CLAUDE.md` → "Logging Conventions".

Never log: OTPs, session tokens, full Cloudinary secure URLs, full vendor bank account numbers (last 4 only), PII fields from AI responses without filtering.

---

## What to ask Suresh for (in this order)

| When | What |
|---|---|
| Day 1 | GitHub repo invite (Write access). `.env.local` bundle. Your own ADMIN user at `/masters/users`. |
| When you start writing E2E tests | `.env.test` (Playwright `playwright-test@rachisu.com` credentials). |
| When you need to apply a migration | A dedicated OCI SSH key + Coolify dashboard login. Don't share Suresh's key. |
| When you need to debug RLS / server bypass scripts | Supabase service-role key (server-only — never paste in client code). |
| When you're added to the platform owners | `SUPER_ADMIN_EMAILS` entry. Only if explicitly told. |

---

## Red flags — flag these to Suresh before acting

- Any change to `lib/supabase/*`, `types/database.ts`, `middleware.ts`, `lib/utils/audit.ts`
- Any DB DDL or bulk DML
- Any change to auth, RLS, payment logic, or financial calculations
- Anything that touches more than 2 modules at once
- Adding or upgrading dependencies
- Changes to deploy config, CI, or env vars

For everything else (typo fixes, in-path bug fixes, obvious null guards, following a TODO you wrote yourself, adding tests for code you just wrote) — proceed without asking, report at the end.

---

## If stuck

1. Re-read `CLAUDE.md` — the answer is probably there.
2. In Claude Code, ask: "according to CLAUDE.md, how should I X?"
3. Ping Suresh on Slack/WhatsApp with: repro path, what you tried, what you expected, what you got. Don't ask "is it OK if I...". Show the diff and ask "any reason not to ship this?"

Welcome aboard.
