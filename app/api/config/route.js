export const dynamic = "force-dynamic";

export function GET() {
  const config = {
    apiUrl: process.env.SENTINELX_API_URL || "",
    supabaseUrl: process.env.SUPABASE_URL || "",
    supabaseKey: process.env.SUPABASE_PUBLISHABLE_KEY || "",
  };

  return Response.json(config, {
    headers: {
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
