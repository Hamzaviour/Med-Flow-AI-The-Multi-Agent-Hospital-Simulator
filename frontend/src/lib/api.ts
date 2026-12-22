export const API_URL = process.env.NEXT_PUBLIC_MEDFLOW_API_URL ?? "http://127.0.0.1:8100";
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws";
const API_KEY = process.env.NEXT_PUBLIC_MEDFLOW_API_KEY ?? "dev-medflow-key";

export async function get<T = unknown>(path: string): Promise<T> {
  const res = await fetch(API_URL + path, { cache: "no-store" });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export async function post<T = unknown>(path: string, body: unknown = {}): Promise<T> {
  const res = await fetch(API_URL + path, {
    method: "POST",
    headers: { "content-type": "application/json", "X-MedFlow-Key": API_KEY },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail ?? `${res.status}`);
  return data as T;
}
