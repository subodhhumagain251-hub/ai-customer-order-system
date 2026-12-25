import json
from pathlib import Path
from dotenv import load_dotenv
from groq import Groq

from database import get_all_products

env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path)
client = Groq()


def extract_order_from_txt(message: str) -> dict:
    products = get_all_products()
    catalog_names = [p["name"] for p in products]

    system_prompt = f"""You are an automated customer service assistant for an online store in Nepal.
Our store sells these exact products: {catalog_names}

The customer message may be in English, Nepali, or Romanized Nepali (e.g., 'dai 2 ta hoodie pathaidinu na', 'mero naam Bikash ho', 'kasari ho yesko price', 'dui ota chahiyo').
Translate number words in Nepali (e.g., 'ek'/'yeuta'=1, 'dui'/'duita'=2, 'tin'=3) into integer numbers.

Analyze the customer message. You must respond ONLY with a raw JSON object with these exact keys:
- "intent": string — must be ONLY one of:
    "ORDER" (customer is explicitly confirming/placing an order to be delivered or packed, e.g., 'pathaidinu', 'order gardinu', 'linchu')
    "INCOMPLETE" (customer wants to buy, but forgot to name the specific product)
    "INQUIRY" (customer is asking a question about price, discount, availability, or greeting)
- "is_order": boolean (true ONLY if intent is "ORDER", otherwise false)
- "customer": string (the customer's name, or "Customer" if not mentioned)
- "product": string (the exact product name from our catalog if it matches, otherwise the item they asked for, or "" if not an order)
- "quantity": integer (number of items as an integer, default to 1 if not specified)

IMPORTANT PRIORITY RULE:
If the customer asks a question (like 'kasari ho', 'kati parcha', 'price k ho', 'available cha?', or uses a question mark '?'), intent MUST be "INQUIRY", NOT "ORDER", even if they mentioned a product name or number!

Do not add any explanation or markdown formatting. Output pure JSON only."""
    try:      
        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": str(message)},
        ],
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        data = json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"Error during AI extraction: {e}")
        return {
            "intent": "ERROR",
            "is_order": False,
            "customer": "Customer",
            "product": "",
            "quantity": 0,
            "error":str(e)

        }
    
    intent = str(data.get("intent") or "INQUIRY").strip().upper()
    if intent not in ("ORDER","INQUIRY","INCOMPLETE"):
        intent= 'INQUIRY'
    data["intent"]=intent
    data["is_order"]=(intent == "ORDER")
    data["customer"] = (data.get("customer") or "Customer").strip()
    data["product"] = (data.get("product") or "").strip()

    try:
        data["quantity"] = int(data.get("quantity") or 1)
    except (ValueError, TypeError):
        data["quantity"] = 1
    if intent != "ORDER":
        data["quantity"] = 0 

    return data

if __name__ == "__main__":
    sample_message = "I want to order 2 Black Hoodies, my name is Suman."
    msg1 = "dai malai dui ota hoodie chaiyeko thyo kasari ho yesko price?"
    print("--- Test 1 (Inquiry) ---")
    print("Message:", msg1)
    print("AI Extracted:", extract_order_from_txt(msg1))

    # Test 2: Order in Romanized Nepali
    msg2 = "dai namaste, mero naam Suman ho. Malai 2 ta Black Hoodie pathaidinu na."
    print("\n--- Test 2 (Order) ---")
    print("Message:", msg2)
    print("AI Extracted:", extract_order_from_txt(msg2))

    print("Customer Message:", sample_message)
    order_data = extract_order_from_txt(sample_message)
    print("\nExtracted Data from AI:")
    print(order_data)
    print("Data Type:", type(order_data))
    