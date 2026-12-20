"""
Drop-in flight search tool for the LangGraph travel planner.
Place this file at:
E:\Multi_Agent_AI_Travel_Planning\tools\flight_tool.py
"""
import os
import re
import requests
from dotenv import load_dotenv
load_dotenv()

API_KEY = os.getenv("AVIATIONSTACK_API_KEY")
FLIGHTS_URL = "https://api.aviationstack.com/v1/flights"
REQUEST_TIMEOUT = 20

# City name -> IATA code
AIRPORTS = {
    "bengaluru": "BLR", "bangalore": "BLR",
    "delhi": "DEL", "new delhi": "DEL",
    "mumbai": "BOM", "bombay": "BOM",
    "hyderabad": "HYD",
    "chennai": "MAA", "madras": "MAA",
    "kolkata": "CCU", "calcutta": "CCU",
    "pune": "PNQ",
    "ahmedabad": "AMD",
    "jaipur": "JAI",
    "kochi": "COK", "cochin": "COK",
    "thiruvananthapuram": "TRV", "trivandrum": "TRV",
    "goa": "GOI",
    "mangaluru": "IXE", "mangalore": "IXE",
    "lucknow": "LKO",
    "chandigarh": "IXC",
    "varanasi": "VNS",
    "srinagar": "SXR",
    "leh": "IXL", "ladakh": "IXL",
    "indore": "IDR",
    "bhopal": "BHO",
    "nagpur": "NAG",
    "patna": "PAT",
    "guwahati": "GAU",
    "bagdogra": "IXB",
    "dehradun": "DED",
}

# Cities with no commercial airport -> nearest city WITH an airport
NEARBY_AIRPORTS = {
    "mysuru": ("Bengaluru", "BLR"), "mysore": ("Bengaluru", "BLR"),
    "coorg": ("Mangaluru", "IXE"), "madikeri": ("Mangaluru", "IXE"),
    "pondicherry": ("Chennai", "MAA"), "puducherry": ("Chennai", "MAA"),
    "hampi": ("Bengaluru", "BLR"),
    "agra": ("Delhi", "DEL"),
    "rishikesh": ("Dehradun", "DED"), "haridwar": ("Dehradun", "DED"),
    "shimla": ("Chandigarh", "IXC"),
    "manali": ("Delhi", "DEL"),
    "darjeeling": ("Bagdogra", "IXB"), "gangtok": ("Bagdogra", "IXB"),
    "puri": ("Bhubaneswar", "BBI"), "konark": ("Bhubaneswar", "BBI"),
    "shirdi": ("Mumbai", "BOM"),
    "ajmer": ("Jaipur", "JAI"), "pushkar": ("Jaipur", "JAI"),
    "rishikesh": ("Dehradun", "DED"),
}

# If no flights from this airport, suggest these bigger hubs as alternatives
ALTERNATE_HUBS = {
    "PNQ": [("Mumbai", "BOM", "~3 hrs by train/road")],
    "IXC": [("Delhi", "DEL", "~4 hrs by road")],
    "JAI": [("Delhi", "DEL", "~5 hrs by road/train")],
    "IDR": [("Mumbai", "BOM", "~6 hrs by train"), ("Delhi", "DEL", "~8 hrs")],
    "BHO": [("Delhi", "DEL", "~7 hrs by train")],
    "NAG": [("Mumbai", "BOM", "~8 hrs by train")],
    "DED": [("Delhi", "DEL", "~6 hrs by road")],
    "IXB": [("Kolkata", "CCU", "~4 hrs by road")],
    "IXL": [("Delhi", "DEL", "~1 hr by flight")],
}


def _extract_departure_city(query: str):
    text = query.strip()
    patterns = [
        r"\bdeparture\s+city\s*:\s*([A-Za-z][A-Za-z .'-]*)",
        r"\bdepart(?:ing)?\s+from\s+([A-Za-z][A-Za-z .'-]*)",
        r"\bfrom\s+([A-Za-z][A-Za-z .'-]*)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" .,!?:;")
            candidate = re.split(
                r"\b(for|to|on|with|under|within|and|including)\b",
                candidate, maxsplit=1, flags=re.IGNORECASE,
            )[0].strip(" .,!?:;")
            if candidate:
                return candidate
    return None


def has_departure_city(query: str) -> bool:
    """Public helper: returns True if the query mentions a departure city."""
    return _extract_departure_city(query) is not None


def _resolve_airport(city: str):
    normalized = city.lower().strip()
    if re.fullmatch(r"[A-Za-z]{3}", city.strip()):
        return city.strip().upper(), f"Departure airport code: {city.strip().upper()}"
    if normalized in AIRPORTS:
        code = AIRPORTS[normalized]
        return code, f"{city.title()} ({code})"
    if normalized in NEARBY_AIRPORTS:
        nearby_city, code = NEARBY_AIRPORTS[normalized]
        return code, (
            f"No commercial airport in {city.title()}. "
            f"Using nearby {nearby_city} ({code}) instead."
        )
    return None, (
        f"I couldn't identify an airport for '{city}'. "
        "Please provide a nearby airport city or its 3-letter IATA code "
        "(for example, Bengaluru or BLR)."
    )


def _destination_airport(query: str):
    text = query.lower()
    destination_terms = [
        (r"\b(ladakh|leh)\b", "IXL", "Leh, Ladakh"),
        (r"\b(delhi|new delhi)\b", "DEL", "Delhi"),
        (r"\b(mumbai|bombay)\b", "BOM", "Mumbai"),
        (r"\b(bengaluru|bangalore)\b", "BLR", "Bengaluru"),
        (r"\b(hyderabad)\b", "HYD", "Hyderabad"),
        (r"\b(chennai|madras)\b", "MAA", "Chennai"),
        (r"\b(kolkata|calcutta)\b", "CCU", "Kolkata"),
        (r"\b(jaipur)\b", "JAI", "Jaipur"),
        (r"\b(kochi|cochin)\b", "COK", "Kochi"),
        (r"\b(goa)\b", "GOI", "Goa"),
        (r"\b(srinagar)\b", "SXR", "Srinagar"),
    ]
    for pattern, code, label in destination_terms:
        if re.search(pattern, text):
            return code, label
    return None, None


def search_flights(query: str) -> str:
    if not API_KEY:
        return "Flight search is not configured: AVIATIONSTACK_API_KEY is missing from .env."

    departure_city = _extract_departure_city(query)
    if not departure_city:
        return (
            "I need your departure city to search for relevant flights. "
            "Please enter your trip like: 'Plan an 8-day trip to Ladakh from Bengaluru'."
        )

    dep_code, departure_message = _resolve_airport(departure_city)
    if not dep_code:
        return departure_message

    arr_code, destination_label = _destination_airport(query)
    if not arr_code:
        return (
            "I identified your departure airport, but couldn't identify the "
            "destination airport. Please include the destination city or "
            "its 3-letter IATA code."
        )

    params = {
        "access_key": API_KEY,
        "dep_iata": dep_code,
        "arr_iata": arr_code,
        "limit": 5,
    }
    try:
        response = requests.get(FLIGHTS_URL, params=params, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        return f"Flight API request failed: {exc}"
    except ValueError:
        return "Flight API returned a response that was not valid JSON."

    if payload.get("error"):
        error_info = payload["error"]
        message = error_info.get("message", str(error_info))
        return f"AviationStack API error: {message}"

    flights_data = payload.get("data") or []

    if not flights_data:
        # Build a helpful "no flights" message with nearby-hub suggestions
        base_msg = (
            f"No direct flight records were found for "
            f"{dep_code} → {arr_code} ({destination_label}). "
            "This doesn't mean the route doesn't exist — it just means our "
            "live API didn't return matches right now."
        )
        if dep_code in ALTERNATE_HUBS:
            suggestions = ALTERNATE_HUBS[dep_code]
            lines = ["\n💡 Try departing from a nearby bigger airport instead:"]
            for city, code, distance in suggestions:
                lines.append(f"   • {city} ({code}) — {distance}")
            lines.append(
                "\nYou can re-run your query like: "
                f"'{query} from {suggestions[0][0]}'"
            )
            return base_msg + "\n".join(lines)
        return base_msg

    results = [
        f"Flight search: {departure_message} → {destination_label} ({arr_code})",
        "Note: These are records returned by AviationStack, not guaranteed bookable fares.",
    ]
    for item in flights_data[:5]:
        airline = (item.get("airline") or {}).get("name") or "Unknown airline"
        flight_info = item.get("flight") or {}
        flight_number = flight_info.get("iata") or flight_info.get("number") or "N/A"
        departure = item.get("departure") or {}
        arrival = item.get("arrival") or {}
        dep_airport = departure.get("airport") or dep_code
        arr_airport = arrival.get("airport") or arr_code
        dep_time = departure.get("scheduled") or "Time unavailable"
        arr_time = arrival.get("scheduled") or "Time unavailable"
        status = item.get("flight_status") or "Unknown"
        results.append(
            f"\nAirline: {airline}"
            f"\nFlight: {flight_number}"
            f"\nDeparture: {dep_airport} ({dep_code})"
            f"\nDeparture time: {dep_time}"
            f"\nArrival: {arr_airport} ({arr_code})"
            f"\nArrival time: {arr_time}"
            f"\nStatus: {status}\n"
        )
    return "\n".join(results)