import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // In a frame of another site, clicks would count as coming from this page.
  headers: async () => [
    { source: "/:path*", headers: [{ key: "Content-Security-Policy", value: "frame-ancestors 'none'" }] },
  ],
};

export default nextConfig;
