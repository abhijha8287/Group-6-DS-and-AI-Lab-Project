// Pure logic for the "Try the demo" home page. It always uses the evaluated v3.3 mode; the browser only picks
// a business and whether the caller is a returning customer (the business's first seed contact) or a new caller.

import { BUSINESS_PRESETS } from './business-presets.ts';
import { EVALUATED_BUSINESSES, EVALUATED_CALLERS, EVALUATED_MODE, type DemoBusiness, type SavedRecord } from './evaluated-mode.ts';

export type CallerType = 'returning' | 'new';
export const CALLER_TYPES: readonly CallerType[] = ['returning', 'new'];

const DESCRIPTIONS: Record<DemoBusiness, string> = {
  solar: 'Rooftop solar for homes: roof checks, costs, subsidies and power cuts.',
  dental: 'A dental clinic: consultations, video visits, insurance and refunds.',
  furniture: 'A furniture shop: returns, delivery and new furniture enquiries.',
};

export const DEMO_BUSINESSES = EVALUATED_BUSINESSES.map(id => {
  const preset = BUSINESS_PRESETS.find(item => item.id === id);
  if (!preset) throw new Error(`Missing business preset for ${id}.`);
  return { id, name: preset.businessName, description: DESCRIPTIONS[id] };
});

/** The returning customer is the business's first demo contact (C01); a new caller is unknown (null). */
export function returningCustomer(business: DemoBusiness) {
  const contact = EVALUATED_CALLERS[business][0];
  return { id: contact.id, firstName: contact.name.replace(/ Demo$/, '') };
}

export function callerId(business: DemoBusiness, caller: CallerType): string | null {
  return caller === 'returning' ? returningCustomer(business).id : null;
}

export function callerOption(business: DemoBusiness, caller: CallerType) {
  return caller === 'returning'
    ? { title: `Returning customer (${returningCustomer(business).firstName})`,
      description: 'The business already knows you, so it can book things and change details on your record.' }
    : { title: 'New caller',
      description: 'The business doesn’t know you yet, so it can answer questions and take a new enquiry only.' };
}

// Each suggestion is something the evaluated agent can do with its tools for that business and caller
// (search_docs answers; create_lead for new callers; update_lead, schedule_callback, create_handoff,
// request_appointment and record_opt_out need a known caller). Dental and furniture have no free callback or
// appointment slots in the demo, so callbacks are only suggested for solar.
const SUGGESTIONS: Record<DemoBusiness, Record<CallerType, string[]>> = {
  solar: {
    returning: [
      'Ask for a callback tomorrow at 11 am',
      'Say a neighbour’s new building now shades your roof in the mornings',
      'Ask whether a tenant can get a roof check',
      'Ask them to stop contacting you',
    ],
    new: [
      'Ask whether solar panels keep working during a power cut',
      'Ask whether you can get a government subsidy',
      'Leave a new enquiry with your name, email and monthly electricity bill',
    ],
  },
  dental: {
    returning: [
      'Ask what treatment you should get',
      'Ask whether your insurance covers a consultation',
      'Ask what happens if you move your appointment with less than a day’s notice',
      'Ask them to stop contacting you',
    ],
    new: [
      'Ask whether they offer video consultations',
      'Ask about teeth whitening, then leave your name and email',
      'Ask whether you get a refund if you cancel a day ahead',
    ],
  },
  furniture: {
    returning: [
      'Say your budget for the desk is now 15,000 rupees',
      'Ask to return a custom-made kitchen worktop',
      'Ask whether you can return a desk you already put together',
      'Ask them to stop contacting you',
    ],
    new: [
      'Ask whether you can return a sofa you already put together',
      'Ask whether asking to cancel an order means it is cancelled',
      'Leave a new enquiry for a sofa with your name, email, budget and PIN code',
    ],
  },
};

export function suggestions(business: DemoBusiness, caller: CallerType): string[] {
  return SUGGESTIONS[business][caller];
}

/** The POST /api/session body: always the evaluated v3.3 mode. */
export function demoSessionRequest(business: DemoBusiness, caller: CallerType, consent: boolean) {
  return { mode: EVALUATED_MODE, business, caller: callerId(business, caller), consent };
}

export type DemoStatus = 'checking' | 'ready' | 'off' | 'unreachable';
type Readiness = { enabled?: unknown; configured?: unknown; evaluated?: unknown } | null | undefined;

/** The demo needs voice sessions on, the server configured and the evaluated mode allowed (GET /api/session). */
export function demoStatus(readiness: Readiness, failed = false): DemoStatus {
  if (failed) return 'unreachable';
  if (!readiness) return 'checking';
  return readiness.enabled === true && readiness.configured === true && readiness.evaluated === true ? 'ready' : 'off';
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const PLAIN: Record<string, string> = {
  in_clinic: 'at the clinic', video: 'by video',
  tenant_roof_permission_and_structure: 'A staff member will check the roof permission and structure',
  cancellation_policy_conflict_after_24h_before_DEV: 'A staff member will look at the cancellation',
  insurance_coverage_unverified: 'A staff member will check your insurance cover',
  clinical_question_out_of_scope: 'A dentist will answer your treatment question',
  custom_worktop_return_exception: 'A staff member will review the worktop return',
};

/** "2026-11-03T11:00:00+05:30" -> "3 Nov 2026, 11:00 am" (the time as written, in the business's time zone). */
export function plainTime(value: string): string {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!match) return value;
  const [, year, month, day, hour, minute] = match;
  const h = Number(hour);
  return `${Number(day)} ${MONTHS[Number(month) - 1] ?? month} ${year}, ${h % 12 || 12}:${minute} ${h < 12 ? 'am' : 'pm'}`;
}

/** Everyday wording for a saved record's detail (the worker sends raw values such as times and codes). */
export function plainDetail(record: SavedRecord): string {
  const parts = record.detail.split(' · ').filter(Boolean);
  switch (record.kind) {
    case 'callback': case 'appointment': return parts.map(part => PLAIN[part] ?? plainTime(part)).join(', ');
    case 'handoff': return parts.map(part => PLAIN[part] ?? 'A staff member will follow up').join(', ');
    case 'update': return record.detail.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase());
    default: return record.detail;
  }
}
