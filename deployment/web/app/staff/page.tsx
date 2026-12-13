import type { Metadata } from 'next';
import StaffView from '../../components/staff-view';

export const metadata: Metadata = { title: 'Relay: Staff' };

export default function Staff() {
  return <StaffView />;
}
