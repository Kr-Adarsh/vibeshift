# Guide screenshot edits

Edited with the built-in imagegen tool. The seven guide images live in `static/assets/guide/` and are served at `/assets/guide/`. Unused raw screenshots were removed; the source paths below record the original edit inputs.

The following prompt was used for each original screenshot, substituting its filename and edit request below:

```text
Use case: precise-object-edit. Asset type: polished screenshot for a simple setup guide. Edit target: the attached existing screenshot. [EDIT REQUEST] Invariants: this is a real software screenshot, not a mockup; preserve the original pixels, UI geometry, typography, colors and exact wording within the retained crop. Change only crop/framing and specified privacy redactions. No decorative backgrounds, illustrations, extra callouts, invented text or recreated UI. Ensure any blurred content is baked into the final bitmap, not an overlay that could be removed.
```

## create-app.png

Source: `assets/create-app.png`

Crop away the browser toolbar and site navigation/profile at the top and empty right margin. Keep the Create app title, app details and complete redirect URI field. Improve framing and legibility without changing the original UI. Keep the exact redirect URI http://127.0.0.1:8888/callback readable. Do not add any fields not visible in the source.

## add-user.png

Source: `assets/add-user.png`

Crop away top site navigation and profile, keeping the VibeShift app heading, User Management tab, Add user form and existing user row. In the existing user row, keep only the first 3 characters of the name and email visible; irreversibly blur every remaining character, including email domain, strongly. Keep form placeholders Jane Doe and jane@example.com readable since these are examples.

## client-id.png

Source: `assets/client-id.png`

Crop to the VibeShift heading, Basic Information and User Management tabs, and Credentials card only; remove top navigation/profile and lower App scopes. Keep only the first four characters of the Client ID visible and irreversibly obscure every remaining character with a strong blur. Keep the Client secret fully obscured as already shown. Preserve all field labels and copy icon. No credential may remain recoverable.

## home.png

Source: `assets/home.png`

Crop tightly to the Set up your connection card and the two account cards. Remove the hero, header and footer. Preserve the exact UI wording, blank Client ID placeholder, redirect URI, buttons and layout. Do not add any new button.

## transfer.png

Source: `assets/transfer.png`

Crop tightly to the two account cards and TRANSFERRING progress card, removing header/footer and all empty surrounding space. In both account cards, keep only the first three characters of each display name and account ID visible; irreversibly strongly blur every remaining character. Preserve Read only / Receives music labels, progress bar and Keep the Python process running text exactly.

## connected.png

Source: `assets/connected.png`

Crop tightly to the TRANSFER COMPLETE results card only, removing both account cards, header and all outer whitespace. Preserve the exact displayed results and playlist links/track counts. Improve framing without inventing anything.

## if-you-get-this-error.png

Source: `assets/if-you-get-this-error.png`

Crop tightly to ONLY the orange Spotify returned 403 error banner, with a small warm off-white margin. Remove everything else in the screenshot, including all account cards, credentials, header, hero and setup card. Preserve the exact original error message and color. Output a simple wide horizontal banner.
