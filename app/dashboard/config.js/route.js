export const dynamic = "force-dynamic";

export function GET() {
  const config = {
    apiUrl: process.env.SENTINELX_API_URL || "",
    supabaseUrl: process.env.SUPABASE_URL || "",
    supabaseKey: process.env.SUPABASE_PUBLISHABLE_KEY || "",
  };

  return new Response(`const CONFIG = ${JSON.stringify(config)};\n`, {
    headers: {
      "Content-Type": "application/javascript; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
