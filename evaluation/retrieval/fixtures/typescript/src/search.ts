import { rankResults } from './ranking'
import { IndexCache } from './cache'

export class SearchService {
  constructor(private cache: IndexCache) {}

  async searchRepository(query: string): Promise<string[]> {
    const candidates = await this.cache.loadCandidates(query)
    return rankResults(query, candidates)
  }
}

export function normalizeRepositoryQuery(query: string): string {
  return query.trim().toLocaleLowerCase()
}
