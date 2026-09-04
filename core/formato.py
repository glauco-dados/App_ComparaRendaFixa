"""Conversões e formatação em padrão brasileiro."""

from __future__ import annotations


def pct_to_decimal(x: float) -> float:
    return float(x) / 100


def decimal_to_pct(x: float) -> float:
    return float(x) * 100


def formata_moeda(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def formata_pct(v: float) -> str:
    return f"{v * 100:,.2f}%".replace(",", "X").replace(".", ",").replace("X", ".")


def parse_moeda_brl(texto: str) -> float:
    limpo = texto.replace("R$", "").strip().replace(".", "").replace(",", ".")
    try:
        return float(limpo) if limpo else 0.0
    except ValueError:
        return 0.0
