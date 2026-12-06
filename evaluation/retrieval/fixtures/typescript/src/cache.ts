import type { Candidate } from './ranking'

export class IndexCache {
  private ready = false

  async loadCandidates(query: string): Promise<Candidate[]> {
    this.ready = true
    return [{ source: query, symbol: 'match' }]
  }

  invalidate(): void {
    this.ready = false
  }
}
