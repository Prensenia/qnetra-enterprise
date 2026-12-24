// Next's App Router injects inline bootstrap scripts, and Tailwind/cytoscape set
// inline styles, so those two directives need 'unsafe-inline'. connect-src is
// limited to this site plus the configured API origin (N-03) instead of every
// http/https host. Development also needs 'unsafe-eval' and a websocket for
// Next's hot-reload runtime; production stays without them.
const isDev = process.env.NODE_ENV === 'development'

// The API origin comes from the same build-time variable the API client uses.
// A malformed or missing value leaves only 'self' in connect-src.
let apiOrigin = ''
try {
  const configured = process.env.NEXT_PUBLIC_API_URL || ''
  apiOrigin = configured ? new URL(configured).origin : ''
} catch {
  apiOrigin = ''
}
const connectSources = ["'self'", apiOrigin, isDev ? 'ws: http://localhost:*' : ''].filter(Boolean)
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'${isDev ? " 'unsafe-eval'" : ''}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src ${connectSources.join(' ')}`,
  "media-src 'self' blob:",
  // The dossier preview is a blob: PDF in an iframe; frame-src falls back to
  // default-src 'self' when it is absent, which blocks the blob URL.
  "frame-src 'self' blob:",
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'self'",
].join('; ')

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // The server framework is not worth advertising to a scanner.
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'SAMEORIGIN' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Content-Security-Policy', value: contentSecurityPolicy },
          // Voice input needs the microphone; nothing needs the camera here.
          { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=(self)' },
        ],
      },
    ]
  },
}

module.exports = nextConfig
