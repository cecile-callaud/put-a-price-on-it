# Put a Price On It

My agent, **Goldy**, is a pricing assistant for jewelry Maisons. If you give him a US retail price, he gives you a ready-to-sell shelf price for any market (available in the tools), with the current exchange rate, local sales tax and a clean rounding. The assistant can also give the value of the metal (available in the tools) contained in the jewel, given its weight, and the ratio between this value and the final price of the jewel.

## Why I built Goldy

I did my summer internship as a pricing analytics intern at Tiffany & Co., where my colleagues' daily tasks included finding the price of a jewel that was priced in USD and that we wanted to price globally. We used many Excel files with formulas, but didn't have a tool that used current exchange rates and other live data to compare our prices with changing rates. I wanted to try it with an AI agent. This is a personal project using only public data, not affiliated with Tiffany & Co. I built it to keep developing the skills I used during my internship and to test how AI agents can support the pricing team of a company.

## Tools explanation and remarks

- `get_exchange_rates`: live ECB exchange rates (Frankfurter API)
- `get_vat_rate`: sales tax included in shelf prices for a country (APIFreaks API)
- `round_price`: rounds to the price with the most zeros within 3% (e.g. 49,000 would be 50,000)
- `localize_price`: US price to local shelf price in one step (FX, tax, rounding), so that the computation is done in the code and Gemini doesn't mess it up
- `get_metal_cost`: value of the gold, silver or platinum given the quantity (gold-api.com)

- The math stays in the code so Gemini doesn't mess it up (e.g. On the first test, Gemini priced a $4,000 ring at €4,000 in France instead of €4,200 by doing the multiplication itself). 
- US prices exclude sales tax while European prices include VAT, so the tools always separate the two.
- No guessing: a price without a currency/exact country to convert to isn't assumed to be any currency (not even USD), and a vague region is not considered one of its countries (e.g. "euros" isn't treated as a country, since VAT differs across the eurozone: Goldy has to ask).

## Sample queries

1. My ring is USD 4,000, please price it for France, Japan and the UK.
2. A 5g 18k gold ring sells for USD 2,500. How much of the price is the value of gold?
3. Hey, what's a $4,000 ring in euros?
(For the last one, Goldy should ask you which country before giving the price post-VAT as it varies in the eurozone)

## Run locally

Set `APIFREAKS_API_KEY` (free key at apifreaks.com), run `gcloud auth application-default login`, then `uv run app.py` and open http://localhost:8000.

## Setup

1. A GCP project with billing and the Agent Platform API enabled
   (older docs and the endpoint itself still call it Vertex AI)
2. `gcloud auth application-default login`. The app uses your gcloud default
   project, so run `gemini-hello-world` first to check it.
3. `uv run app.py`, then open http://localhost:8000

