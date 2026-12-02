# Backend User Guide

## What this project currently has

This project has a React front end and a Python back end:

- Vite
- React
- JavaScript (`.js` and `.jsx`)
- Tailwind CSS
- `server/` — the FastAPI back end: the fine-tuned model, the Music21 guardrail and session memory (see `server/README.md`)

There is no database or authentication system. Session memory is stored as JSON Lines files on the server.

## Where frontend code lives

- `src/App.jsx` — main screen and frontend layout
- `src/main.jsx` — React entry point
- `src/utils/chatLogic.js` — chat behavior: asks the back end and adds its chord shapes to the library
- `src/utils/api.js` — the calls to the back end (`POST /api/generate`) and the session id
- `src/index.css` — global styles and Tailwind styles
- `public/` — static images and files
- `package.json` — scripts and dependencies

## How to add a backend safely

1. Decide what the backend needs to do. Examples: save chats, create accounts, store projects, or call an external API.
2. Choose the data source and authentication method before writing frontend calls.
3. Keep private keys on the server. Never place secret keys in `src/` or variables beginning with `VITE_`.
4. Add one small API endpoint at a time.
5. Connect the frontend to the endpoint with a clear function in `src/utils/`.
6. Test loading, success, empty, and error states.
7. Document every endpoint and required environment variable.

## Recommended project structure

```text
src/
  components/       Reusable frontend components
  utils/            Small frontend helpers and API functions
  App.jsx           Main frontend screen
  main.jsx          Application entry point
server/
  routes/           Backend endpoints
  services/         Database and external-service logic
  validation/       Input validation
.env.example        Names of required variables, never real secrets
```

## Backend rules for beginners

- Do not edit `node_modules/`.
- Do not commit `.env` files or passwords.
- Validate all user input on the backend.
- Use parameterized database queries.
- Return useful HTTP status codes and safe error messages.
- Keep database access in one service layer instead of scattering queries through UI components.
- Add loading and error handling in the frontend for every API request.
- Remove unused endpoints, packages, and duplicate helpers after confirming they have no callers.
- Keep frontend and backend responsibilities separate: React displays data; the backend validates, stores, and protects data.

## Example API contract

### `GET /api/health`

Returns:

```json
{ "ok": true }
```

### `POST /api/chats`

Request:

```json
{ "message": "Hello" }
```

Success response:

```json
{ "reply": "Hello!" }
```

The backend should reject missing or invalid messages with a `400` response and should never expose private credentials.

## Connecting the frontend

Keep API calls in a dedicated helper, for example `src/utils/api.js`:

```js
export async function createChat(message) {
  const response = await fetch('/api/chats', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })

  if (!response.ok) {
    throw new Error('Unable to create chat')
  }

  return response.json()
}
```

Then call the helper from a React component and show a loading state while it runs.

## Before merging backend changes

- Confirm the frontend still starts normally.
- Confirm the production build succeeds.
- Test the endpoint with valid and invalid input.
- Check that secrets are not committed.
- Check that the endpoint is actually used by the frontend.
- Update this guide when the backend structure changes.

## Current status

FretBot's replies come from the back end in `server/`, which runs the team's final fine-tuned model (Run 3) on an NVIDIA GPU. To run the app, follow `HOW_TO_RUN.md`: `start_fretbot.cmd` in the repository root starts the back end and the front end from one terminal. For front-end work without a GPU, use `start_fretbot.cmd -Mode mock`. The dev server forwards `/api` to `http://localhost:8000`. For a production build, set `VITE_API_BASE` to the back end's address (`.env.example`). The API contract, the intents, session memory and the tests are documented in `server/README.md`.

## Beginner setup: open the project locally

### 1. Install the required tools

Install these applications on your computer:

- Visual Studio Code: https://code.visualstudio.com/
- Node.js LTS: https://nodejs.org/
- GitHub Desktop: https://desktop.github.com/

After installing Node.js, open a terminal and check that it works:

```bash
node --version
npm --version
```

### 2. Open the ZIP file

1. Download the project ZIP file.
2. Right-click the ZIP file and choose **Extract All**.
3. Extract it to a simple location, such as `Documents/ChordLogic`.
4. Open Visual Studio Code.
5. Select **File > Open Folder**.
6. Choose the extracted `ChordLogic` folder.
7. Open the folder that contains `package.json`. Do not open a folder inside `src`.

Do not edit files directly inside the ZIP file. Always extract it first.

### 3. Install dependencies

In Visual Studio Code, select **Terminal > New Terminal**, then run:

```bash
npm install
```

If this project includes `pnpm-lock.yaml`, use pnpm instead:

```bash
corepack enable
pnpm install
```

Use the same package manager for future installs. Do not run both commands for the same checkout.

### 4. Start the local website

Run the development server:

```bash
npm run dev
```

Or, when using pnpm:

```bash
pnpm dev
```

The terminal will show a local address, usually `http://localhost:5173`. Ctrl-click that address, or copy it into your browser.

Keep the terminal running while using the website. To stop the server, press `Ctrl+C`.

### 5. Make and test a small change

1. Edit a file inside `src/` in Visual Studio Code.
2. Save the file.
3. Refresh the browser if it does not update automatically.
4. Check the browser and terminal for errors.
5. Run a production check before sharing:

```bash
npm run build
```

## Beginner collaboration guide with GitHub Desktop

### Create the GitHub repository

1. Open GitHub in your browser and sign in.
2. Select **New repository**.
3. Give it a clear name, such as `chordlogic-frontend`.
4. Choose **Private** for school or group work unless your group wants it public.
5. Do not add another README if this project already contains this guide.
6. Create the repository.

### Publish the project with GitHub Desktop

1. Open GitHub Desktop.
2. Select **File > Add Local Repository**.
3. Choose the extracted project folder containing `package.json`.
4. If GitHub Desktop says it is not a Git repository, choose **create a repository**.
5. Confirm the local path and select **Create Repository**.
6. In the **Changes** tab, review the files.
7. Make sure `.env`, `.env.*`, and `node_modules` are not selected. The project `.gitignore` should exclude them.
8. Enter a message such as `Initial frontend setup`.
9. Select **Commit to main**.
10. Select **Publish repository** at the top.
11. Choose the GitHub account, repository name, and visibility.
12. Select **Publish Repository**.

Never commit passwords, API keys, `.env` files, or the `node_modules` folder.

### Add group members

1. Open the repository page on GitHub.
2. Select **Settings > Collaborators**.
3. Select **Add people**.
4. Enter each member's GitHub username or email.
5. Give members the least access they need, usually **Write**.

### How group members download the project

1. Open GitHub Desktop.
2. Select **File > Clone Repository**.
3. Select the team's repository.
4. Choose where to save it.
5. Select **Clone**.
6. Open that folder in Visual Studio Code.
7. Run `npm install` once.
8. Run `npm run dev` to open the local website.

### Safe daily collaboration workflow

Before starting work:

1. In GitHub Desktop, select **Fetch origin**.
2. Select **Pull origin** to get the newest changes.
3. Select **Current branch > New branch**.
4. Name the branch after the task, such as `improve-chat-panel`.

After making and testing changes:

1. Review the changed files in GitHub Desktop.
2. Commit only related changes with a clear message.
3. Select **Push origin**.
4. Select **Create Pull Request**.
5. Explain what changed and how it was tested.
6. Ask another group member to review it.
7. Merge only after review and a successful test.
8. Everyone should pull the updated `main` branch before beginning the next task.

Avoid working directly on `main`. Do not commit `dist/` unless the team specifically needs built files. The source files in `src/` are the files developers normally edit.

## Quick troubleshooting

- **`npm` is not recognized:** close and reopen Visual Studio Code after installing Node.js.
- **The page does not open:** confirm the terminal is still running and use the exact URL shown there.
- **A package is missing:** run `npm install` in the folder containing `package.json`.
- **Port 5173 is busy:** stop the other development server or use the new port shown in the terminal.
- **GitHub Desktop shows unwanted files:** check `.gitignore` and never commit `node_modules`, `.env`, or secrets.
- **A merge conflict appears:** do not delete files randomly; ask the teammate who owns the conflicting code, resolve the marked sections, test the app, then commit the resolution.
