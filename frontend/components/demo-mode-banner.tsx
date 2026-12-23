'use client'

export function DemoModeBanner() {
  if (process.env.NEXT_PUBLIC_DEMO_MODE !== 'true') return null
  return (
    <div className="fixed inset-x-0 top-0 z-[100] bg-amber-400 px-4 py-2 text-center text-sm font-semibold text-black shadow-md">
      Demo Mode: UI label only — requests use the configured backend and are not simulated.
    </div>
  )
}
