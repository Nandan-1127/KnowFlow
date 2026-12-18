// The backend's password rule (backend/app/schemas/auth.py): 8 to 128 characters, no composition rules.
// Length is counted in characters (code points), the same as the server. The server checks again on every set.
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;

export function passwordRules(password) {
  const length = [...password].length;
  const rules = [{ code: "min_length", label: `At least ${PASSWORD_MIN} characters`, met: length >= PASSWORD_MIN }];
  // The upper limit rarely matters, so it shows only once crossed.
  if (length > PASSWORD_MAX) rules.push({ code: "max_length", label: `At most ${PASSWORD_MAX} characters`, met: false, exceeded: true });
  return rules;
}

export const UNMET_POLICY_MESSAGE = `Your password must be ${PASSWORD_MIN} to ${PASSWORD_MAX} characters.`;
