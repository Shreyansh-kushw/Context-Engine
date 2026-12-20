import { NextRequest, NextResponse } from 'next/server'

import { getBackendOwnerToken, OWNER_TOKEN_COOKIE, proxyToBackend } from '@/lib/server/backend'

export async function GET(
  _request: NextRequest,
  { params }: { params: Promise<{ jobId: string }> },
) {
  try {
    const { jobId } = await params
    const { token, shouldSetCookie } = await getBackendOwnerToken()
    const response = await proxyToBackend(`/status/${encodeURIComponent(jobId)}`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
    }, token)
    const contentType = response.headers.get('content-type') || ''
    const body = contentType.includes('application/json')
      ? await response.json()
      : await response.text()

    const result = typeof body === 'string'
      ? NextResponse.json(body, { status: response.status })
      : NextResponse.json(body, { status: response.status })

    if (shouldSetCookie) {
      result.cookies.set(OWNER_TOKEN_COOKIE, token, {
        httpOnly: true,
        sameSite: 'lax',
        secure: process.env.NODE_ENV === 'production',
        path: '/',
        maxAge: 365 * 24 * 60 * 60,
      })
    }
    return result
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Backend configuration error.'
    return NextResponse.json({ detail: message }, { status: 500 })
  }
}
