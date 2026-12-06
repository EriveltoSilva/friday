# Electron Development Guidelines

## Code style

- Functions: 4-20 lines. Split if longer.
- Files: under 500 lines. Split by responsibility.
- One thing per function, one responsibility per module (SRP).
- Names: specific and unique. Avoid `data`, `handler`, `Manager`.
  Prefer names that return &lt;5 grep hits in the codebase.
- Types: explicit. No `any`, no untyped functions.
- No code duplication. Extract shared logic into a function/module.
- Early returns over nested ifs. Max 2 levels of indentation.
- Exception messages must include the offending value and expected shape.
- Keep a `constants.ts` file. No magic strings/numbers scattered in code.
- Utility and value-formatting functions live in `src/shared/utils/`.
- Files are kebab-case and topic-scoped: `format-datetime.ts` holds every datetime formatting function, nothing else.

## Architecture & processes

- Follow Electron's three-process architecture: Main, Preload and Renderer.
- Main Process owns application lifecycle, native OS integrations, windows, menus, notifications, filesystem and privileged operations.
- Preload exposes a strictly controlled API between Main and Renderer.
- Renderer handles UI, user interactions and presentation only.
- Never access Electron or Node.js APIs directly from Renderer.
- Never expose `ipcRenderer`, `process`, `require` or unrestricted Node.js APIs through `contextBridge`.
- Keep `contextIsolation: true`, `nodeIntegration: false` and `sandbox: true` wherever compatible with the application architecture.
- Use dependency injection instead of importing global application services.
- Keep process-specific code separated. Never mix Main, Preload and Renderer responsibilities.
- Shared types and IPC contracts live in `src/shared/`.
- Never import Main Process modules into Renderer or vice versa.

## Main Process

- Keep the entry point minimal. Delegate responsibilities to dedicated modules.
- Application lifecycle operations live in `src/main/app/`.
- Window creation and configuration live in `src/main/windows/`.
- Native OS integrations live in `src/main/native/`.
- Database and persistence operations live in `src/main/database/`.
- File system operations live in `src/main/filesystem/`.
- Each IPC channel must have one clearly defined responsibility.
- Register IPC handlers centrally and keep their implementation in dedicated modules.
- Never place business logic directly inside IPC handlers.
- Validate all incoming IPC payloads using schemas (Zod or equivalent).
- Handle errors explicitly. Never allow unhandled exceptions or rejected promises to silently propagate.
- Avoid blocking the Main Process with CPU-intensive operations. Use Worker Threads or utility processes when appropriate.

## Preload & IPC

- Every interaction between Renderer and Main must go through a controlled IPC contract.
- Expose APIs using `contextBridge.exposeInMainWorld()`.
- Never expose unrestricted IPC methods to Renderer.
- Use descriptive and specific channel names: `products:delete`, `settings:update`, `files:export`.
- Keep IPC channel names in `src/shared/constants.ts`.
- Define explicit TypeScript interfaces for every IPC request and response.
- Prefer `ipcRenderer.invoke()` and `ipcMain.handle()` for request-response operations.
- Use `ipcRenderer.on()` and `webContents.send()` only for event-driven communication.
- Validate payloads on the Main Process, even when Renderer already performs validation.
- Validate the sender of sensitive IPC requests.
- Never trust data received from Renderer.
- Return structured results with explicit success and error states.
- Every exposed Preload API must have a documented purpose and limited permissions.

## Components & rendering

- Use React components with a clear separation between presentation and business logic.
- Anything that loads data gets its own component or dedicated data-access hook.
- Keep components focused and reusable.
- Isolate client-side interactions into dedicated components.
- Avoid unnecessary global state.
- Use React Context or a state management library only when shared state genuinely requires it.
- Images always go through the appropriate rendering component with meaningful `alt` attributes.
- Handle loading, empty, success and error states explicitly.
- Keep Electron-specific logic outside React components.
- Never access `window.electronAPI` without a typed interface.

## Data access & persistence

- All privileged filesystem, database and OS operations must go through Main Process services.
- Renderer must never access SQLite, local files or unrestricted filesystem APIs directly.
- Keep database access behind repository interfaces.
- Separate database models, domain entities and UI types.
- Database migrations must be versioned and repeatable.
- Use transactions for operations that require atomicity.
- Never store sensitive credentials or authentication secrets in Renderer storage.
- Use secure storage mechanisms for sensitive credentials, such as OS-backed credential storage.
- Treat local application data as untrusted input.
- Validate files, paths and imported data before processing.
- Keep persistence logic independent from UI components.

## Forms

- Every form uses `react-hook-form` with per-field validation and error handling.
- Use Zod or equivalent for schema-based validation.
- Inputs get their IDs from `useId` — never hardcoded ID strings.
- Validate data in Renderer for user experience and again in Main before privileged operations.
- Handle submission states explicitly.
- Prevent duplicate submissions.
- Display meaningful error messages.

## Security

- Never disable `contextIsolation` to simplify development.
- Never enable `nodeIntegration` in Renderer.
- Keep `sandbox: true` wherever possible.
- Never execute arbitrary code received from external sources.
- Never use `eval()` or dynamically execute untrusted scripts.
- Validate and sanitize all IPC inputs.
- Restrict navigation and external URLs to trusted destinations.
- Open external links through Electron's `shell.openExternal()` after validating the URL.
- Restrict permissions for camera, microphone, notifications and other system resources.
- Define a Content Security Policy (CSP).
- Never load remote content with unrestricted Node.js access.
- Keep Electron and dependencies updated.
- Never commit API keys, private certificates or signing credentials.
- Never expose privileged application capabilities to untrusted web content.

## Windows & application lifecycle

- Every BrowserWindow must have an explicit security configuration.
- Keep window creation and lifecycle management outside business logic.
- Handle application startup, shutdown and window recreation explicitly.
- Support appropriate operating system conventions.
- Persist window dimensions and position when useful.
- Handle multiple windows without duplicating application services.
- Ensure IPC listeners are properly removed when no longer needed.
- Handle application updates and restart workflows explicitly.

## Responsiveness & UI

- Mobile-first principles are not required, but layouts must adapt to different window dimensions.
- Support window resizing and minimum window dimensions.
- Test layouts at different resolutions and scaling factors.
- Handle high-DPI displays correctly.
- Support keyboard navigation and accessibility.
- Avoid blocking UI interactions during long-running operations.
- Use progress indicators for long-running tasks.
- Respect system themes when appropriate.
- Handle application window resizing without layout breaking.

## Comments

- Keep existing comments. Don't strip them on refactor — they carry intent and provenance.
- Write WHY, not WHAT. Skip `// increment counter` above `i++`.
- Docstrings on public functions: intent + one usage example.
- Reference issue numbers / commit SHAs when a line exists because of a specific bug or upstream constraint.

## Tests

- Tests run with a single command: `&lt;project-specific&gt;`.
- Every new function gets a test.
- Bug fixes get a regression test.
- Mock external I/O (IPC, API, DB, filesystem, OS integrations) with named fake classes, not inline stubs.
- Test Main Process services independently.
- Test IPC contracts and payload validation.
- Test Preload API exposure and permissions.
- Test Renderer components independently.
- Include integration tests for critical Main-Preload-Renderer workflows.
- Tests must be F.I.R.S.T: fast, independent, repeatable, self-validating, timely.

## Dependencies

- Inject dependencies through constructors or parameters, not global imports.
- Wrap third-party libraries behind thin interfaces owned by this project.
- Keep Electron-specific dependencies out of shared business logic.
- Avoid unnecessary dependencies that duplicate native Electron functionality.
- Keep Main, Preload and Renderer dependencies separated.
- Review native module compatibility with the target Electron version.

## Structure

- Follow Electron architecture conventions.
- Keep process-specific code separated.
- Predictable paths. Prefer small focused modules over god files.

Suggested structure:

```text
src/
├── main/
│   ├── app/
│   ├── windows/
│   ├── ipc/
│   ├── services/
│   ├── database/
│   ├── filesystem/
│   └── native/
│
├── preload/
│   ├── index.ts
│   └── api/
│
├── renderer/
│   ├── app/
│   ├── components/
│   ├── features/
│   ├── hooks/
│   ├── services/
│   └── styles/
│
└── shared/
    ├── types/
    ├── schemas/
    ├── constants.ts
    └── utils/
```

- Keep IPC contracts in shared types and schemas.
- Keep business logic independent from Electron.
- Never place application logic inside configuration files.
- Separate features by domain rather than creating oversized generic folders.

## Formatting

- Use `prettier`.
- Use ESLint with TypeScript and React rules.
- Enforce consistent imports and naming conventions.

## Logging

- Use structured JSON logging for debugging and observability in production.
- Include timestamps, log levels, process identifiers and relevant context.
- Never log passwords, tokens, credentials or sensitive user information.
- Use appropriate log levels: debug, info, warn and error.
- Keep user-facing notifications separate from internal application logs.

## Build, packaging & distribution

- Use a consistent build and packaging toolchain (Electron Forge or electron-builder).
- Keep development, staging and production configurations separate.
- Never package development-only dependencies unnecessarily.
- Configure application metadata, icons, product name and version explicitly.
- Support code signing for distributed production builds.
- Test installers and packaged applications, not only development builds.
- Verify compatibility with supported operating systems and architectures.
- Implement a controlled application update mechanism when required.
- Keep build artifacts and signing credentials out of version control.

## Electron documentation

- This project may use Electron APIs that differ between versions.
- Before implementing or modifying Electron APIs, consult the official documentation matching the installed Electron version.
- Check deprecation notices and security recommendations.
- Never assume an API is supported just because it exists in older examples.
- Prefer official Electron documentation over outdated tutorials.