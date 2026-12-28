/**
 * apply-paths.mjs - read data/paths.json and apply custom locations before launch.
 *
 * Usage: node apply-paths.mjs [portableRoot]
 *
 * data/paths.json (optional):
 *   {
 *     "workspace": "H:\\work",   // default workspace directory shown in the Web UI
 *     "sessions":  "H:\\sess"    // where session files live (linked to data/.dsh/sessions)
 *   }
 *
 * Both keys are optional. Empty / missing -> keep the portable default
 * (workspace records untouched, sessions stay in data/.dsh/sessions).
 *
 * Why this exists: DSH itself has no config for a workspace or session
 * directory. The workspace registry stores absolute paths in
 * $DSH_HOME/storages/workspace.json, and sessions always live under
 * $DSH_HOME/sessions. This script bridges that gap at the portable launcher
 * level so moving to another PC only needs editing data/paths.json.
 */
import fs from 'node:fs'
import path from 'node:path'
import { randomUUID } from 'node:crypto'
import { fileURLToPath } from 'node:url'

function log(msg) {
  console.log('[paths] ' + msg)
}

function expandHome(p) {
  if (!p) return p
  if (p === '~') return process.env.USERPROFILE || process.env.HOME || p
  if (p.startsWith('~/') || p.startsWith('~\\')) {
    const home = process.env.USERPROFILE || process.env.HOME || ''
    return path.join(home, p.slice(2))
  }
  return p
}

const portableRoot = path.resolve(
  process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), '..'),
)
const dataDir = path.join(portableRoot, 'data')
const dshHome = process.env.DSH_HOME || path.join(dataDir, '.dsh')
const cfgPath = path.join(dataDir, 'paths.json')

if (!fs.existsSync(cfgPath)) {
  log('no data/paths.json - using portable defaults')
  process.exit(0)
}

let cfg
try {
  cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
} catch (e) {
  console.error('[paths] WARN: data/paths.json is not valid JSON, ignored: ' + e.message)
  process.exit(0)
}

// ---------------------------------------------------------------------------
// 1) workspace: register the directory as a Workspace project in the registry
// ---------------------------------------------------------------------------
function applyWorkspace(raw) {
  const target = expandHome(String(raw || '').trim())
  if (!target) return
  let abs = path.resolve(target)
  if (!fs.existsSync(abs)) {
    fs.mkdirSync(abs, { recursive: true })
    log('workspace dir created: ' + abs)
  }
  if (!fs.statSync(abs).isDirectory()) {
    console.error('[paths] WARN: workspace is not a directory: ' + abs)
    return
  }
  // The registry stores fs.realpath output; use the same canonical form.
  abs = fs.realpathSync(abs)

  const storeDir = path.join(dshHome, 'storages')
  const storePath = path.join(storeDir, 'workspace.json')
  fs.mkdirSync(storeDir, { recursive: true })

  let store = null
  if (fs.existsSync(storePath)) {
    try {
      store = JSON.parse(fs.readFileSync(storePath, 'utf8'))
    } catch (e) {
      console.error('[paths] WARN: workspace.json unreadable, skipped: ' + e.message)
      return
    }
  }
  if (!store) {
    store = {
      unit: { name: 'workspace', version: 3 },
      global: { initialized: true, workspaceIds: [], archivedSessionIds: [], pinnedSessionIds: [] },
      tables: { workspaces: {}, environments: {} },
    }
  }
  const version = (store.unit && store.unit.version) || 3
  store.tables = store.tables || {}
  store.tables.workspaces = store.tables.workspaces || {}
  store.tables.environments = store.tables.environments || {}
  store.global = store.global || {}
  store.global.workspaceIds = store.global.workspaceIds || []
  store.global.archivedSessionIds = store.global.archivedSessionIds || []

  // already registered?
  for (const [id, env] of Object.entries(store.tables.environments)) {
    const res = (env && env.resources) || []
    if (res[0] && res[0].path === abs) {
      log('workspace already registered: ' + abs)
      return
    }
  }
  if (version < 3) {
    for (const w of Object.values(store.tables.workspaces)) {
      if (w && w.path === abs) {
        log('workspace already registered (v2): ' + abs)
        return
      }
    }
  }

  const now = new Date().toISOString()
  const title = path.basename(abs) || abs
  const id = randomUUID()
  if (version >= 3) {
    const envId = randomUUID()
    store.tables.workspaces[id] = {
      title,
      defaultEnvironmentId: envId,
      sessionIds: [],
      createdAt: now,
      updatedAt: now,
    }
    store.tables.environments[envId] = {
      resources: [{ kind: 'dir', path: abs }],
      createdAt: now,
      updatedAt: now,
    }
  } else {
    store.tables.workspaces[id] = { path: abs, title, sessionIds: [], createdAt: now, updatedAt: now }
  }
  // newest first, matching the registry's display order
  store.global.workspaceIds = [id, ...store.global.workspaceIds.filter((x) => x !== id)]

  fs.writeFileSync(storePath, JSON.stringify(store, null, 2) + '\n')
  log('workspace registered: ' + abs)
}

// ---------------------------------------------------------------------------
// 2) sessions: link data/.dsh/sessions to the configured directory
// ---------------------------------------------------------------------------
function applySessions(raw) {
  const target = expandHome(String(raw || '').trim())
  if (!target) return
  const abs = path.resolve(target)
  fs.mkdirSync(abs, { recursive: true })

  const linkPath = path.join(dshHome, 'sessions')
  fs.mkdirSync(dshHome, { recursive: true })

  let st = null
  try { st = fs.lstatSync(linkPath) } catch { /* not there yet */ }

  if (st) {
    if (st.isSymbolicLink()) {
      let cur = ''
      try { cur = fs.realpathSync(linkPath) } catch { cur = '' }
      if (cur && path.resolve(cur).toLowerCase() === fs.realpathSync(abs).toLowerCase()) {
        log('sessions already linked: ' + abs)
        return
      }
      // points somewhere else -> re-point
      fs.unlinkSync(linkPath)
    } else if (st.isDirectory()) {
      const entries = fs.readdirSync(linkPath)
      if (entries.length === 0) {
        fs.rmdirSync(linkPath)
      } else {
        // merge existing sessions into the new location, then replace with a link
        for (const name of entries) {
          const from = path.join(linkPath, name)
          const to = path.join(abs, name)
          if (!fs.existsSync(to)) {
            fs.cpSync(from, to, { recursive: true })
          }
        }
        fs.rmSync(linkPath, { recursive: true, force: true })
        log('moved existing sessions into: ' + abs)
      }
    } else {
      fs.unlinkSync(linkPath)
    }
  }

  const type = process.platform === 'win32' ? 'junction' : 'dir'
  fs.symlinkSync(abs, linkPath, type)
  log('sessions linked: ' + linkPath + ' -> ' + abs)
}

try {
  if (cfg.workspace) applyWorkspace(cfg.workspace)
  if (cfg.sessions) applySessions(cfg.sessions)
  if (!cfg.workspace && !cfg.sessions) log('paths.json has no workspace/sessions set - nothing to do')
} catch (e) {
  console.error('[paths] WARN: failed to apply data/paths.json: ' + (e && e.message ? e.message : e))
}
process.exit(0)
