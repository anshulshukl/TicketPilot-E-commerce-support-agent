# Shipping SLA & Delivery Policy

## 1. Standard Delivery Timelines
- **Metro Cities** (Mumbai, Delhi, Bengaluru, Hyderabad, Chennai, Pune, Kolkata): **2–4 business days** from dispatch.
- **Rest of India (Tier-2 / Tier-3)**: **4–7 business days** from dispatch.
- **Carriers**: Delhivery, BlueDart, Xpressbees, Ekart.

## 2. Delayed Shipments
- If current time is past `estimated_delivery_at`, the shipment is marked **delayed**.
- Delays under 48 hours: share latest carrier checkpoint and revised ETA.
- Delays exceeding 48 hours past SLA: apologize, offer priority carrier follow-up, and escalate if the customer requests urgent intervention or compensation.

## 3. Lost-in-Transit Shipments
- A shipment with status `lost` or no tracking movement for **5+ days** past `estimated_delivery_at` is treated as **lost in transit**.
- Lost prepaid orders are eligible for a full refund (if `<= INR 5,000`, auto-refund; if `> INR 5,000`, escalate for human approval).

## 4. Partially Shipped Orders
- Multi-item orders may be dispatched from separate warehouses as split shipments.
- When status is `partially_shipped`, verify each shipment/item status: inform the customer which items are delivered/in transit and the dispatch ETA for remaining items.

## 5. Hinglish / Common Customer Terms
- Common queries: "order kahan pahuncha", "delivery late hai", "abhi tak nahi aaya", "packet kho gaya", "aadha order aaya".
