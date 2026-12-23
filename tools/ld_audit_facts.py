"""World accounts from the complete EFW snapshot, independent of EFJ sampling."""

CAPITAL_KEYS = ("cap_active", "cap_sleep", "cap_liq")
HOUSEHOLD_KEYS = ("pop_week", "pop_month")
ACCOUNT_KEYS = CAPITAL_KEYS + HOUSEHOLD_KEYS + ("cap_residual", "bc_late")


def account_facts(row):
    """Preserve missing legacy fields. A residual can include unallocated local accounts."""
    facts = {k: row[k] for k in ACCOUNT_KEYS if k in row}
    if "bkcap" in row and all(k in row for k in CAPITAL_KEYS):
        facts["cap_residual"] = round(row["bkcap"] - sum(row[k] for k in CAPITAL_KEYS), 5)
    return facts


def book_status(row):
    if "liquidating" not in row or "dormant" not in row:
        return "unknown"
    if row["liquidating"]:
        return "liquidating"
    return "dormant" if row["dormant"] else "active"
