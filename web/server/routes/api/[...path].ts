export default defineEventHandler(async (event) => {
  const config = useRuntimeConfig()
  const target = String(config.apiTarget).replace(/\/$/, "")
  const fullPath = event.path || "/"
  const stripped = fullPath.replace(/^\/api/, "") || "/"
  const url = `${target}${stripped}`
  return proxyRequest(event, url)
})
