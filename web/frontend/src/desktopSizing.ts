export interface DesktopResolution {
  value: string
  width: number
  height: number
  area: number
  aspectRatio: number
}

export function parseDesktopResolutions(values: unknown): DesktopResolution[] {
  if (!Array.isArray(values)) return []
  const unique = new Map<string, DesktopResolution>()
  for (const item of values) {
    if (typeof item !== 'string') continue
    const match = /^([0-9]{3,4})x([0-9]{3,4})$/.exec(item)
    if (!match) continue
    const width = Number(match[1])
    const height = Number(match[2])
    if (width < 800 || height < 600 || width > 3840 || height > 2160) continue
    unique.set(item, {
      value: item,
      width,
      height,
      area: width * height,
      aspectRatio: width / height,
    })
  }
  return [...unique.values()]
}

export function chooseDesktopResolution(
  availableModes: unknown,
  viewportWidth: number,
  viewportHeight: number,
): string | null {
  if (!Number.isFinite(viewportWidth) || !Number.isFinite(viewportHeight)) return null
  if (viewportWidth < 1 || viewportHeight < 1) return null

  const modes = parseDesktopResolutions(availableModes)
  if (!modes.length) return null

  const width = Math.floor(viewportWidth)
  const height = Math.floor(viewportHeight)
  const fitting = modes.filter(mode => mode.width <= width && mode.height <= height)

  // If the viewport is smaller than the minimum server mode, use the smallest
  // real mode and let noVNC scale it down rather than inventing a mode.
  if (!fitting.length) {
    return modes.sort((a, b) => a.area - b.area || a.width - b.width)[0].value
  }

  const targetRatio = width / height
  const ratioError = (mode: DesktopResolution) =>
    Math.abs(Math.log(mode.aspectRatio / targetRatio))
  const closeToViewport = fitting.filter(mode => ratioError(mode) <= Math.log(1.08))
  const candidates = closeToViewport.length ? closeToViewport : fitting

  candidates.sort((a, b) =>
    b.area - a.area ||
    ratioError(a) - ratioError(b) ||
    a.width - b.width,
  )
  return candidates[0].value
}
