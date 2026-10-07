"""The tools the harness can run, and the JSON that describes them to the model."""

import json
import os #I have a key for VAT rates
import requests

#Exchange rates from the European Central Bank (free, no API key).
FX_URL = "https://api.frankfurter.app/latest"

#Live precious metal spot prices in US$ (free, no API key).
METAL_URL = "https://api.gold-api.com/price"

#APIFreaks gives VAT rates for most countries. Needs a free API key in APIFREAKS_API_KEY.
VAT_URL = "https://api.apifreaks.com/v1.0/vat/rates/country"

TAX_EXCLUSIVE = {"US": "USD", "CA": "CAD"} #Markets excluding sales tax

#Max change accepted when rounding a price (3%).
MAX_ROUNDING_CHANGE = 0.03

#Metal names the user may say -> symbols used by gold-api.com.
METALS = {"gold": "XAU", "silver": "XAG", "platinum": "XPT", "palladium": "XPD"}

#Metal prices are quoted per troy ounce.
TROY_OUNCE_G = 31.1035

# Words that name a currency or a region, not a single country.
NOT_A_COUNTRY = {"euro", "euros", "eur", "€", "europe", "eurozone", "eu", "asia", "emea", "apac"}

def get_exchange_rates(base: str = "USD") -> str:
    """Today's exchange rates from 1 unit of base currency to every currency."""
    try:
        data = requests.get(FX_URL, params={"from": base.upper()}, timeout=10).json()
    except requests.RequestException as e:
        #API down or too slow.
        return json.dumps({"error": f"Exchange rate service failed: {e}. Try again later."})

    if "rates" not in data:
        #Unknown code, or a currency the European Central Bank does not have.
        return json.dumps({
            "error": f"Currency '{base}' is not available. It may be a typo or a currency the ECB doesn't have. Use an ISO code like USD, EUR, GBP or JPY, or tell the user this currency is not covered."
        })

    return json.dumps({"base": base.upper(), "date": data["date"], "rates": data["rates"]})

def get_vat_rate(country: str) -> str:
    """Get the standard VAT rate for a country."""
    code = country.upper()
    if code in TAX_EXCLUSIVE:
        #Shown prices in there never include sales tax.
        return json.dumps({"country": code, "currency": TAX_EXCLUSIVE[code], "tax_included_in_price": 0.0, "note": "Shown prices here exclude sales tax, which varies by state or province."})

    api_key = os.environ.get("APIFREAKS_API_KEY")
    if not api_key:
        return json.dumps({"error": "VAT service is not configured (missing API key). "
                                    "Tell the user VAT rates are unavailable right now."})

    try:
        data = requests.get(VAT_URL, params={"country": code},
                            headers={"X-apiKey": api_key}, timeout=10).json()
    except requests.RequestException as e:
        return json.dumps({"error": f"VAT service failed: {e}. Try again later."})

    if not isinstance(data, list) or not data:
        # Unknown code, a region like "Europe", or an API problem (e.g. no credits left).
        return json.dumps({
            "error": f"No VAT rate found for '{country}' (service replied: {data}). Use a 2-letter ISO country code like FR, GB or JP. If the user named a region like 'Europe', ask which country they mean."
        })

    rate = data[0]
    return json.dumps({"country": code, "currency": rate.get("currency"), "tax_included_in_price": rate.get("standard_rate")})

def round_price(price: float) -> str:
    """Round a raw price to the roundest number (most zeros) within 3% of it."""
    if price <= 0:
        return json.dumps({"error": f"Price must be a positive number, got {price}. "
                                    "Ask the user for a valid price."})

    for step in [1_000_000, 100_000, 10_000, 1_000, 100, 10, 1]:
        rounded = round(price / step) * step
        if rounded > 0 and abs(rounded - price) / price <= MAX_ROUNDING_CHANGE:
            return json.dumps({"raw_price": price, "rounded_price": rounded})

    return json.dumps({"raw_price": price, "rounded_price": round(price)})

def localize_price(usd_price: float, country: str, market_as_written: str) -> str:
    """Turn a US retail price into a local 'ready to sell' price: FX, then tax, then rounding."""
    
    if any(word in NOT_A_COUNTRY for word in market_as_written.lower().split()):
        return json.dumps({"error": f"'{market_as_written}' is a currency or region, not a country, and sales tax differs between countries. Ask the user which country they mean."})
    
    if usd_price <= 0:
        return json.dumps({"error": f"US price must be a positive number, got {usd_price}. "
                                    "Ask the user for a valid US retail price."})

    vat = json.loads(get_vat_rate(country))
    if "error" in vat:
        return json.dumps(vat)

    fx = json.loads(get_exchange_rates("USD"))
    if "error" in fx:
        return json.dumps(fx)

    currency = vat["currency"]
    rate = 1.0 if currency == "USD" else fx["rates"].get(currency)
    if rate is None:
        return json.dumps({"error": f"No exchange rate for {currency} ({country}). "
                                    "Tell the user this market's currency is not covered."})

    raw = usd_price * rate * (1 + vat["tax_included_in_price"])
    rounded = json.loads(round_price(raw))["rounded_price"]

    return json.dumps({
        "country": vat["country"],
        "currency": currency,
        "us_price_usd": usd_price,
        "fx_rate": rate,
        "tax_included": vat["tax_included_in_price"],
        "raw_local_price": round(raw, 2),
        "shelf_price": rounded,
        "fx_date": fx["date"],
    })

def get_metal_cost(metal: str, purity: float, weight_g: float, retail_price_usd: float = 0) -> str:
    """Get today's value, in USD, of the metal in a piece of jewelry."""
    symbol = METALS.get(metal.lower())
    if not symbol:
        return json.dumps({"error": f"Unknown metal '{metal}'. Use one of {list(METALS)}."})
    if not 0 < purity <= 1000:
        return json.dumps({"error": f"Purity {purity} is not valid. Purity is in thousandths: 750 for 18k gold, 585 for 14k, 950 for platinum, 925 for sterling silver."})
    if not 0 < weight_g <= 1000:
        return json.dumps({"error": f"Weight {weight_g} g looks wrong for jewelry. Check with the user that the weight is in grams."})

    try:
        data = requests.get(f"{METAL_URL}/{symbol}", timeout=10).json()
    except requests.RequestException as e:
        return json.dumps({"error": f"Metal price service failed: {e}. Try again later."})
    if "price" not in data:
        return json.dumps({"error": f"Metal price service gave no price (replied: {data}). Try again later."})

    price_per_gram = data["price"] / TROY_OUNCE_G
    metal_cost = price_per_gram * purity / 1000 * weight_g
    result = {
        "metal": metal.lower(),
        "purity": purity,
        "weight_g": weight_g,
        "spot_price_usd_per_gram": round(price_per_gram, 2),
        "metal_cost_usd": round(metal_cost, 2),
    }
    if retail_price_usd > 0:
        result["metal_share_of_price"] = round(metal_cost / retail_price_usd, 3)
        result["price_to_metal_multiple"] = round(retail_price_usd / metal_cost, 2)
    return json.dumps(result)

# What the model sees: the "set notes" in the screenplay.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_exchange_rates",
            "description": (
                "Get today's exchange rates from 1 unit of a base currency (usually USD) to every currency published by the European Central Bank. Use it whenever a price must be converted between currencies."),
            "parameters": {
                "type": "object",
                "properties": {
                    "base": {
                        "type": "string",
                        "description": "ISO code of the currency to convert from, e.g. 'USD' or 'EUR'. Defaults to USD.",
                    },
                },
            },
        },
    },

    {
        "type": "function",
        "function": {
            "name": "get_vat_rate",
            "description": (
                "Get the sales tax (VAT) included in shelf prices for a country, and its local currency. Use it whenever a price must be shown as a local shelf price."),
            "parameters": {
                "type": "object",
                "properties": {
                    "country": {
                        "type": "string",
                        "description": "2-letter ISO code of a country the user explicitly named, e.g. 'FR', 'GB', 'JP'. A currency or region ('euros', 'Europe') is NOT a country: do not call this tool, ask the user which country instead. Never pick a default country.",
                    },
                },
                "required": ["country"],
            },
        },
    },

    {
        "type": "function",
        "function": {
            "name": "round_price",
            "description": (
                "Round a raw price to a clean luxury shelf price: the roundest number (most zeros) within 3 percent of the raw price, like 49,000 -> 50,000 or 4,248.53 -> 4,200. Works for any currency. Use it as the last step before showing any calculated price to the user."),
            "parameters": {
                "type": "object",
                "properties": {
                    "price": {
                        "type": "number",
                        "description": "The raw price to round, as a number without currency symbol, e.g. 4248.53.",
                    },
                },
                "required": ["price"],
            },
        },
    },

    {
        "type": "function",
        "function": {
            "name": "localize_price",
            "description": (
                "Turn a US retail price into a local 'ready-to-sell' price for one country, in one step: converts with today's exchange rate, adds the tax included in local shelf prices, and rounds to a clean price. Always use this tool to price a product in another country, instead of doing the math yourself. Call it once per country."),
            "parameters": {
                "type": "object",
                "properties": {
                    "usd_price": {
                        "type": "number",
                        "description": "US retail price in USD, before sales tax, e.g. 4000.",
                    },
                    "country": {
                        "type": "string",
                        "description": (
                            "2-letter ISO code of a country the user explicitly named, e.g. 'FR', 'GB', 'JP'. "
                            "A currency or region ('euros', 'Europe') is NOT a country: do not call this "
                            "tool, ask the user which country instead. Never pick a default country."
                        ),
                    },
                    "market_as_written": {
                        "type": "string",
                        "description": "The user's exact words for the market, copied verbatim, e.g. 'France', 'in euros', 'Japan'.",
                    },
                },
                "required": ["usd_price", "country", "market_as_written"],
            },
        },
    },

 {
        "type": "function",
        "function": {
            "name": "get_metal_cost",
            "description": (
                "Get today's value, in USD, of the precious metal in a piece of jewelry, from live spot prices. Use it to check how much of a retail price is raw material."),
            "parameters": {
                "type": "object",
                "properties": {
                    "metal": {
                        "type": "string",
                        "description": "One of 'gold', 'silver', 'platinum', 'palladium'.",
                    },
                    "purity": {
                        "type": "number",
                        "description": (
                            "Purity in thousandths, NOT karats. Convert karats first: 24k = 1000, 22k = 916, 18k = 750, 14k = 585, 9k = 375. Platinum is usually 950, sterling silver 925."
                        ),
                    },
                    "weight_g": {
                        "type": "number",
                        "description": "Weight of the metal in grams, e.g. 5.",
                    },
                    "retail_price_usd": {
                        "type": "number",
                        "description": "Optional US retail price of the piece, to get the metal's share of the price.",
                    },
                },
                "required": ["metal", "purity", "weight_g"],
            },
        },
    },

]


# What the harness runs: tool name -> Python function.
TOOL_MAP = {
    "get_exchange_rates": get_exchange_rates,
    "get_vat_rate": get_vat_rate,
    "round_price": round_price,
    "localize_price": localize_price,
    "get_metal_cost": get_metal_cost,
}


def run_tool(name: str, args: dict) -> str:
    """Run one tool call. Models invent tool names and arguments; never let that crash the loop."""
    if name not in TOOL_MAP:
        return json.dumps({"error": f"Unknown tool '{name}'. Available: {list(TOOL_MAP)}"})
    try:
        return TOOL_MAP[name](**args)
    except TypeError as e:
        return json.dumps({"error": f"Bad arguments for {name}: {e}"})
