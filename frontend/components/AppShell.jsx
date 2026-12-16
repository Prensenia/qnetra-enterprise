'use client'
import { usePathname } from 'next/navigation'
import CommandBar from './CommandBar'
import NavRail from './NavRail'
import { Toaster } from 'sonner'

/** @param {{ children: import('react').ReactNode }} props */
export default function AppShell({ children }) {
  const pathname = usePathname()
  const isLogin = pathname === '/login'
  if (isLogin) return <>{children}<Toaster theme="dark" /></>
  return (
    <div className="flex flex-col h-screen">
      <CommandBar />
      {/* pb-6 reserves the height of the fixed legal-disclaimer bar, so the bar
          never covers the last row of a table or the graph legend. */}
      <div className="flex flex-1 min-h-0 pb-7">
        <NavRail />
        <main id="main-content" className="flex-1 overflow-auto">{children}</main>
      </div>
      <Toaster theme="dark" />
    </div>
  )
}
