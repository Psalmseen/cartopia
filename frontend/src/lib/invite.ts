/** The invite link someone opened to apply to sell: /sell/apply?invite=CODE. It is kept for the
 *  tab, because signing in or registering takes them to other pages first. */
const KEY = "cartopia_invite";

export function rememberInvite(): string | null {
  if (typeof window === "undefined") return null;
  const fromLink = new URLSearchParams(window.location.search).get("invite")?.trim();
  try {
    if (fromLink) sessionStorage.setItem(KEY, fromLink);
    return fromLink || sessionStorage.getItem(KEY);
  } catch {
    return fromLink || null;
  }
}

export function forgetInvite() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {}
}
