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
          // Voice input needs the microphone; nothing needs the camera here.
          { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=(self)' },
        ],
      },
    ]
  },
}

module.exports = nextConfig
