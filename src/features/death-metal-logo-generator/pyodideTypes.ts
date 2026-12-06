/**
 * The small part of the Pyodide API this app uses. Pyodide is loaded from the CDN at runtime and
 * is not an npm dependency, so its own type definitions are not available here.
 */

export interface PyodideApi {
  readonly version: string
  loadPackage(names: string | string[], options?: {
    messageCallback?: (message: string) => void
    errorCallback?: (message: string) => void
  }): Promise<unknown>
  runPython(code: string): unknown
  readonly FS: {
    mkdirTree(path: string): void
    writeFile(path: string, data: string | Uint8Array): void
  }
  readonly globals: {
    get(name: string): unknown
  }
}

export interface PyodideModule {
  loadPyodide(options?: { indexURL?: string }): Promise<PyodideApi>
}
