"""Supplier name matching: case-insensitive exact match after trimming."""


def supplier_key(name: str) -> str:
    return name.strip().casefold()
