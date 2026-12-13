import { spawn, spawnSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

const webRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = resolve(webRoot, '..')
const apiPort = Number(process.env.CODETURN_E2E_API_PORT ?? 8001)
const webPort = Number(process.env.CODETURN_E2E_WEB_PORT ?? 5173)
const isWindows = process.platform === 'win32'
const e2eRoot =
  process.env.CODETURN_E2E_ROOT ??
  (isWindows ? 'E:/Projects' : '/tmp/codeturn-e2e')
const pythonExecutable = isWindows
  ? join(repoRoot, '.venv', 'Scripts', 'python.exe')
  : join(repoRoot, '.venv', 'bin', 'python')
const databaseUrl =
  process.env.CODETURN_E2E_DATABASE_URL ??
  'postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_e2e'
const children = []
let cleaningUp = false

mkdirSync(e2eRoot, { recursive: true })
const sharedEnvironment = {
  ...process.env,
  CODETURN_E2E_API_PORT: String(apiPort),
  CODETURN_E2E_ROOT: e2eRoot,
  CODETURN_E2E_DATABASE_URL: databaseUrl,
}

function launch(command, args, options) {
  const child = spawn(command, args, {
    ...options,
    env: { ...sharedEnvironment, ...options.env },
    stdio: 'inherit',
    windowsHide: true,
  })
  children.push(child)
  return child
}

function launchPnpm(args, options) {
  const npmExecPath = process.env.npm_execpath
  if (npmExecPath) {
    return launch(process.execPath, [npmExecPath, ...args], options)
  }
  return launch('pnpm', args, { ...options, shell: isWindows })
}

function terminateChildren() {
  if (cleaningUp) return
  cleaningUp = true
  for (const child of children.reverse()) {
    if (child.exitCode !== null || child.pid === undefined) continue
    if (isWindows) {
      spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], {
        stdio: 'ignore',
        windowsHide: true,
      })
    } else {
      child.kill('SIGTERM')
    }
  }
}

async function waitFor(url, label) {
  const deadline = Date.now() + 120_000
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url)
      if (response.ok) return
    } catch {
      // Service is still starting.
    }
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 300))
  }
  throw new Error(`${label} did not become ready`)
}

process.once('SIGINT', () => {
  terminateChildren()
  process.exit(130)
})
process.once('SIGTERM', () => {
  terminateChildren()
  process.exit(143)
})

try {
  launch(pythonExecutable, ['scripts/start_e2e_backend.py', '--port', String(apiPort)], {
    cwd: repoRoot,
    env: {
      CODETURN_ALLOWED_WORKSPACE_ROOT: e2eRoot,
      CODETURN_WORKSPACE_ROOT: join(
        e2eRoot,
        'codeturn-artifacts',
        'e2e',
        'workspaces',
      ),
      CODETURN_ARTIFACT_ROOT: join(
        e2eRoot,
        'codeturn-artifacts',
        'e2e',
        'artifacts',
      ),
      CODETURN_MODEL_PROVIDER: 'mock',
    },
  })
  launchPnpm(
    ['dev', '--host', '127.0.0.1', '--port', String(webPort), '--strictPort'],
    {
      cwd: webRoot,
      env: {
        CODETURN_PORT: String(webPort),
        VITE_API_TARGET: `http://127.0.0.1:${apiPort}`,
      },
    },
  )
  await Promise.all([
    waitFor(`http://127.0.0.1:${apiPort}/api/v1/sessions`, 'backend'),
    waitFor(`http://127.0.0.1:${webPort}`, 'web'),
  ])
  const received = process.argv.slice(2)
  const argumentsForPlaywright = received.some((argument) =>
    argument.startsWith('--workers'),
  )
    ? received
    : [...received, '--workers=1']
  const playwright = launchPnpm(
    ['exec', 'playwright', 'test', ...argumentsForPlaywright],
    { cwd: webRoot },
  )
  const exitCode = await new Promise((resolveExit) => {
    playwright.once('exit', (code, signal) => {
      resolveExit(code ?? (signal ? 1 : 0))
    })
  })
  process.exitCode = exitCode
} finally {
  terminateChildren()
}
