import { BlockList, isIP } from 'node:net'

// Same env name and default as backend/app/net.py: only a proxy in these
// networks may appear in X-Forwarded-For without being treated as the caller.
const TRUSTED_PROXY_CIDRS = process.env.TRUSTED_PROXY_CIDRS || '127.0.0.1/32,::1/128'

/** Build the trusted-proxy block list once from TRUSTED_PROXY_CIDRS. */
function buildTrustedList() {
  const list = new BlockList()
  for (const raw of TRUSTED_PROXY_CIDRS.split(',')) {
    const entry = raw.trim()
    if (!entry) continue
    const [address, prefix] = entry.split('/')
    const family = isIP(address)
    if (!family) continue
    if (family === 4) list.addSubnet(address, Number(prefix ?? 32), 'ipv4')
    else list.addSubnet(address, Number(prefix ?? 128), 'ipv6')
  }
  return list
}

const trustedProxies = buildTrustedList()

/** True when an address is a configured trusted proxy. @param {string} address */
function isTrustedProxy(address) {
  const family = isIP(address)
  if (!family) return false
  return trustedProxies.check(address, family === 6 ? 'ipv6' : 'ipv4')
}

/**
 * Caller address for a rate limit. A proxy appends the address it saw, so the
 * right-most hop that is not a trusted proxy is the caller; a client-supplied
 * first hop is ignored, as in backend/app/net.py.
 * @param {Request} request
 */
export function clientIp(request) {
  const forwarded = request.headers.get('x-forwarded-for') || ''
  const hops = forwarded
    .split(',')
    .map(part => part.trim())
    .filter(part => isIP(part))
  for (let i = hops.length - 1; i >= 0; i -= 1) {
    if (!isTrustedProxy(hops[i])) return hops[i].slice(0, 64)
  }
  return 'unknown'
}
