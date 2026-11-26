import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Relay: Your voice agent workspace',
  description: 'Configure a voice assistant for your business. Bring your knowledge, choose your voice engine, and test a conversation with LiveKit.',
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
