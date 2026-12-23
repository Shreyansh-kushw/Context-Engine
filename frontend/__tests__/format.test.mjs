import assert from 'node:assert/strict'
import test from 'node:test'

import {
  ACCEPTED_EXTENSIONS,
  fileKind,
  formatBytes,
  isAccepted,
  MAX_BATCH_BYTES,
  MAX_FILE_BYTES,
  MAX_FILES_PER_UPLOAD,
} from '../lib/format.ts'

test('rejects .doc and accepts supported extensions', () => {
  assert.equal(ACCEPTED_EXTENSIONS.includes('.doc'), false)
  assert.equal(isAccepted({ name: 'report.doc', type: 'application/msword' }), false)
  assert.equal(isAccepted({ name: 'report.pdf', type: 'application/pdf' }), true)
  assert.equal(isAccepted({ name: 'notes.txt', type: '' }), true)
  assert.equal(isAccepted({ name: 'photo.pdf', type: 'image/png' }), false)
})

test('classifies file kinds and formats byte sizes', () => {
  assert.equal(fileKind({ name: 'a.pdf' }), 'pdf')
  assert.equal(fileKind({ name: 'a.txt' }), 'text')
  assert.equal(fileKind({ name: 'a.webp' }), 'image')
  assert.equal(fileKind({ name: 'a.doc' }), 'other')
  assert.equal(formatBytes(0), '0 B')
  assert.equal(formatBytes(1024), '1.0 KB')
  assert.equal(MAX_FILES_PER_UPLOAD, 10)
  assert.equal(MAX_FILE_BYTES, 25 * 1024 * 1024)
  assert.equal(MAX_BATCH_BYTES, 100 * 1024 * 1024)
})
