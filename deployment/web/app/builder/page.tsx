import type { Metadata } from 'next';
import Workspace from '../../components/workspace';

// The original agent builder, reachable from the demo page's "Advanced" link.
export const metadata: Metadata = {
  title: 'Relay: Your voice agent workspace',
  description: 'Configure a voice assistant for your business. Bring your knowledge, choose your voice engine, and test a conversation with LiveKit.',
};

export default function Builder() {
  return <Workspace />;
}
