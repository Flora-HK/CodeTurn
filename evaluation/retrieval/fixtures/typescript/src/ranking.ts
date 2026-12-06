export type Candidate = {
  source: string
  symbol: string
}

export function rankResults(query: string, candidates: Candidate[]): string[] {
  return candidates
    .filter((candidate) => candidate.source.includes(query))
    .map((candidate) => candidate.symbol)
}
