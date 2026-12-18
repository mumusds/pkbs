# Privacy policy

"pkbs 收藏" talks **only to the single server address you enter** — your own self-hosted pkbs instance (`kb serve`). The author of this add-on runs no server and receives none of your data. There is no analytics, no advertising and no third party.

## What is transmitted, and when

Data is sent only when you act (toolbar button, keyboard shortcut, context menu, or the vault page), and only to the address you entered:

1. **Website content**: the HTML of the page you save (scripts, styles, frames and event attributes are removed first), or the text you selected, or the image you save.
2. **Addresses and titles**: the URL of the page, link or image you save, the page title, and the note, category and tags you type.
3. **Vault contents**: ciphertext only. Encryption happens in the browser (libsodium: Argon2id, X25519, XChaCha20-Poly1305). The master password and the decrypted contents never leave the browser.

Every request carries the access token you entered, to authenticate to your own server.

## What stays in this browser

- The server address, access token and your settings: in extension storage (`storage.local`).
- The unlocked vault key: in session storage (memory only); cleared after 15 minutes of inactivity or when the browser closes.
- The vault public key: pinned on this device, to detect a replaced key on the server.

## What the add-on does not do

- It does not read the pages you visit in the background and does not record browsing history.
- Your data goes only to the address you entered. While saving a page, the add-on may re-request that page's own content from the site you are on (the page itself, the image you chose to save, the site icon), exactly as visiting the page does; it contacts nothing else.
- It does not collect anything for analytics or to identify you.

## After the data reaches the server

The server is yours. What it does with the content (for example, whether it passes it to a language model you configured to write a summary) is controlled by your settings on that server; see https://github.com/mumusds/pkbs .

## Contact

https://github.com/mumusds/pkbs/issues
