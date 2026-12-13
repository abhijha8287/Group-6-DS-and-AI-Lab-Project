// Server-only: the call-flow files the worker saves when RELAY_SAVE_SESSIONS=true (one <room>.json per call).
// Reads RELAY_SESSIONS_DIR, or the worker's default recordings/relay-sessions/ at the repository root.

import { readdir, readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import { flowSummary, parseFlowDocument, ROOM_ID, type FlowDocument } from './call-flow.ts';

const MAX_FILE = 8 * 1024 * 1024;
const MAX_LISTED = 200;

export function sessionsDir(env: Record<string, string | undefined>, cwd: string): string {
  const value = env.RELAY_SESSIONS_DIR?.trim();
  return value ? path.resolve(cwd, value) : path.resolve(cwd, '../../recordings/relay-sessions');
}

export function savingEnabled(env: Record<string, string | undefined>): boolean {
  return env.RELAY_SAVE_SESSIONS === 'true';
}

export async function readSession(dir: string, id: string): Promise<FlowDocument | null> {
  if (!ROOM_ID.test(id)) return null;
  const file = path.join(dir, `${id}.json`);
  try {
    if ((await stat(file)).size > MAX_FILE) return null;
    const doc = parseFlowDocument(JSON.parse(await readFile(file, 'utf8')));
    return doc && doc.id === id ? doc : null;
  } catch { return null; }
}

export type SessionSummary = {
  id: string; mode?: string; business: string; caller: string | null; model: string; startedAt: string; durationMs: number;
} & ReturnType<typeof flowSummary>;

/** Saved sessions, newest first. A missing folder is an empty list. */
export async function listSessions(dir: string): Promise<SessionSummary[]> {
  let names: string[];
  try { names = await readdir(dir); } catch { return []; }
  const ids = names.filter(name => name.endsWith('.json')).map(name => name.slice(0, -5)).filter(id => ROOM_ID.test(id));
  const docs = await Promise.all(ids.map(id => readSession(dir, id)));
  return docs.filter((doc): doc is FlowDocument => doc !== null)
    .map(doc => ({ id: doc.id, mode: doc.mode, business: doc.business ?? '', caller: doc.caller ?? null, model: doc.model ?? '',
      startedAt: doc.startedAt, durationMs: doc.durationMs, ...flowSummary(doc.events) }))
    .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
    .slice(0, MAX_LISTED);
}
