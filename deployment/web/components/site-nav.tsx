import { AudioLines, Database, FolderOpen, History, PhoneCall, Settings2, UserCog } from 'lucide-react';

// One top bar for every demo page.
const LINKS = [
  { href: '/', label: 'Try the demo', Icon: PhoneCall },
  { href: '/crm', label: 'CRM', Icon: Database },
  { href: '/resumable', label: 'Resumable enquiries', Icon: FolderOpen },
  { href: '/staff', label: 'Staff', Icon: UserCog },
  { href: '/sessions', label: 'Call logs', Icon: History },
  { href: '/builder', label: 'Advanced', Icon: Settings2 },
];

export default function SiteNav({ current }: { current?: string }) {
  return <header className="demo-topbar">
    <a className="wordmark" href="/" aria-label="Relay home"><span className="brand-symbol"><AudioLines size={23} strokeWidth={2.5} /></span>relay<span className="brand-period">.</span></a>
    <nav className="demo-nav">{LINKS.map(({ href, label, Icon }) =>
      <a key={href} className="demo-advanced" href={href} aria-current={current === href ? 'page' : undefined}><Icon size={15} />{label}</a>)}</nav>
  </header>;
}
