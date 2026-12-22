// The page that is open can describe its state for issue reports. The report dialog asks
// for it when it opens, so nothing has to be stored while the user browses.
let provider = null

export function setIssueContextProvider(buildContext) {
  provider = buildContext
  return () => {
    if (provider === buildContext) provider = null
  }
}

export function getIssueContext() {
  try {
    return provider?.() ?? null
  } catch {
    return null
  }
}
