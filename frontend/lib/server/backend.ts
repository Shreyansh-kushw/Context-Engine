import 'server-only'

import { cookies } from 'next/headers'

export const OWNER_TOKEN_COOKIE = 'context_owner_token'

function getBackendConfig() {
  const baseUrl = process.env.BACKEND_API_URL?.replace(/\/$/, '')
  const apiKey = process.env.BACKEND_API_KEY
  const demoMode = process.env.NEXT_PUBLIC_DEMO_MODE === 'true'
  const isProd = process.env.NODE_ENV === 'production'

  if (!baseUrl) {
    throw new Error('BACKEND_API_URL is required; this frontend does not provide a mock backend.')
  }
  if (!apiKey) {
    throw new Error('BACKEND_API_KEY is required for backend access.')
  }
  if (demoMode && isProd) {
    throw new Error('Demo/mock mode cannot be enabled in production!')
  }
  return { baseUrl, apiKey }
}

export async function getBackendOwnerToken(): Promise<{
  token: string
  shouldSetCookie: boolean
}> {
  const cookieStore = await cookies()
  const existing = cookieStore.get(OWNER_TOKEN_COOKIE)?.value
  if (existing) return { token: existing, shouldSetCookie: false }

  const token = `owner_${crypto.randomUUID().replace(/-/g, '')}`
  return { token, shouldSetCookie: true }
}

export function setOwnerTokenCookie(response: Response, token: string) {
  if (response instanceof Response === false) return

  const headers = new Headers(response.headers)
  const secure = process.env.NODE_ENV === 'production' ? '; Secure' : ''
  headers.append(
    'Set-Cookie',
    `${OWNER_TOKEN_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${365 * 24 * 60 * 60}${secure}`,
  )
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  })
}

export async function proxyToBackend(
  path: string,
  init: RequestInit,
  ownerToken?: string,
): Promise<Response> {
  const { baseUrl, apiKey } = getBackendConfig()
  const token = ownerToken ?? (await getBackendOwnerToken()).token
  const headers = new Headers(init.headers)
  headers.set('X-OWNER-TOKEN', token)
  headers.set('X-API-KEY', apiKey)

  return fetch(`${baseUrl}${path}`, { ...init, headers, cache: 'no-store' })
}
