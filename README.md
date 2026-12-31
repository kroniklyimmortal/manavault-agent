# ManaVault agent profile

ManaVault is a personal Magic: The Gathering collection app for Android.

This repository holds only its public agent profile (`.well-known/ucp`), which stores using Shopify's Universal Commerce
Protocol read to see who is asking. ManaVault uses it to look up price and stock for cards its owner has:

- read-only catalogue lookups (search and product detail), never carts or checkout;
- at most once a day per card, one request at a time;
- it slows down when a store answers 429 and follows Retry-After;
- every card links back to the store's own product page.
- every request is signed (HTTP Message Signatures, ES256); the public key is in the profile's `keys`.

## Silver City Games prices

`silvercity/` holds a daily copy of Silver City Games' Magic singles in stock (prices in CAD, stock, links), made by a
scheduled job; see [silvercity/README.md](silvercity/README.md).
