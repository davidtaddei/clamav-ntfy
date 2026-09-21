// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  compatibilityDate: "2025-07-15",
  devtools: { enabled: true },
  ssr: false,
  css: ["~/assets/css/main.css"],
  app: {
    head: {
      title: "clamav-ntfy",
      meta: [
        {
          name: "description",
          content:
            "ClamAV scan console — status, results, quarantine, and database updates.",
        },
      ],
      link: [
        {
          rel: "preconnect",
          href: "https://fonts.googleapis.com",
        },
        {
          rel: "preconnect",
          href: "https://fonts.gstatic.com",
          crossorigin: "",
        },
        {
          rel: "stylesheet",
          href: "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Syne:wght@600;700;800&display=swap",
        },
      ],
    },
  },
  runtimeConfig: {
    apiTarget: process.env.CLAMAV_API_URL || "http://127.0.0.1:8080",
    public: {
      apiBase: process.env.NUXT_PUBLIC_API_BASE || "/api",
      pollMs: Number(process.env.NUXT_PUBLIC_POLL_MS || 2500),
    },
  },
})
