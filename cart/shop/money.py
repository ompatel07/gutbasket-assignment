"""Money is whole paise (int) everywhere. Floats cannot hold 0.1 exactly, so rupee sums drift."""


def percent_of(paise, basis_points):
    """basis_points / 100 percent of paise, rounded half up: 1500 basis points = 15%."""
    return (paise * basis_points + 5000) // 10000


def share(total, weights):
    """Split total paise across weights so the parts add up exactly (largest remainder method)."""
    whole = sum(weights)
    if not whole:
        return [0] * len(weights)
    parts = [total * w // whole for w in weights]
    leftover = total - sum(parts)
    by_remainder = sorted(range(len(weights)), key=lambda i: (total * weights[i]) % whole, reverse=True)
    for i in by_remainder[:leftover]:
        parts[i] += 1
    return parts


def rupees(paise):
    """For people: ₹1,234 or ₹1,234.50."""
    whole, part = divmod(paise, 100)
    return f"₹{whole:,}" + (f".{part:02d}" if part else "")
