import './globals.css'
import RootShell from '../components/RootShell'
import DemoOverlay from '../components/DemoOverlay'
import { Toaster } from 'sonner'
import { DemoModeProvider } from '../context/DemoModeContext'

export const metadata = {
  title: 'Q-Netra — Fiat-to-Crypto Fund-Flow Tracing, Exhibit Custody & Dossier Suite',
  description: 'Cybercrime & Financial Forensics Suite',
  icons: { icon: '/icon.svg', shortcut: '/favicon.ico' },
}

/** @param {{ children: import('react').ReactNode }} props */
export default function RootLayout({ children }) {
  return (
    <html lang="en" dir="ltr">
      <body className="min-h-screen">
        <DemoModeProvider>
          <RootShell>{children}</RootShell>
          <DemoOverlay />
          <Toaster theme="dark" />
        </DemoModeProvider>
      </body>
    </html>
  )
}
