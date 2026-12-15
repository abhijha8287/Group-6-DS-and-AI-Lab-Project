// Relay mode `evaluated_v3_3`: the evaluated single GPT Realtime agent (frozen v3.3 prompt, CRM sandbox tools)
// for the three demo businesses. The browser only chooses a business and a simulated phone-system result;
// the worker renders the prompt and re-validates the caller against the business's seed contacts.

export const EVALUATED_MODE = 'evaluated_v3_3';
export type EvaluatedMode = typeof EVALUATED_MODE;
export const EVALUATED_BUSINESSES = ['solar', 'dental', 'furniture'] as const;
export type DemoBusiness = typeof EVALUATED_BUSINESSES[number];
export const EVALUATED_NAMES: Record<DemoBusiness, string> = { solar: 'SunGrid Rooftop Solar', dental: 'BrightSmile Dental Studio', furniture: 'UrbanNest Furniture' };

export const EVALUATED_ENGINE = {
  label: 'Evaluated agent · v3.3', short: 'Evaluated v3.3',
  description: 'The single GPT Realtime agent measured in the project evaluation: frozen v3.3 prompt, demo CRM tools and safety checks.',
  path: ['Audio in', 'GPT Realtime + CRM tools', 'Audio out'],
} as const;

// Seed contacts of each business's demo CRM (copied from the CRM seeds the evaluation uses; a test keeps them in step).
const names = (list: string) => list.split(',').map((name, i) => ({ id: `C${String(i + 1).padStart(2, '0')}`, name: `${name} Demo` }));
export const EVALUATED_CALLERS: Record<DemoBusiness, { id: string; name: string }[]> = {
  solar: names('Anika,Kiran,Kiran,Leela,Manav,Naina,Pranav,Rhea,Samar,Tejal,Varun,Yamini'),
  dental: names('Anvi,Kiran,Kiran,Leena,Samir,Reva,Nayan,Pia,Yash,Bela,Tarun,Mahi'),
  furniture: names('Asha,Ravi,Ravi,Meera,Kabir,Nila,Dev,Ira,Zoya,Arun,Tara,Omar'),
};

export function isDemoBusiness(id: unknown): id is DemoBusiness {
  return typeof id === 'string' && (EVALUATED_BUSINESSES as readonly string[]).includes(id);
}

export function evaluatedEnabled(env: Record<string, string | undefined>): boolean {
  return env.RELAY_EVALUATED_ENABLED === 'true';
}

export function callerLabel(business: DemoBusiness, caller: string | null): string {
  if (caller === null) return 'Unconfirmed caller';
  const contact = EVALUATED_CALLERS[business].find(item => item.id === caller);
  return contact ? `Confirmed: ${contact.name} (${contact.id})` : CONTACT_ID.test(caller) ? `Confirmed: custom caller (${caller})` : 'Unknown caller';
}

export const CONTACT_ID = /^C[0-9]{2}$/;

/** A caller the static seed list doesn't know, but that may be a profile in the business's persistent demo CRM
 * (created on the demo page, or a lead an earlier call saved). The session route asks the CRM before allowing it. */
export function needsCrmLookup(business: unknown, caller: unknown): caller is string {
  return isDemoBusiness(business) && typeof caller === 'string' && CONTACT_ID.test(caller)
    && !EVALUATED_CALLERS[business].some(item => item.id === caller);
}

/** customCallers: contact IDs the server has just confirmed exist in this business's demo CRM. */
export function evaluatedMetadata(business: unknown, caller: unknown, customCallers: readonly string[] = []) {
  if (!isDemoBusiness(business)) throw new Error('The evaluated agent is available for the solar, dental and furniture demos only.');
  if (caller !== null && (typeof caller !== 'string' || !(EVALUATED_CALLERS[business].some(item => item.id === caller)
    || (CONTACT_ID.test(caller) && customCallers.includes(caller)))))
    throw new Error('Choose a caller from this business’s demo contacts, or an unconfirmed caller.');
  return { version: 2, mode: EVALUATED_MODE, business, callerContactId: caller as string | null, maxDurationSeconds: 180 };
}

export const SAVED_KINDS = {
  lead: 'New enquiry', update: 'Record updated', callback: 'Callback requested', appointment: 'Appointment requested',
  handoff: 'Handoff to staff', opt_out: 'Opt-out recorded',
  // Resumable mode only (kept in the case store after the call):
  case: 'Case opened', case_detail: 'Detail confirmed', callback_moved: 'Callback moved', callback_cancelled: 'Callback cancelled',
} as const;
export type SavedRecord = { kind: keyof typeof SAVED_KINDS; id: string; contactId: string; detail: string };

// The worker publishes {"version":1,"records":[...]} as the agent's `relay.saved` attribute. Anything else is ignored.
export function parseSavedRecords(raw: string | undefined): SavedRecord[] | null {
  if (!raw || raw.length > 16 * 1024) return null;
  let value: unknown;
  try { value = JSON.parse(raw); } catch { return null; }
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const { version, records } = value as Record<string, unknown>;
  if (version !== 1 || !Array.isArray(records) || records.length > 20) return null;
  const out: SavedRecord[] = [];
  for (const item of records) {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return null;
    const record = item as Record<string, unknown>;
    if (!Object.hasOwn(SAVED_KINDS, record.kind as string)) return null;
    for (const key of ['id', 'contactId', 'detail'] as const)
      if (typeof record[key] !== 'string' || (record[key] as string).length > 200) return null;
    out.push({ kind: record.kind as SavedRecord['kind'], id: record.id as string, contactId: record.contactId as string, detail: record.detail as string });
  }
  return out;
}
