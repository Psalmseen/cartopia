/** Which cached data a notification says has changed, so open pages refresh at once. */
const AREAS: [RegExp, string[][]][] = [
  // A new message or decision on a report, and what it does to the order.
  [/^\/(account|seller)\/disputes\b/, [["disputes"], ["orders"]]],
  [/^\/(account|seller)\/returns\b/, [["returns"], ["orders"]]],
  [/^\/(account|seller)\/orders\b/, [["orders"], ["returns"], ["disputes"]]],
  [/^\/seller\/payouts\b/, [["seller", "payouts"]]],
  [/^\/inbox\b/, [["seller", "requests"], ["quote"]]],
];

export function changedBy(url: string): string[][] {
  return AREAS.find(([pattern]) => pattern.test(url))?.[1] ?? [];
}
