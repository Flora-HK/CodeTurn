export function fallbackSessionTitle(prompt: string): string {
  const normalized = prompt.trim().replace(/\s+/g, ' ')
  if (!normalized) return '新聊天'
  const sentence =
    normalized.split(/[。！？!?]/)[0]?.trim() || normalized
  const unquoted = sentence
    .replace(/^["'“”「」]+/, '')
    .replace(/["'“”「」]+$/, '')
    .trim()
  return Array.from(unquoted || '新聊天').slice(0, 40).join('')
}
