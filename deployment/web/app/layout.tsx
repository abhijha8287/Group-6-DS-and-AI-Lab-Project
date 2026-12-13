import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Relay: Try the demo',
  description: 'Call a demo business and talk to its AI assistant. See what it saves while you talk.',
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
