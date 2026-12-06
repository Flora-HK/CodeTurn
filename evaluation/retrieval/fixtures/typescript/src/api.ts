import { SearchService } from './search'
import { IndexCache } from './cache'

export async function loadRepository(query: string): Promise<string[]> {
  const service = new SearchService(new IndexCache())
  return service.searchRepository(query)
}
