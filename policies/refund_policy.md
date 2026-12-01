# Refund Policy (India Operations — INR)

## 1. Eligibility Windows
- **Standard Categories (`fashion`, `home_kitchen`)**: Eligible for return and refund within **10 calendar days** of `delivered_at`.
- **Electronics (`electronics`)**: Eligible within **7 calendar days** of `delivered_at`. Transit damage or wrong item shipped qualifies for full refund; minor dissatisfaction beyond 7 days is ineligible.
- **Non-Refundable Categories**: `groceries_perishables`, `innerwear`, `beauty_personal_care`, and `digital_gift_cards` are **non-refundable** for change-of-mind returns.
  - **Exception**: If an item in a non-refundable category arrives **damaged**, **expired**, **wrong item**, or is **lost in transit**, it qualifies for a refund.

## 2. High-Value Refund Threshold
- Any refund exceeding **INR 5,000** (`amount > 5000`) requires **human approval** via escalation.
- Automated agents must **never** auto-issue a refund above INR 5,000; they must escalate with priority `high` and summarize the order and eligibility check.

## 3. Caps, Partial Refunds & Idempotency
- Cumulative refunds on an order must never exceed the original order value (`order.total_inr`).
- Pre-paid orders (`upi`, `card`, `netbanking`) are refunded to the original payment source in 3–5 business days.
- Cash-on-Delivery (`cod`) orders are refunded via UPI/bank transfer link after verification.
- Duplicate refund requests for the same incident must be idempotent and must not create double payouts.

## 4. Hinglish / Common Customer Terms
- Customers may write in English or Hinglish (e.g., "paise wapas chahiye", "refund kab aayega", "broken mila", "kharab product", "galat item"). Treat these identically under the same eligibility rules.
