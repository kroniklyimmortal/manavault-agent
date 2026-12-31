# Silver City Games prices

A daily copy of the Magic singles in stock at [Silver City Games](https://silvercitygames.ca), for the ManaVault app.

- **`prices.json`**: every card in stock: name, set (Scryfall code), collector number, lowest and highest price (CAD
  cents), stock, finishes and conditions, and the exact product page. `v` holds exact prices per finish and condition
  where known (filled in gradually, up to 1,500 cards a day).
- **`history/YYYY-MM.csv`**: one line for each card whose price or stock changed that day (an empty price and `0`
  means it sold out).

How it's read (`crawl.py`, run daily by `.github/workflows/silvercity.yml`): only pages the store's
[robots.txt](https://silvercitygames.ca/robots.txt) allows, one at a time, a few seconds apart, with an honest
User-Agent. It reads the store's set pages (48 cards each) and a capped number of single-card pages. Prices are the
store's own and can change at any time; check the store before buying.
