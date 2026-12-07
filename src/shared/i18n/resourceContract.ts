const pluralSuffix = /_(zero|one|two|few|many|other)$/
const interpolation = /{{\s*([\w.]+)\s*}}/g

export interface ResourceContractIssue {
  readonly locale: string
  readonly key: string
  readonly message: string
}

function leaves(value: unknown, prefix = '', result = new Map<string, string>()): Map<string, string> {
  if (typeof value === 'string') { result.set(prefix, value); return result }
  if (!value || typeof value !== 'object') return result
  for (const [key, child] of Object.entries(value)) leaves(child, prefix ? `${prefix}.${key}` : key, result)
  return result
}

function variables(value: string): string[] {
  return [...value.matchAll(interpolation)].map(match => match[1]).sort()
}

/** Compare semantic messages, allowing locales to have different plural branch counts. */
export function inspectResourceContract(reference: unknown, locales: Readonly<Record<string, unknown>>): ResourceContractIssue[] {
  const referenceLeaves = leaves(reference)
  const semanticReference = new Map<string, Set<string>>()
  for (const [key, value] of referenceLeaves) {
    const semantic = key.replace(pluralSuffix, '')
    const set = semanticReference.get(semantic) ?? new Set<string>()
    variables(value).forEach(variable => set.add(variable))
    semanticReference.set(semantic, set)
  }
  const issues: ResourceContractIssue[] = []
  for (const [key, value] of referenceLeaves) {
    if (value.length === 0) issues.push({ locale: 'reference', key, message: 'Message is empty.' })
  }
  for (const [locale, resource] of Object.entries(locales)) {
    const localeLeaves = leaves(resource)
    const semanticLocale = new Map<string, Set<string>>()
    for (const [key, value] of localeLeaves) {
      if (value.length === 0) issues.push({ locale, key, message: 'Message is empty.' })
      const semantic = key.replace(pluralSuffix, '')
      const set = semanticLocale.get(semantic) ?? new Set<string>()
      variables(value).forEach(variable => set.add(variable))
      semanticLocale.set(semantic, set)
    }
    for (const [key, required] of semanticReference) {
      const actual = semanticLocale.get(key)
      if (!actual) { issues.push({ locale, key, message: 'Missing semantic message.' }); continue }
      if ([...required].join('|') !== [...actual].sort().join('|')) {
        issues.push({ locale, key, message: `Interpolation variables differ: expected ${[...required].sort().join(', ')}, received ${[...actual].sort().join(', ')}.` })
      }
    }
    for (const key of semanticLocale.keys()) {
      if (!semanticReference.has(key)) issues.push({ locale, key, message: 'Unexpected semantic message.' })
    }
  }
  return issues
}
