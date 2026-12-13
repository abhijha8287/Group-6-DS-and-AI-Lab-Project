import { CalendarClock, CheckCircle2, CircleDashed, FileText, Hourglass, UserCog } from 'lucide-react';
import { plainTime } from '../lib/demo';
import { FACT_LABELS, factValue, STEP_LABELS, type CaseView } from '../lib/resumable-mode';

/** One case as the shared store holds it: step, confirmed details, staff question and decision, callback. */
export default function CaseCard({ view, highlightStep }: { view: CaseView; highlightStep?: string | null }) {
  const confirmed = Object.entries(view.facts).filter(([, fact]) => fact.source === 'caller_confirmed');
  const context = Object.entries(view.facts).filter(([, fact]) => fact.source !== 'caller_confirmed');
  return <div className="case-card">
    <div className="case-card-head">
      <strong>{view.title}</strong>
      <span className={`case-step step-${view.step}`}>{STEP_LABELS[view.step] ?? view.step}</span>
    </div>
    <p className="demo-muted demo-small">Case {view.case_id}{view.contact_name ? ` · ${view.contact_name}` : ''}{highlightStep && highlightStep !== view.step ? ` · was “${STEP_LABELS[highlightStep] ?? highlightStep}” when the call started` : ''}</p>
    {confirmed.length > 0 && <dl className="case-facts">{confirmed.map(([key, fact]) => <div key={key}>
      <dt><CheckCircle2 size={13} />{FACT_LABELS[key] ?? key.replace(/_/g, ' ')}</dt><dd>{factValue(fact.value)}</dd>
    </div>)}</dl>}
    {context.length > 0 && <p className="demo-muted demo-small">Not confirmed on a call: {context.map(([key, fact]) => `${FACT_LABELS[key] ?? key} ${factValue(fact.value)}`).join(', ')}</p>}
    {view.missing_keys.length > 0 && <p className="case-line"><CircleDashed size={14} />Still to collect: {view.missing_keys.map(key => FACT_LABELS[key] ?? key.replace(/_/g, ' ')).join(', ')}</p>}
    {view.handoff && view.handoff.status === 'pending' && <p className="case-line"><Hourglass size={14} />Sent to staff ({view.handoff.id}): {view.staff_question}</p>}
    {view.decision && <div className="case-decision">
      <p className="case-line"><UserCog size={14} />Staff decision: {view.decision.text}</p>
      {view.decision.documents.length > 0 && <ul>{view.decision.documents.map(doc => <li key={doc}><FileText size={13} />{doc}</li>)}</ul>}
      {view.decision.callback_recommended && <p className="demo-muted demo-small">Staff recommend a callback.</p>}
    </div>}
    <p className="case-line"><CalendarClock size={14} />{view.active_callback ? `Callback booked: ${plainTime(view.active_callback.at)} (${view.active_callback.id})` : 'No callback booked'}</p>
  </div>;
}
