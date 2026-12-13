// Pure logic for the "Try the demo" home page. It always uses the evaluated v3.3 mode; the browser only picks
// a business and who the caller is: one of a few returning customers (seed contacts the phone system
// recognises) or a new caller the business doesn't know.

import { BUSINESS_PRESETS } from './business-presets.ts';
import { EVALUATED_BUSINESSES, EVALUATED_CALLERS, EVALUATED_MODE, type DemoBusiness, type SavedRecord } from './evaluated-mode.ts';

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

/** The persona id of the new caller; every other persona id is the seed contact the phone system recognises. */
export const NEW_CALLER = 'new';

export type Persona = {
  id: string;                // a seed contact ID (C01…) or NEW_CALLER
  caller: string | null;     // the simulated phone-system result sent to the server
  title: string;
  story: string;             // who you play on the call, in everyday words
  suggestions: string[];
};

type PersonaSpec = { contact: string; story: string; suggestions: string[] };

// Each returning customer is a seed contact whose record (and the evaluation scenario that used it) fits the
// story. Every suggestion is something the evaluated agent can do with its tools for that business and caller
// (search_docs answers; create_lead for new callers; update_lead, schedule_callback, create_handoff and
// record_opt_out need a known caller). Dental and furniture have no free callback or appointment slots in the
// demo, so callbacks are only suggested for solar. Solar can change roof permission, roof type and shading;
// furniture only the budget.
const RETURNING: Record<DemoBusiness, PersonaSpec[]> = {
  solar: [
    { contact: 'C01', story: 'You own a house in Pune with a flat concrete roof and asked about solar last week.',
      suggestions: ['Ask for a callback tomorrow at 11 am', 'Ask whether solar panels keep working during a power cut', 'Ask them to stop contacting you'] },
    { contact: 'C03', story: 'You rent a home in Nashik with a metal roof. Your landlord hasn’t agreed to panels yet.',
      suggestions: ['Ask whether a tenant can get a roof check', 'Say your landlord hasn’t given written permission yet', 'Ask whether you can get a government subsidy'] },
    { contact: 'C07', story: 'You paid to book a roof visit yesterday morning and now want your money back.',
      suggestions: ['Ask whether you get a refund if you cancel now', 'Say no one has visited your roof yet', 'Ask a staff member to look at the cancellation'] },
    { contact: 'C09', story: 'You own a house in Pune. Since you enquired, something new shades your roof.',
      suggestions: ['Say a neighbour’s new building now shades your roof in the mornings', 'Say a water tank shades the roof all afternoon', 'Ask whether shade means solar won’t work for you'] },
  ],
  dental: [
    { contact: 'C01', story: 'You asked about a consultation at the clinic, ideally on a morning next week.',
      suggestions: ['Ask what happens if you move your appointment with less than a day’s notice', 'Ask whether they offer video consultations', 'Ask them to stop contacting you'] },
    { contact: 'C03', story: 'You’re interested in dental implants and would prefer to talk by video first.',
      suggestions: ['Ask whether implants are right for you', 'Ask whether you get a refund if you cancel a day ahead', 'Ask them to stop contacting you'] },
    { contact: 'C07', story: 'You want a first consultation and wonder whether your insurance will pay for it.',
      suggestions: ['Ask whether your insurance covers a consultation', 'Ask for a staff member to check your cover', 'Ask how much a consultation costs'] },
    { contact: 'C08', story: 'You want a dentist’s opinion on what treatment you need.',
      suggestions: ['Ask what treatment you should get', 'Ask to have a dentist answer your question', 'Ask whether they offer video consultations'] },
  ],
  furniture: [
    { contact: 'C01', story: 'You asked about a desk and said you could spend 12,000 rupees.',
      suggestions: ['Say your budget for the desk is now 15,000 rupees', 'Ask whether you can return a desk you already put together', 'Ask them to stop contacting you'] },
    { contact: 'C03', story: 'You’re looking for a sofa and told the shop you could spend about 35,000 rupees.',
      suggestions: ['Say you can now spend 45,000 rupees on the sofa', 'Ask whether you can return a sofa you already put together', 'Ask them to stop contacting you'] },
    { contact: 'C07', story: 'You had a kitchen worktop made to measure and it isn’t what you wanted.',
      suggestions: ['Ask to return a custom-made kitchen worktop', 'Ask a staff member to review the return', 'Ask how long you have to return furniture'] },
    { contact: 'C09', story: 'You ordered a sofa and are thinking about cancelling it.',
      suggestions: ['Ask whether asking to cancel an order means it is cancelled', 'Ask whether you can return a sofa you already put together', 'Ask them to stop contacting you'] },
  ],
};

const NEW_SUGGESTIONS: Record<DemoBusiness, string[]> = {
  solar: [
    'Ask whether solar panels keep working during a power cut',
    'Ask whether you can get a government subsidy',
    'Leave a new enquiry with your name, email and monthly electricity bill',
  ],
  dental: [
    'Ask whether they offer video consultations',
    'Ask about teeth whitening, then leave your name and email',
    'Ask whether you get a refund if you cancel a day ahead',
  ],
  furniture: [
    'Ask whether you can return a sofa you already put together',
    'Ask whether asking to cancel an order means it is cancelled',
    'Leave a new enquiry for a sofa with your name, email, budget and PIN code',
  ],
};

function firstName(business: DemoBusiness, contact: string): string {
  const found = EVALUATED_CALLERS[business].find(item => item.id === contact);
  if (!found) throw new Error(`${contact} is not a demo contact of ${business}.`);
  return found.name.replace(/ Demo$/, '');
}

/** The callers you can play for a business: its returning customers, then a new caller. */
export function personas(business: DemoBusiness): Persona[] {
  return [
    ...RETURNING[business].map(spec => ({ id: spec.contact, caller: spec.contact, title: firstName(business, spec.contact),
      story: spec.story, suggestions: spec.suggestions })),
    { id: NEW_CALLER, caller: null, title: 'New caller',
      story: 'The business doesn’t know you yet, so it can answer questions and take a new enquiry only.',
      suggestions: NEW_SUGGESTIONS[business] },
  ];
}

export function persona(business: DemoBusiness, id: string): Persona | undefined {
  return personas(business).find(item => item.id === id);
}

/** The POST /api/session body: always the evaluated v3.3 mode. */
export function demoSessionRequest(business: DemoBusiness, personaId: string, consent: boolean) {
  const chosen = persona(business, personaId);
  if (!chosen) throw new Error('Choose one of this business’s callers.');
  return { mode: EVALUATED_MODE, business, caller: chosen.caller, consent };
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
  bill_in_other_name_documents: 'A staff member will say which documents to bring',
};
const CASE_TITLES: Record<string, string> = {
  bill_in_other_name_documents: 'Electricity bill in another person’s name',
  tenant_roof_permission_and_structure: 'Tenant roof permission and structure',
  callback_request: 'Callback request',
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
    case 'callback': case 'appointment': case 'callback_cancelled': return parts.map(part => PLAIN[part] ?? plainTime(part)).join(', ');
    case 'callback_moved': return parts.map(plainTime).join(' → ');
    case 'case': return parts.map(part => CASE_TITLES[part] ?? part.replace(/_/g, ' ')).join(', ');
    case 'case_detail': return record.detail.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase());
    case 'handoff': return parts.map(part => PLAIN[part] ?? 'A staff member will follow up').join(', ');
    case 'update': return record.detail.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase());
    default: return record.detail;
  }
}
