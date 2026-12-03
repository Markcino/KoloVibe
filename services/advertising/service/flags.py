"""Closed capability flags for Advertising (DEC-P2-25; DR-AD-01, DR-AD-27; DEC-P2-10).

Each flag is a reviewed constant, not an environment setting: opening one needs an owner decision and a reviewed
code change, so no deployment file or variable can turn live advertising on. EXTERNAL_DESTINATIONS guards a built
path (destinations.py refuses while it is closed). The other three guard paths that do not exist yet: they are closed
because nothing they would open is built, and each path must check its flag when it lands (A4, A5, A7).
"""

# Ad decisions, impressions and clicks (A4, A5). Approved campaigns stay `approved`; none becomes scheduled or active.
LIVE_DELIVERY = False
# Spend, budget reservations and billable events (A7). No budget is consumed or reserved.
PAID_DELIVERY = False
# Advertiser purchase and payment channels (PAY-D2, DEC-P2-10). No charge, payment or collection path exists.
PAYMENT_CHANNELS = False
# Outward `external_https` creative destinations (DR-AD-27; DR-BZ-28: none in the first release). The validator in
# destinations.py is built and tested, but a creative cannot store such a destination while this is closed.
EXTERNAL_DESTINATIONS = False
