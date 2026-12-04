import { FIXTURE_RUN_ID } from "./fixture";

/**
 * What a member's response must never carry (decision 0038, point 4): the run id, the estimate version and the build's identifiers. Tests only. The guard
 * looks for the key names, and for the internal build's values under any key, so a renamed key or a value moved elsewhere in the response still fails.
 */
export const IDENTIFIER_KEYS = /runId|buildId|mainSha|estimateVersion|tierNotesSha256/;
export const IDENTIFIER_VALUES = [FIXTURE_RUN_ID, "estimate-fixture", "0".repeat(64)];

export function leakedIdentifier(text: string): string | null {
  return text.match(IDENTIFIER_KEYS)?.[0] ?? IDENTIFIER_VALUES.find((v) => text.includes(v)) ?? null;
}
