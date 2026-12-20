export function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  const value = bytes / Math.pow(k, i)
  return `${value.toFixed(value >= 10 || i === 0 ? 0 : 1)} ${sizes[i]}`
}

export const ACCEPTED_EXTENSIONS = [
  '.pdf',
  '.txt',
  '.png',
  '.jpg',
  '.jpeg',
  '.webp',
  '.gif',
  '.bmp',
  '.tiff',
  '.tif',
] as const

export const ACCEPTED_ATTR = ACCEPTED_EXTENSIONS.join(',')

export const ACCEPTED_MIME_TYPES = [
  'application/pdf',
  'text/plain',
  'image/jpeg',
  'image/png',
  'image/gif',
  'image/bmp',
  'image/webp',
  'image/tiff',
] as const

export const EXTENSION_MIME_TYPES: Readonly<Record<string, readonly string[]>> = {
  '.pdf': ['application/pdf'],
  '.txt': ['text/plain'],
  '.jpg': ['image/jpeg'],
  '.jpeg': ['image/jpeg'],
  '.png': ['image/png'],
  '.gif': ['image/gif'],
  '.bmp': ['image/bmp'],
  '.webp': ['image/webp'],
  '.tiff': ['image/tiff'],
  '.tif': ['image/tiff'],
}

export const MAX_FILES_PER_UPLOAD = 10
export const MAX_FILE_BYTES = 25 * 1024 * 1024
export const MAX_BATCH_BYTES = 100 * 1024 * 1024

export function isAccepted(file: File): boolean {
  const name = file.name.toLowerCase()
  const extension = ACCEPTED_EXTENSIONS.find((ext) => name.endsWith(ext))
  if (!extension) return false

  // Some browsers omit type. In that case, the backend must perform detected-MIME validation.
  if (!file.type) return true

  return EXTENSION_MIME_TYPES[extension].includes(file.type.toLowerCase())
}

export type FileKind = 'pdf' | 'text' | 'image' | 'other'

export function fileKind(file: File): FileKind {
  const name = file.name.toLowerCase()
  if (name.endsWith('.pdf')) return 'pdf'
  if (name.endsWith('.txt')) return 'text'
  if (/\.(png|jpe?g|webp|gif|bmp|tiff?)$/.test(name)) return 'image'
  return 'other'
}
