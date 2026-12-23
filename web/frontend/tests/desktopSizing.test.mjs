import test from 'node:test'
import assert from 'node:assert/strict'
import { chooseDesktopResolution, parseDesktopResolutions } from '../src/desktopSizing.ts'

const modes = [
  '800x600',
  '1024x768',
  '1280x720',
  '1280x800',
  '1366x768',
  '1600x900',
  '1920x1080',
  '2560x1440',
]

test('selects the largest 16:9 mode that fits the viewport', () => {
  assert.equal(chooseDesktopResolution(modes, 1900, 1060), '1600x900')
})

test('prefers a close aspect ratio when a similarly sized mode is available', () => {
  assert.equal(chooseDesktopResolution(modes, 1440, 900), '1280x800')
})

test('selects the largest available mode when the viewport is larger than all modes', () => {
  assert.equal(chooseDesktopResolution(modes, 3840, 2160), '2560x1440')
})

test('uses the smallest real mode when the viewport is smaller than every mode', () => {
  assert.equal(chooseDesktopResolution(modes, 640, 480), '800x600')
})

test('rejects malformed and out-of-range modes', () => {
  assert.deepEqual(
    parseDesktopResolutions(['1920x1080', '1920x1080', '1x1', '4000x3000', '1280x720;id']),
    [
      { value: '1920x1080', width: 1920, height: 1080, area: 2073600, aspectRatio: 1920 / 1080 },
    ],
  )
})

test('returns null for an empty or invalid viewport', () => {
  assert.equal(chooseDesktopResolution([], 1280, 720), null)
  assert.equal(chooseDesktopResolution(modes, 0, 720), null)
  assert.equal(chooseDesktopResolution(modes, Number.NaN, 720), null)
})
