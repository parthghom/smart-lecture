/**
 * Derive a human-friendly display name from the authenticated Supabase user.
 *
 * Resolution order:
 *   1. user_metadata.full_name  — set by Google (and most OAuth providers)
 *   2. user_metadata.name       — common alternative claim
 *   3. local part of the email  — the sensible fallback for email/password users
 *   4. "there"                  — last resort, so the greeting never renders blank
 *
 * This exists so no component ever hardcodes a person's name. Both the
 * dashboard greeting and the sidebar account block resolve the name from the
 * same authenticated user object.
 */
export function getDisplayName(user) {
  if (!user) return "there";

  const metadata = user.user_metadata || {};
  const fromMetadata = (metadata.full_name || metadata.name || "").trim();
  if (fromMetadata) return fromMetadata;

  const email = (user.email || "").trim();
  if (email) return email.split("@")[0];

  return "there";
}
