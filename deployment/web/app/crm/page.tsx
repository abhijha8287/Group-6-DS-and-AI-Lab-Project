import type { Metadata } from 'next';
import CrmView from '../../components/crm-view';

export const metadata: Metadata = { title: 'Relay: CRM' };

export default function Crm() {
  return <CrmView />;
}
