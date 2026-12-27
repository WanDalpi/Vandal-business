# VANDAL web app setup

## UI route

The same-origin dashboard is served at `/app`. It includes Auth0 login, a company selector, Google Workspace and Microsoft 365 connection cards, disconnect controls, and a read-only “Ask VANDAL” panel for company owners/admins.

## Auth0 configuration required

The browser must use a dedicated Auth0 **Single Page Application** client. Do not put a client secret in the browser and do not reuse a confidential client secret.

Set these values in the backend environment:

- `VANDAL_PUBLIC_CLIENT_ID`: the public Client ID of the Auth0 SPA application.
- `OIDC_ISSUER`: the existing Auth0 issuer URL.
- `OIDC_AUDIENCE`: the API audience expected by the backend.
- `OIDC_ALLOWED_CLIENT_IDS`: include the SPA Client ID while preserving any other approved client IDs.

In the Auth0 SPA application settings, add the deployed VANDAL origin and `/app` to:

- Allowed Callback URLs: `https://YOUR_VANDAL_HOST/app`
- Allowed Logout URLs: `https://YOUR_VANDAL_HOST/app`
- Allowed Web Origins: `https://YOUR_VANDAL_HOST`

Enable the Google/Microsoft social or enterprise login connections in Auth0 if they should appear on the Universal Login page. This is separate from connecting a company's Gmail/Drive or Outlook/OneDrive data accounts inside VANDAL.

The SPA uses the Auth0 SPA SDK Authorization Code + PKCE flow and keeps its token cache in memory rather than localStorage. The backend validates every access token and enforces company permissions. If the browser cannot silently restore the Auth0 session after a provider consent redirect, the user may need to sign in again.

## Integration connection flow

The dashboard calls the UI-friendly `authorize-url` endpoint, receives an authorization URL and redirects the browser to the provider. The provider callback returns to the backend; once `VANDAL_PUBLIC_CLIENT_ID` is configured, successful consent redirects to `/app?connected=provider`.

Provider client IDs, client secrets, OAuth tokens and refresh tokens remain server-side. The frontend receives only connection status and source metadata.

## Current limitations

- The UI is implemented in the repository but has not been deployed or tested against a live Auth0 SPA client.
- The public SPA Client ID and Auth0 allowed URLs still need to be configured by the account owner.
- Google/Microsoft provider credentials and consent verification still need live sandbox validation.
- The dashboard does not yet support selecting among multiple accounts for the same provider; VANDAL withholds that provider's agent tools rather than guessing.
- OneDrive search is currently limited to the first 100 recent root-folder items.
