const upstream = new URL(process.env.SENTINELX_DASHBOARD_UPSTREAM || "http://127.0.0.1:5178");
if (!["http:", "https:"].includes(upstream.protocol) || upstream.username || upstream.password) {
  throw new Error("SENTINELX_DASHBOARD_UPSTREAM must be an HTTP(S) URL without credentials");
}

const assets = "index.html|app.js|data.js|live.js|fleet.js|x3d.js|style.css|favicon.svg|config.js";

export default {
  async redirects() {
    return [{ source: "/dashboard", destination: "/dashboard/index.html", permanent: false }];
  },
  async rewrites() {
    return [
      { source: `/dashboard/:asset(${assets.replaceAll(".", "\\.")})`, destination: `${upstream.href.replace(/\/?$/, "/")}:asset` },
    ];
  },
};
