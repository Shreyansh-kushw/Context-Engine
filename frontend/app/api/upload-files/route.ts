import { NextRequest, NextResponse } from 'next/server'

import {
  getBackendOwnerToken,
  OWNER_TOKEN_COOKIE,
  proxyToBackend,
} from '@/lib/server/backend'

export async function POST(request: NextRequest) {
  try {
    const formData = await request.formData()
    const backendForm = new FormData()

    for (const file of formData.getAll('files')) {
      if (file instanceof File) backendForm.append('files', file, file.name)
    }

    if (!backendForm.has('files')) {
      return NextResponse.json({ message: 'No files were provided.' }, { status: 400 })
    }

    const { token, shouldSetCookie } = await getBackendOwnerToken()
    const response = await proxyToBackend('/upload-files', {
      method: 'POST',
      body: backendForm,
    }, token)

    const contentType = response.headers.get('content-type') || ''
    const resultBody = contentType.includes('application/json')
      ? await response.json()
      : await response.text()
    const result = NextResponse.json(resultBody, { status: response.status })
    if (shouldSetCookie) {
      const secure = process.env.NODE_ENV === 'production'
      result.cookies.set(OWNER_TOKEN_COOKIE, token, {
        httpOnly: true,
        sameSite: 'lax',
        secure,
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
