/** How close to the end still counts as reading the newest message. */
const NEAR_END = 80;

type Scroller = Pick<HTMLElement, "scrollTop" | "scrollHeight" | "clientHeight">;

/**
 * Should a chat thread keep following new content after this scroll event?
 * Being far from the end isn't enough to stop: a photo loading just after we
 * scrolled down leaves us there too. Only moving up means the reader left.
 */
export function followsNewest(el: Scroller, previousTop: number, following: boolean): boolean {
  if (el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_END) return true;
  return el.scrollTop < previousTop ? false : following;
}
