import { redirect } from 'next/navigation'
export const metadata = { title: 'Q-Netra' }
export default function Home() { redirect('/login') }
