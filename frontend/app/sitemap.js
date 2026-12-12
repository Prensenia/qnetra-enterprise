// A sitemap needs absolute URLs. The deployment host comes from the public env
// var the app already uses; without it the local origin is listed, never a
// guessed production domain.
const BASE = (process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000').replace(/\/$/, '')

/** @returns {import('next').MetadataRoute.Sitemap} */
export default function sitemap() {
  const now = new Date()
  return [
    { url: `${BASE}/`, lastModified: now, changeFrequency: 'monthly', priority: 1 },
    { url: `${BASE}/login`, lastModified: now, changeFrequency: 'yearly', priority: 0.5 },
    { url: `${BASE}/register`, lastModified: now, changeFrequency: 'yearly', priority: 0.5 },
  ]
}
