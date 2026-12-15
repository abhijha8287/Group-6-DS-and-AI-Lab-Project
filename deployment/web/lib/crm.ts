// Relay's persistent demo CRM (Relay harness relay_h2) for the evaluated v3.3 mode: what /api/crm returns, the
// before/after diff the demo page shows around a call, and the custom-caller form's checks. The Python store
// (deployment/relay_crm.py) is the only code that reads or writes the CRM files.

import type { DemoBusiness } from './evaluated-mode.ts';

export type CrmRecord = Record<string, unknown> & { id: string };
export const CRM_COLLECTIONS = ['contacts', 'appointments', 'callbacks', 'handoffs'] as const;
export type CrmCollection = typeof CRM_COLLECTIONS[number];
// Registration fields of a business (from the server): a list of choices, free text, a PIN code or a number range.
export type ProfileRule = string[] | 'text' | 'pincode' | [number, number];
export type CallMemory = { id: string; contactId: string | null; startedAt: string | null; durationMs: number | null;
  endReason: string | null; callerSaid: string[]; agentSaid: string[]; saved: { kind: string; detail: string }[] };
export type CrmState = {
  business: DemoBusiness; name: string; persisted: boolean; updatedAt: string | null; seedContactIds: string[];
  profileFields: Record<string, ProfileRule>; calls: CallMemory[];
} & Record<CrmCollection, CrmRecord[]>;

const strings = (value: unknown) => Array.isArray(value) ? value.filter((x): x is string => typeof x === 'string') : [];

export const COLLECTION_LABELS: Record<CrmCollection, string> = {
  contacts: 'Customer profiles', appointments: 'Appointments', callbacks: 'Callback requests', handoffs: 'Handoffs to staff (enquiries)',
};
export const CUSTOM_EMAIL = /^[^@\s]+@example\.invalid$/;

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);

/** The state from GET /api/crm?business=…, or null if it is not one. */
export function parseCrmState(value: unknown): CrmState | null {
  if (!isObject(value) || typeof value.business !== 'string' || typeof value.name !== 'string') return null;
  const out: Record<string, unknown> = {
    business: value.business, name: value.name, persisted: value.persisted === true,
    updatedAt: typeof value.updatedAt === 'string' ? value.updatedAt : null,
    seedContactIds: strings(value.seedContactIds),
    profileFields: isObject(value.profileFields) ? Object.fromEntries(Object.entries(value.profileFields).filter(([, rule]) =>
      rule === 'text' || rule === 'pincode' || (Array.isArray(rule) && rule.every(x => typeof x === 'string' || typeof x === 'number')))) : {},
    calls: (Array.isArray(value.calls) ? value.calls : []).filter(isObject).map(call => ({
      id: String(call.id ?? ''), contactId: typeof call.contactId === 'string' ? call.contactId : null,
      startedAt: typeof call.startedAt === 'string' ? call.startedAt : null,
      durationMs: typeof call.durationMs === 'number' ? call.durationMs : null,
      endReason: typeof call.endReason === 'string' ? call.endReason : null,
      callerSaid: strings(call.callerSaid), agentSaid: strings(call.agentSaid),
      saved: (Array.isArray(call.saved) ? call.saved : []).filter(isObject).map(r => ({ kind: String(r.kind ?? ''), detail: String(r.detail ?? '') })),
    })),
  };
  for (const name of CRM_COLLECTIONS) {
    const list = value[name] ?? [];
    if (!Array.isArray(list) || !list.every(item => isObject(item) && typeof item.id === 'string')) return null;
    out[name] = list;
  }
  return out as CrmState;
}

/** Contacts that are not in the seed: profiles created on the demo page, and leads an earlier call saved. */
export function customContacts(state: CrmState | null): CrmRecord[] {
  if (!state) return [];
  const seed = new Set(state.seedContactIds);
  return state.contacts.filter(contact => !seed.has(contact.id));
}

export type CrmChange = { collection: CrmCollection; id: string; change: 'added' | 'changed'; fields: string[]; record: CrmRecord };

/** Records added or changed between two CRM snapshots (before and after a call). */
export function crmDiff(before: CrmState | null, after: CrmState | null): CrmChange[] {
  if (!before || !after) return [];
  const changes: CrmChange[] = [];
  for (const collection of CRM_COLLECTIONS) {
    const old = new Map(before[collection].map(record => [record.id, record]));
    for (const record of after[collection]) {
      const previous = old.get(record.id);
      if (!previous) { changes.push({ collection, id: record.id, change: 'added', fields: [], record }); continue; }
      const fields = [...new Set([...Object.keys(previous), ...Object.keys(record)])]
        .filter(key => JSON.stringify(previous[key]) !== JSON.stringify(record[key]));
      if (fields.length) changes.push({ collection, id: record.id, change: 'changed', fields, record });
    }
  }
  return changes;
}

/** A cell value in everyday text. */
export function cell(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (Array.isArray(value)) return value.map(cell).join('; ');
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value).replace(/_/g, ' ');
}

/** The columns shown for each collection (anything else is in the row's details). */
export const COLUMNS: Record<CrmCollection, string[]> = {
  contacts: ['id', 'name', 'email', 'status', 'opted_out'],
  appointments: ['id', 'contact_id', 'at', 'visit_mode', 'status'],
  callbacks: ['id', 'contact_id', 'at', 'status'],
  handoffs: ['id', 'contact_id', 'reason_code', 'status'],
};

/** The body of POST /api/crm {action: "create_contact", …}, checked before it reaches the Python store. */
export function parseCreateContact(value: unknown) {
  if (!isObject(value)) throw new Error('Expected a caller.');
  const { business, name, email, profile } = value;
  if (business !== 'solar' && business !== 'dental' && business !== 'furniture') throw new Error('Pick a business first.');
  if (typeof name !== 'string' || !name.trim() || name.trim().length > 80) throw new Error('Enter a name (up to 80 characters).');
  if (typeof email !== 'string' || !CUSTOM_EMAIL.test(email.trim().toLowerCase()) || email.length > 120)
    throw new Error('Use a made-up email ending in @example.invalid.');
  const fields: Record<string, string | number> = {};
  if (profile !== undefined && profile !== null) {
    if (!isObject(profile) || Object.keys(profile).length > 8) throw new Error('Invalid profile details.');
    for (const [key, field] of Object.entries(profile)) {
      if (field === '' || field === null) continue;
      if (!/^[a-z_]{2,40}$/.test(key) || !(typeof field === 'string' ? field.length <= 60 : Number.isInteger(field))) throw new Error('Invalid profile details.');
      fields[key] = typeof field === 'string' ? field.trim() : field as number;
    }
  }
  return { business, name: name.trim(), email: email.trim().toLowerCase(), profile: fields };
}

/** The body of POST /api/crm {action: "decide", …}: staff confirm or decline a requested appointment or callback. */
export function parseDecision(value: unknown) {
  if (!isObject(value)) throw new Error('Expected a decision.');
  const { business, collection, id, decision, note, staff_id: staff } = value;
  if (business !== 'solar' && business !== 'dental' && business !== 'furniture') throw new Error('Unknown business.');
  if (collection !== 'appointments' && collection !== 'callbacks') throw new Error('Only appointments and callbacks can be confirmed.');
  if (typeof id !== 'string' || !/^(AP|CB)[0-9]{1,4}$/.test(id)) throw new Error('Unknown booking.');
  if (decision !== 'confirmed' && decision !== 'declined') throw new Error('Choose confirm or decline.');
  if (note !== undefined && note !== null && (typeof note !== 'string' || note.length > 300)) throw new Error('Keep the note under 300 characters.');
  if (typeof staff !== 'string' || !staff.trim() || staff.length > 40) throw new Error('Enter your staff ID (up to 40 characters).');
  return { business, collection, id, decision, note: typeof note === 'string' ? note.trim() : '', staff_id: staff.trim() };
}

/** Requested (not yet decided) bookings of a business that are still in the future, soonest first. */
export function pendingBookings(state: CrmState | null, now = Date.now()) {
  if (!state) return [];
  return (['appointments', 'callbacks'] as const).flatMap(collection => state[collection]
    .filter(record => record.status === 'requested' && typeof record.at === 'string' && Date.parse(record.at) > now)
    .map(record => ({ collection, record })))
    .sort((a, b) => String(a.record.at).localeCompare(String(b.record.at)));
}

const ERRORS: Record<string, string> = {
  already_decided: 'Someone already confirmed or declined this booking. Refresh to see it.',
  unknown_record: 'That booking no longer exists (the CRM may have been reset).',
  invalid_decision: 'Choose confirm or decline, with a note under 300 characters.',
  invalid_staff_id: 'Enter your staff ID.',
  email_exists: 'A customer with that email is already in this CRM.',
  invalid_email: 'Use a made-up email ending in @example.invalid.',
  invalid_name: 'Enter a name (up to 80 characters).',
  crm_full: 'This demo CRM is full. Reset it on the CRM page.',
  invalid_profile: 'One of the details isn’t valid (a PIN code has 6 digits; amounts are whole numbers).',
  unknown_business: 'Pick a business first.',
};
export function crmError(code: unknown): string {
  return typeof code === 'string' && ERRORS[code] ? ERRORS[code] : 'The CRM refused this request.';
}
