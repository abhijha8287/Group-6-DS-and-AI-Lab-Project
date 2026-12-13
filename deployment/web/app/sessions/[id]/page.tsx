import type { Metadata } from 'next';
import { connection } from 'next/server';
import { readSession, sessionsDir } from '../../../lib/session-store';
import { BrowserSession, SessionsShell, SessionView } from '../../../components/session-view';

export const metadata: Metadata = { title: 'Relay: Call flow' };

export default async function Session(props: PageProps<'/sessions/[id]'>) {
  await connection();
  const { id } = await props.params;
  const doc = await readSession(sessionsDir(process.env, process.cwd()), id);
  return <SessionsShell>{doc ? <SessionView doc={doc} source="server" /> : <BrowserSession id={id} />}</SessionsShell>;
}
