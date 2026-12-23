// Session credentials live only in memory and are never attached to /predict.
let session = null,
  refreshing = null;
export function apiURL(path) {
  const base = new URL(window.DERMAGUARD_API_BASE_URL || location.origin);
  const url = new URL(path, base.origin);
  if (url.origin !== base.origin) throw Error("Unsupported service address.");
  return url.href;
}
async function action(name, body, token) {
  const headers = body ? { "Content-Type": "application/json" } : {};
  if (token) headers.Authorization = "Bearer " + token;
  const res = await fetch(apiURL("/api/v2/auth/" + name), {
    method: "POST",
    headers,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
  });
  if (!res.ok)
    throw Error(
      res.status === 401
        ? "Credentials were rejected or expired."
        : "Account service unavailable.",
    );
  return res.status === 204 ? null : res.json();
}
function accept(data, email) {
  if (!data?.access_token || !data.refresh_token)
    throw Error("A verified session was not returned.");
  session = {
    email,
    access: data.access_token,
    refresh: data.refresh_token,
    expires: Date.now() + 1000 * (data.expires_in || 3600),
  };
}
export async function bearer() {
  if (!session) return null;
  if (session.expires - Date.now() < 30000) {
    if (!refreshing) {
      const old = session;
      refreshing = action("refresh", { refresh_token: old.refresh })
        .then((data) => {
          if (session === old) accept(data, old.email);
        })
        .catch((e) => {
          if (session === old) session = null;
          throw e;
        })
        .finally(() => {
          refreshing = null;
        });
    }
    await refreshing;
  }
  return session?.access;
}
export const auth = {
  async session() {
    return (await bearer()) ? { email: session.email } : null;
  },
  async login(fields) {
    accept(await action("login", fields), fields.email);
  },
  async register(fields) {
    const result = await action("register", fields);
    if (!result?.confirmation_required) accept(result, fields.email);
  },
  async logout() {
    await action("logout", null, await bearer());
    session = null;
  },
};
