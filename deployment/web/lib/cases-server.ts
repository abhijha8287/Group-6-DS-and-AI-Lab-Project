// Server-only: run deployment/relay_cases.py, the JSON command line over the shared case store of the resumable
// demo (the same SQLite file the worker writes). The Python store stays the only code that reads or writes cases,
// so the staff page follows exactly the rules the offline scenarios check (one resolve per handoff, version check).
//
// Python: RELAY_PYTHON, else the repository's .venv-voice if it exists, else python3. Case file: RELAY_CASES_DB
// (relative to the repository root), else data/cases/solar.sqlite.

import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';

const TIMEOUT_MS = 15000;
const MAX_OUTPUT = 4 * 1024 * 1024;

export function repoRoot(cwd: string): string {
  return path.resolve(cwd, '../..');
}

export function pythonFor(env: Record<string, string | undefined>, root: string): string {
  const chosen = env.RELAY_PYTHON?.trim();
  if (chosen) return chosen;
  const venv = path.join(root, '.venv-voice/bin/python');
  return existsSync(venv) ? venv : 'python3';
}

export type CasesResult = { ok: true; data: Record<string, unknown> } | { ok: false; error: string; status: number };

/** Run one relay_cases.py command (fixed argument list, no shell). Body, if any, goes to stdin as JSON. */
export function runCases(args: string[], body?: unknown, env = process.env, cwd = process.cwd()): Promise<CasesResult> {
  return runScript('deployment/relay_cases.py', args, body, env, cwd);
}

/** Run one relay_crm.py command: the evaluated mode's persistent demo CRM (RELAY_CRM_DIR, else data/crm/). */
export function runCrm(args: string[], body?: unknown, env = process.env, cwd = process.cwd()): Promise<CasesResult> {
  return runScript('deployment/relay_crm.py', args, body, env, cwd);
}

function runScript(relative: string, args: string[], body: unknown, env: NodeJS.ProcessEnv, cwd: string): Promise<CasesResult> {
  const root = repoRoot(cwd);
  const script = path.join(root, relative);
  const childEnv = { PATH: env.PATH ?? '', PYTHONIOENCODING: 'utf-8' } as unknown as NodeJS.ProcessEnv;
  for (const key of ['RELAY_CASES_DB', 'RELAY_CRM_DIR']) if (env[key]?.trim()) childEnv[key] = env[key]!.trim();
  return new Promise(resolve => {
    const child = execFile(pythonFor(env, root), [script, ...args], { cwd: root, env: childEnv, timeout: TIMEOUT_MS, maxBuffer: MAX_OUTPUT },
      (error: Error | null, stdout: string | Buffer) => {
        let data: unknown;
        try { data = JSON.parse(String(stdout)); } catch { data = null; }
        if (data && typeof data === 'object' && !Array.isArray(data)) {
          const record = data as Record<string, unknown>;
          if (typeof record.error === 'string') return resolve({ ok: false, error: record.error, status: ['unknown_handoff', 'unknown_business', 'unknown_record'].includes(record.error) ? 404 : 409 });
          if (!error) return resolve({ ok: true, data: record });
        }
        resolve({ ok: false, error: 'case_store_unavailable', status: 503 });
      });
    child.stdin?.end(body === undefined ? '' : JSON.stringify(body));
  });
}
