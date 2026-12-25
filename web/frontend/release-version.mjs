import { readFileSync } from 'node:fs'

export const releaseVersion = process.env.HDM_BUILD_VERSION ||
  readFileSync(new URL('../../VERSION', import.meta.url), 'utf8').trim()
if (!/^\d+\.\d+\.\d+$/.test(releaseVersion)) throw Error('Invalid HDM build version')
