# Federated sign-in support — design

**Status:** approved for the manual (token-paste) path. The hosted-page path is blocked on
Settle Up authorising a domain.

## Problem

`SettleUpAPI.login()` calls Firebase `accounts:signInWithPassword`. Accounts created with
Google or Apple sign-in have no password on them, so that call can never succeed. Affected
users see a bare `invalid_auth` with no explanation.

Confirmed empirically against a real federated account:

```
accounts:createAuthUri → "signinMethods": ["apple.com", "google.com"]
```

No `password` method. The scope is federated sign-in generally, not Google alone.

## Approaches considered

| Approach | Verdict | Evidence |
|---|---|---|
| Email-link sign-in (`sendOobCode`, `EMAIL_SIGNIN`) | Rejected | `400 OPERATION_NOT_ALLOWED` — not enabled on Settle Up's project |
| `signInWithIdp` with our own Google OAuth client | Rejected | Firebase validates the ID token audience against clients registered to Settle Up's project |
| HA-served Firebase sign-in page | Rejected | Firebase checks the initiating origin against `authorizedDomains`; HA hostnames vary per user and are not listed |
| Hosted page on an authorised domain | **Preferred, blocked** | Needs Settle Up to add a hostname to `authorizedDomains` |
| Refresh-token paste | **Implementing now** | Works today; no third-party cooperation needed |

`localhost` is in Settle Up's `authorizedDomains`, which is what makes the hosted-page
approach viable at all once a domain is granted.

## Design

### Auth model

`ensure_token()` already branches on whether a refresh token is present:

```python
if not self.refresh_token:
    await self.login()
elif not self.id_token or time.time() >= self._token_expiry:
    await self._refresh_id_token()
```

Seeding `refresh_token` at construction therefore bypasses `login()` entirely, and
`_refresh_id_token()` already populates `user_id`. Federated support is an optional
constructor argument, not a second auth path.

`email` and `password` become optional. Exactly one of (email + password) or refresh_token
must be supplied; anything else is a programming error and raises `ValueError`.

### Config entry shapes

```
{api_key, email, password}      # password accounts, unchanged
{api_key, refresh_token}        # federated accounts
```

`unique_id` remains the Firebase `user_id` in both cases, so the account-identity checks on
reauth and reconfigure work unchanged.

### Config flow

`async_step_user` becomes a menu:

- **credentials** — the existing form, unchanged.
- **token** — API key + refresh token, with instructions for extracting it.

A menu rather than inferring the account type from a failed login: auto-detection would
spend a network call on every mistyped password and make the flow's behaviour depend on a
remote lookup.

Reauth routes to whichever step matches the stored data shape.

### Token extraction (documented, not automated)

1. Sign in at settleup.app in a desktop browser.
2. DevTools → Application → IndexedDB → `firebaseLocalStorageDb`.
3. Record `firebase:authUser:<apiKey>:[DEFAULT]` → `stsTokenManager.refreshToken`.

This is the weak point of the design: it needs a desktop browser and is user-hostile.
It exists because it is the only mechanism that works without third-party cooperation.
The hosted page replaces steps 2–3 with a copy button once a domain is authorised.

### Error handling

- Invalid or revoked token at setup → `invalid_token` on the form.
- Revocation later → `SettleUpAuthError` → `ConfigEntryAuthFailed` → reauth, unchanged.
- Refresh tokens do not expire by time, but are revoked by sign-out-everywhere and account
  changes. Occasional reauth is expected and normal.

### Security

`refresh_token` joins `TO_REDACT` in `diagnostics.py`. Omitting it would leak a live
credential into every diagnostics download.

## Testing

- `SettleUpAPI` seeded with a refresh token never calls `login()`.
- Constructing with neither auth method raises.
- Token config-flow success sets `unique_id` from `user_id`.
- Token config-flow failure surfaces `invalid_token`.
- Reauth routes to the step matching the entry's data shape.
- Diagnostics redacts `refresh_token`.

## Deliberately out of scope

- **Fetching the account email** (`accounts:lookup`) to title the entry. With
  `single_config_entry: true` there is only ever one entry, so the title carries little
  information. Entry title is a static string for token entries.
- **Provider detection on login failure** via `createAuthUri`. Worth doing — it turns a
  confusing `invalid_auth` into an accurate message — but it is independent of this change
  and belongs in its own PR.
