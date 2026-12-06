## Code style

- Functions: 4-20 lines. Split if longer.
- Files: under 500 lines. Split by responsibility.
- One thing per function, one responsibility per module (SRP).
- Names: specific and unique. Avoid `data`, `handler`, `Manager`.
  Prefer names that return <5 grep hits in the codebase.
- Types: explicit. No `any`, no untyped functions.
- No code duplication. Extract shared logic into a function/module.
- Early returns over nested ifs. Max 2 levels of indentation.
- Exception messages must include the offending value and expected shape.
- Keep a `constants.ts` file. No magic strings/numbers scattered in code.
- Utility and value-formatting functions live in `src/utils/`.
  Files are kebab-case and topic-scoped: `format-datetime.ts` holds
  every datetime formatting function, nothing else.


## Components & rendering

- Never make `layout.tsx` or `page.tsx` a client component. Isolate client interaction into a dedicated child component (`"use client"` only where needed).
- Anything that loads data gets its own component: fetch and render there, then wrap it in `<Suspense>`:

```jsx
<Suspense fallback={<Spinner />}>
  <ProductList />
</Suspense>
```

- Every route gets a `loading.tsx` so navigation shows a spinner:

```jsx
export default function LoadingRoot() {
  return <div className="border border-t-transparent border-gray-900 animate-spin" />
}
```

- Images always go through `next/image`, with `alt`

## Server Actions

- All server interaction goes through Server Actions — even calls to external APIs. Client components never talk to APIs directly.
- One action per file, named like the action: `src/actions/delete-post-action.ts`.
- Action files contain actions ONLY. No helpers, no utils, no shared logic — those live in `src/utils/` or their own module.
- Forms use `useActionState` to handle action state and errors.
- Client-side loading/fetching uses `useTransition`. Name the pair consistently: `startTransition` + a specific boolean like `isFormPending`, `isUploadPending`.

## Forms

- Every form uses `react-hook-form` with per-field validation and error handling.
- Inputs get their ids from `useId` — never hardcoded id strings.

## Auth & cookies

- Cookie management for authentication happens ONLY in Server Actions or Server Components. Never in client code.
- Auth cookies are always `httpOnly: true` and `secure: true`.

## HTML & accessibility

- Semantic HTML always: `<time>` for dates/times, `<section>` and `<article>` instead of generic `<div>`, plus `<header>`, `<nav>`, `<footer>` where they apply.
- Add `aria-label` for screen readers whenever an element's purpose isn't clear from visible text.

## Responsiveness

- Mobile-first, always. Base styles target mobile; scale up with breakpoints: `md` (tablets), `lg` (desktops), `xl` (large screens).
- Text sizes must adapt per breakpoint — check readability at every screen size, not just desktop.
- Padding and margin scale with the breakpoint too. What fits on `lg` usually needs tightening on mobile.
- Any frontend change must be checked against all breakpoints before it's considered done.

## Comments

- Keep your own comments. Don't strip them on refactor — they carry intent and provenance.
- Write WHY, not WHAT. Skip `// increment counter` above `i++`.
- Docstrings on public functions: intent + one usage example.
- Reference issue numbers / commit SHAs when a line exists because of a specific bug or upstream constraint.

## Tests

- Tests run with a single command: `<project-specific>`, .
- Every new function gets a test. Bug fixes get a regression test.
- Mock external I/O (API, DB, filesystem) with named fake classes, not inline stubs.
- Tests must be F.I.R.S.T: fast, independent, repeatable, self-validating, timely.

## Dependencies

- Inject dependencies through constructor/parameter, not global/import.
- Wrap third-party libs behind a thin interface owned by this project.

## Structure

- Follow Next.js conventions
- Follow Next.js App Router conventions: `app/` for routes, `src/actions/` for Server Actions, `src/utils/` for utilities, `src/components/` for shared components, `src/hooks` for hooks, `src/types/` for types
- Predictable paths. Prefer small focused modules over god files.

## Formatting

- Use `prettier`. Don't discuss style beyond that.

## Logging

- Structured JSON when logging for debugging / observability in production
- Default plain text only for user-facing CLI output while development.

<!-- BEGIN:nextjs-agent-rules -->

# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->