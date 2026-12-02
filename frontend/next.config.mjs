const backend = (process.env.CAMPUS_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export default {
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  distDir: process.env.CAMPUS_NEXT_DIR || ".next",
  async rewrites() {
    return [
      { source: "/api/:path*", destination: backend + "/api/:path*" },
      { source: "/photos/:path*", destination: backend + "/photos/:path*" },
    ];
  },
};
