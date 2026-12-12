// The suite is an officer and citizen tool, not a public site. Only the entry
// pages are offered to a crawler; case, officer and API routes stay out.
/** @returns {import('next').MetadataRoute.Robots} */
export default function robots() {
  return {
    rules: [
      {
        userAgent: '*',
        allow: ['/', '/login', '/register'],
        disallow: ['/officer/', '/citizen/', '/investigate/', '/api/'],
      },
    ],
  }
}
