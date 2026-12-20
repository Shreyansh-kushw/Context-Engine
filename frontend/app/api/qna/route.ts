import { NextRequest, NextResponse } from 'next/server'

import { getBackendOwnerToken, OWNER_TOKEN_COOKIE, proxyToBackend } from '@/lib/server/backend'

export async function POST(request: NextRequest) {
  try {
    const body = await request.json()
    if (!body?.query || !body?.job_id) {
      return NextResponse.json(
        { message: 'Both "query" and "job_id" are required.' },
        { status: 400 },
      )
    }

    const { token, shouldSetCookie } = await getBackendOwnerToken()
    const response = await proxyToBackend('/qna', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, token)

    const contentType = response.headers.get('content-type') || ''
    const resultBody = contentType.includes('application/json')
      ? await response.json()
      : await response.text()
    const result = NextResponse.json(resultBody, { status: response.status })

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
