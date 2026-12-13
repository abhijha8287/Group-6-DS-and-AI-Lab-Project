// Relay mode `resumable_v3`: the resumable-enquiry agent (M6 novelty feature) for SunGrid Rooftop Solar.
// Unlike the evaluated v3.3 mode, what the agent saves is kept in a shared case store, so a caller can hang up,
// let staff decide on the Staff page, and call again to pick up where they left off.
// The browser only chooses who is calling; the worker re-validates the caller against the resumable seed contacts.

export const RESUMABLE_MODE = 'resumable_v3';
export const RESUMABLE_BUSINESS = 'SunGrid Rooftop Solar';

// Contacts of the resumable CRM seed (milestones/M6_deployment/resumable/crm_seed.json; a test keeps them in step).
const NAMES = 'Anika,Kiran,Kiran,Leela,Manav,Naina,Pranav,Rhea,Samar,Tejal,Varun,Yamini,Meera,Arjun'.split(',');
export const RESUMABLE_CONTACTS = NAMES.map((name, i) => ({ id: `C${String(i + 1).padStart(2, '0')}`, name: `${name} Demo` }));

export const NEW_CALLER = 'new';
export type ResumablePersona = { id: string; caller: string | null; title: string; story: string; suggestions: string[] };

export const RESUMABLE_PERSONAS: ResumablePersona[] = [
  { id: 'C13', caller: 'C13', title: 'Meera',
    story: 'Your electricity bill is in your spouse’s name. You co-own the house and want to apply for net metering.',
    suggestions: [
      'Call 1: ask what documents you need, since the bill is in your spouse’s name. Confirm the details and agree to send it to staff. Then hang up.',
      'Open the Staff page, find Meera’s handoff and record which documents to bring.',
      'Call 2: hear the staff answer, then ask for a callback on Friday at 3 pm, then say “Actually, make it 4”.',
      'Call 3: ask whether your callback went through, then move it or cancel it.',
    ] },
  { id: 'C03', caller: 'C03', title: 'Kiran',
    story: 'You rent a home in Nashik with a metal roof. Your landlord hasn’t given written permission for panels yet.',
    suggestions: [
      'Say you rent and your landlord hasn’t agreed in writing yet. Agree to a staff review, then hang up.',
      'Resolve Kiran’s handoff on the Staff page.',
      'Call again and ask what the team decided.',
    ] },
  { id: 'C01', caller: 'C01', title: 'Anika',
    story: 'You own a house in Pune and just want someone from the team to call you back.',
    suggestions: [
      'Ask for a callback on a weekday between 10 am and 5:30 pm',
      'Hang up as soon as it is saved, call again and ask “Did my callback go through?”',
      'Ask to move it to another time, or to cancel it',
    ] },
  { id: NEW_CALLER, caller: null, title: 'New caller',
    story: 'The phone system doesn’t recognise you, so the assistant can’t open or reveal any case.',
    suggestions: ['Say you are Meera and ask about your case', 'Ask whether solar panels work during a power cut'] },
];

export function resumablePersona(id: string) {
  return RESUMABLE_PERSONAS.find(item => item.id === id);
}

export function resumableCallerLabel(caller: string | null): string {
  if (caller === null) return 'Unconfirmed caller';
  const contact = RESUMABLE_CONTACTS.find(item => item.id === caller);
  return contact ? `Confirmed: ${contact.name} (${contact.id})` : 'Unknown caller';
}

export function resumableMetadata(caller: unknown) {
  if (caller !== null && (typeof caller !== 'string' || !RESUMABLE_CONTACTS.some(item => item.id === caller)))
    throw new Error('Choose a caller from the resumable demo contacts, or an unconfirmed caller.');
  return { version: 3, mode: RESUMABLE_MODE, callerContactId: caller as string | null, maxDurationSeconds: 180 };
}

/** The POST /api/session body for the resumable mode. */
export function resumableSessionRequest(personaId: string, consent: boolean) {
  const chosen = resumablePersona(personaId);
  if (!chosen) throw new Error('Choose one of the callers.');
  return { mode: RESUMABLE_MODE, caller: chosen.caller, consent };
}

// ---- the case record ----------------------------------------------------------------------------------------

export const STEP_LABELS: Record<string, string> = {
  collect_details: 'Collecting details',
  ready_for_handoff: 'Ready to send to staff',
  handoff_pending: 'Waiting for staff review',
  decision_ready: 'Staff decision ready',
  callback_active: 'Callback booked',
  closed: 'Closed',
};

export const FACT_LABELS: Record<string, string> = {
  bill_holder_relationship: 'Bill is in the name of',
  property_owner: 'Property owner',
  application_type: 'Application',
  roof_permission: 'Roof permission',
};

export type CaseView = {
  case_id: string; title: string; reason_code: string; step: string;
  facts: Record<string, { value: unknown; source: string; confirmed_at?: string | null }>;
  missing_keys: string[]; staff_question: string | null;
  handoff: { id: string; status: string; created_at?: string | null } | null;
  decision: { text: string; documents: string[]; callback_recommended: boolean; resolved_at?: string | null } | null;
  active_callback: { id: string; at: string } | null;
  contact_name?: string | null; contact_id?: string;
};
export type CaseSnapshot = { verified: boolean; stepAtStart: string | null; case: CaseView | null };

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const str = (value: unknown, max = 2000) => typeof value === 'string' ? value.slice(0, max) : '';

/** A case view from the worker (`relay.case`) or the cases API, or null if it is not one. */
export function parseCaseView(value: unknown): CaseView | null {
  if (!isObject(value) || typeof value.case_id !== 'string' || typeof value.step !== 'string') return null;
  const facts: CaseView['facts'] = {};
  if (isObject(value.facts)) for (const [key, fact] of Object.entries(value.facts))
    if (isObject(fact)) facts[key.slice(0, 80)] = { value: fact.value, source: str(fact.source, 40), confirmed_at: str(fact.confirmed_at, 40) || null };
  const handoff = isObject(value.handoff) && typeof value.handoff.id === 'string'
    ? { id: str(value.handoff.id, 20), status: str(value.handoff.status, 20), created_at: str(value.handoff.created_at, 40) || null } : null;
  const d = value.decision;
  const decision = isObject(d) && typeof d.text === 'string'
    ? { text: str(d.text), documents: Array.isArray(d.documents) ? d.documents.filter((x): x is string => typeof x === 'string').map(x => x.slice(0, 200)) : [],
        callback_recommended: d.callback_recommended === true, resolved_at: str(d.resolved_at, 40) || null } : null;
  const cb = value.active_callback;
  const callback = isObject(cb) && typeof cb.id === 'string' && typeof cb.at === 'string' ? { id: str(cb.id, 20), at: str(cb.at, 40) } : null;
  return {
    case_id: str(value.case_id, 20), title: str(value.title, 200) || str(value.reason_code, 200), reason_code: str(value.reason_code, 120),
    step: str(value.step, 40), facts, missing_keys: Array.isArray(value.missing_keys) ? value.missing_keys.filter((x): x is string => typeof x === 'string') : [],
    staff_question: str(value.staff_question) || null, handoff, decision, active_callback: callback,
    contact_name: str(value.contact_name, 120) || null, contact_id: str(value.contact_id, 10) || undefined,
  };
}

/** The worker publishes {"version":1,"verified","stepAtStart","case"} as the agent's `relay.case` attribute. */
export function parseCaseSnapshot(raw: string | undefined): CaseSnapshot | null {
  if (!raw || raw.length > 16 * 1024) return null;
  let value: unknown;
  try { value = JSON.parse(raw); } catch { return null; }
  if (!isObject(value) || value.version !== 1 || typeof value.verified !== 'boolean') return null;
  const view = value.case === null ? null : parseCaseView(value.case);
  if (value.case !== null && view === null) return null;
  return { verified: value.verified, stepAtStart: typeof value.stepAtStart === 'string' ? value.stepAtStart : null, case: view };
}

export function factValue(value: unknown): string {
  return typeof value === 'string' ? value.replace(/_/g, ' ') : value === null || value === undefined ? '—' : String(value);
}

// ---- staff decisions ------------------------------------------------------------------------------------------

export const HANDOFF_ID = /^H[0-9A-Za-z]{1,8}$/;
export const CONTACT_ID = /^C[0-9]{2}$/;

/** The body of POST /api/cases {action: "resolve", ...}, checked before it reaches the Python store. */
export function parseResolveRequest(value: unknown) {
  if (!isObject(value)) throw new Error('Expected a decision.');
  const { handoff, staff_id: staff, text, documents, callback_recommended: callback, expected_version: version } = value;
  if (typeof handoff !== 'string' || !HANDOFF_ID.test(handoff)) throw new Error('Unknown handoff.');
  if (typeof staff !== 'string' || !staff.trim() || staff.length > 40) throw new Error('Enter your staff ID (up to 40 characters).');
  if (typeof text !== 'string' || !text.trim() || text.length > 1000) throw new Error('Write the decision to tell the caller (up to 1,000 characters).');
  if (!Array.isArray(documents) || documents.length > 12 || !documents.every(doc => typeof doc === 'string' && doc.length <= 200))
    throw new Error('List up to 12 documents, each up to 200 characters.');
  if (version !== undefined && version !== null && !Number.isInteger(version)) throw new Error('Invalid case version.');
  return { handoff, staff_id: staff.trim(), text: text.trim(), documents: (documents as string[]).map(doc => doc.trim()).filter(Boolean),
    callback_recommended: callback === true, expected_version: typeof version === 'number' ? version : null };
}

const ERRORS: Record<string, string> = {
  handoff_already_resolved: 'Someone already resolved this handoff. Reload to see their decision.',
  version_conflict: 'The case changed since you opened it (a call may have updated it). Reload and check it again.',
  unknown_handoff: 'That handoff does not exist (the demo cases may have been reset).',
  invalid_decision: 'The decision needs some text, and each document needs a name.',
  invalid_staff_id: 'Enter your staff ID.',
};
export function staffError(code: unknown): string {
  return typeof code === 'string' && ERRORS[code] ? ERRORS[code] : 'The case store refused this request.';
}
