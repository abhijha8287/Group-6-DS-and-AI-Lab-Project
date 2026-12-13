import type { Metadata } from 'next';
import ResumableDemo from '../../components/resumable-demo';

export const metadata: Metadata = { title: 'Relay: Resumable enquiries' };

export default function Resumable() {
  return <ResumableDemo />;
}
