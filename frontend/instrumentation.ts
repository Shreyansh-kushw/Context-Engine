export async function register() {
  if (process.env.NEXT_RUNTIME === 'nodejs') {
    if (
      process.env.NODE_ENV === 'production' &&
      process.env.NEXT_PUBLIC_DEMO_MODE === 'true'
    ) {
      throw new Error('NEXT_PUBLIC_DEMO_MODE must not be enabled in production.')
    }
    if (!process.env.BACKEND_API_URL) {
      throw new Error('BACKEND_API_URL is required; mock API behavior is disabled.')
    }
    if (!process.env.BACKEND_API_KEY) {
      throw new Error('BACKEND_API_KEY is required for backend access.')
    }
  }
}
