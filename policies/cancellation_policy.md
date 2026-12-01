# Order Cancellation Policy

## 1. Pre-Dispatch Cancellation (Allowed)
- Orders with status `processing` (or shipment status `label_created`) have **not yet been handed to the courier**.
- These orders can be **cancelled immediately** upon customer request.
- If the order was prepaid (`upi`, `card`, `netbanking`), cancelling triggers a full refund subject to the INR 5,000 auto-refund threshold (orders above INR 5,000 are cancelled or escalated per refund approval rules).

## 2. Post-Dispatch Cancellation (Not Allowed Directly)
- Orders with status `in_transit`, `out_for_delivery`, `delayed`, or `partially_shipped` (where at least one item has already dispatched) **cannot be cancelled** in transit.
- Advise the customer to refuse delivery at the doorstep; once returned to origin (RTO), a refund is processed per the Refund Policy.

## 3. Terminal States
- Orders already marked `delivered` cannot be cancelled — direct the customer to the Return/Refund workflow instead.
- Orders already marked `cancelled` should be confirmed as cancelled along with refund status if prepaid.

## 4. Hinglish / Common Customer Terms
- Common queries: "order cancel karna hai", "galti se order ho gaya", "ab nahi chahiye", "cancel kar do".
